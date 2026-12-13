"""Deterministic crop lifecycle calculations and daily task generation (Asia/Kolkata)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase3 import (
    CropProfileSummary,
    CropTimelineResponse,
    DailyTaskItem,
    TaskToggleResponse,
)
from backend.services.weather_service import normalize_lang_code

FRONTEND_LIMITATION_NOTE = (
    "The locked My Crop (#Timeline) UI currently has no crop creation or planting-date form; "
    "no farmer crop profile is fabricated until explicitly saved via API."
)

STAGE_LABELS: dict[str, dict[str, str]] = {
    "seedling": {
        "en": "Seedling stage",
        "te": "నారు దశ",
        "hi": "अंकुरण अवस्था",
    },
    "growth": {
        "en": "Vegetative growth",
        "te": "పెరుగుదల దశ",
        "hi": "वानस्पतिक वृद्धि",
    },
    "flowering": {
        "en": "Flowering stage",
        "te": "పూత దశ",
        "hi": "फूल आने की अवस्था",
    },
    "fruiting": {
        "en": "Fruiting & grain fill",
        "te": "కాయ / గింజ పెరుగుదల",
        "hi": "फल और दाने भरने की अवस्था",
    },
    "harvest": {
        "en": "Maturity & harvest",
        "te": "పక్వత & కోత దశ",
        "hi": "पकने और कटाई की अवस्था",
    },
}

# Verified stage day windows per crop aligned with TNAU / PPQS crop calendars
CROP_STAGE_WINDOWS: dict[str, tuple[tuple[str, int, int], ...]] = {
    "tomato": (
        ("seedling", 0, 20),
        ("growth", 21, 40),
        ("flowering", 41, 65),
        ("fruiting", 66, 95),
        ("harvest", 96, 150),
    ),
    "paddy": (
        ("seedling", 0, 20),
        ("growth", 21, 50),
        ("flowering", 51, 80),
        ("fruiting", 81, 110),
        ("harvest", 111, 160),
    ),
    "chilli": (
        ("seedling", 0, 25),
        ("growth", 26, 55),
        ("flowering", 56, 85),
        ("fruiting", 86, 120),
        ("harvest", 121, 180),
    ),
    "cotton": (
        ("seedling", 0, 25),
        ("growth", 26, 60),
        ("flowering", 61, 95),
        ("fruiting", 96, 140),
        ("harvest", 141, 190),
    ),
    "maize": (
        ("seedling", 0, 15),
        ("growth", 16, 45),
        ("flowering", 46, 65),
        ("fruiting", 66, 90),
        ("harvest", 91, 130),
    ),
    "groundnut": (
        ("seedling", 0, 15),
        ("growth", 16, 35),
        ("flowering", 36, 65),
        ("fruiting", 66, 100),
        ("harvest", 101, 135),
    ),
}

TIME_SUBTITLES: dict[str, dict[str, str]] = {
    "morning": {"en": "Morning", "te": "ఉదయం", "hi": "सुबह"},
    "evening": {"en": "Evening", "te": "సాయంత్రం", "hi": "शाम"},
}

STAGE_TASK_TEMPLATES: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "seedling": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check seedling bed moisture",
            "te": "నారుమడి తేమను పరిశీలించండి",
            "hi": "नर्सरी की नमी जांचें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Check seedlings for damping off",
            "te": "నారుపై ఎండు తెగులు చూడండి",
            "hi": "पौध में गलन रोग देखें",
        },
    ),
    "growth": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check root-zone moisture & weeds",
            "te": "వేరు వద్ద తేమ & కలుపు చూడండి",
            "hi": "जड़ क्षेत्र की नमी व खरपतवार देखें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Inspect new leaves for sucking pests",
            "te": "లేత ఆకులపై పురుగులను చూడండి",
            "hi": "नई पत्तियों पर रस चूसक कीट देखें",
        },
    ),
    "flowering": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Keep steady moisture for flowering",
            "te": "పూతకు సరిపడా తేమ ఉంచండి",
            "hi": "फूल के लिए संतुलित नमी रखें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Inspect flowers & lower leaves",
            "te": "పూలు & దిగువ ఆకులు పరిశీలించండి",
            "hi": "फूल और निचली पत्तियां जांचें",
        },
    ),
    "fruiting": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check irrigation uniformity",
            "te": "నీటిపారుదల సమానంగా ఉందో చూడండి",
            "hi": "सिंचाई की समानता जांचें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Check developing pods/fruits for borers",
            "te": "కాయలపై తొలుచు పురుగులను చూడండి",
            "hi": "फल व फली पर छेदक कीट देखें",
        },
    ),
    "harvest": (
        {
            "key": "t0",
            "category": "harvest",
            "en": "Inspect maturity & field dryness",
            "te": "పంట పక్వత & పొలం తడి చూడండి",
            "hi": "पकने की स्थिति व खेत सूखापन देखें",
        },
        {
            "key": "t1",
            "category": "harvest",
            "en": "Plan clean harvest handling",
            "te": "శుభ్రమైన కోత ఏర్పాట్లు చూడండి",
            "hi": "साफ-सुथरी कटाई की तैयारी करें",
        },
    ),
}

DEFAULT_CROP_ALIASES: dict[str, str] = {
    "rice": "paddy",
    "corn": "maize",
    "peanut": "groundnut",
    "chillies": "chilli",
    "chili": "chilli",
}


def canonical_crop_key(crop_name: str) -> str:
    low = crop_name.strip().lower()
    return DEFAULT_CROP_ALIASES.get(low, low)


@dataclass(frozen=True)
class LifecycleSnapshot:
    """Computed deterministic crop age and growth stage."""

    days_since_planting: int
    stage_index: int
    stage_key: str
    stage_label: str
    progress_pct: int


def calculate_lifecycle(
    crop_name: str,
    planted_date_str: str,
    as_of_date: date,
    lang: str = "en",
) -> LifecycleSnapshot:
    """Calculate exact days since planting and growth stage from verified windows."""
    planted = date.fromisoformat(planted_date_str)
    if planted > as_of_date:
        raise ValueError("planted_date cannot be in the future")

    days = (as_of_date - planted).days
    crop_key = canonical_crop_key(crop_name)
    windows = CROP_STAGE_WINDOWS.get(crop_key, CROP_STAGE_WINDOWS["tomato"])
    total_cycle_days = max(1, windows[-1][2])

    stage_index = len(windows) - 1
    stage_key = windows[-1][0]
    for idx, (s_key, start_d, end_d) in enumerate(windows):
        if start_d <= days <= end_d:
            stage_index = idx
            stage_key = s_key
            break

    lang_code = normalize_lang_code(lang)
    stage_label = STAGE_LABELS[stage_key].get(lang_code, STAGE_LABELS[stage_key]["en"])
    progress_pct = max(5, min(100, int(round((days / total_cycle_days) * 100))))

    return LifecycleSnapshot(
        days_since_planting=days,
        stage_index=stage_index,
        stage_key=stage_key,
        stage_label=stage_label,
        progress_pct=progress_pct,
    )


class CropLifecycleService:
    """Manages session-scoped crop profiles, schedules, and local-date daily tasks."""

    def __init__(self, settings: Settings, repo: SQLiteRepository) -> None:
        self.settings = settings
        self.repo = repo

    def today_local_date(self, override_date: date | None = None) -> date:
        if override_date is not None:
            return override_date
        return datetime.now(ZoneInfo(self.settings.default_timezone)).date()

    async def save_crop_profile(
        self,
        session_id: str,
        crop_name: str,
        planted_date: str,
        variety: str = "",
        soil_type: str = "",
        plot_label: str = "Plot 1",
        location_label: str = "Vijayawada",
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> CropTimelineResponse:
        today = self.today_local_date(as_of_date)
        snapshot = calculate_lifecycle(crop_name, planted_date, today, lang=lang)
        crop_key = canonical_crop_key(crop_name)

        profile = await self.repo.upsert_crop_profile(
            session_id=session_id,
            crop_name=crop_key,
            variety=variety,
            soil_type=soil_type,
            growth_stage=snapshot.stage_key,
            location_label=location_label,
            planted_date=planted_date,
            plot_label=plot_label,
            deactivate_others=True,
        )
        windows = CROP_STAGE_WINDOWS.get(crop_key, CROP_STAGE_WINDOWS["tomato"])
        for stage_key, d_start, d_end in windows:
            await self.repo.upsert_growth_schedule(
                session_id=session_id,
                crop_profile_id=int(profile["id"]),
                stage_key=stage_key,
                stage_name=STAGE_LABELS[stage_key]["en"],
                day_start=d_start,
                day_end=d_end,
                guidance_summary=STAGE_TASK_TEMPLATES[stage_key][0]["en"],
            )

        return await self.get_timeline(
            session_id=session_id,
            lang=lang,
            as_of_date=today,
        )

    async def get_timeline(
        self,
        session_id: str,
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> CropTimelineResponse:
        lang_code = normalize_lang_code(lang)
        today = self.today_local_date(as_of_date)
        today_str = today.isoformat()
        profile = await self.repo.get_active_crop_profile(session_id)

        if profile is None or not profile.get("planted_date"):
            # Honest empty profile state: never fabricate a crop profile from sample HTML.
            existing_tasks = await self.repo.list_daily_tasks(session_id, task_date=today_str)
            tasks = [
                DailyTaskItem(
                    task_key=str(t["task_key"]),
                    task_date=str(t["task_date"]),
                    title=str(t["title"]),
                    subtitle=str(t["subtitle"]),
                    category=str(t["category"]),
                    done=bool(t["done"]),
                )
                for t in existing_tasks
            ]
            return CropTimelineResponse(
                has_profile=False,
                language=lang_code,
                local_date=today_str,
                timezone=self.settings.default_timezone,
                tasks=tasks,
                frontend_limitation_note=FRONTEND_LIMITATION_NOTE,
            )

        snapshot = calculate_lifecycle(
            str(profile["crop_name"]),
            str(profile["planted_date"]),
            today,
            lang=lang_code,
        )
        templates = STAGE_TASK_TEMPLATES[snapshot.stage_key]
        tasks: list[DailyTaskItem] = []
        for idx, tmpl in enumerate(templates):
            time_slot = "morning" if idx == 0 else "evening"
            subtitle = TIME_SUBTITLES[time_slot].get(lang_code, TIME_SUBTITLES[time_slot]["en"])
            title = tmpl.get(lang_code, tmpl["en"])
            row = await self.repo.upsert_daily_task(
                session_id=session_id,
                crop_profile_id=int(profile["id"]),
                task_date=today_str,
                task_key=tmpl["key"],
                title=title,
                subtitle=subtitle,
                category=tmpl["category"],
            )
            tasks.append(
                DailyTaskItem(
                    task_key=str(row["task_key"]),
                    task_date=str(row["task_date"]),
                    title=str(row["title"]),
                    subtitle=str(row["subtitle"]),
                    category=str(row["category"]),
                    done=bool(row["done"]),
                )
            )

        done_count = sum(1 for t in tasks if t.done)
        boosted_pct = min(100, snapshot.progress_pct + done_count * 6)

        return CropTimelineResponse(
            has_profile=True,
            language=lang_code,
            local_date=today_str,
            timezone=self.settings.default_timezone,
            crop_profile=CropProfileSummary(
                crop_name=str(profile["crop_name"]),
                variety=str(profile.get("variety") or ""),
                soil_type=str(profile.get("soil_type") or ""),
                plot_label=str(profile.get("plot_label") or "Plot 1"),
                location_label=str(profile.get("location_label") or self.settings.default_fallback_city),
                planted_date=str(profile["planted_date"]),
            ),
            days_since_planting=snapshot.days_since_planting,
            stage_index=snapshot.stage_index,
            stage_key=snapshot.stage_key,
            stage_label=snapshot.stage_label,
            progress_pct=boosted_pct,
            tasks=tasks,
            frontend_limitation_note=FRONTEND_LIMITATION_NOTE,
        )

    async def toggle_task(
        self,
        session_id: str,
        task_key: str,
        done: bool | None = None,
        task_date_str: str | None = None,
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> TaskToggleResponse:
        lang_code = normalize_lang_code(lang)
        effective_date = task_date_str or self.today_local_date(as_of_date).isoformat()
        profile = await self.repo.get_active_crop_profile(session_id)

        # Ensure task rows exist for active profile today before toggling cleanly
        if profile is not None and profile.get("planted_date") and task_date_str is None:
            await self.get_timeline(session_id=session_id, lang=lang_code, as_of_date=date.fromisoformat(effective_date))

        existing_today = await self.repo.list_daily_tasks(session_id, task_date=effective_date)
        match = next((t for t in existing_today if t["task_key"] == task_key), None)

        if match is None:
            # Allow persisting UI checklist toggle (e.g. t0/t1) on today's local date without inventing a crop profile.
            fallback_titles = {
                "t0": {"en": "Check soil moisture", "te": "నేల తేమను చూడండి", "hi": "मिट्टी की नमी जांचें"},
                "t1": {"en": "Look for pests", "te": "పురుగులను గమనించండి", "hi": "कीटों की जांच करें"},
            }
            slot = "morning" if task_key == "t0" else "evening"
            title_map = fallback_titles.get(task_key, {"en": f"Task {task_key}", "te": task_key, "hi": task_key})
            match = await self.repo.upsert_daily_task(
                session_id=session_id,
                task_date=effective_date,
                task_key=task_key,
                title=title_map.get(lang_code, title_map["en"]),
                subtitle=TIME_SUBTITLES[slot].get(lang_code, TIME_SUBTITLES[slot]["en"]),
                category="general",
                crop_profile_id=int(profile["id"]) if profile else None,
            )

        target_done = (not bool(match["done"])) if done is None else bool(done)
        updated = await self.repo.set_daily_task_done_by_key(
            session_id=session_id,
            task_date=effective_date,
            task_key=task_key,
            done=target_done,
        )
        assert updated is not None

        all_today = await self.repo.list_daily_tasks(session_id, task_date=effective_date)
        done_count = sum(1 for t in all_today if bool(t["done"]))
        total_tasks = len(all_today)
        base_pct = 42
        if profile is not None and profile.get("planted_date"):
            snap = calculate_lifecycle(
                str(profile["crop_name"]),
                str(profile["planted_date"]),
                date.fromisoformat(effective_date),
                lang=lang_code,
            )
            base_pct = snap.progress_pct
        progress_pct = min(100, base_pct + done_count * 6)

        return TaskToggleResponse(
            task_key=str(updated["task_key"]),
            task_date=str(updated["task_date"]),
            done=bool(updated["done"]),
            done_count=done_count,
            total_tasks=total_tasks,
            progress_pct=progress_pct,
        )
