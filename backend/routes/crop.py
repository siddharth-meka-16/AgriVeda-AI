"""My Crop lifecycle timeline and daily task persistence routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response

from backend.schemas.phase3 import (
    CropListResponse,
    CropProfileCreateRequest,
    CropTimelineResponse,
    TaskToggleRequest,
    TaskToggleResponse,
)
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.weather_service import normalize_lang_code

router = APIRouter(prefix="/api", tags=["my-crop"])


@router.get("/timeline", response_model=CropTimelineResponse)
async def get_crop_timeline(
    request: Request,
    response: Response,
    language: str = Query(default="en"),
) -> CropTimelineResponse:
    """Return session's computed crop lifecycle and today's daily tasks (Asia/Kolkata)."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    return await crop_service.get_timeline(
        session_id=session_row["session_id"],
        lang=lang_code,
    )


@router.post("/crop", response_model=CropTimelineResponse)
async def upsert_crop_profile(
    body: CropProfileCreateRequest,
    request: Request,
    response: Response,
) -> CropTimelineResponse:
    """Save or update an explicit farmer crop profile and growth schedule in SQLite."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(body.language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    try:
        return await crop_service.save_crop_profile(
            session_id=session_row["session_id"],
            crop_name=body.crop_name,
            planted_date=body.planted_date,
            variety=body.variety,
            soil_type=body.soil_type,
            plot_label=body.plot_label,
            location_label=body.location_label,
            lang=lang_code,
            crop_id=body.crop_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/crops", response_model=CropListResponse)
async def list_session_crops(
    request: Request,
    response: Response,
    language: str = Query(default="en"),
) -> CropListResponse:
    """List all saved crop/plot entries in the caller's session (extensible multi-crop store)."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    return await crop_service.list_crops(
        session_id=session_row["session_id"],
        lang=lang_code,
    )


@router.post("/crops/{crop_id}/activate", response_model=CropTimelineResponse)
async def activate_session_crop(
    crop_id: int,
    request: Request,
    response: Response,
    language: str = Query(default="en"),
) -> CropTimelineResponse:
    """Switch active crop/plot for the caller's session cleanly."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    timeline = await crop_service.activate_crop(
        session_id=session_row["session_id"],
        crop_id=crop_id,
        lang=lang_code,
    )
    if timeline is None:
        raise HTTPException(status_code=404, detail="Crop plot not found")
    return timeline


@router.delete("/crops/{crop_id}", response_model=CropTimelineResponse)
async def delete_session_crop(
    crop_id: int,
    request: Request,
    response: Response,
    language: str = Query(default="en"),
) -> CropTimelineResponse:
    """Delete an owned crop/plot entry cleanly from the caller's session."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    timeline = await crop_service.delete_crop(
        session_id=session_row["session_id"],
        crop_id=crop_id,
        lang=lang_code,
    )
    if timeline is None:
        raise HTTPException(status_code=404, detail="Crop plot not found")
    return timeline


@router.post("/tasks/toggle", response_model=TaskToggleResponse)
async def toggle_daily_task(
    body: TaskToggleRequest,
    request: Request,
    response: Response,
) -> TaskToggleResponse:
    """Persist daily checklist completion in SQLite scoped to anonymous session + local IST date."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    crop_service = request.app.state.crop
    lang_code = normalize_lang_code(body.language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    try:
        return await crop_service.toggle_task(
            session_id=session_row["session_id"],
            task_key=body.task_key,
            done=body.done,
            task_date_str=body.task_date,
            lang=lang_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
