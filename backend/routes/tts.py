"""Edge TTS audio synthesis route (POST /api/tts) returning MP3 bytes."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from backend.schemas.phase5 import TTSRequest
from backend.security import attach_session_cookie, resolve_anonymous_session
from backend.services.tts import TTSProviderError, TTSValidationError

router = APIRouter(prefix="/api", tags=["voice-tts"])


def _iter_chunks(audio_bytes: bytes, chunk_size: int) -> Iterator[bytes]:
    for idx in range(0, len(audio_bytes), chunk_size):
        yield audio_bytes[idx : idx + chunk_size]


@router.post("/tts")
async def synthesize_speech(
    body: TTSRequest,
    request: Request,
    response: Response,
) -> StreamingResponse:
    """Synthesize advisory text completely in memory via Edge TTS and stream MP3 chunks."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    tts_service = request.app.state.tts

    # Maintain session rate/cookie isolation cleanly without sending session data to Edge TTS.
    _, new_token = await resolve_anonymous_session(request, repo, settings)

    try:
        mp3_bytes = await tts_service.synthesize_mp3(
            raw_text=body.text,
            language=body.language,
        )
    except TTSValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except TTSProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    stream_res = StreamingResponse(
        _iter_chunks(mp3_bytes, settings.tts_stream_chunk_bytes),
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Content-Length": str(len(mp3_bytes)),
        },
    )
    if new_token is not None:
        attach_session_cookie(stream_res, new_token, settings)
    return stream_res
