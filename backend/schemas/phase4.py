"""Pydantic schemas for Phase 4 Chatbot (POST /api/chat) and Crop Scan (POST /api/scan)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Exact chat request sent by frontend/api.js initAskScreen()."""

    message: str = Field(min_length=1, max_length=200)
    language: str = Field(default="en", max_length=24)


class ChatResponse(BaseModel):
    """Exact chat response expected by frontend/api.js initAskScreen()."""

    headline: str
    answer: str
    language: Literal["en", "te", "hi"]
    grounded: bool
    sources: list[str] = Field(default_factory=list)


class ScanResponse(BaseModel):
    """Exact scan response expected by frontend/api.js initScanScreen()."""

    is_plant: bool
    is_plant_leaf: bool
    crop: str
    issue_type: Literal["disease", "pest", "nutrient", "weed", "healthy", "unclear"]
    problem: str
    confidence: Literal["high", "medium", "low"]
    steps: list[str] = Field(default_factory=list)
    not_sure: bool = False
