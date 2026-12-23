"""FastAPI application entry point: ``uvicorn app.main:app --port 8000``."""

from __future__ import annotations

import logging
import shutil
from contextlib import asynccontextmanager

import cv2
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .config import PIPELINE_VERSION, SCHEMA_VERSION, Settings, load_settings
from .storage.repository import Repository
from .worker import WorkerThread


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = None
        if settings.embedded_worker:
            worker = WorkerThread(app.state.repo, settings)
            worker.start()
        app.state.worker = worker
        yield
        if worker:
            worker.stop()
            worker.join(timeout=5)

    app = FastAPI(title="SportIQ CV service", version=PIPELINE_VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.repo = Repository(settings.data_dir)
    app.state.worker = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(router)

    @app.get("/health")
    def health():
        w = app.state.worker
        return {
            "status": "ok",
            "pipeline_version": PIPELINE_VERSION,
            "schema_version": SCHEMA_VERSION,
            "opencv_version": cv2.__version__,
            "ffprobe_available": shutil.which("ffprobe") is not None,
            "detector": settings.detector,
            "detector_fallback": settings.detector_fallback,
            "worker": "embedded" if w else "external",
            "worker_alive": bool(w and w.is_alive()) if w else None,
            "youtube_metadata_api": settings.youtube_api_key is not None,
            "retention": {
                "keep_original_hours": settings.keep_original_hours or None,
                "keep_results_days": settings.keep_results_days or None,
                "purge_interval_minutes": settings.purge_interval_minutes,
            },
        }

    return app


logging.basicConfig(level=logging.INFO)
app = create_app()
