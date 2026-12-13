"""Liveness, readiness, and anonymous session foundation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from backend.schemas.health import (
    ChromaReadiness,
    HealthResponse,
    ReadinessResponse,
    SQLiteReadiness,
)
from backend.schemas.session import SessionInfoResponse
from backend.security import attach_session_cookie, resolve_anonymous_session

router = APIRouter(prefix="/api", tags=["foundation"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Fast liveness check compatible with frontend/api.js hasLiveBackend()."""
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        service="agriveda-backend",
        environment=settings.environment,
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    """Readiness probe verifying SQLite WAL + schema version and ChromaDB."""
    settings = request.app.state.settings
    db = request.app.state.db
    chroma = request.app.state.chroma

    sqlite_ok = False
    journal_mode: str | None = None
    schema_version = 0
    sqlite_error: str | None = None
    try:
        sqlite_ok, journal_mode, schema_version = await db.health_check()
    except Exception as exc:
        sqlite_error = type(exc).__name__

    chroma_ok = False
    chroma_error: str | None = None
    chroma_count = 0
    default_disabled = True
    try:
        info = await chroma.info()
        chroma_ok = True
        chroma_count = info.document_count
        default_disabled = info.default_embedding_disabled
    except Exception as exc:
        chroma_error = type(exc).__name__

    overall_ready = sqlite_ok and schema_version >= 1 and chroma_ok
    if not overall_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if overall_ready else "degraded",
        environment=settings.environment,
        ephemeral_demo=settings.allow_ephemeral_demo,
        sqlite=SQLiteReadiness(
            ok=sqlite_ok,
            journal_mode=journal_mode,
            schema_version=schema_version,
            error=sqlite_error,
        ),
        chromadb=ChromaReadiness(
            ok=chroma_ok,
            collection_name=chroma.full_collection_name,
            collection_version=chroma.collection_version,
            embedding_model=chroma.embedding_model,
            embedding_dim=chroma.embedding_dim,
            default_embedding_disabled=default_disabled,
            document_count=chroma_count,
            error=chroma_error,
        ),
    )


@router.get("/session", response_model=SessionInfoResponse)
async def session_info(request: Request, response: Response) -> SessionInfoResponse:
    """Return or mint an anonymous HttpOnly browser session without login UI."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    session_row, new_raw_token = await resolve_anonymous_session(request, repo, settings)
    if new_raw_token is not None:
        attach_session_cookie(response, new_raw_token, settings)
    return SessionInfoResponse(
        session_id=session_row["session_id"],
        preferred_lang=session_row.get("preferred_lang", "English"),
    )
