"""Tests for SQLite WAL, repeatable migrations, restart durability, and session isolation."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db.migrations import CURRENT_SCHEMA_VERSION, apply_migrations
from backend.db.sqlite import DatabaseManager, SQLiteRepository
from backend.main import create_app


@pytest.mark.asyncio
async def test_migrations_are_idempotent_and_enable_wal_and_fks(tmp_path: Path) -> None:
    db_path = tmp_path / "idempotent.db"

    v1 = await apply_migrations(db_path)
    v2 = await apply_migrations(db_path)
    assert v1 == CURRENT_SCHEMA_VERSION >= 1
    assert v2 == v1

    async with aiosqlite.connect(str(db_path)) as conn:
        await conn.execute("PRAGMA foreign_keys=ON;")
        async with conn.execute("PRAGMA journal_mode;") as cur:
            mode = await cur.fetchone()
        assert str(mode[0]).lower() == "wal"

        async with conn.execute("SELECT COUNT(*) FROM schema_migrations;") as cur:
            count_row = await cur.fetchone()
        assert int(count_row[0]) == CURRENT_SCHEMA_VERSION

        # Foreign key must reject orphaned crop profiles.
        with pytest.raises(aiosqlite.IntegrityError):
            await conn.execute(
                """
                INSERT INTO crop_profiles (
                    session_id, crop_name, created_at, updated_at
                ) VALUES ('missing_session', 'Paddy', '2026-01-01', '2026-01-01')
                """
            )


@pytest.mark.asyncio
async def test_sqlite_records_survive_restart_and_strict_session_isolation(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "persistent.db"
    db1 = DatabaseManager(db_path)
    await db1.initialize()
    repo1 = SQLiteRepository(db1)

    sess_a = await repo1.create_session("sess_a_1234567890", "hash_a", "English")
    sess_b = await repo1.create_session("sess_b_1234567890", "hash_b", "Telugu")

    crop_a = await repo1.upsert_crop_profile(
        session_id=sess_a["session_id"],
        crop_name="Paddy",
        variety="MTU-1010",
        soil_type="Alluvial",
        growth_stage="Tillering",
    )
    await repo1.upsert_growth_schedule(
        session_id=sess_a["session_id"],
        crop_profile_id=crop_a["id"],
        stage_key="tillering",
        stage_name="Tillering Stage",
        day_start=15,
        day_end=35,
        guidance_summary="Maintain shallow water level",
    )
    task_a = await repo1.upsert_daily_task(
        session_id=sess_a["session_id"],
        task_date="2026-12-11",
        task_key="soil_moisture",
        title="Check soil moisture",
        crop_profile_id=crop_a["id"],
    )
    await repo1.add_chat_message(
        session_id=sess_a["session_id"],
        role="user",
        body="How often to check paddy water?",
        lang="English",
    )
    await repo1.add_scan_metadata(
        session_id=sess_a["session_id"],
        crop_name="Paddy",
        issue_type="disease",
        problem_label="Leaf blight signs",
        confidence_level="medium",
        confidence_score=0.72,
        steps=["Inspect lower leaves", "Consult agriculture officer"],
        lang="English",
    )
    await repo1.set_weather_cache(
        cache_key="16.51,80.65",
        lat_round=16.51,
        lon_round=80.65,
        location_label="Vijayawada, NTR",
        payload={"temp_c": 29},
        expires_at="2026-12-12T00:00:00+00:00",
    )
    await repo1.set_farming_suggestion_cache(
        cache_key="16.51,80.65:Paddy:English",
        lat_round=16.51,
        lon_round=80.65,
        crop_name="Paddy",
        lang="English",
        payload={"items": ["Check soil moisture"]},
        expires_at="2026-12-12T00:00:00+00:00",
    )

    # Cross-session isolation before restart: Session B must not read/mutate Session A data.
    assert await repo1.list_crop_profiles(sess_b["session_id"]) == []
    assert await repo1.list_growth_schedules(sess_b["session_id"], crop_a["id"]) == []
    assert await repo1.list_daily_tasks(sess_b["session_id"]) == []
    assert await repo1.list_chat_messages(sess_b["session_id"]) == []
    assert await repo1.list_scan_metadata(sess_b["session_id"]) == []
    assert (
        await repo1.set_daily_task_done(sess_b["session_id"], task_a["id"], True)
        is None
    )
    assert (
        await repo1.upsert_growth_schedule(
            session_id=sess_b["session_id"],
            crop_profile_id=crop_a["id"],
            stage_key="hacked",
            stage_name="Hack",
            day_start=1,
            day_end=2,
        )
        is None
    )

    # Simulate clean restart against the same persistent SQLite path.
    db2 = DatabaseManager(db_path)
    await db2.initialize()
    repo2 = SQLiteRepository(db2)

    crops_after = await repo2.list_crop_profiles(sess_a["session_id"])
    assert len(crops_after) == 1
    assert crops_after[0]["crop_name"] == "Paddy"

    schedules_after = await repo2.list_growth_schedules(
        sess_a["session_id"], crop_a["id"]
    )
    assert len(schedules_after) == 1
    assert schedules_after[0]["stage_key"] == "tillering"

    tasks_after = await repo2.list_daily_tasks(sess_a["session_id"], "2026-12-11")
    assert len(tasks_after) == 1
    assert tasks_after[0]["done"] == 0

    chats_after = await repo2.list_chat_messages(sess_a["session_id"])
    assert len(chats_after) == 1
    assert "paddy water" in chats_after[0]["body"]

    scans_after = await repo2.list_scan_metadata(sess_a["session_id"])
    assert len(scans_after) == 1
    assert scans_after[0]["problem_label"] == "Leaf blight signs"

    weather_cached = await repo2.get_weather_cache("16.51,80.65")
    assert weather_cached is not None
    assert weather_cached["location_label"] == "Vijayawada, NTR"

    plan_cached = await repo2.get_farming_suggestion_cache(
        "16.51,80.65:Paddy:English"
    )
    assert plan_cached is not None


def test_anonymous_session_endpoint_mints_and_isolates(dev_settings: Settings) -> None:
    app = create_app(settings_override=dev_settings)
    with TestClient(app) as client_a, TestClient(app) as client_b:
        res_a1 = client_a.get("/api/session")
        assert res_a1.status_code == 200
        cookie_a = res_a1.cookies.get(dev_settings.session_cookie_name)
        assert cookie_a is not None
        assert len(cookie_a) >= 32
        sess_id_a = res_a1.json()["session_id"]

        # Same client reuses same anonymous session ID without minting a second row.
        res_a2 = client_a.get("/api/session")
        assert res_a2.status_code == 200
        assert res_a2.json()["session_id"] == sess_id_a

        # Different browser context receives a completely separate anonymous session ID.
        res_b = client_b.get("/api/session")
        assert res_b.status_code == 200
        assert res_b.json()["session_id"] != sess_id_a
