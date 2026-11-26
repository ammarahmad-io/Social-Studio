"""Groq fallback must wait out a 429 (per Retry-After / "try again in Xs") instead of failing the run."""

from typing import Any, List

import groq
import httpx
import openai
import pytest
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from app.services import llm as llm_service


class Ping(BaseModel):
    reply: str


def _groq_429(message: str, retry_after: str | None = None) -> groq.RateLimitError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    response = httpx.Response(status_code=429, headers=headers, request=request)
    return groq.RateLimitError(message=message, response=response, body={"error": {"message": message}})


def _agnes_down(_messages: Any) -> Ping:
    request = httpx.Request("POST", "https://apihub.agnes-ai.com/v1/chat/completions")
    raise openai.APITimeoutError(request=request)


@pytest.fixture()
def sleeps(monkeypatch: pytest.MonkeyPatch) -> List[float]:
    recorded: List[float] = []
    monkeypatch.setattr(llm_service.time, "sleep", lambda s: recorded.append(s))
    return recorded


def test_groq_fallback_waits_for_retry_after_header_then_succeeds(sleeps: List[float]) -> None:
    calls = {"n": 0}

    def _groq(_messages: Any) -> Ping:
        calls["n"] += 1
        if calls["n"] == 1:
            raise _groq_429("Rate limit reached for model on tokens per minute (TPM)", retry_after="19")
        return Ping(reply="ok")

    result, telemetry = llm_service.invoke_structured_with_telemetry(
        Ping,
        messages=[{"role": "user", "content": "hi"}],
        primary_override=RunnableLambda(_agnes_down),
        fallback_override=RunnableLambda(_groq),
    )

    assert result.reply == "ok"
    assert calls["n"] == 2
    assert telemetry["llm_provider"] == "groq_fallback"
    assert len(sleeps) == 1 and 19 <= sleeps[0] <= 21


def test_groq_wait_parsed_from_message_when_header_missing(sleeps: List[float]) -> None:
    calls = {"n": 0}

    def _groq(_messages: Any) -> Ping:
        calls["n"] += 1
        if calls["n"] == 1:
            raise _groq_429("Rate limit reached ... Please try again in 19.2675s. Need more tokens?")
        return Ping(reply="ok")

    result, _ = llm_service.invoke_structured_with_telemetry(
        Ping,
        messages=[{"role": "user", "content": "hi"}],
        primary_override=RunnableLambda(_agnes_down),
        fallback_override=RunnableLambda(_groq),
    )

    assert result.reply == "ok"
    assert len(sleeps) == 1 and 19.2 <= sleeps[0] <= 21


def test_groq_gives_up_after_max_attempts(sleeps: List[float]) -> None:
    def _groq(_messages: Any) -> Ping:
        raise _groq_429("Rate limit reached. Please try again in 2s.")

    with pytest.raises(groq.RateLimitError):
        llm_service.invoke_structured_with_telemetry(
            Ping,
            messages=[{"role": "user", "content": "hi"}],
            primary_override=RunnableLambda(_agnes_down),
            fallback_override=RunnableLambda(_groq),
        )
    assert len(sleeps) == llm_service.RATE_LIMIT_MAX_ATTEMPTS - 1


def test_rate_limit_wait_is_capped() -> None:
    err = _groq_429("Please try again in 7m12s.")
    assert llm_service.rate_limit_wait_seconds(err, attempt=1) == llm_service.RATE_LIMIT_MAX_WAIT_SEC
