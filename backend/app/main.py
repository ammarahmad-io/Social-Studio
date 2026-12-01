import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    competitors,
    ingest,
    oauth,
    pipeline,
    publish,
    research,
    search,
    specs,
    storage,
    strategy,
    uploads,
)
from app.config import settings
from app.db.session import init_db
from app.graphs.checkpointer import checkpointer_manager
from app.services.storage import get_upload_root

logger = logging.getLogger("social_studio")


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_upload_root()  # ensure LOCAL_UPLOAD_DIR exists
    try:
        init_db()
        logger.info("Database tables verified.")
    except Exception as exc:  # noqa: BLE001 — keep /health and /api/platform-specs available
        logger.error("Database initialisation failed (check DATABASE_URL): %s", exc)

    # Initialize durable LangGraph Neon PostgresSaver (InMemorySaver ONLY in explicit offline test mode)
    if not checkpointer_manager.is_initialized:
        offline_test = (
            os.environ.get("SOCIAL_STUDIO_OFFLINE_TEST") == "1"
            or settings.APP_ENV == "test"
        )
        if offline_test:
            checkpointer_manager.use_in_memory_checkpointer()
        else:
            try:
                checkpointer_manager.init_postgres_checkpointer(settings.DATABASE_URL)
            except Exception as exc:  # noqa: BLE001 — never silently hide bad Neon credentials
                logger.error(
                    "LangGraph PostgresSaver initialization failed (check DATABASE_URL): %s",
                    exc,
                )

    try:
        yield
    finally:
        # Close Postgres pool cleanly on shutdown (leave injected test savers undisturbed if needed)
        if checkpointer_manager.backend == "postgres":
            checkpointer_manager.close()


app = FastAPI(
    title=settings.APP_NAME,
    version="0.3.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(specs.router)
app.include_router(storage.router)
app.include_router(search.router)
app.include_router(uploads.router)
app.include_router(ingest.router)
app.include_router(research.router)
app.include_router(strategy.router)
app.include_router(pipeline.router)
app.include_router(oauth.router)
app.include_router(publish.router)
app.include_router(competitors.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
        "checkpointer": checkpointer_manager.backend,
    }
