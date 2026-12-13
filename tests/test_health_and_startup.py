"""Tests for FastAPI startup, health/readiness probes, CORS, limits, and static mount."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


def test_health_and_readiness_endpoints(dev_settings: Settings) -> None:
    app = create_app(settings_override=dev_settings)
    with TestClient(app) as client:
        health_res = client.get("/api/health", headers={"X-Request-ID": "req-health-001"})
        assert health_res.status_code == 200
        assert health_res.headers["X-Request-ID"] == "req-health-001"
        assert health_res.json() == {
            "status": "ok",
            "service": "agriveda-backend",
            "environment": "test",
        }

        ready_res = client.get("/api/ready")
        assert ready_res.status_code == 200
        payload = ready_res.json()
        assert payload["status"] == "ready"
        assert payload["sqlite"]["ok"] is True
        assert payload["sqlite"]["journal_mode"] == "wal"
        assert payload["sqlite"]["schema_version"] >= 1
        assert payload["chromadb"]["ok"] is True
        assert payload["chromadb"]["default_embedding_disabled"] is True
        assert payload["chromadb"]["document_count"] == 0
        assert payload["chromadb"]["embedding_model"] == dev_settings.gemini_embed_model
        assert payload["chromadb"]["embedding_dim"] == dev_settings.gemini_embed_dim


def test_static_frontend_served_without_shadowing_api(dev_settings: Settings) -> None:
    app = create_app(settings_override=dev_settings)
    with TestClient(app) as client:
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "AgriVeda" in root_res.text

        api_res = client.get("/api/health")
        assert api_res.status_code == 200
        assert api_res.json()["status"] == "ok"


def test_exact_origin_cors_enforcement(dev_settings: Settings) -> None:
    app = create_app(settings_override=dev_settings)
    with TestClient(app) as client:
        allowed_res = client.get(
            "/api/health",
            headers={"Origin": "http://localhost:8000"},
        )
        assert allowed_res.headers.get("access-control-allow-origin") == "http://localhost:8000"

        blocked_res = client.get(
            "/api/health",
            headers={"Origin": "https://evil.example.com"},
        )
        assert "access-control-allow-origin" not in blocked_res.headers


def test_request_size_limit_and_rate_limiter(tmp_path: Path) -> None:
    data_dir = tmp_path / "limits"
    data_dir.mkdir(parents=True, exist_ok=True)
    strict_settings = Settings(
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        max_request_bytes=1024,
        rate_limit_requests=3,
        rate_limit_window_seconds=60,
        serve_static_frontend=False,
    )
    app = create_app(settings_override=strict_settings)
    with TestClient(app) as client:
        oversized = client.post("/api/health", content=b"x" * 2048)
        assert oversized.status_code == 413

        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health").status_code == 200
        throttled = client.get("/api/health")
        assert throttled.status_code == 429
