"""Cached deterministic + optional Gemini phrasing service for Home 3-action plan."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.adapters.gemini import GeminiAdapter, ProviderAdapterError
from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase3 import PlanActionItem
from backend.services.crop_lifecycle import STAGE_LABELS, canonical_crop_key
from backend.services.grounding import strip_unverified_dosages
from backend.services.rag_service import HybridRAGService
from backend.services.resilience import InFlightDeduplicator
from backend.services.weather_service import WeatherResult, normalize_lang_code

logger = logging.getLogger("agriveda.suggestions")

# Verified conservative multilingual weather action rules (never assume unmeasured soil/disease)
_LOCALIZED_RULES: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "rain_drain": ("Check field drainage", "Rain likelihood is high; keep bund drains clear"),
        "rain_skip_spray": ("Hold foliar spraying", "Expected rain may wash sprays off leaves"),
        "wind_skip_spray": ("Avoid windy spraying", "Strong wind increases spray drift risk"),
        "heat_morning": ("Work in cool morning", "High daytime heat stresses plants and workers"),
        "soil_check": ("Check surface soil moisture", "Inspect topsoil by hand before irrigating"),
        "leaf_inspect": ("Inspect lower leaves", "Check foliage underside for early pest or spot signs"),
        "spray_window": ("Schedule calm morning care", "Calm weather window is suitable for field checks"),
    },
    "te": {
        "rain_drain": ("పొలం నీటి కాలువలు చూడండి", "వర్ష సూచన ఉంది; గట్లు, కాలువలు శుభ్రంగా ఉంచండి"),
        "rain_skip_spray": ("పిచికారీ తాత్కాలికంగా వాయిదా వేయండి", "వర్షంతో మందు ఆకులపై నుండి కడిగిపోవచ్చు"),
        "wind_skip_spray": ("గాలి ఎక్కువగా ఉన్నప్పుడు పిచికారీ వద్దు", "ఎక్కువ గాలిలో పిచికారీ పక్కకు చెదిరిపోతుంది"),
        "heat_morning": ("ఉదయం చల్లగా ఉన్నప్పుడు పని చేయండి", "మధ్యాహ్నం అధిక వేడి పంటకు ఒత్తిడి కలిగిస్తుంది"),
        "soil_check": ("నేల తేమను చేతితో పరిశీలించండి", "నీరు పెట్టే ముందు పైమట్టి తేమను గమనించండి"),
        "leaf_inspect": ("దిగువ ఆకులు పరిశీలించండి", "ఆకుల కింద పురుగులు లేదా మచ్చల జాడ చూడండి"),
        "spray_window": ("ఉదయం ప్రశాంత వాతావరణంలో చూడండి", "తక్కువ గాలిలో పొలం పనులు సురక్షితం"),
    },
    "hi": {
        "rain_drain": ("खेत की जल निकासी जांचें", "बारिश की संभावना अधिक है; नालियां खुली रखें"),
        "rain_skip_spray": ("छिड़काव अभी रोकें", "संभावित बारिश से पत्तियों पर दवा धुल सकती है"),
        "wind_skip_spray": ("तेज हवा में छिड़काव न करें", "तेज हवा से छिड़काव बहने का खतरा रहता है"),
        "heat_morning": ("सुबह ठंडे समय में काम करें", "दोपहर की तेज गर्मी फसल को तनाव देती है"),
        "soil_check": ("मिट्टी की नमी हाथ से जांचें", "सिंचाई से पहले ऊपरी मिट्टी की नमी देखें"),
        "leaf_inspect": ("निचली पत्तियां जांचें", "पत्तियों के नीचे प्रारंभिक धब्बे या कीट देखें"),
        "spray_window": ("शांत सुबह में खेत की देखभाल करें", "कम हवा में खेत निरीक्षण सुरक्षित रहता है"),
    },
}


def _weather_bucket(wx: WeatherResult) -> str:
    rain_b = "highrain" if wx.weather.rain_pct >= 50 else "lowrain"
    wind_b = "windy" if wx.weather.wind_kmh >= 15 else "calm"
    temp_b = "hot" if wx.weather.temp_c >= 35 else ("cool" if wx.weather.temp_c <= 18 else "mild")
    return f"{rain_b}_{wind_b}_{temp_b}_{int(wx.meta.is_stale_cache)}"


def _deterministic_actions(
    wx: WeatherResult,
    lang: str,
    crop_name: str | None,
    stage_key: str | None,
) -> list[PlanActionItem]:
    lang_code = normalize_lang_code(lang)
    t = _LOCALIZED_RULES[lang_code]

    if wx.weather.rain_pct >= 50:
        row1 = t["rain_drain"]
        row2 = t["leaf_inspect"]
        row3 = t["rain_skip_spray"]
    elif wx.weather.wind_kmh >= 15:
        row1 = t["soil_check"]
        row2 = t["leaf_inspect"]
        row3 = t["wind_skip_spray"]
    elif wx.weather.temp_c >= 35:
        row1 = t["soil_check"]
        row2 = t["leaf_inspect"]
        row3 = t["heat_morning"]
    else:
        row1 = t["soil_check"]
        row2 = t["leaf_inspect"]
        row3 = t["spray_window"]

    items = [
        PlanActionItem(title=row1[0], reason=row1[1]),
        PlanActionItem(title=row2[0], reason=row2[1]),
        PlanActionItem(title=row3[0], reason=row3[1]),
    ]
    if crop_name and stage_key and stage_key in STAGE_LABELS:
        stage_lbl = STAGE_LABELS[stage_key].get(lang_code, STAGE_LABELS[stage_key]["en"])
        crop_title = crop_name.capitalize() if lang_code == "en" else crop_name
        prefix = f"{crop_title} ({stage_lbl}): "
        first_reason = items[0].reason
        if len(prefix) + len(first_reason) <= 72:
            items[0] = PlanActionItem(title=items[0].title, reason=f"{prefix}{first_reason}")
    return items


class FarmingSuggestionsService:
    """Builds and caches 3 concise Home suggestion cards without LLM calls on every refresh."""

    def __init__(
        self,
        settings: Settings,
        repo: SQLiteRepository,
        rag: HybridRAGService | None = None,
        gemini: GeminiAdapter | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.rag = rag
        self.gemini = gemini
        self._inflight = InFlightDeduplicator(ttl_seconds=0.0)

    async def get_suggestions(
        self,
        wx: WeatherResult,
        lang: str,
        crop_name: str | None = None,
        stage_key: str | None = None,
    ) -> tuple[list[PlanActionItem], bool]:
        """Return ``(3 PlanActionItems, from_cache)`` keyed by crop/stage/weather/date/lang."""
        lang_code = normalize_lang_code(lang)
        crop_key = canonical_crop_key(crop_name) if crop_name else "none"
        stage_val = stage_key or "none"
        bucket = _weather_bucket(wx)
        cache_key = (
            f"plan:{wx.lat_round:.2f},{wx.lon_round:.2f}:{crop_key}:{stage_val}:"
            f"{bucket}:{wx.meta.local_date}:{lang_code}"
        )
        return await self._inflight.run(
            cache_key,
            lambda: self._resolve_suggestions(cache_key, wx, lang_code, crop_name, crop_key, stage_key, stage_val),
        )

    async def _resolve_suggestions(
        self,
        cache_key: str,
        wx: WeatherResult,
        lang_code: str,
        crop_name: str | None,
        crop_key: str,
        stage_key: str | None,
        stage_val: str,
    ) -> tuple[list[PlanActionItem], bool]:
        now_utc = datetime.now(timezone.utc)

        cached = await self.repo.get_farming_suggestion_cache(cache_key)
        if cached is not None:
            try:
                exp = datetime.fromisoformat(str(cached["expires_at"]))
                if exp > now_utc:
                    raw_items = json.loads(str(cached["payload_json"])).get("actions", [])
                    if len(raw_items) == 3:
                        return [PlanActionItem(**item) for item in raw_items], True
            except (ValueError, json.JSONDecodeError, KeyError, TypeError):
                pass

        actions = _deterministic_actions(wx, lang_code, crop_name, stage_key)

        # Retrieve verified crop guidance only when a real crop profile exists
        rag_snippets: list[str] = []
        if self.rag is not None and crop_name:
            try:
                res = await self.rag.retrieve(
                    f"{crop_key} {stage_val if stage_key else ''} irrigation pest field care",
                    mode="hybrid",
                )
                for p in res.passages[:2]:
                    rag_snippets.append(str(p.get("text", ""))[:240])
            except Exception:
                rag_snippets = []

        # Optional concise multilingual phrasing with Gemini ONLY on cache miss
        if self.gemini is not None and self.gemini.is_configured():
            try:
                actions = await self._refine_with_gemini(
                    wx=wx,
                    lang_code=lang_code,
                    crop_name=crop_name,
                    stage_key=stage_key,
                    fallback=actions,
                    rag_snippets=rag_snippets,
                )
            except (ProviderAdapterError, ValueError, json.JSONDecodeError) as exc:
                logger.info("Using deterministic agricultural rules fallback: %s", exc)

        expires_iso = (
            now_utc + timedelta(seconds=self.settings.suggestion_cache_ttl_seconds)
        ).isoformat()
        await self.repo.set_farming_suggestion_cache(
            cache_key=cache_key,
            lat_round=wx.lat_round,
            lon_round=wx.lon_round,
            crop_name=crop_key,
            lang=lang_code,
            payload={"actions": [a.model_dump() for a in actions]},
            expires_at=expires_iso,
        )
        return actions, False

    async def _refine_with_gemini(
        self,
        wx: WeatherResult,
        lang_code: str,
        crop_name: str | None,
        stage_key: str | None,
        fallback: list[PlanActionItem],
        rag_snippets: list[str],
    ) -> list[PlanActionItem]:
        lang_name = {"en": "English", "te": "Telugu", "hi": "Hindi"}[lang_code]
        crop_info = f"Crop: {crop_name}, Stage: {stage_key}." if crop_name else "No farmer crop profile configured."
        guide_ctx = "\n".join(rag_snippets) if rag_snippets else "Use weather-safe inspection guidance only."

        prompt = (
            f"Write exactly 3 short agricultural field check suggestions strictly in {lang_name}.\n"
            f"Weather ({wx.meta.freshness}, local date {wx.meta.local_date}): "
            f"{wx.weather.temp_c}C, {wx.weather.condition}, rain probability {wx.weather.rain_pct}%, "
            f"humidity {wx.weather.humidity_pct}%, wind {wx.weather.wind_kmh} km/h.\n"
            f"{crop_info}\n"
            "Rules:\n"
            "- NEVER assume current soil moisture, nutrient levels, or active diseases.\n"
            "- Recommend inspecting/observing safely, never chemical dosages or quantities.\n"
            "- Row 2 must focus on inspecting lower leaves.\n"
            "- Title <= 5 words, Reason <= 10 words.\n"
            f"Reference guidance:\n{guide_ctx}\n\n"
            'Return pure JSON only: {"actions":[{"title":"...","reason":"..."},{"title":"...","reason":"..."},{"title":"...","reason":"..."}]}'
        )
        raw = await self.gemini.generate_text(prompt=prompt, temperature=0.1)  # type: ignore[union-attr]
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`").removeprefix("json").strip()
        parsed = json.loads(cleaned)
        items = parsed.get("actions")
        if not isinstance(items, list) or len(items) != 3:
            return fallback

        refined: list[PlanActionItem] = []
        for idx, item in enumerate(items):
            title_safe, _ = strip_unverified_dosages(str(item.get("title", "")).strip(), True)
            reason_safe, _ = strip_unverified_dosages(str(item.get("reason", "")).strip(), True)
            if not title_safe or not reason_safe:
                return fallback
            refined.append(PlanActionItem(title=title_safe[:60], reason=reason_safe[:90]))
        return refined
