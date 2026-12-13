"""Ask AgriVeda chat endpoint (POST /api/chat)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from backend.schemas.phase4 import ChatRequest, ChatResponse
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.weather_service import normalize_lang_code

router = APIRouter(prefix="/api", tags=["ask-chat"])

_CHAT_ERRORS: dict[str, dict[str, str]] = {
    "en": {"invalid": "Please enter a short farming question (1-200 characters)."},
    "te": {"invalid": "దయచేసి చిన్న వ్యవసాయ ప్రశ్నను నమోదు చేయండి (1-200 అక్షరాలు)."},
    "hi": {"invalid": "कृपया एक छोटा कृषि प्रश्न दर्ज करें (1-200 अक्षर)।"},
}


@router.post("/chat", response_model=ChatResponse)
async def ask_chat(
    body: ChatRequest,
    request: Request,
    response: Response,
) -> ChatResponse:
    """Answer farming queries grounded in AgriVeda RAG + isolated session context."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    chat_service = request.app.state.chat

    lang_code = normalize_lang_code(body.language)
    session_row, new_token = await resolve_anonymous_session(
        request, repo, settings, preferred_lang=lang_code
    )
    if new_token is not None:
        attach_session_cookie(response, new_token, settings)

    try:
        return await chat_service.answer_question(
            session_id=session_row["session_id"],
            raw_message=body.message,
            language=lang_code,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail=_CHAT_ERRORS[lang_code]["invalid"]
        ) from exc
