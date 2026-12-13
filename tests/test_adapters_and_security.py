"""Tests for Gemini/Groq adapters (settings-driven models) and log secret sanitization."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from backend.adapters import GeminiAdapter, GroqAdapter, ProviderAdapterError
from backend.config import Settings
from backend.security import SanitizingLogFilter, sanitize_log_text


@pytest.mark.asyncio
async def test_gemini_adapter_reads_model_names_from_settings(
    dev_settings: Settings,
) -> None:
    seen_urls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if ":generateContent" in str(request.url):
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Hello farmer"}]}}]},
            )
        if ":embedContent" in str(request.url):
            return httpx.Response(
                200,
                json={"embedding": {"values": [0.01] * dev_settings.gemini_embed_dim}},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiAdapter(dev_settings, client=client)
        reply = await adapter.generate_text("hi")
        assert reply == "Hello farmer"

        vec = await adapter.embed_text("paddy soil moisture")
        assert len(vec) == dev_settings.gemini_embed_dim

    assert any(dev_settings.gemini_flash_lite_model in url for url in seen_urls)
    assert any(dev_settings.gemini_embed_model in url for url in seen_urls)


@pytest.mark.asyncio
async def test_groq_adapter_reads_models_and_sanitizes_errors(
    dev_settings: Settings,
) -> None:
    seen_models: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if "/chat/completions" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            seen_models.append(body["model"])
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Fallback ok"}}]},
            )
        if "/audio/transcriptions" in str(request.url):
            return httpx.Response(200, json={"text": "water crop"})
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = GroqAdapter(dev_settings, client=client)
        chat_reply = await adapter.chat_completion([{"role": "user", "content": "hi"}])
        assert chat_reply == "Fallback ok"

        stt_reply = await adapter.transcribe_audio(b"fake-audio", language_hint="en")
        assert stt_reply == "water crop"

    assert seen_models == [dev_settings.groq_fallback_model]

    # Upstream HTTP error must never leak the API key.
    async def error_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(error_handler)) as client:
        adapter = GroqAdapter(dev_settings, client=client)
        with pytest.raises(ProviderAdapterError) as exc_info:
            await adapter.chat_completion([{"role": "user", "content": "hi"}])
        assert "gsk_" not in str(exc_info.value)


def test_log_sanitizer_redacts_keys_and_tokens() -> None:
    fake_gem = "AIza" + "Sy" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    fake_groq = "gsk" + "_" + "1234567890abcdefghijklmnopqrstuv"
    raw = (
        f"gemini={fake_gem} "
        f"groq={fake_groq} "
        "auth=Bearer secret_token_value_12345 "
        "cookie=agriveda_session=opaque_cookie_val_99"
    )
    cleaned = sanitize_log_text(raw)
    assert "AIzaSy" not in cleaned
    assert "gsk_12345" not in cleaned
    assert "secret_token_value_12345" not in cleaned
    assert "opaque_cookie_val_99" not in cleaned
    assert "[REDACTED]" in cleaned

    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Token %s",
        args=(fake_gem,),
        exc_info=None,
    )
    assert SanitizingLogFilter().filter(record) is True
    assert "AIzaSy" not in str(record.args)
