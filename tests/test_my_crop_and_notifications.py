"""Tests for My Crop lifecycle estimation, crop-specific smart tasks, multi-plot, and notifications."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db.sqlite import DatabaseManager, SQLiteRepository
from backend.main import create_app
from backend.services.crop_lifecycle import CropLifecycleService, calculate_lifecycle
from backend.services.notifications_service import NotificationsService


@pytest.mark.asyncio
async def test_crop_specific_tasks_variety_estimation_and_stage_transition(
    tmp_path: Path,
) -> None:
    db = DatabaseManager(tmp_path / "mycrop.db")
    await db.initialize()
    repo = SQLiteRepository(db)
    settings = Settings(_env_file=None, environment="test", data_dir=str(tmp_path))
    svc = CropLifecycleService(settings, repo)

    sess = await repo.create_session("sess_crop_spec_1234", "hash_spec", "en")
    day0 = date(2026, 12, 14)

    # Distinct crop-specific tasks across Paddy, Tomato, and Cotton
    paddy_tl = await svc.save_crop_profile(
        session_id=sess["session_id"],
        crop_name="paddy",
        planted_date=(day0 - timedelta(days=30)).isoformat(),
        variety="MTU-1010",
        plot_label="Plot 1",
        as_of_date=day0,
    )
    tomato_tl = await svc.save_crop_profile(
        session_id=sess["session_id"],
        crop_name="tomato",
        planted_date=(day0 - timedelta(days=30)).isoformat(),
        variety="Arka Vikas",
        plot_label="Plot 2",
        as_of_date=day0,
    )
    assert paddy_tl.tasks[0].title != tomato_tl.tasks[0].title
    assert "paddy" in paddy_tl.tasks[0].title.lower() or "tillering" in paddy_tl.tasks[0].title.lower()
    assert "tomato" in tomato_tl.tasks[0].title.lower()
    assert tomato_tl.is_estimated is True
    assert tomato_tl.stage_label and tomato_tl.stage_label.startswith("Est.")

    # Variety duration tuning + weather pace estimation
    std_snap = calculate_lifecycle("tomato", "2026-10-01", date(2026, 11, 10), variety="Standard")
    short_snap = calculate_lifecycle("tomato", "2026-10-01", date(2026, 11, 10), variety="Short early", temp_c=36.0)
    assert short_snap.progress_pct >= std_snap.progress_pct
    assert short_snap.is_estimated is True

    # Marking task done must NOT inflate the lifecycle duration ring (+0% boost)
    base_pct = tomato_tl.progress_pct
    toggled = await svc.toggle_task(sess["session_id"], "t0", done=True, as_of_date=day0)
    assert toggled.done is True
    assert toggled.progress_pct == base_pct

    later_day = day0 + timedelta(days=20)
    flowering_tl = await svc.save_crop_profile(
        session_id=sess["session_id"],
        crop_name="tomato",
        planted_date=(day0 - timedelta(days=30)).isoformat(),
        variety="Arka Vikas",
        plot_label="Plot 2",
        as_of_date=later_day,
    )
    assert flowering_tl.stage_key == "flowering"
    assert flowering_tl.tasks[0].done is False


@pytest.mark.asyncio
async def test_multi_plot_routes_task_persistence_and_notifications_bell(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "http_mycrop"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        serve_static_frontend=False,
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client_a, TestClient(app) as client_b:
        # Fresh session without crop receives setup reminder in notifications
        n0 = client_a.get("/api/notifications?language=en").json()
        assert n0["unread_count"] >= 1
        assert any(item["category"] == "crop_setup" for item in n0["items"])

        # Seed cached weather warning in SQLite to trigger real weather advisory notification
        import asyncio

        async def _seed_wx() -> None:
            lat_r = round(settings.default_fallback_lat, 2)
            lon_r = round(settings.default_fallback_lon, 2)
            await app.state.repo.set_weather_cache(
                cache_key=f"wx:{lat_r:.2f},{lon_r:.2f}:fb=1",
                lat_round=lat_r,
                lon_round=lon_r,
                location_label="Vijayawada",
                payload={"temp_c": 36, "humidity_pct": 60, "wind_kmh": 18, "wmo_code": 63, "rain_pct": 70},
                expires_at="2099-01-01T00:00:00+00:00",
            )

        client_a.portal.call(_seed_wx) if hasattr(client_a, "portal") else asyncio.run(_seed_wx())

        # Save Tomato on Plot 1 AND Tomato on Plot 2 -> both tracked distinctly
        r1 = client_a.post(
            "/api/crop",
            json={
                "crop_name": "tomato",
                "planted_date": (date.today() - timedelta(days=25)).isoformat(),
                "variety": "Arka Vikas",
                "plot_label": "Plot 1",
                "language": "en",
            },
        )
        assert r1.status_code == 200
        r2 = client_a.post(
            "/api/crop",
            json={
                "crop_name": "tomato",
                "planted_date": (date.today() - timedelta(days=50)).isoformat(),
                "variety": "Pusa Ruby",
                "plot_label": "Plot 2",
                "language": "en",
            },
        )
        assert r2.status_code == 200
        crops = client_a.get("/api/crops?language=en").json()["crops"]
        assert len(crops) == 2
        plot1_id = next(c["id"] for c in crops if c["plot_label"] == "Plot 1")

        # Activate Plot 1 again and verify active timeline switches back cleanly
        act = client_a.post(f"/api/crops/{plot1_id}/activate?language=en")
        assert act.status_code == 200
        assert act.json()["crop_profile"]["plot_label"] == "Plot 1"
        assert act.json()["crop_profile"]["variety"] == "Arka Vikas"

        # Session B must NOT activate Session A's plot
        assert client_b.post(f"/api/crops/{plot1_id}/activate?language=en").status_code == 404

        # Notifications deliver suggestion, reminder, and weather caution (NO pending-task spam)
        n1 = client_a.get("/api/notifications?language=en").json()
        cats = {i["category"] for i in n1["items"]}
        assert "suggestion" in cats
        assert "reminder" in cats
        assert "caution" in cats
        assert "task_reminder" not in cats
        assert not any("pending" in i["title"].lower() for i in n1["items"])
        assert n1["unread_count"] >= 2

        # Marking read persists unread_count == 0 on reload
        mark = client_a.post("/api/notifications/read", json={"language": "en"}).json()
        assert mark["unread_count"] == 0
        n2 = client_a.get("/api/notifications?language=en").json()
        assert n2["unread_count"] == 0

        # Task completion persists independently per plot (Plot 1 done stays done after switching to Plot 2)
        before_pct = act.json()["progress_pct"]
        tog = client_a.post("/api/tasks/toggle", json={"task_key": "t0", "done": True, "language": "en"}).json()
        assert tog["done"] is True
        assert tog["progress_pct"] == before_pct

        plot2_id = next(c["id"] for c in crops if c["plot_label"] == "Plot 2")
        p2_tl = client_a.post(f"/api/crops/{plot2_id}/activate?language=en").json()
        assert p2_tl["tasks"][0]["done"] is False
        p1_back = client_a.post(f"/api/crops/{plot1_id}/activate?language=en").json()
        assert p1_back["tasks"][0]["done"] is True
        assert p1_back["progress_pct"] == before_pct

        # Updating Plot 1 via crop_id replaces Plot 1 crop cleanly and prunes stale notifications
        p1_edit = client_a.post(
            "/api/crop",
            json={
                "crop_id": plot1_id,
                "crop_name": "paddy",
                "planted_date": (date.today() - timedelta(days=18)).isoformat(),
                "variety": "MTU-1010",
                "plot_label": "Plot 1",
                "language": "en",
            },
        )
        assert p1_edit.status_code == 200
        assert p1_edit.json()["crop_profile"]["crop_name"] == "paddy"
        assert len(client_a.get("/api/crops?language=en").json()["crops"]) == 2
        n_after_edit = client_a.get("/api/notifications?language=en").json()
        assert any("Paddy" in item["title"] for item in n_after_edit["items"])
        assert not any("Tomato" in item["title"] and "Plot 1" in item["title"] for item in n_after_edit["items"])
        assert len(n_after_edit["items"]) <= 4

        # Deleting Plot 1 is rejected for Session B, and falls back to Plot 2 for Session A
        assert client_b.delete(f"/api/crops/{plot1_id}?language=en").status_code == 404
        del_p1 = client_a.delete(f"/api/crops/{plot1_id}?language=en")
        assert del_p1.status_code == 200
        assert del_p1.json()["has_profile"] is True
        assert del_p1.json()["crop_profile"]["plot_label"] == "Plot 2"
        n_after_del = client_a.get("/api/notifications?language=en").json()
        assert all("Paddy" not in item["title"] for item in n_after_del["items"])

        plot2_id = client_a.get("/api/crops?language=en").json()["crops"][0]["id"]
        del_last = client_a.delete(f"/api/crops/{plot2_id}?language=en")
        assert del_last.status_code == 200
        assert del_last.json()["has_profile"] is False


def test_static_js_html_no_store_headers(tmp_path: Path) -> None:
    data_dir = tmp_path / "static_hdr"
    settings = Settings(
        _env_file=None,
        environment="test",
        data_dir=str(data_dir),
        sqlite_path=str(data_dir / "agriveda.db"),
        chroma_path=str(data_dir / "chroma"),
        serve_static_frontend=True,
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "no-store" in r_root.headers.get("Cache-Control", "")
        r_api_js = client.get("/api.js?v=15")
        assert r_api_js.status_code == 200
        assert "no-store" in r_api_js.headers.get("Cache-Control", "")
