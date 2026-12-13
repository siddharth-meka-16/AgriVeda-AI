"""Async SQLite connection manager and strictly session-scoped repository helpers."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from backend.db.migrations import apply_migrations, configure_connection


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


class DatabaseManager:
    """Manages short-lived async SQLite connections (no shared global cursor)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.resolve()

    async def initialize(self) -> int:
        """Apply pending migrations idempotently and verify WAL/FK configuration."""
        return await apply_migrations(self.db_path)

    @asynccontextmanager
    async def connection(self, write: bool = False) -> AsyncIterator[aiosqlite.Connection]:
        """Yield a fresh per-operation SQLite connection with short transaction scope."""
        async with aiosqlite.connect(str(self.db_path)) as conn:
            await configure_connection(conn)
            if write:
                await conn.execute("BEGIN IMMEDIATE;")
                try:
                    yield conn
                    await conn.commit()
                except Exception:
                    await conn.rollback()
                    raise
            else:
                yield conn

    async def health_check(self) -> tuple[bool, str | None, int]:
        """Check connectivity, active journal mode, and latest schema version."""
        async with self.connection(write=False) as conn:
            async with conn.execute("PRAGMA journal_mode;") as cur:
                mode_row = await cur.fetchone()
            async with conn.execute("SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations;") as cur:
                ver_row = await cur.fetchone()
        journal_mode = str(mode_row[0]).lower() if mode_row else None
        schema_version = int(ver_row["ver"]) if ver_row else 0
        return (True, journal_mode, schema_version)


class SQLiteRepository:
    """Parameterized repository enforcing strict session_id ownership on user tables."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ── Sessions ──────────────────────────────────────────────────────
    async def create_session(
        self, session_id: str, token_hash: str, preferred_lang: str = "English"
    ) -> dict[str, Any]:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                INSERT INTO sessions (session_id, token_hash, preferred_lang, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, token_hash, preferred_lang, now, now),
            )
        return {
            "session_id": session_id,
            "preferred_lang": preferred_lang,
            "created_at": now,
            "last_seen_at": now,
        }

    async def get_session_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT session_id, token_hash, preferred_lang, created_at, last_seen_at
                FROM sessions
                WHERE token_hash = ?
                """,
                (token_hash,),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def touch_session(self, session_id: str, preferred_lang: str | None = None) -> None:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            if preferred_lang:
                await conn.execute(
                    """
                    UPDATE sessions
                    SET last_seen_at = ?, preferred_lang = ?
                    WHERE session_id = ?
                    """,
                    (now, preferred_lang, session_id),
                )
            else:
                await conn.execute(
                    "UPDATE sessions SET last_seen_at = ? WHERE session_id = ?",
                    (now, session_id),
                )

    # ── Crop Profiles & Growth Schedules ──────────────────────────────
    async def upsert_crop_profile(
        self,
        session_id: str,
        crop_name: str,
        variety: str = "",
        soil_type: str = "",
        growth_stage: str = "",
        location_label: str = "Vijayawada",
        lat: float | None = None,
        lon: float | None = None,
        planted_date: str | None = None,
        plot_label: str = "Plot 1",
        deactivate_others: bool = False,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            if deactivate_others:
                await conn.execute(
                    "UPDATE crop_profiles SET is_active = 0 WHERE session_id = ? AND crop_name != ?",
                    (session_id, crop_name),
                )
            await conn.execute(
                """
                INSERT INTO crop_profiles (
                    session_id, crop_name, variety, soil_type, growth_stage,
                    location_label, lat, lon, planted_date, plot_label,
                    is_active, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(session_id, crop_name) DO UPDATE SET
                    variety = excluded.variety,
                    soil_type = excluded.soil_type,
                    growth_stage = excluded.growth_stage,
                    location_label = excluded.location_label,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    planted_date = COALESCE(excluded.planted_date, crop_profiles.planted_date),
                    plot_label = excluded.plot_label,
                    is_active = 1,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    crop_name,
                    variety,
                    soil_type,
                    growth_stage,
                    location_label,
                    lat,
                    lon,
                    planted_date,
                    plot_label,
                    now,
                    now,
                ),
            )
            async with conn.execute(
                """
                SELECT * FROM crop_profiles
                WHERE session_id = ? AND crop_name = ?
                """,
                (session_id, crop_name),
            ) as cur:
                row = await cur.fetchone()
        return dict(row)  # type: ignore[arg-type]

    async def get_active_crop_profile(self, session_id: str) -> dict[str, Any] | None:
        """Return active crop profile for ``session_id`` or None if none saved."""
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT * FROM crop_profiles
                WHERE session_id = ? AND is_active = 1
                ORDER BY updated_at DESC, id DESC
                LIMIT 1
                """,
                (session_id,),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def list_crop_profiles(self, session_id: str) -> list[dict[str, Any]]:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT * FROM crop_profiles
                WHERE session_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (session_id,),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def upsert_growth_schedule(
        self,
        session_id: str,
        crop_profile_id: int,
        stage_key: str,
        stage_name: str,
        day_start: int,
        day_end: int,
        guidance_summary: str = "",
    ) -> dict[str, Any] | None:
        """Create/update a schedule stage only if ``crop_profile_id`` belongs to ``session_id``."""
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            async with conn.execute(
                "SELECT id FROM crop_profiles WHERE id = ? AND session_id = ?",
                (crop_profile_id, session_id),
            ) as cur:
                owned = await cur.fetchone()
            if not owned:
                return None

            await conn.execute(
                """
                INSERT INTO growth_schedules (
                    session_id, crop_profile_id, stage_key, stage_name,
                    day_start, day_end, guidance_summary, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, crop_profile_id, stage_key) DO UPDATE SET
                    stage_name = excluded.stage_name,
                    day_start = excluded.day_start,
                    day_end = excluded.day_end,
                    guidance_summary = excluded.guidance_summary
                """,
                (
                    session_id,
                    crop_profile_id,
                    stage_key,
                    stage_name,
                    day_start,
                    day_end,
                    guidance_summary,
                    now,
                ),
            )
            async with conn.execute(
                """
                SELECT * FROM growth_schedules
                WHERE session_id = ? AND crop_profile_id = ? AND stage_key = ?
                """,
                (session_id, crop_profile_id, stage_key),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def list_growth_schedules(
        self, session_id: str, crop_profile_id: int
    ) -> list[dict[str, Any]]:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT * FROM growth_schedules
                WHERE session_id = ? AND crop_profile_id = ?
                ORDER BY day_start ASC, id ASC
                """,
                (session_id, crop_profile_id),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Daily Tasks ───────────────────────────────────────────────────
    async def upsert_daily_task(
        self,
        session_id: str,
        task_date: str,
        task_key: str,
        title: str,
        subtitle: str = "",
        category: str = "general",
        crop_profile_id: int | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            if crop_profile_id is not None:
                async with conn.execute(
                    "SELECT id FROM crop_profiles WHERE id = ? AND session_id = ?",
                    (crop_profile_id, session_id),
                ) as cur:
                    if not await cur.fetchone():
                        raise PermissionError("Crop profile does not belong to this session")

            await conn.execute(
                """
                INSERT INTO daily_tasks (
                    session_id, crop_profile_id, task_date, task_key,
                    title, subtitle, category, done, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(session_id, task_date, task_key) DO UPDATE SET
                    title = excluded.title,
                    subtitle = excluded.subtitle,
                    category = excluded.category,
                    updated_at = excluded.updated_at
                """,
                (
                    session_id,
                    crop_profile_id,
                    task_date,
                    task_key,
                    title,
                    subtitle,
                    category,
                    now,
                    now,
                ),
            )
            async with conn.execute(
                """
                SELECT * FROM daily_tasks
                WHERE session_id = ? AND task_date = ? AND task_key = ?
                """,
                (session_id, task_date, task_key),
            ) as cur:
                row = await cur.fetchone()
        return dict(row)  # type: ignore[arg-type]

    async def set_daily_task_done(
        self, session_id: str, task_id: int, done: bool
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                UPDATE daily_tasks
                SET done = ?, updated_at = ?
                WHERE id = ? AND session_id = ?
                """,
                (1 if done else 0, now, task_id, session_id),
            )
            async with conn.execute(
                "SELECT * FROM daily_tasks WHERE id = ? AND session_id = ?",
                (task_id, session_id),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def list_daily_tasks(
        self, session_id: str, task_date: str | None = None
    ) -> list[dict[str, Any]]:
        async with self.db.connection(write=False) as conn:
            if task_date:
                sql = """
                    SELECT * FROM daily_tasks
                    WHERE session_id = ? AND task_date = ?
                    ORDER BY id ASC
                """
                params: tuple[Any, ...] = (session_id, task_date)
            else:
                sql = """
                    SELECT * FROM daily_tasks
                    WHERE session_id = ?
                    ORDER BY task_date DESC, id ASC
                """
                params = (session_id,)
            async with conn.execute(sql, params) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Chat Messages ─────────────────────────────────────────────────
    async def add_chat_message(
        self,
        session_id: str,
        role: str,
        body: str,
        headline: str = "",
        source_label: str = "",
        lang: str = "English",
        used_fallback: bool = False,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            cur = await conn.execute(
                """
                INSERT INTO chat_messages (
                    session_id, role, headline, body, source_label, lang, used_fallback, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    role,
                    headline,
                    body,
                    source_label,
                    lang,
                    1 if used_fallback else 0,
                    now,
                ),
            )
            msg_id = cur.lastrowid
            async with conn.execute(
                "SELECT * FROM chat_messages WHERE id = ? AND session_id = ?",
                (msg_id, session_id),
            ) as sel:
                row = await sel.fetchone()
        return dict(row)  # type: ignore[arg-type]

    async def list_chat_messages(
        self, session_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT * FROM chat_messages
                WHERE session_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (session_id, limit),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Scan Metadata (No Raw Photo Blobs) ─────────────────────────────
    async def add_scan_metadata(
        self,
        session_id: str,
        crop_name: str,
        issue_type: str,
        problem_label: str,
        confidence_level: str,
        confidence_score: float,
        steps: list[str],
        lang: str = "English",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        steps_json = json.dumps(steps, ensure_ascii=False)
        async with self.db.connection(write=True) as conn:
            cur = await conn.execute(
                """
                INSERT INTO scan_metadata (
                    session_id, crop_name, issue_type, problem_label,
                    confidence_level, confidence_score, steps_json, lang, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    crop_name,
                    issue_type,
                    problem_label,
                    confidence_level,
                    confidence_score,
                    steps_json,
                    lang,
                    now,
                ),
            )
            scan_id = cur.lastrowid
            async with conn.execute(
                "SELECT * FROM scan_metadata WHERE id = ? AND session_id = ?",
                (scan_id, session_id),
            ) as sel:
                row = await sel.fetchone()
        return dict(row)  # type: ignore[arg-type]

    async def list_scan_metadata(self, session_id: str) -> list[dict[str, Any]]:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                """
                SELECT * FROM scan_metadata
                WHERE session_id = ?
                ORDER BY id DESC
                """,
                (session_id,),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Shared Location Caches (Non-PII) ──────────────────────────────
    async def set_weather_cache(
        self,
        cache_key: str,
        lat_round: float,
        lon_round: float,
        location_label: str,
        payload: dict[str, Any],
        expires_at: str,
    ) -> None:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                INSERT INTO weather_cache (
                    cache_key, lat_round, lon_round, location_label, payload_json, fetched_at, expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    location_label = excluded.location_label,
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (
                    cache_key,
                    lat_round,
                    lon_round,
                    location_label,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                    expires_at,
                ),
            )

    async def get_weather_cache(self, cache_key: str) -> dict[str, Any] | None:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                "SELECT * FROM weather_cache WHERE cache_key = ?",
                (cache_key,),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def set_farming_suggestion_cache(
        self,
        cache_key: str,
        lat_round: float,
        lon_round: float,
        crop_name: str,
        lang: str,
        payload: dict[str, Any],
        expires_at: str,
    ) -> None:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                INSERT INTO farming_suggestion_cache (
                    cache_key, lat_round, lon_round, crop_name, lang, payload_json, fetched_at, expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (
                    cache_key,
                    lat_round,
                    lon_round,
                    crop_name,
                    lang,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                    expires_at,
                ),
            )

    async def get_farming_suggestion_cache(self, cache_key: str) -> dict[str, Any] | None:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                "SELECT * FROM farming_suggestion_cache WHERE cache_key = ?",
                (cache_key,),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def set_daily_task_done_by_key(
        self, session_id: str, task_date: str, task_key: str, done: bool
    ) -> dict[str, Any] | None:
        """Toggle task completion strictly scoped to session_id, task_date, and task_key."""
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                UPDATE daily_tasks
                SET done = ?, updated_at = ?
                WHERE session_id = ? AND task_date = ? AND task_key = ?
                """,
                (1 if done else 0, now, session_id, task_date, task_key),
            )
            async with conn.execute(
                """
                SELECT * FROM daily_tasks
                WHERE session_id = ? AND task_date = ? AND task_key = ?
                """,
                (session_id, task_date, task_key),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def set_geocode_cache(
        self,
        cache_key: str,
        lat_round: float,
        lon_round: float,
        location_label: str,
        expires_at: str,
    ) -> None:
        now = utc_now_iso()
        async with self.db.connection(write=True) as conn:
            await conn.execute(
                """
                INSERT INTO geocode_cache (
                    cache_key, lat_round, lon_round, location_label, fetched_at, expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    location_label = excluded.location_label,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (cache_key, lat_round, lon_round, location_label, now, expires_at),
            )

    async def get_geocode_cache(self, cache_key: str) -> dict[str, Any] | None:
        async with self.db.connection(write=False) as conn:
            async with conn.execute(
                "SELECT * FROM geocode_cache WHERE cache_key = ?",
                (cache_key,),
            ) as cur:
                row = await cur.fetchone()
        return dict(row) if row else None

    async def purge_retention_data(
        self,
        *,
        chat_days: int = 30,
        scan_days: int = 30,
        cache_grace_hours: int = 24,
    ) -> dict[str, int]:
        """Prune expired caches and aged chat/scan rows per documented retention policy."""
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        cache_cutoff = (now - timedelta(hours=max(1, int(cache_grace_hours)))).isoformat()
        chat_cutoff = (now - timedelta(days=max(1, int(chat_days)))).isoformat()
        scan_cutoff = (now - timedelta(days=max(1, int(scan_days)))).isoformat()
        counts: dict[str, int] = {}

        async with self.db.connection(write=True) as conn:
            for tbl, col, cutoff in (
                ("weather_cache", "expires_at", cache_cutoff),
                ("geocode_cache", "expires_at", cache_cutoff),
                ("farming_suggestion_cache", "expires_at", cache_cutoff),
                ("chat_messages", "created_at", chat_cutoff),
                ("scan_metadata", "created_at", scan_cutoff),
            ):
                cur = await conn.execute(
                    f"DELETE FROM {tbl} WHERE {col} < ?",
                    (cutoff,),
                )
                counts[tbl] = cur.rowcount if cur.rowcount is not None else 0
        return counts
