"""Punctul de intrare FastAPI pentru aplicația web locală."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.config import data_dir
from app.services.dictionary import init_database

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Pregătește directoarele și schema la pornirea serverului."""
    data_dir()
    init_database()
    yield


def create_app() -> FastAPI:
    application = FastAPI(
        title="AutoSub-Learn",
        description="Transcriere locală, editor de subtitrări și dicționar adaptiv.",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.include_router(router)

    @application.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return application


app = create_app()
