"""Async Groq REST adapter for text fallback and Whisper STT."""

from __future__ import annotations

from typing import Any

import httpx

from backend.adapters.gemini import ProviderAdapterError
from backend.config import Settings
from backend.security import sanitize_log_text
from backend.services.resilience import parse_retry_after

GROQ_API_BASE = "https://api.groq.com/openai/v1"


class GroqAdapter:
    """Async adapter for Groq GPT-OSS 20B fallback and Whisper V3 STT."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._external_client = client

    def is_configured(self) -> bool:
        return bool(self.settings.groq_api_key.get_secret_value().strip())

    def _require_key(self) -> str:
        key = self.settings.groq_api_key.get_secret_value().strip()
        if not key:
            raise ProviderAdapterError("GROQ_API_KEY is not configured")
        return key

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        timeout: float | None = None,
    ) -> str:
        """Run fallback chat completion on ``settings.groq_fallback_model``."""
        api_key = self._require_key()
        url = f"{GROQ_API_BASE}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.settings.groq_fallback_model,
            "messages": messages,
            "temperature": temperature,
        }
        effective_timeout = (
            timeout if timeout is not None else self.settings.request_timeout_seconds
        )

        try:
            if self._external_client is not None:
                res = await self._external_client.post(
                    url, headers=headers, json=payload, timeout=effective_timeout
                )
            else:
                async with httpx.AsyncClient(timeout=effective_timeout) as client:
                    res = await client.post(url, headers=headers, json=payload)
            res.raise_for_status()
            data = dict(res.json())
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            retry_after = parse_retry_after(exc.response.headers.get("Retry-After"))
            raise ProviderAdapterError(
                sanitize_log_text(f"Groq HTTP {status}"),
                status_code=status,
                retry_after=retry_after,
                retryable=(status in (429, 500, 502, 503, 504)),
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderAdapterError(
                "Groq request timed out",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAdapterError(
                sanitize_log_text(f"Groq request failed: {type(exc).__name__}"),
                status_code=502,
                retryable=True,
            ) from exc

        choices = data.get("choices") or []
        content = ((choices[0].get("message") or {}).get("content", "")) if choices else ""
        text = str(content).strip()
        if not text:
            raise ProviderAdapterError("Groq returned empty chat response")
        return text

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        mime_type: str = "audio/webm",
        language_hint: str | None = None,
        prompt: str | None = None,
        use_accuracy_fallback: bool = False,
        timeout: float | None = None,
    ) -> str:
        """Transcribe audio bytes in memory via Whisper Turbo or accuracy fallback."""
        api_key = self._require_key()
        model = (
            self.settings.whisper_accuracy_model
            if use_accuracy_fallback
            else self.settings.whisper_turbo_model
        )
        url = f"{GROQ_API_BASE}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {api_key}"}
        form_data: dict[str, str] = {
            "model": model,
            "response_format": "verbose_json",
        }
        if language_hint:
            form_data["language"] = language_hint
        if prompt:
            form_data["prompt"] = prompt
        files = {"file": (filename, audio_bytes, mime_type)}
        effective_timeout = (
            timeout if timeout is not None else self.settings.request_timeout_seconds
        )

        try:
            if self._external_client is not None:
                res = await self._external_client.post(
                    url,
                    headers=headers,
                    data=form_data,
                    files=files,
                    timeout=effective_timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=effective_timeout) as client:
                    res = await client.post(url, headers=headers, data=form_data, files=files)
            res.raise_for_status()
            data = dict(res.json())
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            retry_after = parse_retry_after(exc.response.headers.get("Retry-After"))
            raise ProviderAdapterError(
                sanitize_log_text(f"Groq Whisper HTTP {status}"),
                status_code=status,
                retry_after=retry_after,
                retryable=(status in (429, 500, 502, 503, 504)),
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderAdapterError(
                "Groq Whisper request timed out",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderAdapterError(
                sanitize_log_text(f"Groq Whisper request failed: {type(exc).__name__}"),
                status_code=502,
                retryable=True,
            ) from exc

        return str(data.get("text", "")).strip()
