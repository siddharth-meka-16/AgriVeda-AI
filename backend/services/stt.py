"""In-memory Speech-to-Text service using Groq Whisper Turbo + V3 accuracy retry."""

from __future__ import annotations

import asyncio
import logging
import re

from backend.adapters.gemini import ProviderAdapterError
from backend.adapters.groq import GroqAdapter
from backend.config import Settings
from backend.schemas.phase5 import TranscribeResponse
from backend.services.resilience import InFlightDeduplicator, RequestDeadline
from backend.services.weather_service import normalize_lang_code

logger = logging.getLogger("agriveda.stt")

_SUPPORTED_AUDIO_MIMES = frozenset(
    {
        "audio/webm",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/aac",
        "audio/ogg",
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
        "video/webm",  # Chrome MediaRecorder occasionally emits video/webm for mic containers
    }
)
_SUPPORTED_AUDIO_EXTS = (".webm", ".m4a", ".mp4", ".ogg", ".opus", ".mp3", ".wav")

_HALLUCINATION_PHRASES = frozenset(
    {
        "thank you",
        "thank you.",
        "thank you very much",
        "thank you for watching",
        "thanks for watching",
        "you",
        "bye",
        "goodbye",
        "subscribe",
        "please subscribe",
        "subtitles by",
        "...",
    }
)

_LETTER_RE = re.compile(r"[A-Za-z\u0900-\u097F\u0C00-\u0C7F]")


class AudioValidationError(ValueError):
    """Raised when uploaded audio is empty, oversized, too long, or unsupported MIME."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class UnclearSpeechError(ValueError):
    """Raised when Whisper produces empty/hallucinated/unintelligible text."""


class STTUnavailableError(RuntimeError):
    """Raised when Groq Whisper cannot be reached after retry."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def is_unclear_or_hallucination(text: str) -> bool:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return True
    low = cleaned.lower().rstrip("!.?,।")
    if low in _HALLUCINATION_PHRASES or cleaned.lower() in _HALLUCINATION_PHRASES:
        return True
    letters = _LETTER_RE.findall(cleaned)
    return len(letters) < 3


def normalize_audio_upload(
    content_type: str | None,
    filename: str | None,
) -> tuple[str, str]:
    """Validate audio MIME/extension without assuming heavy local codecs like FFmpeg."""
    base_mime = (content_type or "").split(";")[0].strip().lower()
    fname = (filename or "recording.webm").strip()
    ext_ok = any(fname.lower().endswith(ext) for ext in _SUPPORTED_AUDIO_EXTS)
    mime_ok = base_mime in _SUPPORTED_AUDIO_MIMES
    if not mime_ok and not ext_ok:
        raise AudioValidationError(
            "Unsupported audio format; record WebM, M4A/MP4, OGG, MP3, or WAV.",
            status_code=400,
        )
    safe_mime = base_mime if mime_ok else "audio/webm"
    return fname, safe_mime


class STTService:
    """Bounded in-memory Groq Whisper Turbo transcription with V3 accuracy retry."""

    def __init__(self, settings: Settings, groq: GroqAdapter) -> None:
        self.settings = settings
        self.groq = groq
        self._semaphore = asyncio.Semaphore(settings.stt_max_concurrency)
        self._dedup = InFlightDeduplicator(ttl_seconds=0.0)

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str | None,
        content_type: str | None,
        language: str = "en",
        duration_ms: int | None = None,
    ) -> TranscribeResponse:
        lang_code = normalize_lang_code(language)

        if not audio_bytes or len(audio_bytes) < self.settings.stt_min_audio_bytes:
            raise UnclearSpeechError("I didn't catch that, please try again")
        if len(audio_bytes) > self.settings.max_upload_bytes:
            raise AudioValidationError("Audio exceeds maximum 5 MB limit", status_code=413)
        if duration_ms is not None and duration_ms > int(self.settings.stt_max_duration_seconds * 1000):
            raise AudioValidationError("Recording exceeds maximum allowed duration", status_code=400)

        safe_name, safe_mime = normalize_audio_upload(content_type, filename)

        if not self.groq.is_configured():
            raise STTUnavailableError("Voice transcription service unavailable", status_code=503)

        dedup_key = InFlightDeduplicator.build_key("stt", lang_code, audio_bytes)
        return await self._dedup.run(
            dedup_key,
            lambda: self._transcribe_once(audio_bytes, safe_name, safe_mime, lang_code),
        )

    async def _transcribe_once(
        self,
        audio_bytes: bytes,
        safe_name: str,
        safe_mime: str,
        lang_code: str,
    ) -> TranscribeResponse:
        deadline = RequestDeadline(self.settings.request_timeout_seconds)
        turbo_cap = max(4.0, self.settings.request_timeout_seconds * 0.6)

        async with self._semaphore:
            # 1. Primary call: Whisper Large V3 Turbo with language hint + agri vocabulary prompt
            text = ""
            turbo_transient_failed = False
            turbo_status = 502
            try:
                text = await self.groq.transcribe_audio(
                    audio_bytes=audio_bytes,
                    filename=safe_name,
                    mime_type=safe_mime,
                    language_hint=lang_code,
                    prompt=self.settings.stt_vocab_prompt,
                    use_accuracy_fallback=False,
                    timeout=deadline.remaining(cap=turbo_cap),
                )
                if not is_unclear_or_hallucination(text):
                    return TranscribeResponse(
                        text=text,
                        language=lang_code,  # type: ignore[arg-type]
                        model_used=self.settings.whisper_turbo_model,
                    )
            except TimeoutError:
                turbo_transient_failed = True
                turbo_status = 504
            except ProviderAdapterError as exc:
                turbo_transient_failed = True
                turbo_status = exc.status_code or 502
                if not exc.retryable:
                    raise STTUnavailableError(str(exc), status_code=turbo_status) from exc
                if deadline.has_time(min_needed=1.5):
                    await deadline.sleep_backoff(
                        attempt=0,
                        max_wait_seconds=self.settings.ai_retry_max_wait_seconds,
                        retry_after=exc.retry_after,
                    )

            # 2. Accuracy retry ONCE via Whisper Large V3 within remaining deadline
            if not deadline.has_time(min_needed=0.5):
                raise STTUnavailableError("Voice transcription timed out", status_code=504)
            try:
                retry_text = await self.groq.transcribe_audio(
                    audio_bytes=audio_bytes,
                    filename=safe_name,
                    mime_type=safe_mime,
                    language_hint=lang_code,
                    prompt=self.settings.stt_vocab_prompt,
                    use_accuracy_fallback=True,
                    timeout=deadline.remaining(cap=self.settings.request_timeout_seconds),
                )
            except TimeoutError as exc:
                raise STTUnavailableError("Voice transcription timed out", status_code=504) from exc
            except ProviderAdapterError as exc:
                status = exc.status_code or turbo_status
                if turbo_transient_failed or exc.status_code:
                    raise STTUnavailableError("Speech service temporarily unavailable", status_code=status) from exc
                raise STTUnavailableError("Speech service failed", status_code=502) from exc

            if is_unclear_or_hallucination(retry_text):
                raise UnclearSpeechError("I didn't catch that, please try again")

            return TranscribeResponse(
                text=retry_text,
                language=lang_code,  # type: ignore[arg-type]
                model_used=self.settings.whisper_accuracy_model,
            )
