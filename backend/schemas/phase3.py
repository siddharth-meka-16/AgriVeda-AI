"""Pydantic schemas for Phase 3 Home (/api/plan) and My Crop (/api/timeline, /api/crop, /api/tasks/toggle)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class WeatherMetrics(BaseModel):
    """Normalized weather values expected by frontend/api.js."""

    temp_c: int
    condition: str
    rain_pct: int = Field(ge=0, le=100)
    humidity_pct: int = Field(ge=0, le=100)
    wind_kmh: int = Field(ge=0)


class WeatherFreshnessMeta(BaseModel):
    """Explicit provenance and freshness metadata so stale data is never disguised as live."""

    source: str = "open-meteo"
    freshness: Literal["live", "cached", "stale_fallback"]
    is_stale_cache: bool = False
    fetched_at: str
    expires_at: str
    local_date: str
    timezone: str = "Asia/Kolkata"


class PlanActionItem(BaseModel):
    """Single suggestion row rendered inside Home #plan-1..3."""

    title: str
    reason: str


class PlanResponse(BaseModel):
    """Exact contract for GET /api/plan plus weather freshness & crop context metadata."""

    location: str
    is_fallback_location: bool
    weather: WeatherMetrics
    actions: list[PlanActionItem] = Field(min_length=3, max_length=3)
    weather_meta: WeatherFreshnessMeta
    crop_context_used: str | None = None
    suggestions_cached: bool = False


class DailyTaskItem(BaseModel):
    """Daily task item belonging to an anonymous session on a local IST date."""

    task_key: str
    task_date: str
    title: str
    subtitle: str
    category: str
    done: bool


class CropProfileSummary(BaseModel):
    """Stored farmer crop profile summary when explicitly configured."""

    id: int | None = None
    crop_name: str
    variety: str = ""
    soil_type: str = ""
    plot_label: str = "Plot 1"
    location_label: str = "Vijayawada"
    planted_date: str


class CropTimelineResponse(BaseModel):
    """Crop lifecycle & daily checklist state for My Crop (#Timeline)."""

    has_profile: bool
    language: str
    local_date: str
    timezone: str = "Asia/Kolkata"
    crop_profile: CropProfileSummary | None = None
    days_since_planting: int | None = None
    stage_index: int | None = None
    stage_key: str | None = None
    stage_label: str | None = None
    is_estimated: bool = True
    estimation_note: str | None = None
    progress_pct: int | None = None
    tasks: list[DailyTaskItem] = Field(default_factory=list)
    frontend_limitation_note: str | None = None


class CropProfileListItem(BaseModel):
    """Single saved crop/plot summary for extensible multi-crop/multi-plot sessions."""

    id: int
    crop_name: str
    variety: str = ""
    soil_type: str = ""
    plot_label: str = "Plot 1"
    location_label: str = "Vijayawada"
    planted_date: str
    days_since_planting: int
    stage_key: str
    stage_label: str
    progress_pct: int
    is_active: bool


class CropListResponse(BaseModel):
    """All saved crop/plot entries in the current browser session."""

    crops: list[CropProfileListItem] = Field(default_factory=list)


class NotificationItem(BaseModel):
    """Actionable reminder tied to active crop, tasks, or cached weather."""

    id: int
    title: str
    body: str
    category: str
    is_read: bool
    created_at: str


class NotificationsResponse(BaseModel):
    """Session-scoped farming reminders returned for the notification bell."""

    language: str
    unread_count: int
    items: list[NotificationItem] = Field(default_factory=list)


class NotificationsReadRequest(BaseModel):
    """Optional IDs to mark read (empty/omitted marks all session notifications read)."""

    ids: list[int] | None = None
    language: Literal["en", "te", "hi", "English", "తెలుగు", "हिन्दी"] = "en"


class NotificationsReadResponse(BaseModel):
    """Updated unread count after marking reminders read."""

    marked_count: int
    unread_count: int


class CropProfileCreateRequest(BaseModel):
    """Explicit crop profile creation/update payload."""

    crop_id: int | None = Field(default=None, ge=1)
    crop_name: str = Field(min_length=2, max_length=40)
    planted_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    variety: str = Field(default="", max_length=60)
    soil_type: str = Field(default="", max_length=30)
    plot_label: str = Field(default="Plot 1", max_length=40)
    location_label: str = Field(default="Vijayawada", max_length=80)
    language: Literal["en", "te", "hi", "English", "తెలుగు", "हिन्दी"] = "en"


class TaskToggleRequest(BaseModel):
    """Toggle completion status of a daily agricultural task for a local date."""

    task_key: str = Field(min_length=1, max_length=32)
    done: bool | None = None
    task_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    language: Literal["en", "te", "hi", "English", "తెలుగు", "हिन्दी"] = "en"


class TaskToggleResponse(BaseModel):
    """Result after updating a session's daily task completion state."""

    task_key: str
    task_date: str
    done: bool
    done_count: int
    total_tasks: int
    progress_pct: int
