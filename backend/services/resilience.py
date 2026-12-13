"""Reliability primitives: overall request deadlines, Retry-After parsing, jittered backoff, and deduplication."""

from __future__ import annotations

import asyncio
import hashlib
import random
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TypeVar

T = TypeVar("T")


def parse_retry_after(raw_value: str | None) -> float | None:
    """Parse HTTP Retry-After header supporting numeric seconds or IMF-fixdate strings."""
    if not raw_value:
        return None
    val = raw_value.strip()
    if not val:
        return None
    try:
        return max(0.0, float(val))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError, OverflowError):
        return None


class RequestDeadline:
    """Tracks a single monotonic end-to-end request deadline across provider attempts."""

    def __init__(self, budget_seconds: float, safety_margin_seconds: float = 0.25) -> None:
        self.budget_seconds = max(0.1, float(budget_seconds))
        self.margin_seconds = max(0.0, min(self.budget_seconds * 0.2, float(safety_margin_seconds)))
        self.started_at = time.monotonic()
        self.deadline_at = self.started_at + max(0.05, self.budget_seconds - self.margin_seconds)

    def remaining(self, cap: float | None = None, min_needed: float = 0.05) -> float:
        """Return remaining seconds (clamped to ``cap``); raise TimeoutError if budget exhausted."""
        rem = self.deadline_at - time.monotonic()
        if rem < min_needed:
            raise TimeoutError("Overall request deadline exceeded")
        if cap is not None:
            return min(rem, max(min_needed, float(cap)))
        return rem

    def has_time(self, min_needed: float = 0.3) -> bool:
        return (self.deadline_at - time.monotonic()) >= min_needed

    async def sleep_backoff(
        self,
        attempt: int,
        base_seconds: float = 0.35,
        max_wait_seconds: float = 2.0,
        retry_after: float | None = None,
    ) -> float:
        """Sleep bounded exponential backoff with full/equal jitter without blowing the deadline."""
        if retry_after is not None:
            target = max(0.0, float(retry_after))
        else:
            exp_delay = float(base_seconds) * (2 ** max(0, attempt))
            target = exp_delay * random.uniform(0.75, 1.25)
        clamped = min(max(0.0, target), max(0.0, float(max_wait_seconds)))

        # Keep at least ~0.25s for the actual retry HTTP round-trip
        max_sleep_allowed = max(0.0, (self.deadline_at - time.monotonic()) - 0.25)
        actual_sleep = min(clamped, max_sleep_allowed)
        if actual_sleep > 0.0:
            await asyncio.sleep(actual_sleep)
        return actual_sleep


class InFlightDeduplicator:
    """Singleflight coalescing and optional short TTL cache preventing duplicate work."""

    def __init__(self, ttl_seconds: float = 2.5, max_entries: int = 256) -> None:
        self.ttl_seconds = max(0.0, float(ttl_seconds))
        self.max_entries = max(16, int(max_entries))
        self._lock = asyncio.Lock()
        self._inflight: dict[str, asyncio.Task[object]] = {}
        self._recent: dict[str, tuple[float, object]] = {}

    @staticmethod
    def build_key(*parts: str | bytes) -> str:
        hasher = hashlib.sha256()
        for part in parts:
            raw = part.encode("utf-8", errors="ignore") if isinstance(part, str) else part
            hasher.update(raw)
            hasher.update(b"\x00")
        return hasher.hexdigest()

    def _prune_expired(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._recent.items() if exp <= now]
        for k in expired:
            del self._recent[k]
        while len(self._recent) > self.max_entries:
            oldest_key = next(iter(self._recent))
            del self._recent[oldest_key]

    async def run(self, key: str, fn: Callable[[], Awaitable[T]]) -> T:
        """Coalesce identical in-flight calls and optionally reuse results for ``ttl_seconds``."""
        now = time.monotonic()
        async with self._lock:
            if self.ttl_seconds > 0.0:
                self._prune_expired(now)
                cached = self._recent.get(key)
                if cached is not None and cached[0] > now:
                    return cached[1]  # type: ignore[return-value]

            existing_task = self._inflight.get(key)
            is_owner = existing_task is None
            if is_owner:
                task: asyncio.Task[object] = asyncio.create_task(fn())  # type: ignore[arg-type]
                self._inflight[key] = task
            else:
                task = existing_task

        try:
            result = await asyncio.shield(task)
            if is_owner and self.ttl_seconds > 0.0:
                async with self._lock:
                    self._recent[key] = (time.monotonic() + self.ttl_seconds, result)
            return result  # type: ignore[return-value]
        finally:
            if is_owner:
                async with self._lock:
                    if self._inflight.get(key) is task:
                        del self._inflight[key]
