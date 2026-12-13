"""Microsoft Edge neural TTS service (best-effort community edge-tts package)."""

from __future__ import annotations

import asyncio
import logging
import re

import edge_tts
from edge_tts.exceptions import EdgeTTSException, NoAudioReceived

from backend.config import Settings

logger = logging.getLogger("agriveda.tts")

_SUPPORTED_LANG_ALIASES: dict[str, str] = {
    "en": "en",
    "english": "en",
    "te": "te",
    "telugu": "te",
    "తెలుగు": "te",
    "hi": "hi",
    "hindi": "hi",
    "हिन्दी": "hi",
    "हिंदी": "hi",
}


class TTSValidationError(ValueError):
    """Raised when TTS text is empty, oversized, or language/voice is unsupported."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class TTSProviderError(RuntimeError):
    """Raised when best-effort edge-tts fails, times out, or returns empty audio."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def parse_strict_tts_lang(raw_language: str) -> str:
    """Validate strictly that language is one of supported en / te / hi."""
    key = (raw_language or "").strip().lower()
    if key in _SUPPORTED_LANG_ALIASES:
        return _SUPPORTED_LANG_ALIASES[key]
    raise TTSValidationError(
        f"Unsupported speech language '{raw_language}'. Supported: en, te, hi.",
        status_code=400,
    )


def preprocess_tts_text(raw_text: str) -> str:
    """Clean Markdown formatting while preserving agri terms, numbers, units, and warnings."""
    text = (raw_text or "").strip()
    if not text:
        return ""
    # Remove fenced code block delimiters while retaining any text inside
    text = re.sub(r"```[a-zA-Z0-9_-]*\n?", "", text)
    text = text.replace("```", "")
    # Markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Inline formatting symbols (*, _, `, headings, blockquotes, leading bullets)
    text = re.sub(r"^[ \t]*#{1,6}[ \t]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^[ \t]*>[ \t]*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^[ \t]*[-*+][ \t]+", "", text, flags=re.MULTILINE)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    text = re.sub(r"(?<!\w)\*(?!\s)|(?<!\s)\*(?!\w)", "", text)
    # Collapse excess whitespace safely without touching punctuation, numbers, or units
    text = re.sub(r"\s+", " ", text).strip()
    return text


VOICE_MAP: dict[str, str] = {
    "en": "en-IN-PrabhatNeural",
    "te": "te-IN-MohanNeural",
    "hi": "hi-IN-MadhurNeural",
}


class EdgeTTSService:
    """Generates bounded in-memory MP3 audio via Microsoft Edge TTS with fixed allowlist."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.voice_map: dict[str, str] = {
            "en": settings.tts_voice_en,
            "te": settings.tts_voice_te,
            "hi": settings.tts_voice_hi,
        }
        self.allowed_voices: frozenset[str] = frozenset(settings.tts_allowed_voices)
        self._semaphore = asyncio.Semaphore(settings.tts_max_concurrency)

        for lang_key, voice_id in self.voice_map.items():
            if voice_id not in self.allowed_voices:
                raise ValueError(
                    f"Configured voice '{voice_id}' for '{lang_key}' is outside TTS allowlist"
                )

    def resolve_voice(self, language: str) -> tuple[str, str]:
        lang_code = parse_strict_tts_lang(language)
        voice_id = self.voice_map[lang_code]
        if voice_id not in self.allowed_voices:
            raise TTSValidationError("Requested speech voice is not permitted", status_code=400)
        return lang_code, voice_id

    async def _collect_mp3(self, text: str, voice_id: str) -> bytes:
        comm = edge_tts.Communicate(text=text, voice=voice_id)
        audio_buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                data = chunk.get("data")
                if data:
                    audio_buf.extend(data)
        return bytes(audio_buf)

    async def synthesize_mp3(self, raw_text: str, language: str) -> bytes:
        """Synthesize clean advisory text completely in memory into non-empty MP3 bytes."""
        if not raw_text or not raw_text.strip():
            raise TTSValidationError("Speech text must not be empty", status_code=400)
        if len(raw_text) > self.settings.tts_max_chars:
            raise TTSValidationError(
                f"Speech text exceeds {self.settings.tts_max_chars} character limit",
                status_code=400,
            )

        _, voice_id = self.resolve_voice(language)
        clean_text = preprocess_tts_text(raw_text)
        if not clean_text:
            raise TTSValidationError("Speech text contains no speakable content", status_code=400)
        if len(clean_text) > self.settings.tts_max_chars:
            raise TTSValidationError(
                f"Speech text exceeds {self.settings.tts_max_chars} character limit",
                status_code=400,
            )

        async with self._semaphore:
            try:
                audio_bytes = await asyncio.wait_for(
                    self._collect_mp3(clean_text, voice_id),
                    timeout=self.settings.tts_timeout_seconds,
                )
            except TimeoutError as exc:
                raise TTSProviderError("Edge TTS timed out", status_code=504) from exc
            except NoAudioReceived as exc:
                raise TTSProviderError("Edge TTS returned no audio", status_code=502) from exc
            except (EdgeTTSException, OSError, RuntimeError) as exc:
                raise TTSProviderError(
                    f"Edge TTS unavailable ({type(exc).__name__})",
                    status_code=502,
                ) from exc

        if not audio_bytes:
            raise TTSProviderError("Edge TTS produced empty audio buffer", status_code=502)
        return audio_bytes
