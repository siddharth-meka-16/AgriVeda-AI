"""Render ASGI entrypoint (``uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1``)."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure repository root is importable when Uvicorn starts with Root Directory = backend/.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.main import app, create_app  # noqa: E402

__all__ = ["app", "create_app"]
