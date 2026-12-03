"""FastAPI application factory for the JATAYU backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router
from src.config import Settings, get_settings
from src.db import init_db
from src.seed import seed_demo_certificates

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure a FastAPI application.

    Args:
        settings: Optional settings override.

    Returns:
        Configured FastAPI application.
    """
    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """Initialize database tables and seed demo certificates on startup."""
        await init_db()
        try:
            await seed_demo_certificates()
        except Exception:
            logger.exception("failed to seed demo certificates")
        yield

    app = FastAPI(
        title="JATAYU Forensic Resurrection Engine",
        description="Evidence-backed death certificates and verified resurrection plans for abandoned repositories.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.get("/", tags=["meta"])
    async def root() -> dict[str, str]:
        """Return a short service banner."""
        return {"service": "JATAYU", "docs": "/docs", "api": "/api/v1"}

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("src.main:app", host="127.0.0.1", port=8000)
