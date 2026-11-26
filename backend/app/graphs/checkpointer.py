"""Stage 4: Durable Neon PostgreSQL Checkpointer Lifecycle (Sync PostgresSaver)."""

import logging
import os
from typing import Any, Optional

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)


def _normalize_psycopg_dsn(database_url: str) -> str:
    """Convert SQLAlchemy's postgresql+psycopg:// DSN to standard postgresql:// for psycopg_pool."""
    dsn = (database_url or "").strip()
    if dsn.startswith("postgresql+psycopg://"):
        return "postgresql://" + dsn[len("postgresql+psycopg://") :]
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://") :]
    return dsn


class CheckpointerManager:
    """Manages a synchronous Neon PostgresSaver backed by psycopg_pool.ConnectionPool.

    Deliberately synchronous so it runs reliably on Windows without ProactorEventLoop
    restrictions and matches our synchronous SQLAlchemy sessions & Stage 2/3 subgraphs.
    """

    def __init__(self) -> None:
        self._pool: Optional[ConnectionPool] = None
        self._checkpointer: Optional[BaseCheckpointSaver] = None
        self._backend: str = "uninitialized"
        self._parent_graph: Optional[Any] = None

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def is_initialized(self) -> bool:
        return self._checkpointer is not None

    def init_postgres_checkpointer(self, database_url: str) -> BaseCheckpointSaver:
        """Open a Neon-safe psycopg ConnectionPool, instantiate PostgresSaver, and run .setup()."""
        self.close()
        dsn = _normalize_psycopg_dsn(database_url)
        pool = ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=5,
            open=True,
            # Neon's proxy drops idle client connections (and a laptop sleep severs SSL).
            # Validate on checkout so a dead socket is replaced instead of failing the run
            # with "consuming input failed: SSL connection has been closed unexpectedly",
            # and recycle idle connections before Neon closes them (mirrors SQLAlchemy's
            # pool_pre_ping=True / pool_recycle=300 in app/db/session.py).
            check=ConnectionPool.check_connection,
            max_idle=240,
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                "prepare_threshold": 0,
            },
        )
        try:
            checkpointer = PostgresSaver(pool)
            checkpointer.setup()
        except Exception:
            pool.close()
            raise

        self._pool = pool
        self._checkpointer = checkpointer
        self._backend = "postgres"
        self._parent_graph = None
        logger.info("LangGraph PostgresSaver initialized and checkpoint tables verified in Neon.")
        return checkpointer

    def use_in_memory_checkpointer(
        self, saver: Optional[InMemorySaver] = None
    ) -> BaseCheckpointSaver:
        """Explicitly attach an InMemorySaver (ONLY for offline unit tests)."""
        self.close()
        self._checkpointer = saver or InMemorySaver()
        self._backend = "memory"
        self._parent_graph = None
        logger.info("LangGraph InMemorySaver attached (offline test mode).")
        return self._checkpointer

    def set_checkpointer(self, checkpointer: BaseCheckpointSaver) -> None:
        """Override active checkpointer (used by automated tests)."""
        self.close()
        self._checkpointer = checkpointer
        self._backend = "custom"
        self._parent_graph = None

    def get_checkpointer(self) -> BaseCheckpointSaver:
        """Return active checkpointer; raises clearly if PostgresSaver failed to initialize."""
        if self._checkpointer is None:
            if os.environ.get("SOCIAL_STUDIO_OFFLINE_TEST") == "1":
                return self.use_in_memory_checkpointer()
            raise RuntimeError(
                "LangGraph checkpointer is not initialized. Verify DATABASE_URL and Neon connectivity."
            )
        return self._checkpointer

    def get_parent_graph(self) -> Any:
        """Return the compiled parent graph bound to the active checkpointer."""
        if self._parent_graph is None:
            from app.graphs.parent import build_parent_graph

            self._parent_graph = build_parent_graph(self.get_checkpointer())
        return self._parent_graph

    def close(self) -> None:
        """Cleanly close the psycopg connection pool on FastAPI shutdown."""
        if self._pool is not None:
            try:
                self._pool.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error closing PostgresSaver pool: %s", exc)
            finally:
                self._pool = None
        self._checkpointer = None
        self._parent_graph = None
        self._backend = "uninitialized"


checkpointer_manager = CheckpointerManager()
