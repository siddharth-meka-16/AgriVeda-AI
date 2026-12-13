"""Multimodal Crop Scan service (Pillow in-memory normalization + Gemini vision + RAG)."""

from __future__ import annotations

import io
import json
import logging
import re
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase4 import ScanResponse
from backend.services.ai_router import AIRouter
from backend.services.chat_service import cap_words
from backend.services.grounding import strip_unverified_dosages
from backend.services.rag_service import HybridRAGService
from backend.services.resilience import InFlightDeduplicator, RequestDeadline
from backend.services.weather_service import normalize_lang_code

logger = logging.getLogger("agriveda.scan")

_CLEAR_PHOTO_STEP: dict[str, str] = {
    "en": "Please photo a single plant leaf in daylight",
    "te": "దయచేసి పగటి వెలుతురులో ఒక ఆకు ఫోటో తీయండి",
    "hi": "कृपया दिन के उजाले में एक पत्ती की फोटो लें",
}

_UNCLEAR_PROBLEM: dict[str, str] = {
    "en": "Photo unclear",
    "te": "ఫోటో స్పష్టంగా లేదు",
    "hi": "फोटो स्पष्ट नहीं है",
}

_LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "te": "Telugu",
    "hi": "Hindi",
}

_ALLOWED_ISSUE_TYPES = frozenset(
    {"disease", "pest", "nutrient", "weed", "healthy", "unclear"}
)


class InvalidImageError(ValueError):
    """Raised when uploaded file fails size, format, or integrity verification."""


def normalize_image_in_memory(
    raw_bytes: bytes,
    max_bytes: int,
    max_dim: int = 1024,
    min_dim: int = 16,
    max_pixels: int = 25_000_000,
) -> tuple[bytes, str]:
    """Validate, strip EXIF/GPS metadata, and resize <= ``max_dim`` strictly in memory."""
    if not raw_bytes:
        raise InvalidImageError("Uploaded image is empty")
    if len(raw_bytes) > max_bytes:
        raise InvalidImageError("Image exceeds maximum upload size")

    Image.MAX_IMAGE_PIXELS = max_pixels
    buf = io.BytesIO(raw_bytes)
    try:
        with Image.open(buf) as probe:
            width, height = probe.size
            if width * height > max_pixels:
                raise InvalidImageError("Image resolution exceeds safe pixel limit")
            probe.verify()
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise InvalidImageError("Invalid or corrupt image file") from exc

    buf.seek(0)
    try:
        with Image.open(buf) as img:
            transposed = ImageOps.exif_transpose(img)
            width, height = transposed.size
            if width < min_dim or height < min_dim:
                raise InvalidImageError(
                    f"Image resolution too small ({width}x{height})"
                )
            rgb = transposed.convert("RGB")
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

            out_buf = io.BytesIO()
            # Saving fresh RGB JPEG without exif/info strips GPS, device, and camera metadata.
            rgb.save(out_buf, format="JPEG", quality=88, optimize=True)
            return out_buf.getvalue(), "image/jpeg"
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise InvalidImageError("Could not decode uploaded image") from exc


def _extract_scan_json(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return dict(json.loads(cleaned))


class CropScanService:
    """In-memory multimodal plant/leaf scan pipeline with metadata-only persistence."""

    def __init__(
        self,
        settings: Settings,
        repo: SQLiteRepository,
        router: AIRouter,
        rag: HybridRAGService | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.router = router
        self.rag = rag
        self._dedup = InFlightDeduplicator(ttl_seconds=settings.request_dedup_ttl_seconds)

    async def analyze_upload(
        self,
        session_id: str,
        raw_bytes: bytes,
        language: str = "en",
    ) -> ScanResponse:
        lang_code = normalize_lang_code(language)
        normalized_bytes, mime_type = normalize_image_in_memory(
            raw_bytes=raw_bytes,
            max_bytes=self.settings.max_upload_bytes,
            max_dim=self.settings.scan_max_image_dim,
            min_dim=self.settings.scan_min_image_dim,
            max_pixels=self.settings.max_image_pixels,
        )
        dedup_key = InFlightDeduplicator.build_key("scan", session_id, lang_code, normalized_bytes)
        return await self._dedup.run(
            dedup_key,
            lambda: self._analyze_normalized_once(session_id, normalized_bytes, mime_type, lang_code),
        )

    async def _analyze_normalized_once(
        self,
        session_id: str,
        normalized_bytes: bytes,
        mime_type: str,
        lang_code: str,
    ) -> ScanResponse:
        deadline = RequestDeadline(self.settings.scan_timeout_seconds)
        lang_name = _LANGUAGE_NAMES[lang_code]

        system_instruction = (
            f"You are an agricultural crop-inspection vision assistant responding in {lang_name}. "
            "Never diagnose with laboratory certainty from one photo. Never invent chemical dosages or percentages. "
            "If the photo does not show a plant or leaf, or is blurry/dark/ambiguous, set not_sure=true and issue_type='unclear'."
        )
        prompt = (
            f"Analyze this agricultural image and respond strictly in {lang_name} JSON.\n"
            "Identify:\n"
            "1. is_plant (bool) and is_plant_leaf (bool).\n"
            "2. Visible crop characteristics -> crop (short crop name, or 'Unknown').\n"
            "3. Observable symptoms & issue_type ('disease'|'pest'|'nutrient'|'weed'|'healthy'|'unclear').\n"
            "4. problem: concise <= 4 words in " + lang_name + ".\n"
            "5. confidence: qualitative 'high'|'medium'|'low' ONLY (do NOT claim laboratory certainty or numeric %).\n"
            "6. not_sure: true if image quality is poor or diagnosis is uncertain.\n"
            "7. needs_expert: bool.\n"
            "8. steps: 1 or 2 practical safe next steps, <= 8 words each in " + lang_name + ", zero chemical dosages.\n"
            'Return strict JSON: {"is_plant":true/false,"is_plant_leaf":true/false,"crop":"...","issue_type":"...","problem":"...","confidence":"high|medium|low","not_sure":true/false,"needs_expert":true/false,"steps":["...","..."]}'
        )

        vision_res = await self.router.route_vision(
            image_bytes=normalized_bytes,
            mime_type=mime_type,
            prompt=prompt,
            system_instruction=system_instruction,
            deadline=deadline,
        )
        # Drop processed image buffer explicitly once sent
        del normalized_bytes

        try:
            parsed = _extract_scan_json(vision_res.text)
        except (json.JSONDecodeError, ValueError, TypeError):
            parsed = {
                "is_plant": True,
                "is_plant_leaf": False,
                "crop": "Unknown",
                "issue_type": "unclear",
                "problem": _UNCLEAR_PROBLEM[lang_code],
                "confidence": "low",
                "not_sure": True,
                "steps": [],
            }

        is_plant = bool(parsed.get("is_plant", False))
        is_leaf = bool(parsed.get("is_plant_leaf", False))
        issue_raw = str(parsed.get("issue_type") or "unclear").strip().lower()
        issue_type = issue_raw if issue_raw in _ALLOWED_ISSUE_TYPES else "unclear"
        not_sure = bool(parsed.get("not_sure", False))
        crop_label = cap_words(str(parsed.get("crop") or "Unknown"), 3) or "Unknown"
        problem_raw = str(parsed.get("problem") or _UNCLEAR_PROBLEM[lang_code]).strip()
        problem_safe, _ = strip_unverified_dosages(problem_raw, True)
        problem_label = cap_words(problem_safe, 4) or _UNCLEAR_PROBLEM[lang_code]

        conf_raw = str(parsed.get("confidence") or "low").strip().lower()
        confidence = conf_raw if conf_raw in ("high", "medium", "low") else "low"

        # If unclear or non-plant/non-leaf, enforce uncertainty UI state (zero hallucinated steps)
        if not is_plant or not is_leaf or issue_type == "unclear" or not_sure:
            issue_type = "unclear"
            not_sure = True
            confidence = "low"
            steps: list[str] = [_CLEAR_PHOTO_STEP[lang_code]]
            result = ScanResponse(
                is_plant=is_plant,
                is_plant_leaf=is_leaf,
                crop=crop_label,
                issue_type="unclear",
                problem=problem_label if not is_plant or not is_leaf else _UNCLEAR_PROBLEM[lang_code],
                confidence="low",
                steps=steps,
                not_sure=True,
            )
        else:
            raw_steps = parsed.get("steps") or []
            clean_steps: list[str] = []
            for st in raw_steps[:2]:
                safe_st, _ = strip_unverified_dosages(str(st), True)
                capped = cap_words(safe_st, 8)
                if capped:
                    clean_steps.append(capped)

            # Enrich/ground step 2 conservatively with official guide availability when RAG matches crop
            if (
                self.rag is not None
                and crop_label.lower() != "unknown"
                and len(clean_steps) < 2
                and deadline.has_time(min_needed=1.0)
            ):
                try:
                    rag_res = await self.rag.retrieve(
                        f"{crop_label} {issue_type} {problem_label}",
                        mode="hybrid",
                        embed_timeout=deadline.remaining(cap=3.0),
                    )
                    if rag_res.grounded and rag_res.passages:
                        hint_safe, _ = strip_unverified_dosages(
                            str(rag_res.passages[0].get("text") or ""), True
                        )
                        hint_step = cap_words(hint_safe, 8)
                        if hint_step:
                            clean_steps.append(hint_step)
                except Exception:
                    pass

            if not clean_steps:
                clean_steps = [_CLEAR_PHOTO_STEP[lang_code]]

            result = ScanResponse(
                is_plant=True,
                is_plant_leaf=True,
                crop=crop_label,
                issue_type=issue_type,  # type: ignore[arg-type]
                problem=problem_label,
                confidence=confidence,  # type: ignore[arg-type]
                steps=clean_steps[:2],
                not_sure=False,
            )

        # Persist ONLY metadata to SQLite (never photo bytes, never fabricated numeric % precision)
        await self.repo.add_scan_metadata(
            session_id=session_id,
            crop_name=result.crop,
            issue_type=result.issue_type,
            problem_label=result.problem,
            confidence_level=result.confidence,
            confidence_score=0.0,
            steps=result.steps,
            lang=lang_code,
        )
        return result
