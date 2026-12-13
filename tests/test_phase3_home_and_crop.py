"""Tests for Phase 3 Home (/api/plan) and My Crop (/api/timeline, /api/crop, /api/tasks/toggle)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.adapters.gemini import GeminiAdapter
from backend.config import Settings
from backend.db.migrations import CURRENT_SCHEMA_VERSION, apply_migrations
from backend.db.sqlite import DatabaseManager, SQLiteRepository
from backend.main import create_app
from backend.services.crop_lifecycle import CropLifecycleService, calculate_lifecycle
from backend.services.suggestions_service import FarmingSuggestionsService
from backend.services.weather_service import WeatherService, WeatherServiceError


@pytest.mark.asyncio
async def test_weather_live_mapping_caching_and_stale_fallback(tmp_path: Path) -> None:
    data_dir = tmp_path / "wx_test"
    data_dir.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(data_dir / "agriveda.db")
    await db.initialize()
    repo = SQLiteRepository(db)
    settings = Settings(_env_file=None, environment="test", data_dir=str(data_dir))

    call_counts = {"meteo": 0, "nominatim": 0}
    meteo_should_fail = False

    async def transport_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "open-meteo" in url:
            call_counts["meteo"] += 1
            if meteo_should_fail:
                return httpx.Response(503, json={"error": "upstream down"})
            local_hour = datetime.now().strftime("%Y-%m-%dT%H:00")
            return httpx.Response(
                200,
                json={
                    "current": {
                        "temperature_2m": 31.4,
                        "relative_humidity_2m": 68,
                        "weather_code": 2,
                        "wind_speed_10m": 14.2,
                    },
                    "hourly": {
                        "time": [local_hour],
                        "precipitation_probability": [35],
                    },
                },
            )
        if "nominatim" in url:
            call_counts["nominatim"] += 1
            return httpx.Response(
                200,
                json={
                    "address": {
                        "city": "Guntur",
                        "state_district": "Guntur District",
                    }
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport_handler)) as client:
        wx_svc = WeatherService(settings=settings, repo=repo, client=client)

        # 1. Permission denied / omitted GPS -> Vijayawada fallback, zero Nominatim calls
        fb_res = await wx_svc.get_weather(lat=None, lon=None, lang="en")
        assert fb_res.location == "Vijayawada"
        assert fb_res.is_fallback_location is True
        assert fb_res.weather.temp_c == 31
        assert fb_res.weather.humidity_pct == 68
        assert fb_res.weather.wind_kmh == 14
        assert fb_res.weather.rain_pct == 35
        assert fb_res.weather.condition == "Partly cloudy"
        assert fb_res.meta.freshness == "live"
        assert fb_res.meta.timezone == "Asia/Kolkata"
        assert call_counts["nominatim"] == 0
        assert call_counts["meteo"] == 1

        # 2. Immediate repeat refresh serves 15-min weather cache (0 new Open-Meteo calls)
        cached_res = await wx_svc.get_weather(lat=None, lon=None, lang="te")
        assert cached_res.meta.freshness == "cached"
        assert cached_res.meta.is_stale_cache is False
        assert call_counts["meteo"] == 1

        # 3. Real GPS resolves Nominatim once and caches for 24h
        gps_res = await wx_svc.get_weather(lat=16.3067, lon=80.4365, lang="hi")
        assert gps_res.is_fallback_location is False
        assert gps_res.location == "Guntur, Guntur District"
        assert call_counts["nominatim"] == 1
        assert call_counts["meteo"] == 2

        # 4. Expire cached GPS weather, simulate Open-Meteo outage -> returns timestamped stale cache
        expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        await repo.set_weather_cache(
            cache_key="wx:16.31,80.44:fb=0",
            lat_round=16.31,
            lon_round=80.44,
            location_label="Guntur, Guntur District",
            payload={
                "temp_c": 31,
                "humidity_pct": 68,
                "wind_kmh": 14,
                "wmo_code": 2,
                "rain_pct": 35,
            },
            expires_at=expired_iso,
        )
        meteo_should_fail = True
        stale_res = await wx_svc.get_weather(lat=16.3067, lon=80.4365, lang="en")
        assert stale_res.meta.freshness == "stale_fallback"
        assert stale_res.meta.is_stale_cache is True
        assert "cached" in stale_res.weather.condition
        assert "IST" in stale_res.weather.condition

        # 5. Uncached coordinates during Open-Meteo outage -> explicit error (no fabricated data)
        with pytest.raises(WeatherServiceError):
            await wx_svc.get_weather(lat=17.6868, lon=83.2185, lang="en")


@pytest.mark.asyncio
async def test_suggestions_cached_no_repeated_llm_calls(tmp_path: Path) -> None:
    data_dir = tmp_path / "sugg_test"
    data_dir.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(data_dir / "agriveda.db")
    await db.initialize()
    repo = SQLiteRepository(db)
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        gemini_api_key="AIzaSyFakeTestKeyForUnitTestsOnly000000",
    )

    llm_calls = 0

    async def transport(request: httpx.Request) -> httpx.Response:
        nonlocal llm_calls
        url = str(request.url)
        if "open-meteo" in url:
            return httpx.Response(
                200,
                json={
                    "current": {
                        "temperature_2m": 28,
                        "relative_humidity_2m": 72,
                        "weather_code": 61,
                        "wind_speed_10m": 10,
                    },
                    "hourly": {"time": [], "precipitation_probability": [75]},
                },
            )
        if "generativelanguage" in url:
            llm_calls += 1
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "actions": [
                                                    {"title": "Check tomato drainage", "reason": "Rain likely today"},
                                                    {"title": "Inspect lower tomato leaves", "reason": "Look for early wet spots"},
                                                    {"title": "Delay foliar spray", "reason": "Rain may wash foliage"},
                                                ]
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        wx = await WeatherService(settings=settings, repo=repo, client=client).get_weather(lang="en")
        gemini = GeminiAdapter(settings=settings, client=client)
        sugg = FarmingSuggestionsService(settings=settings, repo=repo, gemini=gemini)

        actions_1, cached_1 = await sugg.get_suggestions(
            wx=wx, lang="en", crop_name="tomato", stage_key="flowering"
        )
        assert cached_1 is False
        assert len(actions_1) == 3
        assert llm_calls == 1

        # Second dashboard refresh hits SQLite suggestion cache -> LLM is NOT called again
        actions_2, cached_2 = await sugg.get_suggestions(
            wx=wx, lang="en", crop_name="tomato", stage_key="flowering"
        )
        assert cached_2 is True
        assert actions_2 == actions_1
        assert llm_calls == 1


@pytest.mark.asyncio
async def test_crop_lifecycle_date_rollover_dedup_and_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "crop_lifecycle.db"
    ver = await apply_migrations(db_path)
    assert ver == CURRENT_SCHEMA_VERSION >= 2

    db = DatabaseManager(db_path)
    await db.initialize()
    repo = SQLiteRepository(db)
    settings = Settings(_env_file=None, environment="test", data_dir=str(tmp_path))
    svc = CropLifecycleService(settings=settings, repo=repo)

    await repo.create_session("sess_crop_12345678", "hash_crop_1", "en")

    # 1. No fabricated profile when user has not configured one
    empty_tl = await svc.get_timeline("sess_crop_12345678", lang="en", as_of_date=date(2026, 12, 11))
    assert empty_tl.has_profile is False
    assert empty_tl.crop_profile is None
    assert "no crop creation" in (empty_tl.frontend_limitation_note or "").lower()

    # 2. Future planting date must be rejected
    with pytest.raises(ValueError, match="future"):
        calculate_lifecycle("tomato", "2026-12-20", date(2026, 12, 11))

    # 3. Save real tomato crop planted 46 days ago -> Flowering stage (index 2)
    day_one = date(2026, 12, 11)
    saved = await svc.save_crop_profile(
        session_id="sess_crop_12345678",
        crop_name="Tomato",
        planted_date="2026-10-26",
        plot_label="North Plot",
        lang="en",
        as_of_date=day_one,
    )
    assert saved.has_profile is True
    assert saved.days_since_planting == 46
    assert saved.stage_key == "flowering"
    assert saved.stage_index == 2
    assert len(saved.tasks) == 2

    # Repeat timeline read on same date never duplicates daily tasks
    again = await svc.get_timeline("sess_crop_12345678", lang="en", as_of_date=day_one)
    assert len(again.tasks) == 2

    # 4. Toggle task completion and verify persistence across restart
    toggled = await svc.toggle_task(
        session_id="sess_crop_12345678",
        task_key="t0",
        done=True,
        lang="en",
        as_of_date=day_one,
    )
    assert toggled.done is True
    assert toggled.done_count == 1

    # Simulated restart against same DB
    svc_restarted = CropLifecycleService(settings=settings, repo=SQLiteRepository(DatabaseManager(db_path)))
    after_restart = await svc_restarted.get_timeline("sess_crop_12345678", lang="en", as_of_date=day_one)
    assert after_restart.tasks[0].done is True

    # 5. Next local day rollover creates fresh unchecked tasks while preserving history
    day_two = date(2026, 12, 12)
    rolled = await svc_restarted.get_timeline("sess_crop_12345678", lang="en", as_of_date=day_two)
    assert rolled.days_since_planting == 47
    assert rolled.local_date == "2026-12-12"
    assert all(t.done is False for t in rolled.tasks)
    all_hist = await repo.list_daily_tasks("sess_crop_12345678")
    assert len(all_hist) == 4  # 2 tasks for 12-11 + 2 tasks for 12-12, zero duplicates


def test_http_routes_plan_timeline_crop_and_session_isolation(tmp_path: Path) -> None:
    data_dir = tmp_path / "api_p3"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
    )
    app = create_app(settings_override=settings)

    async def mock_wx(request: httpx.Request) -> httpx.Response:
        if "open-meteo" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "current": {
                        "temperature_2m": 30,
                        "relative_humidity_2m": 62,
                        "weather_code": 1,
                        "wind_speed_10m": 11,
                    },
                    "hourly": {"time": [], "precipitation_probability": [15]},
                },
            )
        return httpx.Response(404)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        app.state.weather = WeatherService(
            settings=settings,
            repo=app.state.repo,
            client=httpx.AsyncClient(transport=httpx.MockTransport(mock_wx)),
        )

        # Invalid coords return 400
        bad = client_a.get("/api/plan?language=en&lat=999&lon=80")
        assert bad.status_code == 400

        plan_res = client_a.get("/api/plan?language=en")
        assert plan_res.status_code == 200
        body = plan_res.json()
        assert body["location"] == "Vijayawada"
        assert body["is_fallback_location"] is True
        assert body["weather"]["temp_c"] == 30
        assert len(body["actions"]) == 3
        assert body["weather_meta"]["timezone"] == "Asia/Kolkata"

        # Client A saves a real crop profile; Client B stays isolated (has_profile=False)
        crop_res = client_a.post(
            "/api/crop",
            json={"crop_name": "paddy", "planted_date": "2026-11-10", "language": "te"},
        )
        assert crop_res.status_code == 200
        assert crop_res.json()["has_profile"] is True

        tl_b = client_b.get("/api/timeline?language=en")
        assert tl_b.status_code == 200
        assert tl_b.json()["has_profile"] is False

        tog = client_a.post(
            "/api/tasks/toggle",
            json={"task_key": "t0", "done": True, "language": "en"},
        )
        assert tog.status_code == 200
        assert tog.json()["done"] is True
