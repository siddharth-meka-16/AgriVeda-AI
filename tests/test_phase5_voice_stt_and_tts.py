"""Tests for Phase 5 Groq Whisper STT and Microsoft Edge TTS."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from edge_tts.exceptions import NoAudioReceived
from fastapi.testclient import TestClient

from backend.adapters.groq import GroqAdapter
from backend.app.services.tts import EdgeTTSService as AppEdgeTTSAlias
from backend.config import Settings
from backend.main import create_app
from backend.services.stt import STTService
from backend.services.tts import (
    EdgeTTSService,
    TTSProviderError,
    TTSValidationError,
    preprocess_tts_text,
)


def _fake_audio(size: int = 2400) -> bytes:
    return b"OggS" + (b"\x11\x22\x33\x44" * (size // 4))


@pytest.mark.asyncio
async def test_stt_english_telugu_hindi_codemixed_and_v3_retry() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        groq_api_key="test-groq-key-for-unit-tests",
        stt_min_audio_bytes=100,
    )
    calls: list[dict[str, str]] = []
    mode = {"scenario": "en"}

    async def handler(request: httpx.Request) -> httpx.Response:
        body_text = request.content.decode("latin1")
        model = (
            settings.whisper_turbo_model
            if settings.whisper_turbo_model in body_text
            else settings.whisper_accuracy_model
        )
        lang = "te" if 'name="language"\r\n\r\nte' in body_text else ("hi" if 'name="language"\r\n\r\nhi' in body_text else "en")
        calls.append({"model": model, "lang": lang})

        sc = mode["scenario"]
        if sc == "en":
            return httpx.Response(200, json={"text": "When to irrigate tomato crop?"})
        if sc == "te":
            return httpx.Response(200, json={"text": "టమోటా ఆకులపై మచ్చలు ఉన్నాయి"})
        if sc == "hi":
            return httpx.Response(200, json={"text": "धान में सिंचाई कब करें"})
        if sc == "codemix":
            return httpx.Response(200, json={"text": "Tomato lo leaf spots unnayi"})
        if sc == "hallucination_retry":
            if len([c for c in calls if c["model"] == settings.whisper_turbo_model]) == 1 and model == settings.whisper_turbo_model:
                return httpx.Response(200, json={"text": "Thank you for watching."})
            return httpx.Response(200, json={"text": "Paddy lower leaves turning yellow"})
        if sc == "turbo_503_retry":
            if model == settings.whisper_turbo_model:
                return httpx.Response(503, json={"error": "overloaded"})
            return httpx.Response(200, json={"text": "Cotton bollworm inspection"})
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        stt = STTService(settings=settings, groq=GroqAdapter(settings, client=client))

        # English -> calls ONLY Turbo once
        res_en = await stt.transcribe(_fake_audio(), "note.webm", "audio/webm", "en")
        assert res_en.text == "When to irrigate tomato crop?"
        assert res_en.model_used == settings.whisper_turbo_model
        assert len(calls) == 1

        # Telugu & Hindi & Code-mixed
        mode["scenario"] = "te"
        res_te = await stt.transcribe(_fake_audio(), "note.m4a", "audio/mp4", "te")
        assert res_te.text == "టమోటా ఆకులపై మచ్చలు ఉన్నాయి"
        assert res_te.language == "te"

        mode["scenario"] = "hi"
        res_hi = await stt.transcribe(_fake_audio(), "note.ogg", "audio/ogg", "hi")
        assert res_hi.text == "धान में सिंचाई कब करें"

        mode["scenario"] = "codemix"
        res_cm = await stt.transcribe(_fake_audio(), "note.webm", "audio/webm", "te")
        assert "Tomato" in res_cm.text

        # Whisper Turbo hallucination -> retries ONCE with Whisper Large V3
        calls.clear()
        mode["scenario"] = "hallucination_retry"
        res_retry = await stt.transcribe(_fake_audio(), "note.webm", "audio/webm", "en")
        assert res_retry.model_used == settings.whisper_accuracy_model
        assert "Paddy" in res_retry.text
        assert [c["model"] for c in calls] == [
            settings.whisper_turbo_model,
            settings.whisper_accuracy_model,
        ]

        # Whisper Turbo 503 -> retries ONCE with Whisper Large V3
        calls.clear()
        mode["scenario"] = "turbo_503_retry"
        res_503 = await stt.transcribe(_fake_audio(), "note.webm", "audio/webm", "en")
        assert res_503.model_used == settings.whisper_accuracy_model

        # Total Groq outage raises STTUnavailableError (no fabricated transcript)
        mode["scenario"] = "outage"
        with pytest.raises(Exception, match="unavailable"):
            await stt.transcribe(_fake_audio(), "note.webm", "audio/webm", "en")


def test_http_stt_validation_empty_mime_size_and_duration(tmp_path: Path) -> None:
    data_dir = tmp_path / "stt_http"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        groq_api_key="test-groq-key-for-unit-tests",
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        # Empty / tiny clip -> 400 unclear
        empty_res = client.post(
            "/api/transcribe",
            files={"audio": ("tiny.webm", b"short", "audio/webm")},
            data={"language": "en"},
        )
        assert empty_res.status_code == 400
        assert "catch that" in empty_res.json()["detail"].lower()

        # Unsupported MIME/ext -> 400
        bad_mime = client.post(
            "/api/transcribe",
            files={"audio": ("photo.png", _fake_audio(), "image/png")},
            data={"language": "en"},
        )
        assert bad_mime.status_code == 400

        # Excess duration -> 400
        too_long = client.post(
            "/api/transcribe",
            files={"audio": ("long.webm", _fake_audio(), "audio/webm")},
            data={"language": "en", "duration_ms": "45000"},
        )
        assert too_long.status_code == 400

        # Over 5 MB upload -> 413
        too_big = client.post(
            "/api/transcribe",
            files={"audio": ("huge.webm", b"x" * (settings.max_upload_bytes + 50), "audio/webm")},
            data={"language": "en"},
        )
        assert too_big.status_code == 413


def test_tts_text_preprocessing_preserves_units_and_warnings() -> None:
    raw = "**Check moisture:** Irrigate **2 times** (`15 mm`) & consult local officer before spraying!"
    cleaned = preprocess_tts_text(raw)
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "2 times" in cleaned
    assert "15 mm" in cleaned
    assert "consult local officer" in cleaned


@pytest.mark.asyncio
async def test_edge_tts_voices_concurrency_failures_and_validation() -> None:
    assert AppEdgeTTSAlias is EdgeTTSService
    settings = Settings(_env_file=None, environment="test", tts_max_concurrency=2, tts_timeout_seconds=0.5)

    # Disallowed / female voice rejected when outside male allowlist
    with pytest.raises(ValueError, match="allowlist"):
        EdgeTTSService(
            Settings(_env_file=None, environment="test", tts_voice_en="en-IN-NeerjaNeural")
        )

    tts = EdgeTTSService(settings)
    assert tts.resolve_voice("en") == ("en", "en-IN-PrabhatNeural")
    assert tts.resolve_voice("te") == ("te", "te-IN-MohanNeural")
    assert tts.resolve_voice("hi") == ("hi", "hi-IN-MadhurNeural")

    # Validation checks: empty, oversized, invalid language
    with pytest.raises(TTSValidationError):
        await tts.synthesize_mp3("   ", "en")
    with pytest.raises(TTSValidationError):
        await tts.synthesize_mp3("a" * (settings.tts_max_chars + 1), "en")
    with pytest.raises(TTSValidationError):
        await tts.synthesize_mp3("Hello farmer", "fr")

    # Concurrency bound & synthesized payloads tested via mocked Communicate
    seen_calls: list[tuple[str, str]] = []
    active = 0
    peak_active = 0

    class FakeCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            self.text = text
            self.voice = voice
            seen_calls.append((text, voice))

        async def stream(self):
            nonlocal active, peak_active
            active += 1
            peak_active = max(peak_active, active)
            try:
                await asyncio.sleep(0.03)
                yield {"type": "WordBoundary", "offset": 0}
                yield {"type": "audio", "data": b"\xff\xf3\x64\x00FAKE_MP3_BYTES"}
            finally:
                active -= 1

    with patch("backend.services.tts.edge_tts.Communicate", FakeCommunicate):
        results = await asyncio.gather(
            tts.synthesize_mp3("**English** paddy advice 20%", "en"),
            tts.synthesize_mp3("టమోటా ఆకులు చూడండి", "te"),
            tts.synthesize_mp3("धान में सिंचाई देखें", "hi"),
        )
        assert all(mp3.startswith(b"\xff\xf3") for mp3 in results)
        assert peak_active <= 2
        assert ("English paddy advice 20%", "en-IN-PrabhatNeural") in seen_calls
        assert ("టమోటా ఆకులు చూడండి", "te-IN-MohanNeural") in seen_calls
        assert ("धान में सिंचाई देखें", "hi-IN-MadhurNeural") in seen_calls

    # NoAudioReceived & timeout & connection errors
    class NoAudioComm:
        def __init__(self, text: str, voice: str) -> None:
            pass

        async def stream(self):
            if False:
                yield {}
            raise NoAudioReceived("empty")

    with patch("backend.services.tts.edge_tts.Communicate", NoAudioComm):
        with pytest.raises(TTSProviderError, match="no audio"):
            await tts.synthesize_mp3("Hello", "en")

    class SlowComm:
        def __init__(self, text: str, voice: str) -> None:
            pass

        async def stream(self):
            await asyncio.sleep(1.5)
            yield {"type": "audio", "data": b"late"}

    with patch("backend.services.tts.edge_tts.Communicate", SlowComm):
        with pytest.raises(TTSProviderError, match="timed out"):
            await tts.synthesize_mp3("Hello", "en")


def test_http_tts_endpoint_streaming_headers_and_privacy(tmp_path: Path) -> None:
    data_dir = tmp_path / "tts_http"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
    )
    app = create_app(settings_override=settings)
    sent_texts: list[str] = []

    class FakeHttpComm:
        def __init__(self, text: str, voice: str) -> None:
            sent_texts.append(text)

        async def stream(self):
            yield {"type": "audio", "data": b"\xff\xf3\x64\x00" * 16}

    with TestClient(app) as client:
        with patch("backend.services.tts.edge_tts.Communicate", FakeHttpComm):
            res = client.post(
                "/api/tts",
                json={"text": "Check lower leaves cleanly.", "language": "en"},
            )
            assert res.status_code == 200
            assert res.headers["content-type"].startswith("audio/mpeg")
            assert "no-store" in res.headers["cache-control"].lower()
            assert res.content.startswith(b"\xff\xf3")
            # Only exact clean requested text sent to Microsoft Edge service
            assert sent_texts == ["Check lower leaves cleanly."]

        bad_lang = client.post(
            "/api/tts",
            json={"text": "Bonjour", "language": "fr"},
        )
        assert bad_lang.status_code == 400
