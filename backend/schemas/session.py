"""Schemas for anonymous session foundation records."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SessionInfoResponse(BaseModel):
    """Public metadata for an anonymous AgriVeda browser session."""

    session_id: str = Field(min_length=16, max_length=128)
    preferred_lang: str = "English"
    ephemeral_notice: str = (
        "Anonymous browser session only; clearing cookies or switching devices starts a new session."
    )
