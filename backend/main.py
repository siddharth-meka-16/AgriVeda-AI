"""AgriVeda FastAPI application entry point (Phase 1 Foundation)."""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.adapters import GeminiAdapter, GroqAdapter
from backend.config import PROJECT_ROOT, Settings, get_settings
from backend.db import DatabaseManager, SQLiteRepository
from backend.routes import chat_router, crop_router, health_router, plan_router, scan_router
from backend.security import (
    InMemoryRateLimiter,
    RequestProtectionMiddleware,
    SanitizingLogFilter,
)
from backend.services.ai_router import AIRouter
from backend.services.bm25 import BM25Index
from backend.services.chat_service import ChatService
from backend.services.chroma_service import ChromaService
from backend.services.crop_lifecycle import CropLifecycleService
from backend.services.rag_service import HybridRAGService
from backend.services.scan_service import CropScanService
from backend.services.suggestions_service import FarmingSuggestionsService
from backend.services.weather_service import WeatherService

FRONTEND_DIR: Path = PROJECT_ROOT / "frontend"


def _model_slug(model_name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", model_name.lower()).strip("_")


def _configure_logging() -> None:
    root_logger = logging.getLogger()
    if not any(isinstance(f, SanitizingLogFilter) for f in root_logger.filters):
        root_logger.addFilter(SanitizingLogFilter())


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Application factory enabling isolated test configuration and clean lifespan."""
    _configure_logging()
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.validate_and_prepare_storage()
        if settings.environment == "production" and settings.allow_ephemeral_demo:
            logging.getLogger("agriveda.startup").warning(
                "Running production app with ALLOW_EPHEMERAL_DEMO=true"
            )

        db = DatabaseManager(settings.resolved_sqlite_path)
        await db.initialize()
        repo = SQLiteRepository(db)

        collection_base = (
            f"{settings.chroma_collection_name}_{_model_slug(settings.gemini_embed_model)}"
        )
        chroma = ChromaService(
            persist_path=settings.resolved_chroma_path,
            collection_base_name=collection_base,
            collection_version=settings.chroma_collection_version,
            embedding_model=settings.gemini_embed_model,
            embedding_dim=settings.gemini_embed_dim,
        )
        await chroma.initialize()

        knowledge_root = (
            Path(settings.knowledge_dir)
            if Path(settings.knowledge_dir).is_absolute()
            else (PROJECT_ROOT / settings.knowledge_dir).resolve()
        )
        corpus_path = (
            knowledge_root
            / "processed"
            / f"corpus_{settings.chroma_collection_version}.json"
        )
        bm25 = BM25Index.from_json_file(corpus_path)
        gemini = GeminiAdapter(settings)
        groq = GroqAdapter(settings)
        rag = HybridRAGService(
            settings=settings,
            chroma=chroma,
            bm25=bm25,
            gemini=gemini,
        )
        weather = WeatherService(settings=settings, repo=repo)
        crop = CropLifecycleService(settings=settings, repo=repo)
        suggestions = FarmingSuggestionsService(
            settings=settings,
            repo=repo,
            rag=rag,
            gemini=gemini,
        )
        ai_router = AIRouter(settings=settings, gemini=gemini, groq=groq)
        chat = ChatService(
            settings=settings,
            repo=repo,
            rag=rag,
            router=ai_router,
            weather=weather,
        )
        scan = CropScanService(
            settings=settings,
            repo=repo,
            router=ai_router,
            rag=rag,
        )

        app.state.settings = settings
        app.state.db = db
        app.state.repo = repo
        app.state.chroma = chroma
        app.state.bm25 = bm25
        app.state.rag = rag
        app.state.gemini = gemini
        app.state.groq = groq
        app.state.weather = weather
        app.state.crop = crop
        app.state.suggestions = suggestions
        app.state.ai_router = ai_router
        app.state.chat = chat
        app.state.scan = scan

        yield

    app = FastAPI(
        title="AgriVeda Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings

    rate_limiter = InMemoryRateLimiter(
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )

    # Exact-origin CORS only (wildcard rejected by Settings).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "X-Session-Token"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(
        RequestProtectionMiddleware,
        settings=settings,
        rate_limiter=rate_limiter,
    )

    app.include_router(health_router)
    app.include_router(plan_router)
    app.include_router(crop_router)
    app.include_router(chat_router)
    app.include_router(scan_router)

    if settings.serve_static_frontend and FRONTEND_DIR.is_dir():
        app.mount(
            "/",
            StaticFiles(directory=str(FRONTEND_DIR), html=True),
            name="frontend",
        )

    return app


app = create_app()
