"""Security utilities: log sanitization, anonymous session tokens, size bounds, and rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository

_KEY_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(agriveda_session=)[^;\s]+", re.IGNORECASE),
    re.compile(r"(X-Session-Token:\s*)[^\s,;]+", re.IGNORECASE),
]

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9\-_]{8,64}$")


def sanitize_log_text(text: str) -> str:
    """Redact API keys, bearer tokens, and session tokens from log output."""
    cleaned = str(text)
    for idx, pattern in enumerate(_KEY_PATTERNS):
        if idx in (2, 3, 4):
            cleaned = pattern.sub(r"\1[REDACTED]", cleaned)
        else:
            cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


class SanitizingLogFilter(logging.Filter):
    """Logging filter that scrubs secrets from every emitted log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_log_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: sanitize_log_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_log_text(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def generate_anonymous_token() -> str:
    """Create a cryptographically random opaque anonymous session token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str, secret: str) -> str:
    """Compute keyed HMAC-SHA256 digest of a raw session token."""
    return hmac.new(
        secret.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


async def resolve_anonymous_session(
    request: Request,
    repo: SQLiteRepository,
    settings: Settings,
    preferred_lang: str = "English",
) -> tuple[dict[str, Any], str | None]:
    """Authenticate an existing anonymous session or mint a new server-verified one.

    Returns ``(session_row, raw_token_to_set_cookie_or_none)``.
    Anonymous tokens never support cross-device identity or account recovery.
    """
    raw_token = (
        request.cookies.get(settings.session_cookie_name)
        or request.headers.get("X-Session-Token")
    )
    secret = settings.session_secret.get_secret_value()

    if raw_token and 16 <= len(raw_token) <= 128:
        token_hash = hash_session_token(raw_token, secret)
        existing = await repo.get_session_by_token_hash(token_hash)
        if existing is not None:
            await repo.touch_session(existing["session_id"])
            return existing, None

    new_token = generate_anonymous_token()
    new_hash = hash_session_token(new_token, secret)
    session_id = f"sess_{secrets.token_hex(16)}"
    created = await repo.create_session(
        session_id=session_id,
        token_hash=new_hash,
        preferred_lang=preferred_lang,
    )
    return created, new_token


def attach_session_cookie(
    response: Response, raw_token: str, settings: Settings
) -> None:
    """Set HttpOnly SameSite cookie for the anonymous browser session."""
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=(settings.environment == "production"),
        path="/",
    )


class InMemoryRateLimiter:
    """Simple fixed/sliding-window in-memory rate limiter for single-worker FastAPI."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True


class RequestProtectionMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, enforce body size bounds, rate limit API routes, and scrub errors."""

    def __init__(
        self,
        app: Any,
        settings: Settings,
        rate_limiter: InMemoryRateLimiter,
    ) -> None:
        super().__init__(app)
        self.settings = settings
        self.rate_limiter = rate_limiter
        self.logger = logging.getLogger("agriveda.http")

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = (
            incoming_id
            if _SAFE_REQUEST_ID_RE.match(incoming_id)
            else uuid.uuid4().hex[:16]
        )
        request.state.request_id = request_id

        # Enforce max payload size on headers early, then exact body bytes for write requests.
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > self.settings.max_request_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"error": "Payload too large", "request_id": request_id},
                        headers={"X-Request-ID": request_id},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"error": "Invalid Content-Length header", "request_id": request_id},
                    headers={"X-Request-ID": request_id},
                )

        if request.url.path.startswith("/api/"):
            client_ip = request.client.host if request.client else "unknown"
            if not self.rate_limiter.allow(client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"error": "Rate limit exceeded", "request_id": request_id},
                    headers={"X-Request-ID": request_id},
                )

        if request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
            if len(body) > self.settings.max_request_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"error": "Payload too large", "request_id": request_id},
                    headers={"X-Request-ID": request_id},
                )

        try:
            response = await call_next(request)
        except Exception:
            self.logger.exception("Unhandled error for %s %s [%s]", request.method, request.url.path, request_id)
            return JSONResponse(
                status_code=500,
                content={"error": "Internal server error", "request_id": request_id},
                headers={"X-Request-ID": request_id},
            )

        response.headers["X-Request-ID"] = request_id
        return response
