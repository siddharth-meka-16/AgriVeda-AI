"""Multimodal Crop Scan upload endpoint (POST /api/scan)."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile

from backend.schemas.phase4 import ScanResponse
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.ai_router import SafetyBlockedError, VisionUnavailableError
from backend.services.scan_service import InvalidImageError
from backend.services.weather_service import normalize_lang_code

router = APIRouter(prefix="/api", tags=["crop-scan"])

_SCAN_ERRORS: dict[str, dict[str, str]] = {
    "en": {
        "too_large": "Photo must be under 5 MB.",
        "invalid": "Please upload a clear plant leaf photo (JPG, PNG, or WebP).",
        "blocked": "Could not scan this photo safely. Please upload a plant leaf photo.",
        "unavailable": "Crop scanner is temporarily unavailable. Please try again.",
        "timeout": "Scanning took too long. Please try again with a clearer photo.",
    },
    "te": {
        "too_large": "ఫోటో 5 MB కంటే తక్కువగా ఉండాలి.",
        "invalid": "దయచేసి స్పష్టమైన ఆకు ఫోటోను అప్‌లోడ్ చేయండి (JPG, PNG, లేదా WebP).",
        "blocked": "ఈ ఫోటోను స్కాన్ చేయలేకపోయాము. దయచేసి పంట ఆకు ఫోటో అప్‌లోడ్ చేయండి.",
        "unavailable": "పంట స్కానర్ ప్రస్తుతం అందుబాటులో లేదు. మళ్ళీ ప్రయత్నించండి.",
        "timeout": "స్కానింగ్ చాలా సమయం తీసుకుంది. దయచేసి మళ్ళీ ప్రయత్నించండి.",
    },
    "hi": {
        "too_large": "फोटो 5 MB से कम होनी चाहिए।",
        "invalid": "कृपया साफ पत्ती की फोटो अपलोड करें (JPG, PNG, या WebP)।",
        "blocked": "इस फोटो को स्कैन नहीं किया जा सका। कृपया पौधे की पत्ती की फोटो लें।",
        "unavailable": "फसल स्कैनर अभी उपलब्ध नहीं है। कृपया फिर कोशिश करें।",
        "timeout": "स्कैनिंग में अधिक समय लगा। कृपया फिर से कोशिश करें।",
    },
}


@router.post("/scan", response_model=ScanResponse)
async def scan_crop_image(
    request: Request,
    response: Response,
    image: UploadFile = File(...),
    language: str = Form(default="en"),
) -> ScanResponse:
    """Inspect an in-memory plant/leaf image without storing raw media on disk."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    scan_service = request.app.state.scan

    lang_code = normalize_lang_code(language)
    msgs = _SCAN_ERRORS[lang_code]

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    # Read bounded chunks in memory rather than writing temp files
    raw_bytes = await image.read(settings.max_upload_bytes + 1)
    await image.close()
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail=msgs["too_large"])

    try:
        return await scan_service.analyze_upload(
            session_id=session_row["session_id"],
            raw_bytes=raw_bytes,
            language=lang_code,
        )
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=msgs["invalid"]) from exc
    except SafetyBlockedError as exc:
        raise HTTPException(status_code=400, detail=msgs["blocked"]) from exc
    except VisionUnavailableError as exc:
        key = "timeout" if exc.status_code == 504 else "unavailable"
        raise HTTPException(status_code=exc.status_code, detail=msgs[key]) from exc
    finally:
        del raw_bytes
