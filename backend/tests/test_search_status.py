"""The status panel shows the search that will really run: Wigolo while it's up, Tavily when it takes over."""

from typing import Any, Tuple

import pytest

from app.db.models import SearchSetting
from app.services import search_provider as sp


def _cfg(preferred: str = "wigolo", fallback: bool = True, key: bool = True) -> SearchSetting:
    return SearchSetting(
        preferred_provider=preferred, auto_fallback=fallback, wigolo_base_url="http://127.0.0.1:3333",
        tavily_api_key_encrypted="x" if key else None,
    )


def _wigolo(monkeypatch: pytest.MonkeyPatch, online: bool) -> None:
    monkeypatch.setattr(sp.settings, "TAVILY_API_KEY", None)
    monkeypatch.setattr(sp, "test_wigolo_connection", lambda _url: (online, "msg"))


@pytest.mark.parametrize(
    ("cfg", "online", "expected"),
    [
        (_cfg(), True, ("wigolo", True)),
        (_cfg(), False, ("tavily", False)),  # Wigolo is down, so Tavily takes over
        (_cfg(fallback=False), False, ("none", False)),
        (_cfg(key=False), False, ("none", False)),
        (_cfg("tavily"), False, ("tavily", False)),
        (_cfg("tavily", key=False), True, ("wigolo", True)),
        (_cfg("off"), True, ("off", True)),
    ],
)
def test_the_search_that_will_really_run(monkeypatch: pytest.MonkeyPatch, cfg: SearchSetting, online: bool, expected: Tuple[str, bool]) -> None:
    _wigolo(monkeypatch, online)

    status = sp.active_search_status(cfg)

    assert (status["active"], status["wigolo_online"]) == expected


def test_the_status_endpoint_uses_the_saved_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import search as api

    _wigolo(monkeypatch, False)
    monkeypatch.setattr(api, "get_active_search_config", lambda _db: _cfg())

    out: Any = api.read_search_status(db=None)

    assert (out.active, out.preferred_provider, out.wigolo_online) == ("tavily", "wigolo", False)
