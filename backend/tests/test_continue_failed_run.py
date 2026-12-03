"""A failed step must not throw away finished work: the job continues from the step that failed."""

import uuid
from typing import Any, Dict, Iterator, List, Tuple
from unittest.mock import MagicMock

import groq
import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver

from app.api import pipeline as pipeline_api
from app.db.session import get_db
from app.graphs import parent as parent_mod
from app.graphs.checkpointer import checkpointer_manager
from app.main import app
from app.services import llm
from app.specs.outputs import CriticVerdict
from tests.test_master_pipeline import _FakeSession, _InMemoryStore, _install_mock_stage2_stage3

POINTS = {"hook_and_title": 28, "discoverability": 24, "formatting": 23, "factual_accuracy": 20}


@pytest.fixture
def studio(monkeypatch: pytest.MonkeyPatch) -> Iterator[Tuple[TestClient, str, Dict[str, MagicMock]]]:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    store = _InMemoryStore()
    _post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)
    spies = {}
    for name in ("run_video_ingestion", "run_web_research", "run_seo_strategy"):
        spies[name] = MagicMock(side_effect=getattr(parent_mod, name))
        monkeypatch.setattr(parent_mod, name, spies[name])
    checkpointer_manager.use_in_memory_checkpointer(InMemorySaver())
    pipeline_api._PENDING_RUNS.clear()

    def _db() -> Iterator[Any]:
        yield _FakeSession(store)

    app.dependency_overrides[get_db] = _db
    try:
        client = TestClient(app)
        start = client.post("/api/pipeline/start", json={
            "asset_ids": [str(asset.id)], "post_type": "short_video", "target_placements": ["youtube_shorts"], "language": "english"})
        yield client, start.json()["post_id"], spies
    finally:
        app.dependency_overrides.pop(get_db, None)
        checkpointer_manager.close()


def _stream(client: TestClient, post_id: str) -> str:
    return client.get(f"/api/pipeline/{post_id}/stream").text


def _fail_once(spy: MagicMock) -> None:
    real = spy.side_effect
    calls: List[int] = []

    def _side(**kw: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("Request too large")
        return real(**kw)

    spy.side_effect = _side


def test_a_failed_seo_step_continues_without_transcribing_or_researching_again(studio: Any) -> None:
    client, post_id, spies = studio
    _fail_once(spies["run_seo_strategy"])
    assert "event: error" in _stream(client, post_id)

    second = _stream(client, post_id)

    assert "event: interrupt" in second
    assert spies["run_video_ingestion"].call_count == 1
    assert spies["run_web_research"].call_count == 1
    assert spies["run_seo_strategy"].call_count == 2


def test_the_job_says_it_can_be_continued(studio: Any) -> None:
    client, post_id, spies = studio
    _fail_once(spies["run_seo_strategy"])
    _stream(client, post_id)
    assert client.get(f"/api/pipeline/{post_id}/state").json()["can_continue"] is True

    _stream(client, post_id)

    assert client.get(f"/api/pipeline/{post_id}/state").json()["can_continue"] is False


def test_a_job_that_is_still_running_is_not_started_twice(studio: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    client, post_id, spies = studio
    monkeypatch.setattr(pipeline_api, "_RUNNING", {post_id})

    assert "still running" in _stream(client, post_id)
    assert spies["run_video_ingestion"].call_count == 0


def test_regenerate_can_be_pressed_again_after_it_failed(studio: Any) -> None:
    client, post_id, spies = studio
    _stream(client, post_id)
    _fail_once(spies["run_seo_strategy"])
    body = {"action": "regenerate", "feedback": "Punchier"}
    assert client.post(f"/api/pipeline/{post_id}/resume", json=body).status_code == 500

    again = client.post(f"/api/pipeline/{post_id}/resume", json={**body, "feedback": "Shorter hook"})

    assert again.status_code == 200, again.text
    assert again.json()["is_interrupted"] is True
    assert "Shorter hook" in spies["run_seo_strategy"].call_args.kwargs["user_instructions"]


# ---- the crash itself: main AI fails, then the backup refuses the request ----
def test_if_the_backup_refuses_a_big_request_the_main_ai_is_tried_again() -> None:
    main_calls: List[int] = []

    def _main(_m: Any) -> Any:
        main_calls.append(1)
        if len(main_calls) == 1:
            raise RuntimeError("main AI timed out")
        return {"seo_score": 95, "passed": True}

    def _backup(_m: Any) -> Any:
        response = httpx.Response(413, request=httpx.Request("POST", "https://api.groq.com"))
        raise groq.APIStatusError("Request too large: Limit 8000, Requested 8303", response=response, body=None)

    out, tel = llm.invoke_structured_with_telemetry(
        CriticVerdict, ["x"], primary_override=RunnableLambda(_main), fallback_override=RunnableLambda(_backup)
    )

    assert out.seo_score == 95
    assert tel["llm_provider"] == "agnes"


@pytest.mark.parametrize(
    "breakdown",
    [
        {"hook_and_title": {**POINTS, "hook_and_title_note": "Clear."}},  # everything inside the first category
        {k: {k: v, f"{k}_note": "Clear."} for k, v in POINTS.items()},  # each category wrapped in itself
    ],
)
def test_grades_nested_one_level_too_deep_are_read(breakdown: Dict[str, Any]) -> None:
    verdict = CriticVerdict.model_validate({"seo_score": 95, "passed": True, "score_breakdown": breakdown})

    assert {k: getattr(verdict.score_breakdown, k) for k in POINTS} == POINTS
    assert verdict.score_breakdown.hook_and_title_note == "Clear."


def test_a_missing_total_is_added_up_from_the_categories() -> None:
    assert CriticVerdict.model_validate({"passed": True, "score_breakdown": POINTS}).seo_score == 95


def test_a_missing_total_without_all_categories_is_still_an_error() -> None:
    with pytest.raises(ValueError):
        CriticVerdict.model_validate({"passed": True, "score_breakdown": {"hook_and_title": 28}})


def test_the_old_version_can_still_be_approved_after_regenerate_failed(studio: Any) -> None:
    client, post_id, spies = studio
    _stream(client, post_id)
    _fail_once(spies["run_seo_strategy"])
    client.post(f"/api/pipeline/{post_id}/resume", json={"action": "regenerate", "feedback": "Punchier"})

    approved = client.post(f"/api/pipeline/{post_id}/resume", json={"action": "approve"})

    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
