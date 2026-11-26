"""The LangGraph checkpointer pool must never hand out a connection Neon already closed."""

from typing import Any, Dict

import pytest
from psycopg_pool import ConnectionPool

from app.graphs import checkpointer as cp


def test_checkpointer_pool_validates_connections_before_use(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: Dict[str, Any] = {}

    class FakePool:
        check_connection = staticmethod(ConnectionPool.check_connection)

        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        def close(self) -> None:
            pass

    class FakeSaver:
        def __init__(self, _pool: Any) -> None:
            pass

        def setup(self) -> None:
            pass

    monkeypatch.setattr(cp, "ConnectionPool", FakePool)
    monkeypatch.setattr(cp, "PostgresSaver", FakeSaver)

    manager = cp.CheckpointerManager()
    manager.init_postgres_checkpointer("postgresql+psycopg://u:p@ep-x-pooler.neon.tech/db")

    # Dead (idle-dropped / severed SSL) connections are detected and replaced on checkout.
    assert captured.get("check") is ConnectionPool.check_connection
    # Idle connections are recycled before Neon's proxy drops them.
    assert 0 < captured.get("max_idle", 0) <= 300
