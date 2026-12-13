"""Home dashboard weather & AI farming suggestions route (GET /api/plan)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response

from backend.schemas.phase3 import PlanResponse
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.crop_lifecycle import calculate_lifecycle
from backend.services.weather_service import (
    WeatherServiceError,
    normalize_lang_code,
)

router = APIRouter(prefix="/api", tags=["home-plan"])

_ERROR_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "invalid_coords": "Invalid location coordinates",
        "weather_down": "Unable to fetch weather right now. Please try again.",
        "weather_timeout": "Weather check took too long. Please try again.",
    },
    "te": {
        "invalid_coords": "సరైన స్థాన వివరాలు అందలేదు",
        "weather_down": "ప్రస్తుతం వాతావరణ వివరాలు అందలేదు. మళ్ళీ ప్రయత్నించండి.",
        "weather_timeout": "వాతావరణ వివరాలు చాలా సమయం తీసుకున్నాయి. మళ్ళీ ప్రయత్నించండి.",
    },
    "hi": {
        "invalid_coords": "स्थान के निर्देशांक सही नहीं हैं",
        "weather_down": "अभी मौसम की जानकारी नहीं मिल सकी। कृपया फिर कोशिश करें।",
        "weather_timeout": "मौसम जांचने में अधिक समय लगा। कृपया फिर कोशिश करें।",
    },
}


@router.get("/plan", response_model=PlanResponse)
async def get_home_plan(
    request: Request,
    response: Response,
    language: str = Query(default="en"),
    lat: float | None = Query(default=None),
    lon: float | None = Query(default=None),
) -> PlanResponse:
    """Return current or timestamped cached weather and 3 cached agricultural actions."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    weather_service = request.app.state.weather
    crop_service = request.app.state.crop
    suggestions_service = request.app.state.suggestions

    lang_code = normalize_lang_code(language)
    msgs = _ERROR_MESSAGES[lang_code]

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    try:
        wx = await weather_service.get_weather(lat=lat, lon=lon, lang=lang_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=msgs["invalid_coords"]) from exc
    except WeatherServiceError as exc:
        detail_key = "weather_timeout" if exc.status_code == 504 else "weather_down"
        raise HTTPException(status_code=exc.status_code, detail=msgs[detail_key]) from exc

    profile = await repo.get_active_crop_profile(session_row["session_id"])
    crop_name: str | None = None
    stage_key: str | None = None
    crop_context_used: str | None = None
    if profile is not None and profile.get("planted_date"):
        crop_name = str(profile["crop_name"])
        snap = calculate_lifecycle(
            crop_name,
            str(profile["planted_date"]),
            crop_service.today_local_date(),
            lang=lang_code,
        )
        stage_key = snap.stage_key
        crop_context_used = f"{crop_name}:{stage_key}"

    actions, from_cache = await suggestions_service.get_suggestions(
        wx=wx,
        lang=lang_code,
        crop_name=crop_name,
        stage_key=stage_key,
    )

    return PlanResponse(
        location=wx.location,
        is_fallback_location=wx.is_fallback_location,
        weather=wx.weather,
        actions=actions,
        weather_meta=wx.meta,
        crop_context_used=crop_context_used,
        suggestions_cached=from_cache,
    )
