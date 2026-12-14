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

_KEY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED]"),
    (re.compile(r"AQ\.[0-9A-Za-z\-_]{20,}"), "[REDACTED]"),
    (re.compile(r"gsk_[0-9A-Za-z]{20,}"), "[REDACTED]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(agriveda_session=)[^;\s]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(X-Session-Token:\s*)[^\s,;]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"([?&](?:apikey|key)=)[^&\s]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"([?&](?:lat|latitude)=)-?\d+(?:\.\d+)?", re.IGNORECASE), r"\1[COORD]"),
    (re.compile(r"([?&](?:lon|longitude)=)-?\d+(?:\.\d+)?", re.IGNORECASE), r"\1[COORD]"),
]

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9\-_]{8,64}$")


def sanitize_log_text(text: str) -> str:
    """Redact API keys, bearer tokens, session tokens, and precise coordinates from log output."""
    cleaned = str(text)
    for pattern, repl in _KEY_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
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
    """Bounded sliding-window rate limiter supporting IP, session, and global scopes."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int,
        max_buckets: int = 5000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_buckets = max(16, int(max_buckets))
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _evict_if_full(self, cutoff: float) -> None:
        if len(self._buckets) < self.max_buckets:
            return
        stale = [k for k, q in self._buckets.items() if not q or q[-1] <= cutoff]
        for k in stale:
            del self._buckets[k]
        while len(self._buckets) >= self.max_buckets:
            oldest_key = next(iter(self._buckets))
            del self._buckets[oldest_key]

    def allow(self, key: str, limit_override: int | None = None) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        if key not in self._buckets:
            self._evict_if_full(cutoff)
        bucket = self._buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        cap = limit_override if limit_override is not None else self.max_requests
        if len(bucket) >= cap:
            return False
        bucket.append(now)
        return True


def _extract_client_ip(request: Request, trust_proxy_headers: bool) -> str:
    if trust_proxy_headers:
        xff = request.headers.get("X-Forwarded-For", "").strip()
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip[:64]
    return request.client.host if request.client else "unknown"


class RequestProtectionMiddleware(BaseHTTPMiddleware):
    """Attach security/request headers, stream-bound body sizes, and enforce scoped rate limits."""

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

    @staticmethod
    def _apply_security_headers(response: Response, request_id: str) -> None:
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(self), microphone=(self), geolocation=(self)",
        )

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

        # 1. Early Content-Length bound before reading stream.
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > self.settings.max_request_bytes:
                    res = JSONResponse(
                        status_code=413,
                        content={"error": "Payload too large", "request_id": request_id},
                    )
                    self._apply_security_headers(res, request_id)
                    return res
            except ValueError:
                res = JSONResponse(
                    status_code=400,
                    content={"error": "Invalid Content-Length header", "request_id": request_id},
                )
                self._apply_security_headers(res, request_id)
                return res

        # 2. Per-IP, per-session, and global abuse limits on API endpoints.
        if request.url.path.startswith("/api/"):
            client_ip = _extract_client_ip(request, self.settings.trust_proxy_headers)
            raw_tok = (
                request.cookies.get(self.settings.session_cookie_name)
                or request.headers.get("X-Session-Token")
                or ""
            ).strip()
            sess_key = (
                f"sess:{hashlib.sha256(raw_tok.encode('utf-8')).hexdigest()[:16]}"
                if raw_tok
                else None
            )
            ip_ok = self.rate_limiter.allow(f"ip:{client_ip}", self.settings.rate_limit_requests)
            sess_ok = (
                self.rate_limiter.allow(sess_key, self.settings.rate_limit_session_requests)
                if sess_key
                else True
            )
            global_ok = self.rate_limiter.allow("global:api", self.settings.rate_limit_global_requests)
            if not (ip_ok and sess_ok and global_ok):
                res = JSONResponse(
                    status_code=429,
                    content={"error": "Rate limit exceeded", "request_id": request_id},
                    headers={"Retry-After": str(self.settings.rate_limit_window_seconds)},
                )
                self._apply_security_headers(res, request_id)
                return res

        # 3. Streaming body size guard catches chunked/missing-Content-Length floods early.
        if request.method in ("POST", "PUT", "PATCH"):
            chunks: list[bytes] = []
            total = 0
            async for chunk in request.stream():
                if not chunk:
                    continue
                total += len(chunk)
                if total > self.settings.max_request_bytes:
                    res = JSONResponse(
                        status_code=413,
                        content={"error": "Payload too large", "request_id": request_id},
                    )
                    self._apply_security_headers(res, request_id)
                    return res
                chunks.append(chunk)
            request._body = b"".join(chunks)

        try:
            response = await call_next(request)
        except Exception:
            self.logger.exception("Unhandled error for %s %s [%s]", request.method, request.url.path, request_id)
            res = JSONResponse(
                status_code=500,
                content={"error": "Internal server error", "request_id": request_id},
            )
            self._apply_security_headers(res, request_id)
            return res

        self._apply_security_headers(response, request_id)
        if request.method in ("GET", "HEAD") and (
            request.url.path == "/"
            or request.url.path.endswith((".html", ".js", ".css"))
        ):
            response.headers.setdefault("Cache-Control", "no-store, must-revalidate")
        return response
