"""Schemas for health and readiness endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness payload compatible with frontend/api.js hasLiveBackend()."""

    status: Literal["ok"] = "ok"
    service: str = "agriveda-backend"
    environment: str


class SQLiteReadiness(BaseModel):
    """SQLite database readiness metadata."""

    ok: bool
    journal_mode: str | None = None
    schema_version: int = 0
    error: str | None = None


class ChromaReadiness(BaseModel):
    """Embedded ChromaDB collection readiness metadata."""

    ok: bool
    collection_name: str
    collection_version: str
    embedding_model: str
    embedding_dim: int
    default_embedding_disabled: bool = True
    document_count: int = Field(default=0, ge=0)
    error: str | None = None


class ReadinessResponse(BaseModel):
    """Readiness probe verifying persistent storage, SQLite, and ChromaDB."""

    status: Literal["ready", "degraded"]
    environment: str
    ephemeral_demo: bool = False
    sqlite: SQLiteReadiness
    chromadb: ChromaReadiness
