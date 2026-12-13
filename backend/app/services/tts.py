"""Re-export of EdgeTTSService at the documented path backend/app/services/tts.py."""

from backend.services.tts import (
    EdgeTTSService,
    TTSProviderError,
    TTSValidationError,
    parse_strict_tts_lang,
    preprocess_tts_text,
)

__all__ = [
    "EdgeTTSService",
    "TTSProviderError",
    "TTSValidationError",
    "parse_strict_tts_lang",
    "preprocess_tts_text",
]
