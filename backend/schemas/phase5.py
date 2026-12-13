"""Pydantic schemas for Phase 5 Voice STT (POST /api/transcribe) and Edge TTS (POST /api/tts)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TranscribeResponse(BaseModel):
    """Exact transcription contract expected by frontend/api.js."""

    text: str
    language: Literal["en", "te", "hi"]
    model_used: str | None = None


class TTSRequest(BaseModel):
    """Speech synthesis request payload accepted by POST /api/tts."""

    text: str = Field(min_length=1)
    language: str = Field(default="en", max_length=24)
