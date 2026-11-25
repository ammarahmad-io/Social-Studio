"""3-Layer Rate-Limited Structured LLM Service (Agnes AI Primary + Groq Failover).

Layer 1: Proactive token-bucket pacing via LangChain InMemoryRateLimiter.
Layer 2: Reactive exponential backoff with jitter via .with_retry().
Layer 3: Automatic provider failover to Groq (llama-3.3-70b-versatile) via .with_fallbacks()
         and explicit telemetry-preserving failover in invoke_structured_with_telemetry().
"""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

import groq
import openai
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Layer 1: Shared proactive token-bucket rate limiter across all Agnes calls
AGNES_RATE_LIMITER = InMemoryRateLimiter(
    requests_per_second=max(0.05, settings.AGNES_RPM_LIMIT / 60.0),
    check_every_n_seconds=0.1,
    max_bucket_size=3,
)

OPENAI_RETRY_EXCEPTIONS = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.InternalServerError,
    openai.APIConnectionError,
)

GROQ_RETRY_EXCEPTIONS = (
    groq.RateLimitError,
    groq.APITimeoutError,
    groq.InternalServerError,
    groq.APIConnectionError,
)


def build_agnes_structured_runnable(
    schema: Type[T],
    temperature: float = 0.2,
    stop_after_attempt: int = 3,
) -> Runnable:
    """Build primary Agnes ChatOpenAI structured output runnable with Layer 1 + Layer 2."""
    if not settings.AGNES_API_KEY:
        raise RuntimeError("AGNES_API_KEY is not configured in backend/.env.")

    # max_retries=0 disables hidden OpenAI SDK retries so LangChain's .with_retry() owns backoff
    base_llm = ChatOpenAI(
        model=settings.AGNES_MODEL,
        api_key=settings.AGNES_API_KEY,  # type: ignore[arg-type]
        base_url=settings.AGNES_BASE_URL,
        temperature=temperature,
        max_retries=0,
        timeout=45.0,
        rate_limiter=AGNES_RATE_LIMITER,
    )
    # CRITICAL ORDERING: .with_structured_output() FIRST, then .with_retry()
    structured = base_llm.with_structured_output(schema, method="function_calling")
    return structured.with_retry(
        retry_if_exception_type=OPENAI_RETRY_EXCEPTIONS,
        wait_exponential_jitter=True,
        stop_after_attempt=stop_after_attempt,
    )


def build_groq_structured_runnable(
    schema: Type[T],
    temperature: float = 0.2,
    stop_after_attempt: int = 3,
) -> Runnable:
    """Build fallback Groq ChatGroq structured output runnable with Layer 2 retry."""
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured in backend/.env.")

    base_groq = ChatGroq(
        model=settings.GROQ_FALLBACK_TEXT_MODEL,
        api_key=settings.GROQ_API_KEY,  # type: ignore[arg-type]
        temperature=temperature,
        max_retries=0,
        timeout=45.0,
    )
    # CRITICAL ORDERING: .with_structured_output() FIRST, then .with_retry()
    structured = base_groq.with_structured_output(schema, method="function_calling")
    return structured.with_retry(
        retry_if_exception_type=GROQ_RETRY_EXCEPTIONS,
        wait_exponential_jitter=True,
        stop_after_attempt=stop_after_attempt,
    )


def build_resilient_structured_chain(
    schema: Type[T],
    temperature: float = 0.2,
) -> Runnable:
    """Build a single LangChain Runnable with Layer 1 + Layer 2 + Layer 3 (.with_fallbacks)."""
    primary = build_agnes_structured_runnable(schema, temperature=temperature)
    fallback = build_groq_structured_runnable(schema, temperature=temperature)
    return primary.with_fallbacks([fallback])


def invoke_structured_with_telemetry(
    schema: Type[T],
    messages: List[Any],
    primary_override: Optional[Runnable] = None,
    fallback_override: Optional[Runnable] = None,
) -> Tuple[T, Dict[str, Any]]:
    """Invoke Agnes primary (Layer 1 + 2), failing over to Groq (Layer 3) with full telemetry."""
    start = time.perf_counter()
    fallback_reason: Optional[str] = None

    # Attempt Primary (Agnes AI)
    primary_runnable = primary_override
    if primary_runnable is None and settings.AGNES_API_KEY:
        try:
            primary_runnable = build_agnes_structured_runnable(schema)
        except Exception as exc:  # noqa: BLE001
            fallback_reason = f"Agnes setup error: {exc}"
    elif primary_runnable is None:
        fallback_reason = "AGNES_API_KEY not set in environment."

    if primary_runnable is not None:
        try:
            result = primary_runnable.invoke(messages)
            if not isinstance(result, schema):
                result = schema.model_validate(result)
            latency_ms = int((time.perf_counter() - start) * 1000)
            return result, {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": latency_ms,
            }
        except Exception as exc:  # noqa: BLE001
            fallback_reason = f"{type(exc).__name__}: {str(exc)[:240]}"
            logger.warning("Agnes primary LLM failed (%s); failing over to Groq.", fallback_reason)

    # Layer 3 Failover: Groq (llama-3.3-70b-versatile)
    fallback_runnable = fallback_override or build_groq_structured_runnable(schema)
    result = fallback_runnable.invoke(messages)
    if not isinstance(result, schema):
        result = schema.model_validate(result)
    latency_ms = int((time.perf_counter() - start) * 1000)
    return result, {
        "llm_provider": "groq_fallback",
        "llm_model": settings.GROQ_FALLBACK_TEXT_MODEL,
        "fallback_triggered": True,
        "fallback_reason": fallback_reason,
        "latency_ms": latency_ms,
    }


def build_agnes_vision_structured_runnable(
    schema: Type[T],
    temperature: float = 0.2,
    stop_after_attempt: int = 3,
) -> Runnable:
    """Build primary Agnes Vision structured output runnable sharing Layer 1 + Layer 2."""
    if not settings.AGNES_API_KEY:
        raise RuntimeError("AGNES_API_KEY is not configured in backend/.env.")

    base_llm = ChatOpenAI(
        model=settings.AGNES_VISION_MODEL,
        api_key=settings.AGNES_API_KEY,  # type: ignore[arg-type]
        base_url=settings.AGNES_BASE_URL,
        temperature=temperature,
        max_retries=0,
        timeout=60.0,
        rate_limiter=AGNES_RATE_LIMITER,
    )
    structured = base_llm.with_structured_output(schema, method="function_calling")
    return structured.with_retry(
        retry_if_exception_type=OPENAI_RETRY_EXCEPTIONS,
        wait_exponential_jitter=True,
        stop_after_attempt=stop_after_attempt,
    )


def build_groq_vision_structured_runnable(
    schema: Type[T],
    temperature: float = 0.2,
    stop_after_attempt: int = 3,
) -> Runnable:
    """Build fallback Groq Vision (qwen/qwen3.8-27b) structured output runnable."""
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured in backend/.env.")

    base_groq = ChatGroq(
        model=settings.GROQ_FALLBACK_VISION_MODEL,
        api_key=settings.GROQ_API_KEY,  # type: ignore[arg-type]
        temperature=temperature,
        max_retries=0,
        timeout=60.0,
    )
    structured = base_groq.with_structured_output(schema, method="function_calling")
    return structured.with_retry(
        retry_if_exception_type=GROQ_RETRY_EXCEPTIONS,
        wait_exponential_jitter=True,
        stop_after_attempt=stop_after_attempt,
    )


def invoke_vision_structured_with_telemetry(
    schema: Type[T],
    messages: List[Any],
    primary_override: Optional[Runnable] = None,
    fallback_override: Optional[Runnable] = None,
) -> Tuple[T, Dict[str, Any]]:
    """Invoke Agnes Vision primary (Layer 1 + 2), failing over to Groq Vision (Layer 3)."""
    start = time.perf_counter()
    fallback_reason: Optional[str] = None

    primary_runnable = primary_override
    if primary_runnable is None and settings.AGNES_API_KEY:
        try:
            primary_runnable = build_agnes_vision_structured_runnable(schema)
        except Exception as exc:  # noqa: BLE001
            fallback_reason = f"Agnes Vision setup error: {exc}"
    elif primary_runnable is None:
        fallback_reason = "AGNES_API_KEY not set in environment."

    if primary_runnable is not None:
        try:
            result = primary_runnable.invoke(messages)
            if not isinstance(result, schema):
                result = schema.model_validate(result)
            latency_ms = int((time.perf_counter() - start) * 1000)
            return result, {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_VISION_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": latency_ms,
            }
        except Exception as exc:  # noqa: BLE001
            fallback_reason = f"{type(exc).__name__}: {str(exc)[:240]}"
            logger.warning("Agnes Vision LLM failed (%s); failing over to Groq Vision.", fallback_reason)

    fallback_runnable = fallback_override or build_groq_vision_structured_runnable(schema)
    result = fallback_runnable.invoke(messages)
    if not isinstance(result, schema):
        result = schema.model_validate(result)
    latency_ms = int((time.perf_counter() - start) * 1000)
    return result, {
        "llm_provider": "groq_fallback",
        "llm_model": settings.GROQ_FALLBACK_VISION_MODEL,
        "fallback_triggered": True,
        "fallback_reason": fallback_reason,
        "latency_ms": latency_ms,
    }
