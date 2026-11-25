import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ingest, research, search, specs, storage, strategy, uploads
from app.config import settings
from app.db.session import init_db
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
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="0.2.0",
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


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "env": settings.APP_ENV}
