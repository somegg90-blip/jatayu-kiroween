"""Tests for the FastAPI app factory."""

from fastapi import FastAPI

from src.config import Settings
from src.main import create_app


def test_create_app_registers_routes() -> None:
    """The factory returns an app with the JATAYU router attached."""
    settings = Settings(cors_origins=["http://localhost:5173"])
    app = create_app(settings)
    assert isinstance(app, FastAPI)
    paths = set(app.openapi()["paths"])
    assert "/api/v1/inquest" in paths
    assert "/" in paths
