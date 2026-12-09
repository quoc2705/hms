from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_v1_router
from app.core.config import settings
from app.core.database import check_db_connection, engine
from app.core.exceptions import register_exception_handlers
import app.models  # noqa: F401 - ensure all 9 ORM models are registered on Base.metadata

logger = logging.getLogger("hms.lifecycle")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Startup initialization and graceful shutdown disposing DB engine pool."""
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    logger.info("HMS application started (env=%s)", settings.APP_ENV)
    try:
        yield
    finally:
        logger.info("Graceful shutdown: disposing database engine pool...")
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="Hotel Management System (HMS) — FastAPI + SQLAlchemy 2.0 + Alembic",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    allow_credentials = "*" not in settings.CORS_ORIGINS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router)

    @app.get("/api/v1/health", tags=["Health"])
    def health_check():
        db_ok = check_db_connection()
        return JSONResponse(
            status_code=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ok" if db_ok else "degraded",
                "database": "connected" if db_ok else "disconnected",
            },
        )

    return app


app = create_app()
