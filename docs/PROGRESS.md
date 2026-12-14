# PROGRESS.md

## Current Phase
- **Phase:** Phase 7 — Final Deployment & End-to-End Verification (**Deployment Configs & Local E2E Complete; Live Cloud Provisioning Pending User Deploy**)
- **Branch:** `backend-design` (branched from `main` `5b047d8`)

## Completed Work (Phases 0–7)
1. **Phases 0–5 Complete:** Protected frontend baseline, FastAPI/SQLite/ChromaDB foundation, 15 official RAG sources (`373` chunks & live vectors), Open-Meteo/Nominatim weather + My Crop lifecycle/tasks, deterministic `AIRouter` (`gemini-3.5-flash-lite` + `openai/gpt-oss-20b`), grounded multilingual Chat, Pillow + Gemini Crop Scan, Groq Whisper STT, allowlisted male Edge TTS + verified-male browser `speechSynthesis` fallback.
2. **Phase 6 Hardening Complete:** Single overall `RequestDeadline`, bounded jitter backoff + HTTP-date/numeric `Retry-After`, pooled `httpx.AsyncClient` lifespan, `InFlightDeduplicator`, per-workload concurrency semaphores, chunked body-size enforcement, Pillow `MAX_IMAGE_PIXELS` bomb protection, multi-scope rate limiter, XML boundary sanitization, log secret/coordinate scrubbing, retention cleanup, online SQLite `backup()` + Chroma snapshot/restore (`scripts/backup_data.py`), and startup/RSS profiling.
3. **Phase 7 Deployment Ready:**
   - Added [`frontend/vercel.json`](../frontend/vercel.json) (static `frontend/` root, security + `Permissions-Policy` headers, `/api/:path*` Render proxy rewrite) and optional configurable `window.AGRIVEDA_API_BASE` support in [`frontend/api.js`](../frontend/api.js).
   - Added [`backend/app/main.py`](../backend/app/main.py), [`backend/requirements.txt`](../backend/requirements.txt), and [`render.yaml`](../render.yaml) (`rootDir: backend`, `pip install -r requirements.txt`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, `/api/health` health check, `/var/data` Persistent Disk for `app.sqlite3`, `chroma/`, and `knowledge/`).
   - Added [`backend/services/knowledge_bootstrap.py`](../backend/services/knowledge_bootstrap.py) to sync bundled manifest/corpus to `/var/data/knowledge/` non-destructively and reconstruct ChromaDB from `corpus_v1.json` when empty (`reconstruct_chroma_on_empty`), without delaying `/api/health`.

## Final Verification Results (Phase 7)
- **Automated `pytest` (`.\venv\Scripts\python.exe -m pytest -v`):** **`42 passed, 0 failed, 0 skipped`** (`60.42 s`), covering Phases 1–7 including Render `backend/` entrypoint imports, `render.yaml`/`frontend/vercel.json` validation, and Chroma reconstruction.
- **Live Render-Style Local E2E (`uvicorn app.main:app` + `smoke_phase7.py`):** Verified frontend `200`, `/api/health` (`ok`), `/api/ready` (`wal`, `373` Chroma chunks), live weather/plan (`Vijayawada`, `30°C`, `3` actions), crop lifecycle save + daily task persistence + strict cross-session isolation (`session_b_has_profile=false`), grounded `en`/`te`/`hi` chat with verified citations, leaf scan + follow-up chat, and male Edge TTS (`16,992` MP3 bytes).
- **Playwright Desktop/Mobile Chromium Regression (`visual_regression.py` + `playwright_p5.py`):** `0` unexpected JS/page errors, `360×800` zero horizontal overflow, swipe navigation verified, baseline MAD (`0..255`): `timeline=0.0`, `recommend=0.0`, `scan=0.0`, `ask=0.01`, `main_360x800=2.04`, `main_390x844=2.72`; live `/api/tts`, `502` fallback, `te`/`hi` switching, and `1/1` URL cleanup verified.
- **Frontend Hash Lock & JS Check:** `9/9` SHA-256 hashes match [`docs/FRONTEND_LOCK.md`](FRONTEND_LOCK.md) (`index.html`, `style.css`, `assets/*`, `script.js`, `ui.js` unmodified); `node --check` passed.
- **Blocked / Pending Cloud & Physical Device Checks:** Live Vercel/Render URL deployment, Render Persistent Disk restart persistence test, live `edge-tts` egress from Render, Paid Tier Gemini billing / Groq ZDR dashboard toggles, and physical Android/iOS device camera/mic testing are **not executed yet** because cloud services were intentionally not provisioned without user deployment approval.

## My Crop & Bell Notifications Update (`feature-updates`)
- **Database & Backend:** Added migrations `003_multi_plot_and_notifications.sql` and `004_tasks_per_crop_profile.sql` (per-plot independent daily tasks via `profile_scope_id`, `stage_key` stage-change reset, CRLF migration checksum normalization in `backend/db/migrations.py`), crop-specific daily tasks + 17-crop lifecycle estimates without task-completion `%` inflation, `GET/DELETE /api/crops`, `POST /api/crops/{id}/activate`, `GET/POST /api/notifications(/read)` (localized crop/stage suggestions, reminders, weather cautions with stale pruning), and `Cache-Control: no-store, must-revalidate` for static HTML/JS/CSS in `backend/security.py`.
- **Frontend (`frontend/api.js` only):** Real empty setup state (`Add your crop`), `.glass-sheet` crop/plot editor with `+ Add 2nd crop`, `×` plot delete, local date handling, full days card trigger, capture-phase task toggling isolated from `ui.js` stale state, and Bell alert drawer sync.
- **Verification:** `venv\Scripts\python.exe -m pytest -q` (`45 passed, 2 warnings`), `node --check frontend/api.js` (exit `0`), `8/8` protected SHA-256 hashes verified against `docs/FRONTEND_LOCK.md`, and live Chrome checks confirmed per-plot task persistence, pure duration ring, and Telugu/English Bell alerts (`0` JS errors).

## Exact Next Task
- Deploy `frontend/` on Vercel and `backend/` via `render.yaml` on Render (replacing `https://agriveda-backend.onrender.com` in `frontend/vercel.json` with your live Render URL and setting secrets in Render), then run live smoke checks against the hosted HTTPS URLs.
