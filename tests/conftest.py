"""Shared pytest fixtures for AgriVeda Phase 1 backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.config import Settings


@pytest.fixture()
def dev_settings(tmp_path: Path) -> Settings:
    """Isolated Settings using temporary persistent-like SQLite and Chroma paths."""
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        environment="test",
        allow_ephemeral_demo=False,
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        allowed_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
        session_secret="test-secret-not-for-prod-1234567890",
        gemini_api_key="AIzaSyFakeTestKeyForUnitTestsOnly000000",
        groq_api_key="gsk_FakeTestKeyForUnitTestsOnly000000000",
    )
