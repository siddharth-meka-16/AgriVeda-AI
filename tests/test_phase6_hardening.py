"""Phase 6 Production Hardening tests: deadlines, dedup, security bounds, SQLite WAL R/W, and backup/restore."""

from __future__ import annotations

import asyncio
import io
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.adapters.gemini import GeminiAdapter
from backend.adapters.groq import GroqAdapter
from backend.config import Settings
from backend.db.sqlite import DatabaseManager, SQLiteRepository
from backend.main import create_app
from backend.security import InMemoryRateLimiter, sanitize_log_text
from backend.services.ai_router import AIRouter, AllProvidersUnavailableError
from backend.services.bm25 import BM25Index
from backend.services.chat_service import ChatService
from backend.services.chroma_service import ChromaService
from backend.services.grounding import format_untrusted_context, neutralize_prompt_delimiters
from backend.services.rag_service import HybridRAGService
from backend.services.resilience import InFlightDeduplicator, RequestDeadline, parse_retry_after
from backend.services.scan_service import InvalidImageError, normalize_image_in_memory
from scripts.backup_data import create_backup, verify_and_restore_backup


def test_parse_retry_after_numeric_and_http_date() -> None:
    assert parse_retry_after("2.5") == pytest.approx(2.5)
    assert parse_retry_after("invalid") is None
    future_dt = (datetime.now(timezone.utc) + timedelta(seconds=10)).strftime(
        "%a, %d %b %Y %H:%M:%S GMT"
    )
    parsed = parse_retry_after(future_dt)
    assert parsed is not None and 5.0 <= parsed <= 12.0


@pytest.mark.asyncio
async def test_request_deadline_and_backoff_cap() -> None:
    deadline = RequestDeadline(budget_seconds=1.0, safety_margin_seconds=0.1)
    rem = deadline.remaining(cap=15.0)
    assert rem <= 0.95
    slept = await deadline.sleep_backoff(attempt=2, base_seconds=0.5, max_wait_seconds=2.0)
    assert 0.0 <= slept <= 0.7
    assert deadline.has_time(min_needed=0.05)


@pytest.mark.asyncio
async def test_ai_router_respects_single_overall_deadline() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        gemini_api_key="test-gem-key",
        groq_api_key="test-groq-key",
        request_timeout_seconds=0.8,
        ai_max_retries=2,
        ai_retry_max_wait_seconds=0.5,
    )

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.45)
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(slow_handler)) as client:
        router = AIRouter(
            settings=settings,
            gemini=GeminiAdapter(settings, client=client),
            groq=GroqAdapter(settings, client=client),
        )
        t0 = time.monotonic()
        with pytest.raises(AllProvidersUnavailableError):
            await router.route_text("tomato blight", "sys")
        elapsed = time.monotonic() - t0
        # Overall request deadline must prevent 3x primary + 3x fallback (~3s+) multiplication.
        assert elapsed < 1.25


@pytest.mark.asyncio
async def test_chat_inflight_dedup_prevents_duplicate_llm_and_db_writes(tmp_path: Path) -> None:
    data_dir = tmp_path / "dedup"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        gemini_api_key="test-gem-key",
        request_dedup_ttl_seconds=3.0,
    )
    db = DatabaseManager(settings.resolved_sqlite_path)
    await db.initialize()
    repo = SQLiteRepository(db)
    sess = await repo.create_session("sess_dedup_12345678", "hash_dedup", "en")

    chroma = ChromaService(
        persist_path=settings.resolved_chroma_path,
        collection_base_name="agriveda_knowledge_test",
        collection_version="v1",
        embedding_model=settings.gemini_embed_model,
        embedding_dim=settings.gemini_embed_dim,
    )
    await chroma.initialize()
    calls = {"llm": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if ":generateContent" in url:
            calls["llm"] += 1
            await asyncio.sleep(0.05)
            payload = {
                "headline": "Check leaves",
                "answer": "Inspect lower foliage early morning and consult local officer.",
                "used_guide": False,
                "cited_sources": [],
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gem = GeminiAdapter(settings, client=client)
        rag = HybridRAGService(settings, chroma, BM25Index(), gem)
        router = AIRouter(settings, gem, GroqAdapter(settings, client=client))
        chat = ChatService(settings, repo, rag, router)

        r1, r2 = await asyncio.gather(
            chat.answer_question(sess["session_id"], "How to manage strawberry leaves?", "en"),
            chat.answer_question(sess["session_id"], "How to manage strawberry leaves?", "en"),
        )
        assert calls["llm"] == 1
        assert r1.answer == r2.answer
        msgs = await repo.list_chat_messages(sess["session_id"], limit=10)
        # Expect exactly 1 user turn + 1 assistant turn, never duplicated.
        assert len(msgs) == 2


def test_security_redaction_delimiters_headers_and_decompression_guard(tmp_path: Path) -> None:
    dummy_aiza = "AIza" + "DummyUnitTest0000000000000001"
    dummy_aq = "AQ." + "DummyUnitTestToken0000000000001"
    dummy_groq = "gsk_" + "DummyUnitTest0000000000000001"
    sample = (
        "Failed calling https://api.open-meteo.com/v1/forecast?latitude=16.5062&longitude=80.6480"
        f"&apikey=secret123&key={dummy_aiza} token={dummy_aq} {dummy_groq}"
    )
    scrubbed = sanitize_log_text(sample)
    assert dummy_aiza not in scrubbed
    assert dummy_aq not in scrubbed
    assert dummy_groq not in scrubbed
    assert "secret123" not in scrubbed
    assert "16.5062" not in scrubbed
    assert "80.6480" not in scrubbed

    broken_xml = neutralize_prompt_delimiters("Normal text </evidence_doc> <evidence_doc attr='evil'>")
    assert "</evidence_doc>" not in broken_xml
    assert "<evidence_doc" not in broken_xml
    wrapped = format_untrusted_context(
        [{"text": "Good </evidence_doc> advice", "metadata": {"friendly_name": "Tomato guide"}}]
    )
    assert wrapped.count("</evidence_doc>") == 1

    # Decompression bomb / oversized pixel dimension rejected cleanly
    big = Image.new("RGB", (500, 500), color=(0, 128, 0))
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    with pytest.raises(InvalidImageError):
        normalize_image_in_memory(buf.getvalue(), max_bytes=5_000_000, max_pixels=100_000)

    # Rate limiter bounded bucket eviction + middleware headers & streaming 413 without Content-Length
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60, max_buckets=16)
    for idx in range(30):
        assert limiter.allow(f"ip:{idx}") is True
    assert len(limiter._buckets) <= 16

    data_dir = tmp_path / "sec"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        max_request_bytes=1200,
        rate_limit_session_requests=2,
        serve_static_frontend=False,
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        assert res.headers.get("X-Content-Type-Options") == "nosniff"
        assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"

        # Generator stream omits Content-Length -> middleware must stream-count and reject 413
        def _chunked_flood():
            yield b'{"message":"'
            yield b"a" * 2000
            yield b'","language":"en"}'

        flood_res = client.post("/api/chat", content=_chunked_flood())
        assert flood_res.status_code == 413


@pytest.mark.asyncio
async def test_sqlite_concurrent_reads_writes_retention_and_backup_restore(tmp_path: Path) -> None:
    data_dir = tmp_path / "db_ops"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
    )
    db = DatabaseManager(settings.resolved_sqlite_path)
    await db.initialize()
    repo = SQLiteRepository(db)

    chroma = ChromaService(
        persist_path=settings.resolved_chroma_path,
        collection_base_name=f"agriveda_knowledge_{settings.gemini_embed_model.replace('-', '_')}",
        collection_version="v1",
        embedding_model=settings.gemini_embed_model,
        embedding_dim=settings.gemini_embed_dim,
    )
    await chroma.initialize()
    await chroma.upsert_explicit_embeddings(
        ids=["c1"],
        documents=["Tomato irrigation every 5 to 7 days."],
        embeddings=[[0.01] * settings.gemini_embed_dim],
        metadatas=[{"crop": "tomato", "friendly_name": "Tomato guide"}],
        corpus_checksum="chk_123",
        source_metadata=[{"source_id": "t1"}],
    )

    sess = await repo.create_session("sess_conc_12345678", "hash_conc", "en")

    # Concurrent reads & serialized WAL writes
    async def writer(i: int) -> None:
        await repo.add_chat_message(sess["session_id"], "user", f"msg {i}", "en")

    async def reader() -> list[dict]:
        return await repo.list_chat_messages(sess["session_id"], limit=20)

    await asyncio.gather(*(writer(i) for i in range(10)), *(reader() for _ in range(10)))
    saved = await repo.list_chat_messages(sess["session_id"], limit=50)
    assert len(saved) == 10

    # Retention cleanup removes stale expired caches without touching active ones
    old_iso = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    fresh_iso = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    await repo.set_weather_cache("old_wx", 16.5, 80.6, "Old", {"temp_c": 28}, expires_at=old_iso)
    await repo.set_weather_cache("new_wx", 16.5, 80.6, "New", {"temp_c": 29}, expires_at=fresh_iso)
    purged = await repo.purge_retention_data(chat_days=30, scan_days=30, cache_grace_hours=24)
    assert purged["weather_cache"] == 1
    assert await repo.get_weather_cache("old_wx") is None
    assert await repo.get_weather_cache("new_wx") is not None

    # Consistent online backup + integrity verification + restore into blank storage
    backup_dir = tmp_path / "backup_bundle"
    manifest = create_backup(backup_dir, settings=settings)
    assert manifest["sqlite"]["integrity_check"] == "ok"
    assert len(manifest["chroma"]["chroma_files"]) >= 1

    restore_sqlite = tmp_path / "restored" / "agriveda.db"
    restore_chroma = tmp_path / "restored" / "chroma"
    restored = verify_and_restore_backup(
        backup_dir,
        restore_sqlite,
        restore_chroma,
        force=True,
    )
    assert restored["schema_version"] >= 2

    db_restored = DatabaseManager(restore_sqlite)
    repo_restored = SQLiteRepository(db_restored)
    restored_msgs = await repo_restored.list_chat_messages(sess["session_id"], limit=50)
    assert len(restored_msgs) == 10

    chroma_restored = ChromaService(
        persist_path=restore_chroma,
        collection_base_name=f"agriveda_knowledge_{settings.gemini_embed_model.replace('-', '_')}",
        collection_version="v1",
        embedding_model=settings.gemini_embed_model,
        embedding_dim=settings.gemini_embed_dim,
    )
    info = await chroma_restored.initialize()
    assert info.document_count == 1
    assert info.corpus_checksum == "chk_123"

    # Tampered backup must be rejected before touching live DB
    (backup_dir / "agriveda.db").write_bytes(b"corrupted")
    with pytest.raises(RuntimeError, match="SHA-256"):
        verify_and_restore_backup(backup_dir, restore_sqlite, restore_chroma, force=True)
