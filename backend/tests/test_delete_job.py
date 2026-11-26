"""DELETE /api/pipeline/{post_id} removes the whole job: media files, rows, and LangGraph thread."""

import uuid
from types import SimpleNamespace
from typing import Any, List

import pytest
from fastapi import HTTPException
from langgraph.checkpoint.memory import InMemorySaver

from app.api import pipeline as pipeline_api
from app.db.models import MediaAsset, Post
from app.graphs.checkpointer import checkpointer_manager


class _Result:
    def __init__(self, items: List[Any]) -> None:
        self._items = items

    def scalars(self) -> "_Result":
        return self

    def all(self) -> List[Any]:
        return list(self._items)


class _FakeDB:
    def __init__(self, post: Any, assets: List[Any]) -> None:
        self.post = post
        self.assets = assets
        self.deleted: List[Any] = []
        self.committed = False

    def get(self, model: Any, pk: Any) -> Any:
        return self.post if model is Post and self.post is not None and pk == self.post.id else None

    def execute(self, _stmt: Any) -> _Result:
        return _Result(self.assets)

    def delete(self, obj: Any) -> None:
        self.deleted.append(obj)

    def commit(self) -> None:
        self.committed = True


@pytest.fixture()
def removed_files(monkeypatch: pytest.MonkeyPatch) -> List[Any]:
    removed: List[Any] = []
    monkeypatch.setattr(pipeline_api, "get_active_storage_config", lambda _db: SimpleNamespace())
    monkeypatch.setattr(pipeline_api, "delete_stored_object", lambda asset, _cfg: removed.append(asset))
    return removed


def test_delete_job_removes_media_post_and_checkpoint_thread(removed_files: List[Any]) -> None:
    saver = InMemorySaver()
    checkpointer_manager.set_checkpointer(saver)
    thread_id = "post-thread-del"
    saver.put(
        {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}},
        {"v": 1, "id": "cp1", "ts": "2026-11-27T00:00:00+00:00", "channel_values": {}, "channel_versions": {}, "versions_seen": {}, "pending_sends": []},
        {},
        {},
    )
    assert saver.get_tuple({"configurable": {"thread_id": thread_id}}) is not None

    post = SimpleNamespace(id=uuid.uuid4(), thread_id=thread_id)
    asset = SimpleNamespace(id=uuid.uuid4(), file_size_bytes=4_800_000, spec=MediaAsset)
    db = _FakeDB(post, [asset])
    pipeline_api._PENDING_RUNS[str(post.id)] = {"post_id": str(post.id)}

    res = pipeline_api.delete_pipeline_post(post.id, db=db)  # type: ignore[arg-type]

    assert res == {"ok": True, "post_id": str(post.id), "deleted_assets": 1, "freed_bytes": 4_800_000}
    assert removed_files == [asset]
    assert asset in db.deleted and post in db.deleted and db.committed
    assert saver.get_tuple({"configurable": {"thread_id": thread_id}}) is None
    assert str(post.id) not in pipeline_api._PENDING_RUNS


def test_delete_job_404_for_unknown_post(removed_files: List[Any]) -> None:
    db = _FakeDB(None, [])
    with pytest.raises(HTTPException) as exc:
        pipeline_api.delete_pipeline_post(uuid.uuid4(), db=db)  # type: ignore[arg-type]
    assert exc.value.status_code == 404
