"""Async Google Gemini REST adapter configured exclusively via Settings."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from backend.config import Settings
from backend.security import sanitize_log_text
from backend.services.resilience import parse_retry_after

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


_SAFETY_FINISH_REASONS = frozenset({"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"})


def _parse_retry_after(headers: httpx.Headers) -> float | None:
    return parse_retry_after(headers.get("Retry-After"))


class ProviderAdapterError(RuntimeError):
    """Sanitized upstream provider error safe for logs and callers."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        retry_after: float | None = None,
        retryable: bool = True,
        safety_blocked: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after
        self.retryable = retryable
        self.safety_blocked = safety_blocked


class GeminiAdapter:
    """Async adapter for Gemini Flash-Lite (text/vision) and multilingual embeddings."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._external_client = client

    def is_configured(self) -> bool:
        return bool(self.settings.gemini_api_key.get_secret_value().strip())

    def _require_key(self) -> str:
        key = self.settings.gemini_api_key.get_secret_value().strip()
        if not key:
            raise ProviderAdapterError(
                "GEMINI_API_KEY is not configured",
                retryable=False,
            )
        return key

    async def _post_json(
        self, path: str, payload: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        api_key = self._require_key()
        url = f"{GEMINI_API_BASE}{path}"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

        try:
            if self._external_client is not None:
                res = await self._external_client.post(
                    url, headers=headers, json=payload, timeout=timeout
                )
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    res = await client.post(url, headers=headers, json=payload)
            res.raise_for_status()
            return dict(res.json())
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            retry_after = _parse_retry_after(exc.response.headers)
            eligible = status in (429, 500, 502, 503, 504)
            detail = sanitize_log_text(f"Gemini HTTP {status}")
            raise ProviderAdapterError(
                detail,
                status_code=status,
                retry_after=retry_after,
                retryable=eligible,
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderAdapterError(
                "Gemini request timed out",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            detail = sanitize_log_text(f"Gemini request failed: {type(exc).__name__}")
            raise ProviderAdapterError(detail, status_code=502, retryable=True) from exc

    async def list_models(self) -> list[str]:
        """List available model IDs from the Gemini provider catalogue."""
        api_key = self._require_key()
        url = f"{GEMINI_API_BASE}/models"
        headers = {"x-goog-api-key": api_key}
        try:
            if self._external_client is not None:
                res = await self._external_client.get(url, headers=headers, timeout=10.0)
            else:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    res = await client.get(url, headers=headers)
            res.raise_for_status()
            return [
                str(m.get("name", "")).replace("models/", "")
                for m in res.json().get("models", [])
            ]
        except httpx.HTTPError as exc:
            raise ProviderAdapterError(
                sanitize_log_text(f"Gemini catalogue check failed: {type(exc).__name__}")
            ) from exc

    def _extract_candidate_text(self, data: dict[str, Any], kind: str) -> str:
        prompt_block = (data.get("promptFeedback") or {}).get("blockReason")
        if prompt_block:
            raise ProviderAdapterError(
                f"Gemini blocked {kind} prompt ({prompt_block})",
                status_code=400,
                retryable=False,
                safety_blocked=True,
            )
        candidates = data.get("candidates") or []
        if candidates:
            finish_reason = str(candidates[0].get("finishReason") or "")
            if finish_reason in _SAFETY_FINISH_REASONS:
                raise ProviderAdapterError(
                    f"Gemini blocked {kind} output ({finish_reason})",
                    status_code=400,
                    retryable=False,
                    safety_blocked=True,
                )
        parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise ProviderAdapterError(f"Gemini returned empty {kind} response", retryable=True)
        return text

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
        timeout: float | None = None,
    ) -> str:
        """Generate text using ``settings.gemini_flash_lite_model``."""
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

        data = await self._post_json(
            f"/models/{self.settings.gemini_flash_lite_model}:generateContent",
            payload,
            timeout=timeout if timeout is not None else self.settings.request_timeout_seconds,
        )
        return self._extract_candidate_text(data, "text")

    async def analyze_image(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        system_instruction: str | None = None,
        timeout: float | None = None,
    ) -> str:
        """Analyze an in-memory leaf/crop image using ``settings.gemini_vision_model``."""
        b64_image = base64.b64encode(image_bytes).decode("ascii")
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inlineData": {"mimeType": mime_type, "data": b64_image}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.1},
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

        data = await self._post_json(
            f"/models/{self.settings.gemini_vision_model}:generateContent",
            payload,
            timeout=timeout if timeout is not None else self.settings.scan_timeout_seconds,
        )
        return self._extract_candidate_text(data, "vision")

    def _build_embed_payload(
        self, text: str, task_type: str | None = "RETRIEVAL_QUERY"
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": f"models/{self.settings.gemini_embed_model}",
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": self.settings.gemini_embed_dim,
        }
        # Only legacy gemini-embedding-001 accepts taskType; gemini-embedding-2 rejects it.
        if task_type and self.settings.gemini_embed_model == "gemini-embedding-001":
            payload["taskType"] = task_type
        return payload

    async def embed_text(
        self,
        text: str,
        task_type: str | None = "RETRIEVAL_QUERY",
        timeout: float | None = None,
    ) -> list[float]:
        """Compute explicit embedding vector using ``settings.gemini_embed_model``."""
        payload = self._build_embed_payload(text, task_type=task_type)
        data = await self._post_json(
            f"/models/{self.settings.gemini_embed_model}:embedContent",
            payload,
            timeout=timeout if timeout is not None else self.settings.request_timeout_seconds,
        )
        values = ((data.get("embedding") or {}).get("values")) or []
        vector = [float(v) for v in values]
        if len(vector) != self.settings.gemini_embed_dim:
            raise ProviderAdapterError(
                f"Gemini embedding dimension {len(vector)} != {self.settings.gemini_embed_dim}"
            )
        return vector

    async def embed_batch(
        self, texts: list[str], task_type: str | None = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        """Generate batched embeddings via Gemini ``:batchEmbedContents``."""
        if not texts:
            return []
        requests_payload = [
            self._build_embed_payload(text, task_type=task_type) for text in texts
        ]
        data = await self._post_json(
            f"/models/{self.settings.gemini_embed_model}:batchEmbedContents",
            {"requests": requests_payload},
            timeout=max(self.settings.request_timeout_seconds, 30.0),
        )
        raw_embeddings = data.get("embeddings") or []
        vectors: list[list[float]] = []
        for item in raw_embeddings:
            vec = [float(v) for v in (item.get("values") or [])]
            if len(vec) != self.settings.gemini_embed_dim:
                raise ProviderAdapterError(
                    f"Gemini batch embedding dimension {len(vec)} != {self.settings.gemini_embed_dim}"
                )
            vectors.append(vec)
        if len(vectors) != len(texts):
            raise ProviderAdapterError(
                f"Gemini batch embedding count mismatch ({len(vectors)} != {len(texts)})"
            )
        return vectors
