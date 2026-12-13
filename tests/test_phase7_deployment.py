"""Phase 7 deployment structure, Render backend/app.main, Vercel proxy, and bootstrap tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from backend.adapters.gemini import GeminiAdapter
from backend.config import PROJECT_ROOT, Settings
from backend.services.chroma_service import ChromaService
from backend.services.knowledge_bootstrap import (
    reconstruct_chroma_from_corpus,
    resolve_and_sync_knowledge_dir,
)


def test_render_backend_entrypoint_imports_from_backend_cwd() -> None:
    backend_dir = PROJECT_ROOT / "backend"
    code = "import app.main as m; assert m.app.title == 'AgriVeda Backend'"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_render_and_vercel_configs_present_and_valid() -> None:
    root_reqs = {
        line.strip()
        for line in (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    backend_reqs = {
        line.strip()
        for line in (PROJECT_ROOT / "backend" / "requirements.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert root_reqs == backend_reqs

    vercel_cfg = json.loads((PROJECT_ROOT / "frontend" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["rewrites"][0]["source"] == "/api/:path*"
    assert "/api/:path*" in vercel_cfg["rewrites"][0]["destination"]
    header_keys = {h["key"] for h in vercel_cfg["headers"][0]["headers"]}
    assert {"X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy"} <= header_keys

    render_yaml = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "rootDir: backend" in render_yaml
    assert "pip install -r requirements.txt" in render_yaml
    assert "uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1" in render_yaml
    assert "healthCheckPath: /api/health" in render_yaml
    assert "mountPath: /var/data" in render_yaml
    assert "/var/data/app.sqlite3" in render_yaml
    assert "/var/data/chroma" in render_yaml
    assert "/var/data/knowledge" in render_yaml


@pytest.mark.asyncio
async def test_knowledge_sync_and_chroma_reconstruction_from_corpus(tmp_path: Path) -> None:
    target_knowledge = tmp_path / "var_data" / "knowledge"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(tmp_path / "var_data"),
        knowledge_dir=str(target_knowledge),
        gemini_api_key="test-gem-key",
        gemini_embed_dim=128,
    )
    resolved = resolve_and_sync_knowledge_dir(settings)
    assert (resolved / "sources_manifest.json").is_file()
    assert (resolved / "processed" / "corpus_v1.json").is_file()

    mini_corpus = tmp_path / "mini_corpus.json"
    mini_corpus.write_text(
        json.dumps(
            {
                "collection_version": "v1",
                "corpus_checksum": "mini-chk-1",
                "sources": [
                    {
                        "source_id": "tomato_ipm",
                        "friendly_name": "Tomato IPM guide",
                        "crop": "tomato",
                        "doc_checksum": "doc1",
                    }
                ],
                "chunks": [
                    {
                        "chunk_id": "c1",
                        "text": "Inspect lower tomato leaves early morning.",
                        "metadata": {"crop": "tomato", "friendly_name": "Tomato IPM guide"},
                    },
                    {
                        "chunk_id": "c2",
                        "text": "Irrigate paddy shallow during tillering stage.",
                        "metadata": {"crop": "paddy", "friendly_name": "Paddy IPM guide"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    chroma = ChromaService(
        persist_path=tmp_path / "chroma_rebuild",
        collection_base_name="agriveda_knowledge_test",
        collection_version="v1",
        embedding_model=settings.gemini_embed_model,
        embedding_dim=128,
    )
    await chroma.initialize()

    embed_calls = {"count": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        embed_calls["count"] += 1
        return httpx.Response(
            200,
            json={
                "embeddings": [
                    {"values": [0.1] * 128},
                    {"values": [0.2] * 128},
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gem = GeminiAdapter(settings, client=client)
        res1 = await reconstruct_chroma_from_corpus(
            chroma=chroma,
            corpus_path=mini_corpus,
            gemini=gem,
            batch_size=10,
        )
        assert res1 == {"status": "reconstructed", "indexed": 2}
        assert embed_calls["count"] == 1

        # Second run skips embedding when checksum & document count already match
        res2 = await reconstruct_chroma_from_corpus(
            chroma=chroma,
            corpus_path=mini_corpus,
            gemini=gem,
            batch_size=10,
        )
        assert res2 == {"status": "already_up_to_date", "indexed": 2}
        assert embed_calls["count"] == 1
