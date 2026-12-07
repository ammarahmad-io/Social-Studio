"""Unified Dual Web Search Service: Wigolo Local REST + Tavily Cloud API with Auto-Fallback."""

import logging
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from tavily import TavilyClient

from app.config import settings
from app.db.models import SearchSetting
from app.services.storage import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

EXCERPT_MAX_CHARS = 3000


class SearchProviderError(Exception):
    """Raised when a search provider call fails."""


# --------------------------------------------------------------------------- #
# Masking & Active Config Helpers
# --------------------------------------------------------------------------- #
def validate_tavily_key_format(raw_key: str) -> str:
    """Validate that a Tavily API key is a clean single-line ASCII token starting with 'tvly-'."""
    cleaned = raw_key.strip()
    if (
        not cleaned
        or not cleaned.isascii()
        or any(ch.isspace() for ch in cleaned)
        or len(cleaned) > 256
        or not cleaned.startswith("tvly-")
    ):
        raise ValueError(
            "Invalid Tavily API key format. Expected a single-line ASCII key starting with 'tvly-'."
        )
    return cleaned


def mask_api_key(raw_key: str) -> str:
    """Return a safe masked hint like 'tvly-••••9a4c'."""
    cleaned = raw_key.strip()
    if len(cleaned) <= 9:
        return f"{cleaned[:2]}••••{cleaned[-2:]}" if len(cleaned) >= 4 else "••••"
    return f"{cleaned[:5]}••••{cleaned[-4:]}"


def get_active_search_config(db: Session) -> SearchSetting:
    """Load singleton SearchSetting row from Neon, auto-seeding from .env on first run."""
    cfg = db.execute(
        select(SearchSetting).order_by(SearchSetting.updated_at.asc()).limit(1)
    ).scalar_one_or_none()
    if cfg is not None:
        return cfg

    encrypted_key: Optional[str] = None
    hint: Optional[str] = None
    if settings.TAVILY_API_KEY:
        encrypted_key = encrypt_secret(settings.TAVILY_API_KEY)
        hint = mask_api_key(settings.TAVILY_API_KEY)

    cfg = SearchSetting(
        preferred_provider=settings.DEFAULT_SEARCH_PROVIDER,
        auto_fallback=True,
        wigolo_base_url=settings.WIGOLO_BASE_URL,
        tavily_api_key_encrypted=encrypted_key,
        tavily_key_hint=hint,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


def resolve_tavily_key(search_cfg: SearchSetting) -> Optional[str]:
    """Decrypt saved Tavily key in memory, falling back to env TAVILY_API_KEY if DB is empty/invalid."""
    if search_cfg.tavily_api_key_encrypted:
        try:
            decrypted = decrypt_secret(search_cfg.tavily_api_key_encrypted)
            return validate_tavily_key_format(decrypted)
        except ValueError as exc:
            logger.warning("Stored Tavily key invalid or unreadable (%s); checking env fallback.", exc)
    if settings.TAVILY_API_KEY:
        try:
            return validate_tavily_key_format(settings.TAVILY_API_KEY)
        except ValueError:
            return None
    return None


def has_tavily_key(search_cfg: SearchSetting) -> bool:
    return bool(search_cfg.tavily_api_key_encrypted or settings.TAVILY_API_KEY)


# --------------------------------------------------------------------------- #
# Wigolo Local REST Adapter (httpx)
# --------------------------------------------------------------------------- #
def test_wigolo_connection(base_url: str) -> Tuple[bool, str]:
    clean_url = base_url.rstrip("/")
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(f"{clean_url}/health")
            if 200 <= resp.status_code < 300:
                return True, f"Connected to Wigolo local daemon at {clean_url}."
            return False, f"Wigolo returned HTTP {resp.status_code} at {clean_url}/health."
    except (httpx.HTTPError, OSError):
        return (
            False,
            f"Wigolo daemon not reachable at {clean_url}. Start it locally with: npx wigolo serve",
        )


def _normalize_wigolo_items(
    raw_items: Any, query_label: str
) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    if not isinstance(raw_items, list):
        return normalized
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or item.get("link") or "").strip()
        if not url:
            continue
        title = str(item.get("title") or url).strip()
        snippet = str(
            item.get("snippet")
            or item.get("description")
            or item.get("content")
            or ""
        ).strip()
        score_raw = item.get("score")
        score = float(score_raw) if isinstance(score_raw, (int, float)) else None
        normalized.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "score": score,
                "query": str(item.get("query") or query_label),
                "provider": "wigolo",
            }
        )
    return normalized


def wigolo_search(
    base_url: str, queries: List[str], max_results: int = 5
) -> List[Dict[str, Any]]:
    """Call POST {base_url}/v1/search on Wigolo daemon and normalize results."""
    clean_url = base_url.rstrip("/")
    clean_queries = [q.strip() for q in queries if q and q.strip()]
    if not clean_queries:
        return []

    hits: List[Dict[str, Any]] = []
    with httpx.Client(timeout=settings.WIGOLO_TIMEOUT_SEC) as client:
        # Try batch query payload first; fall back to per-query string payload if daemon returns 400/422
        resp = client.post(
            f"{clean_url}/v1/search",
            json={"query": clean_queries, "max_results": max_results},
        )
        if resp.status_code in (400, 422):
            for q in clean_queries:
                q_resp = client.post(
                    f"{clean_url}/v1/search",
                    json={"query": q, "max_results": max_results},
                )
                q_resp.raise_for_status()
                body = q_resp.json()
                raw_list = (
                    body
                    if isinstance(body, list)
                    else body.get("results") or body.get("items") or body.get("data") or []
                )
                hits.extend(_normalize_wigolo_items(raw_list, q))
            return hits

        resp.raise_for_status()
        body = resp.json()

        # Handle batch response shapes: list[dict], {"results": [...]}, {"batches": [{"query":..., "results":[...]}]}
        if isinstance(body, list):
            hits.extend(_normalize_wigolo_items(body, clean_queries[0]))
        elif isinstance(body, dict):
            if isinstance(body.get("batches"), list):
                for batch in body["batches"]:
                    q_label = str(batch.get("query") or clean_queries[0])
                    hits.extend(_normalize_wigolo_items(batch.get("results") or [], q_label))
            else:
                raw_list = body.get("results") or body.get("items") or body.get("data") or []
                hits.extend(_normalize_wigolo_items(raw_list, clean_queries[0]))
    return hits


def wigolo_fetch_urls(base_url: str, urls: List[str]) -> List[Dict[str, Any]]:
    """Call POST {base_url}/v1/fetch for each reference URL (capped & truncated to 3,000 chars)."""
    clean_url = base_url.rstrip("/")
    capped = [u.strip() for u in urls if u and u.strip()][: settings.RESEARCH_MAX_REFERENCE_URLS]
    if not capped:
        return []

    fetched: List[Dict[str, Any]] = []
    with httpx.Client(timeout=settings.WIGOLO_TIMEOUT_SEC) as client:
        for url in capped:
            try:
                resp = client.post(f"{clean_url}/v1/fetch", json={"url": url})
                resp.raise_for_status()
                body = resp.json() if resp.content else {}
                title = str(body.get("title") or url).strip()
                raw_content = str(
                    body.get("content")
                    or body.get("markdown")
                    or body.get("text")
                    or body.get("excerpt")
                    or ""
                ).strip()
                fetched.append(
                    {
                        "url": url,
                        "title": title,
                        "content_excerpt": raw_content[:EXCERPT_MAX_CHARS],
                        "ok": True,
                        "error": None,
                    }
                )
            except (httpx.HTTPError, ValueError) as exc:
                fetched.append(
                    {
                        "url": url,
                        "title": url,
                        "content_excerpt": "",
                        "ok": False,
                        "error": str(exc)[:240],
                    }
                )
    return fetched


# --------------------------------------------------------------------------- #
# Tavily Cloud Adapter (tavily-python)
# --------------------------------------------------------------------------- #
def test_tavily_connection(api_key: Optional[str]) -> Tuple[bool, str]:
    if not api_key:
        return False, "Tavily API key is required."
    try:
        client = TavilyClient(api_key=api_key)
        client.search(query="test", max_results=1)
        return True, "Connected to Tavily API successfully."
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "401" in msg or "unauthorized" in msg.lower() or "invalid" in msg.lower():
            return False, "Invalid Tavily API key — check your key and try again."
        if "429" in msg or "quota" in msg.lower() or "limit" in msg.lower():
            return False, "Tavily API rate limit or quota exceeded."
        return False, f"Tavily connection failed: {msg[:240]}"


def tavily_search(
    api_key: str, queries: List[str], max_results: int = 5
) -> List[Dict[str, Any]]:
    """Run each keyword query via TavilyClient.search() and normalize hits."""
    clean_queries = [q.strip() for q in queries if q and q.strip()]
    if not clean_queries:
        return []

    client = TavilyClient(api_key=api_key)
    hits: List[Dict[str, Any]] = []
    for q in clean_queries:
        res = client.search(query=q, max_results=max_results, search_depth="basic")
        for item in res.get("results") or []:
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            score_raw = item.get("score")
            hits.append(
                {
                    "title": str(item.get("title") or url).strip(),
                    "url": url,
                    "snippet": str(item.get("content") or "").strip(),
                    "score": float(score_raw) if isinstance(score_raw, (int, float)) else None,
                    "query": q,
                    "provider": "tavily",
                }
            )
    return hits


def tavily_extract_urls(api_key: str, urls: List[str]) -> List[Dict[str, Any]]:
    """Extract reference URLs via TavilyClient.extract() and normalize both successes and failures."""
    capped = [u.strip() for u in urls if u and u.strip()][: settings.RESEARCH_MAX_REFERENCE_URLS]
    if not capped:
        return []

    client = TavilyClient(api_key=api_key)
    res = client.extract(urls=capped)
    out: List[Dict[str, Any]] = []

    for item in res.get("results") or []:
        url = str(item.get("url") or "").strip()
        raw_content = str(item.get("raw_content") or item.get("content") or "").strip()
        out.append(
            {
                "url": url,
                "title": str(item.get("title") or url).strip(),
                "content_excerpt": raw_content[:EXCERPT_MAX_CHARS],
                "ok": True,
                "error": None,
            }
        )

    for failed in res.get("failed_results") or []:
        url = str(failed.get("url") or "").strip()
        out.append(
            {
                "url": url,
                "title": url,
                "content_excerpt": "",
                "ok": False,
                "error": str(failed.get("error") or "Extraction failed")[:240],
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Deduplication & Resilient Dispatcher
# --------------------------------------------------------------------------- #
def _dedupe_hits(hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    deduped: List[Dict[str, Any]] = []
    for hit in hits:
        url = hit.get("url")
        if url and url not in seen:
            seen.add(url)
            deduped.append(hit)
    return deduped


def active_search_status(search_cfg: SearchSetting) -> Dict[str, Any]:
    """Which search the next research run will really use (same fallback order as execute_research_calls).

    Only Wigolo is checked live (a quick local health call); Tavily is assumed usable when a key is
    saved, so the status panel never spends Tavily credits.
    """
    preferred = search_cfg.preferred_provider
    wigolo_online, _ = test_wigolo_connection(search_cfg.wigolo_base_url or settings.WIGOLO_BASE_URL)
    tavily_ready = has_tavily_key(search_cfg)
    if preferred == "off":
        active = "off"
    elif preferred == "wigolo":
        active = "wigolo" if wigolo_online else "tavily" if search_cfg.auto_fallback and tavily_ready else "none"
    elif preferred == "tavily":
        active = "tavily" if tavily_ready else "wigolo" if search_cfg.auto_fallback and wigolo_online else "none"
    else:
        active = "none"
    return {"active": active, "preferred_provider": preferred, "wigolo_online": wigolo_online}


def execute_research_calls(
    search_cfg: SearchSetting,
    queries: List[str],
    reference_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run web search + reference URL fetch using preferred provider with resilient auto-fallback."""
    ref_urls = [u.strip() for u in (reference_urls or []) if u and u.strip()][
        : settings.RESEARCH_MAX_REFERENCE_URLS
    ]
    capped_queries = [q.strip() for q in queries if q and q.strip()][: settings.RESEARCH_MAX_QUERIES]
    max_results = settings.RESEARCH_MAX_RESULTS_PER_QUERY

    if search_cfg.preferred_provider == "off":
        return {
            "provider_used": "off",
            "fallback_triggered": False,
            "fallback_reason": None,
            "hits": [],
            "fetched_refs": [],
        }

    tavily_key = resolve_tavily_key(search_cfg)
    wigolo_url = (search_cfg.wigolo_base_url or settings.WIGOLO_BASE_URL).rstrip("/")

    # --- Primary: Wigolo Local ---
    if search_cfg.preferred_provider == "wigolo":
        try:
            hits = wigolo_search(wigolo_url, capped_queries, max_results=max_results)
            refs = wigolo_fetch_urls(wigolo_url, ref_urls) if ref_urls else []
            return {
                "provider_used": "wigolo",
                "fallback_triggered": False,
                "fallback_reason": None,
                "hits": _dedupe_hits(hits),
                "fetched_refs": refs,
            }
        except Exception as exc:  # noqa: BLE001
            err_reason = f"Wigolo failed ({type(exc).__name__}: {str(exc)[:160]})"
            logger.warning("%s", err_reason)
            if not search_cfg.auto_fallback:
                return {
                    "provider_used": "none",
                    "fallback_triggered": True,
                    "fallback_reason": f"{err_reason}. Auto-fallback is disabled.",
                    "hits": [],
                    "fetched_refs": [],
                }
            if tavily_key:
                try:
                    hits = tavily_search(tavily_key, capped_queries, max_results=max_results)
                    refs = tavily_extract_urls(tavily_key, ref_urls) if ref_urls else []
                    return {
                        "provider_used": "tavily",
                        "fallback_triggered": True,
                        "fallback_reason": "Wigolo unreachable; automatically switched to Tavily API.",
                        "hits": _dedupe_hits(hits),
                        "fetched_refs": refs,
                    }
                except Exception as tv_exc:  # noqa: BLE001
                    return {
                        "provider_used": "none",
                        "fallback_triggered": True,
                        "fallback_reason": f"Wigolo unreachable and Tavily fallback failed ({type(tv_exc).__name__}).",
                        "hits": [],
                        "fetched_refs": [],
                    }
            return {
                "provider_used": "none",
                "fallback_triggered": True,
                "fallback_reason": (
                    f"Wigolo unreachable at {wigolo_url} and no Tavily API key is configured. "
                    "Start Wigolo (`npx wigolo serve`) or add a Tavily key in Search Settings."
                ),
                "hits": [],
                "fetched_refs": [],
            }

    # --- Primary: Tavily Cloud ---
    if search_cfg.preferred_provider == "tavily":
        if tavily_key:
            try:
                hits = tavily_search(tavily_key, capped_queries, max_results=max_results)
                refs = tavily_extract_urls(tavily_key, ref_urls) if ref_urls else []
                return {
                    "provider_used": "tavily",
                    "fallback_triggered": False,
                    "fallback_reason": None,
                    "hits": _dedupe_hits(hits),
                    "fetched_refs": refs,
                }
            except Exception as exc:  # noqa: BLE001
                err_reason = f"Tavily API failed ({type(exc).__name__}: {str(exc)[:160]})"
                logger.warning("%s", err_reason)
        else:
            err_reason = "Tavily is selected but no Tavily API key is configured."

        if search_cfg.auto_fallback:
            ok, _ = test_wigolo_connection(wigolo_url)
            if ok:
                try:
                    hits = wigolo_search(wigolo_url, capped_queries, max_results=max_results)
                    refs = wigolo_fetch_urls(wigolo_url, ref_urls) if ref_urls else []
                    return {
                        "provider_used": "wigolo",
                        "fallback_triggered": True,
                        "fallback_reason": f"{err_reason} Automatically switched to Wigolo Local.",
                        "hits": _dedupe_hits(hits),
                        "fetched_refs": refs,
                    }
                except Exception as wg_exc:  # noqa: BLE001
                    err_reason = f"{err_reason}; Wigolo fallback also failed ({type(wg_exc).__name__})."

        return {
            "provider_used": "none",
            "fallback_triggered": True,
            "fallback_reason": err_reason,
            "hits": [],
            "fetched_refs": [],
        }

    return {
        "provider_used": "none",
        "fallback_triggered": False,
        "fallback_reason": f"Unknown search provider '{search_cfg.preferred_provider}'.",
        "hits": [],
        "fetched_refs": [],
    }
