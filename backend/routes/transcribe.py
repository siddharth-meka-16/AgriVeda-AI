"""Speech-to-Text upload route (POST /api/transcribe) via Groq Whisper."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile

from backend.schemas.phase5 import TranscribeResponse
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.stt import (
    AudioValidationError,
    STTUnavailableError,
    UnclearSpeechError,
)
from backend.services.weather_service import normalize_lang_code

router = APIRouter(prefix="/api", tags=["voice-stt"])

_STT_ERRORS: dict[str, dict[str, str]] = {
    "en": {
        "unclear": "I didn't catch that, please try again.",
        "too_large": "Recording is too large. Please keep voice notes under 5 MB.",
        "invalid": "Unsupported or invalid audio recording. Please try speaking again.",
        "unavailable": "Voice transcription is temporarily unavailable. Please type your question.",
        "timeout": "Voice transcription took too long. Please try again or type your question.",
    },
    "te": {
        "unclear": "మీ మాట స్పష్టంగా వినిపించలేదు, దయచేసి మళ్ళీ ప్రయత్నించండి.",
        "too_large": "రికార్డింగ్ పరిమాణం ఎక్కువగా ఉంది (5 MB లోపు ఉండాలి).",
        "invalid": "ఆడియో ఫార్మాట్ సరైనది కాదు, దయచేసి మళ్ళీ ప్రయత్నించండి.",
        "unavailable": "వాయిస్ సేవ ప్రస్తుతం అందుబాటులో లేదు, దయచేసి ప్రశ్నను టైప్ చేయండి.",
        "timeout": "వాయిస్ మార్పిడి చాలా సమయం తీసుకుంది, దయచేసి మళ్ళీ ప్రయత్నించండి.",
    },
    "hi": {
        "unclear": "आपकी आवाज़ स्पष्ट नहीं आई, कृपया फिर से कोशिश करें।",
        "too_large": "रिकॉर्डिंग 5 MB से अधिक है, कृपया छोटा संदेश बोलें।",
        "invalid": "ऑडियो फॉर्मेट मान्य नहीं है, कृपया फिर से कोशिश करें।",
        "unavailable": "वॉइस सेवा अभी उपलब्ध नहीं है, कृपया अपना सवाल टाइप करें।",
        "timeout": "वॉइस पहचान में अधिक समय लगा, कृपया फिर से कोशिश करें।",
    },
}


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_voice(
    request: Request,
    response: Response,
    audio: UploadFile = File(...),
    language: str = Form(default="en"),
    duration_ms: int | None = Form(default=None),
) -> TranscribeResponse:
    """Transcribe in-memory voice recording via Groq Whisper Turbo + V3 retry."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    stt_service = request.app.state.stt

    lang_code = normalize_lang_code(language)
    msgs = _STT_ERRORS[lang_code]

    _, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    raw_bytes = await audio.read(settings.max_upload_bytes + 1)
    filename = audio.filename
    content_type = audio.content_type
    await audio.close()

    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=msgs["too_large"])

    try:
        return await stt_service.transcribe(
            audio_bytes=raw_bytes,
            filename=filename,
            content_type=content_type,
            language=lang_code,
            duration_ms=duration_ms,
        )
    except UnclearSpeechError as exc:
        raise HTTPException(status_code=400, detail=msgs["unclear"]) from exc
    except AudioValidationError as exc:
        key = "too_large" if exc.status_code == 413 else "invalid"
        raise HTTPException(status_code=exc.status_code, detail=msgs[key]) from exc
    except STTUnavailableError as exc:
        key = "timeout" if exc.status_code == 504 else "unavailable"
        raise HTTPException(status_code=exc.status_code, detail=msgs[key]) from exc
    finally:
        del raw_bytes
