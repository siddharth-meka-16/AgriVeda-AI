"""Tests for Phase 4 AI Router, Grounded Multilingual Chat, and Multimodal Crop Scan."""

from __future__ import annotations

import io
import json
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
from backend.services.ai_router import (
    AIRouter,
    AllProvidersUnavailableError,
    SafetyBlockedError,
    VisionUnavailableError,
)
from backend.services.bm25 import BM25Index
from backend.services.chat_service import ChatService
from backend.services.chroma_service import ChromaService
from backend.services.rag_service import HybridRAGService
from backend.services.scan_service import (
    CropScanService,
    InvalidImageError,
    normalize_image_in_memory,
)


def _make_jpeg_with_exif(width: int = 1600, height: int = 1200) -> bytes:
    img = Image.new("RGB", (width, height), color=(34, 139, 34))
    exif = Image.Exif()
    # Standard GPS/Make EXIF tag IDs (0x010F = Make, 0x8825 = GPSInfo)
    exif[0x010F] = "SecretPhoneBrand"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.mark.asyncio
async def test_ai_router_primary_fallback_circuit_and_safety_boundaries() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        gemini_api_key="AIzaSyFakeKey000000000000000000000000",
        groq_api_key="gsk_FakeKey00000000000000000000000000",
        ai_max_retries=1,
        ai_retry_max_wait_seconds=0.01,
        ai_circuit_failure_threshold=2,
        ai_circuit_cooldown_seconds=60,
    )

    state = {"gem_mode": "ok", "groq_mode": "ok", "gem_calls": 0, "groq_calls": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage" in url:
            state["gem_calls"] += 1
            assert settings.gemini_flash_lite_model in url
            if state["gem_mode"] == "ok":
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "primary-ok"}]}}]},
                )
            if state["gem_mode"] == "429":
                return httpx.Response(429, headers={"Retry-After": "0.01"})
            if state["gem_mode"] == "safety":
                return httpx.Response(
                    200,
                    json={"candidates": [{"finishReason": "SAFETY"}]},
                )
        if "api.groq.com" in url:
            state["groq_calls"] += 1
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == settings.groq_fallback_model
            if state["groq_mode"] == "ok":
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "groq-fallback-ok"}}]},
                )
            return httpx.Response(503)
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        router = AIRouter(
            settings=settings,
            gemini=GeminiAdapter(settings, client=client),
            groq=GroqAdapter(settings, client=client),
        )

        # 1. Healthy primary calls Gemini once and never invokes Groq
        res1 = await router.route_text("prompt", "sys")
        assert res1.text == "primary-ok"
        assert res1.used_fallback is False
        assert state["gem_calls"] == 1
        assert state["groq_calls"] == 0

        # 2. Safety block must NOT bypass via Groq fallback
        state["gem_mode"] = "safety"
        with pytest.raises(SafetyBlockedError):
            await router.route_text("prompt", "sys")
        assert state["groq_calls"] == 0

        # 3. Transient 429 retries Gemini once, then routes to Groq fallback
        state["gem_mode"] = "429"
        res2 = await router.route_text("prompt", "sys")
        assert res2.text == "groq-fallback-ok"
        assert res2.used_fallback is True
        assert state["groq_calls"] == 1

        # 4. Vision NEVER routes to text-only Groq fallback even when Gemini fails
        with pytest.raises(VisionUnavailableError):
            await router.route_vision(b"img", "image/jpeg", "prompt", "sys")
        assert state["groq_calls"] == 1

        # 5. Circuit breaker opens on threshold and AllProvidersUnavailable triggers cleanly
        state["groq_mode"] = "503"
        router.circuits["gemini_text"].record_failure()
        with pytest.raises(AllProvidersUnavailableError):
            await router.route_text("prompt", "sys")


def test_pillow_image_normalization_strips_exif_resizes_and_rejects_corrupt() -> None:
    raw = _make_jpeg_with_exif(1800, 1200)
    normalized, mime = normalize_image_in_memory(raw, max_bytes=5 * 1024 * 1024, max_dim=1024)
    assert mime == "image/jpeg"

    with Image.open(io.BytesIO(normalized)) as clean_img:
        assert max(clean_img.size) == 1024
        assert len(clean_img.getexif()) == 0

    with pytest.raises(InvalidImageError, match="corrupt"):
        normalize_image_in_memory(b"not-an-image-at-all", max_bytes=1024 * 1024)

    tiny = io.BytesIO()
    Image.new("RGB", (4, 4)).save(tiny, format="PNG")
    with pytest.raises(InvalidImageError, match="too small"):
        normalize_image_in_memory(tiny.getvalue(), max_bytes=1024 * 1024, min_dim=16)


@pytest.mark.asyncio
async def test_chat_pipeline_greetings_rag_citations_multilingual_and_dosages(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "chat_test"
    data_dir.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(data_dir / "agriveda.db")
    await db.initialize()
    repo = SQLiteRepository(db)
    await repo.create_session("sess_chat_001", "hash_chat_001", "en")

    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        gemini_api_key="AIzaSyFakeKey000000000000000000000000",
        rag_min_bm25_score=0.1,
    )
    chroma = ChromaService(
        persist_path=settings.resolved_chroma_path,
        collection_base_name="agriveda_knowledge_gemini_embedding_2",
        collection_version="v1",
        embedding_model="gemini-embedding-2",
        embedding_dim=128,
    )
    await chroma.initialize()

    bm25 = BM25Index.from_records(
        [
            {
                "chunk_id": "tom_1",
                "text": "Tomato early blight shows concentric dark brown leaf spots on lower leaves. Remove spotted lower leaves cleanly.",
                "metadata": {
                    "source_id": "ppqs_tomato_ipm",
                    "friendly_name": "PPQS tomato IPM guide",
                    "title": "AESA IPM Tomato",
                    "institution": "PPQS",
                    "crop": "tomato",
                    "region": "All India",
                    "topic": "disease_management",
                    "language": "en",
                },
            }
        ]
    )
    rag = HybridRAGService(settings=settings, chroma=chroma, bm25=bm25, gemini=None)

    reply_box = {
        "json": {
            "headline": "Remove spotted leaves",
            "answer": "Remove heavily spotted lower tomato leaves safely without 5 ml/l chemical sprays.",
            "used_guide": True,
            "cited_sources": ["PPQS tomato IPM guide", "Invented Fake Book"],
        }
    }

    async def llm_handler(request: httpx.Request) -> httpx.Response:
        if "generativelanguage" in str(request.url):
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply_box["json"])}]}}]},
            )
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(llm_handler)) as client:
        router = AIRouter(
            settings=settings,
            gemini=GeminiAdapter(settings, client=client),
            groq=GroqAdapter(settings, client=client),
        )
        chat = ChatService(settings=settings, repo=repo, rag=rag, router=router)

        # 1. Greetings bypass RAG & LLM
        greet = await chat.answer_question("sess_chat_001", "నమస్తే", language="te")
        assert greet.language == "te"
        assert greet.grounded is False
        assert greet.sources == []
        assert greet.headline == "నమస్తే"

        # 2. Grounded question strips fake source + numeric dosage and respects word caps
        ans = await chat.answer_question(
            "sess_chat_001", "Tomato lower leaves have early blight spots", language="en"
        )
        assert ans.grounded is True
        assert ans.sources == ["PPQS tomato IPM guide"]
        assert "5 ml/l" not in ans.answer
        assert "Invented Fake Book" not in ans.answer
        assert len(ans.headline.split()) <= 4
        assert len(ans.answer.split()) <= 45

        # 3. Unsupported crop abstains cleanly without citing tomato guides
        reply_box["json"] = {
            "headline": "Check local advice",
            "answer": "Grow strawberries in cool raised beds.",
            "used_guide": True,
            "cited_sources": ["PPQS tomato IPM guide"],
        }
        unsup = await chat.answer_question(
            "sess_chat_001", "Strawberry runner care in Hindi", language="hi"
        )
        assert unsup.language == "hi"
        assert unsup.grounded is False
        assert unsup.sources == []
        assert "कृषि अधिकारी" in unsup.answer


def test_http_chat_and_scan_routes_and_session_photo_isolation(tmp_path: Path) -> None:
    data_dir = tmp_path / "p4_http"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        gemini_api_key="AIzaSyFakeKey000000000000000000000000",
        rag_min_bm25_score=0.1,
    )
    app = create_app(settings_override=settings)

    seen_prompts: list[str] = []

    async def mock_ai(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        parts = body["contents"][0]["parts"]
        text_prompt = str(parts[0]["text"])
        seen_prompts.append(text_prompt)

        # Vision request includes inlineData
        if len(parts) > 1 and "inlineData" in parts[1]:
            if len(seen_prompts) == 1:
                payload = {
                    "is_plant": True,
                    "is_plant_leaf": True,
                    "crop": "Tomato",
                    "issue_type": "disease",
                    "problem": "Early blight spots",
                    "confidence": "medium",
                    "not_sure": False,
                    "needs_expert": True,
                    "steps": [
                        "Remove heavily spotted lower leaves safely",
                        "Consult local agriculture officer before spraying",
                    ],
                }
            else:
                payload = {
                    "is_plant": False,
                    "is_plant_leaf": False,
                    "crop": "Unknown",
                    "issue_type": "unclear",
                    "problem": "Not a leaf",
                    "confidence": "low",
                    "not_sure": True,
                    "needs_expert": False,
                    "steps": [],
                }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
            )

        # Chat request
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "headline": "Inspect spotted leaves",
                                            "answer": "Check lower leaves and ask local officer for safe control.",
                                            "used_guide": False,
                                            "cited_sources": [],
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with TestClient(app) as client_a, TestClient(app) as client_b:
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(mock_ai))
        router = AIRouter(
            settings=settings,
            gemini=GeminiAdapter(settings, client=mock_http),
            groq=GroqAdapter(settings, client=mock_http),
        )
        app.state.ai_router = router
        app.state.chat = ChatService(
            settings=settings,
            repo=app.state.repo,
            rag=app.state.rag,
            router=router,
            weather=app.state.weather,
        )
        app.state.scan = CropScanService(
            settings=settings,
            repo=app.state.repo,
            router=router,
            rag=app.state.rag,
        )

        # 1. Valid image scan in Session A
        good_jpg = _make_jpeg_with_exif(800, 600)
        scan_a = client_a.post(
            "/api/scan",
            files={"image": ("leaf.jpg", good_jpg, "image/jpeg")},
            data={"language": "en"},
        )
        assert scan_a.status_code == 200
        s_json = scan_a.json()
        assert s_json["is_plant_leaf"] is True
        assert s_json["crop"] == "Tomato"
        assert s_json["confidence"] == "medium"

        # 2. Unclear/non-plant image returns supported uncertainty state
        unclear_scan = client_b.post(
            "/api/scan",
            files={"image": ("object.jpg", good_jpg, "image/jpeg")},
            data={"language": "en"},
        )
        assert unclear_scan.status_code == 200
        u_json = unclear_scan.json()
        assert u_json["issue_type"] == "unclear"
        assert u_json["not_sure"] is True
        assert "daylight" in u_json["steps"][0].lower()

        # 3. Corrupt image rejected cleanly (400); oversized upload rejected cleanly (413)
        bad_img = client_a.post(
            "/api/scan",
            files={"image": ("bad.jpg", b"corrupt-bytes", "image/jpeg")},
            data={"language": "en"},
        )
        assert bad_img.status_code == 400

        oversized = client_a.post(
            "/api/scan",
            files={"image": ("huge.jpg", b"0" * (settings.max_upload_bytes + 100), "image/jpeg")},
            data={"language": "en"},
        )
        assert oversized.status_code == 413

        # 4. Ask-about-photo isolation: Session A prompt includes Tomato scan; Session B does NOT!
        seen_prompts.clear()
        chat_a = client_a.post(
            "/api/chat",
            json={"message": "What should I do for this scanned photo?", "language": "en"},
        )
        assert chat_a.status_code == 200
        assert "crop=tomato" in seen_prompts[-1].lower()
        assert "Early blight spots" in seen_prompts[-1]

        seen_prompts.clear()
        chat_b = client_b.post(
            "/api/chat",
            json={"message": "What should I do for this scanned photo?", "language": "en"},
        )
        assert chat_b.status_code == 200
        assert "crop=tomato" not in seen_prompts[-1].lower()
        assert "Early blight spots" not in seen_prompts[-1]
