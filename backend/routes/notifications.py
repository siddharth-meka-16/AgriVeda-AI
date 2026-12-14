"""Session-scoped farming notifications & reminders routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response

from backend.schemas.phase3 import (
    NotificationsReadRequest,
    NotificationsReadResponse,
    NotificationsResponse,
)
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.weather_service import normalize_lang_code

router = APIRouter(prefix="/api", tags=["notifications"])


@router.get("/notifications", response_model=NotificationsResponse)
async def get_notifications(
    request: Request,
    response: Response,
    language: str = Query(default="en"),
) -> NotificationsResponse:
    """Return persisted, session-scoped crop/task/weather reminders."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    service = request.app.state.notifications
    lang_code = normalize_lang_code(language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    return await service.get_notifications(
        session_id=session_row["session_id"],
        lang=lang_code,
    )


@router.post("/notifications/read", response_model=NotificationsReadResponse)
async def mark_notifications_read(
    body: NotificationsReadRequest,
    request: Request,
    response: Response,
) -> NotificationsReadResponse:
    """Persist notification read state in SQLite for the caller's session."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    service = request.app.state.notifications
    lang_code = normalize_lang_code(body.language)

    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    marked, unread = await service.mark_read(
        session_id=session_row["session_id"],
        ids=body.ids,
        lang=lang_code,
    )
    return NotificationsReadResponse(marked_count=marked, unread_count=unread)
