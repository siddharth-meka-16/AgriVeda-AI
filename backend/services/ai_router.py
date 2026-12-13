"""Deterministic AI provider router with bounded retries, Retry-After, and circuit breakers."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from backend.adapters.gemini import GeminiAdapter, ProviderAdapterError
from backend.adapters.groq import GroqAdapter
from backend.config import Settings
from backend.services.resilience import RequestDeadline

logger = logging.getLogger("agriveda.router")


class SafetyBlockedError(RuntimeError):
    """Raised when an upstream provider refuses content due to safety policy."""


class AllProvidersUnavailableError(RuntimeError):
    """Raised when both primary and fallback text generation providers fail/open."""


class VisionUnavailableError(RuntimeError):
    """Raised when multimodal vision analysis fails or circuit is open (never falls back to text-only)."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class RouterTextResult:
    """Result from deterministic text routing."""

    text: str
    provider: str
    model: str
    used_fallback: bool


@dataclass(frozen=True)
class RouterVisionResult:
    """Result from multimodal vision routing."""

    text: str
    provider: str
    model: str


class CircuitBreaker:
    """Simple per-provider failure threshold & cooldown circuit breaker."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: int = 60) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._open_until: float = 0.0

    def is_open(self) -> bool:
        if self._open_until <= 0.0:
            return False
        if time.monotonic() >= self._open_until:
            # Cooldown expired -> allow half-open probe
            self._open_until = 0.0
            self._failures = max(0, self.failure_threshold - 1)
            return False
        return True

    def record_success(self) -> None:
        self._failures = 0
        self._open_until = 0.0

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._open_until = time.monotonic() + self.cooldown_seconds


class AIRouter:
    """Simple deterministic router: Gemini primary -> Groq text fallback (no multi-agent loops)."""

    def __init__(
        self,
        settings: Settings,
        gemini: GeminiAdapter,
        groq: GroqAdapter,
    ) -> None:
        self.settings = settings
        self.gemini = gemini
        self.groq = groq
        self._llm_semaphore = asyncio.Semaphore(settings.llm_max_concurrency)
        self._vision_semaphore = asyncio.Semaphore(settings.scan_max_concurrency)
        self.circuits: dict[str, CircuitBreaker] = {
            "gemini_text": CircuitBreaker(
                settings.ai_circuit_failure_threshold,
                settings.ai_circuit_cooldown_seconds,
            ),
            "groq_text": CircuitBreaker(
                settings.ai_circuit_failure_threshold,
                settings.ai_circuit_cooldown_seconds,
            ),
            "gemini_vision": CircuitBreaker(
                settings.ai_circuit_failure_threshold,
                settings.ai_circuit_cooldown_seconds,
            ),
        }

    async def route_text(
        self,
        prompt: str,
        system_instruction: str,
        temperature: float = 0.2,
        deadline: RequestDeadline | None = None,
    ) -> RouterTextResult:
        """Route text generation deterministically under a single overall request deadline."""
        budget = deadline or RequestDeadline(self.settings.request_timeout_seconds)
        max_attempts = 1 + self.settings.ai_max_retries
        gem_breaker = self.circuits["gemini_text"]
        groq_breaker = self.circuits["groq_text"]

        # Reserve part of the request budget for Groq fallback only if Groq is actually usable.
        reserve_fallback = (
            self.groq.is_configured() and not groq_breaker.is_open()
        )
        primary_cap = (
            max(4.0, budget.budget_seconds * 0.62)
            if reserve_fallback
            else budget.budget_seconds
        )

        async with self._llm_semaphore:
            if self.gemini.is_configured() and not gem_breaker.is_open():
                for attempt in range(max_attempts):
                    if not budget.has_time(min_needed=0.35):
                        break
                    try:
                        timeout = budget.remaining(cap=primary_cap)
                        out = await self.gemini.generate_text(
                            prompt=prompt,
                            system_instruction=system_instruction,
                            temperature=temperature,
                            timeout=timeout,
                        )
                        gem_breaker.record_success()
                        return RouterTextResult(
                            text=out,
                            provider="gemini",
                            model=self.settings.gemini_flash_lite_model,
                            used_fallback=False,
                        )
                    except TimeoutError:
                        gem_breaker.record_failure()
                        break
                    except ProviderAdapterError as exc:
                        if exc.safety_blocked:
                            raise SafetyBlockedError(str(exc)) from exc
                        if not exc.retryable:
                            gem_breaker.record_failure()
                            break
                        if attempt + 1 < max_attempts and budget.has_time(min_needed=0.8):
                            await budget.sleep_backoff(
                                attempt=attempt,
                                max_wait_seconds=self.settings.ai_retry_max_wait_seconds,
                                retry_after=exc.retry_after,
                            )
                        else:
                            gem_breaker.record_failure()
                            logger.warning("Primary Gemini text unavailable: %s", exc)
                            break

            # Fallback ONLY to Groq text model (openai/gpt-oss-20b) when configured & closed
            if self.groq.is_configured() and not groq_breaker.is_open():
                messages = [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ]
                for attempt in range(max_attempts):
                    if not budget.has_time(min_needed=0.3):
                        break
                    try:
                        timeout = budget.remaining(cap=self.settings.request_timeout_seconds)
                        out = await self.groq.chat_completion(
                            messages=messages,
                            temperature=temperature,
                            timeout=timeout,
                        )
                        groq_breaker.record_success()
                        return RouterTextResult(
                            text=out,
                            provider="groq",
                            model=self.settings.groq_fallback_model,
                            used_fallback=True,
                        )
                    except TimeoutError:
                        groq_breaker.record_failure()
                        break
                    except ProviderAdapterError as exc:
                        if exc.safety_blocked:
                            raise SafetyBlockedError(str(exc)) from exc
                        if not exc.retryable:
                            groq_breaker.record_failure()
                            break
                        if attempt + 1 < max_attempts and budget.has_time(min_needed=0.8):
                            await budget.sleep_backoff(
                                attempt=attempt,
                                max_wait_seconds=self.settings.ai_retry_max_wait_seconds,
                                retry_after=exc.retry_after,
                            )
                        else:
                            groq_breaker.record_failure()
                            logger.warning("Groq fallback text unavailable: %s", exc)
                            break

        raise AllProvidersUnavailableError("Both Gemini and Groq text providers are unavailable")

    async def route_vision(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        system_instruction: str,
        deadline: RequestDeadline | None = None,
    ) -> RouterVisionResult:
        """Analyze crop images via multimodal Gemini only; bounded concurrency & single deadline."""
        budget = deadline or RequestDeadline(self.settings.scan_timeout_seconds)
        vis_breaker = self.circuits["gemini_vision"]
        if not self.gemini.is_configured():
            raise VisionUnavailableError("Vision service is not configured", status_code=503)
        if vis_breaker.is_open():
            raise VisionUnavailableError("Vision service temporarily paused", status_code=503)

        max_attempts = 1 + self.settings.ai_max_retries
        last_status = 502
        async with self._vision_semaphore:
            for attempt in range(max_attempts):
                if not budget.has_time(min_needed=0.5):
                    last_status = 504
                    break
                try:
                    timeout = budget.remaining(cap=self.settings.scan_timeout_seconds)
                    out = await self.gemini.analyze_image(
                        image_bytes=image_bytes,
                        mime_type=mime_type,
                        prompt=prompt,
                        system_instruction=system_instruction,
                        timeout=timeout,
                    )
                    vis_breaker.record_success()
                    return RouterVisionResult(
                        text=out,
                        provider="gemini",
                        model=self.settings.gemini_vision_model,
                    )
                except TimeoutError:
                    last_status = 504
                    vis_breaker.record_failure()
                    break
                except ProviderAdapterError as exc:
                    if exc.safety_blocked:
                        raise SafetyBlockedError(str(exc)) from exc
                    last_status = exc.status_code or 502
                    if not exc.retryable:
                        vis_breaker.record_failure()
                        raise VisionUnavailableError(str(exc), status_code=last_status) from exc
                    if attempt + 1 < max_attempts and budget.has_time(min_needed=1.0):
                        await budget.sleep_backoff(
                            attempt=attempt,
                            max_wait_seconds=self.settings.ai_retry_max_wait_seconds,
                            retry_after=exc.retry_after,
                        )
                    else:
                        vis_breaker.record_failure()
                        break

        raise VisionUnavailableError("Vision analysis failed", status_code=last_status)
