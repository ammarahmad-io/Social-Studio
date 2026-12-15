import hmac
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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

# Public /api paths that external services (like Google OAuth redirect) hit directly.
_PUBLIC_API_PATHS = {"/api/oauth/youtube/callback"}


@app.middleware("http")
async def app_password_middleware(request: Request, call_next):
    """Optional single-user password lock. Inactive when APP_PASSWORD is unset."""
    expected = settings.APP_PASSWORD
    path = request.url.path
    if (
        expected
        and request.method != "OPTIONS"
        and path.startswith("/api/")
        and path not in _PUBLIC_API_PATHS
    ):
        provided = request.headers.get("X-App-Password") or request.query_params.get("token") or ""
        if not hmac.compare_digest(provided, expected):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing app password."},
            )
    return await call_next(request)


# Added AFTER app_password_middleware so CORSMiddleware runs outermost
# (ensuring 401 responses still carry Access-Control-Allow-Origin headers).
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


@app.post("/api/auth/verify", tags=["Health"])
def verify_auth():
    """Protected by app_password_middleware; returns ok if password is valid (or disabled)."""
    return {"ok": True}


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
        "checkpointer": checkpointer_manager.backend,
        "auth_required": bool(settings.APP_PASSWORD),
    }
