# PROGRESS.md

## Current Phase
- **Phase:** Phase 0 — Project Analysis, Documentation & Frontend Protection (**Complete**)
- **Branch:** `backend-design` (branched from `main` `5b047d8`)

## Completed Work
1. Audited every file in `frontend/` (`index.html`, `style.css`, `script.js`, `ui.js`, `api.js`, `README.md`, `assets/*`).
2. Mapped every UI control and interaction to its backing JS handler and target API contract (`docs/FEATURE_INVENTORY.md`, `docs/API_CONTRACT.md`).
3. Recorded baseline `SHA-256` hashes for all 9 frontend files (`docs/FRONTEND_LOCK.md`).
4. Captured 6 baseline mobile screenshots (`main_390x844.png`, `main_360x800.png`, `timeline_390x844.png`, `recommend_390x844.png`, `scan_390x844.png`, `ask_390x844.png`) using headless Chrome (`Playwright 1.65.3`) with `0` page errors (`Page errors: []`), and visually verified screenshots.
5. Created 5 deterministic JSON fixtures in `docs/fixtures/` for frontend regression testing.
6. Authored `AGENTS.md`, `README.md`, and all 16 architecture/pipeline/planning markdown files in `docs/`.

## Verification & Test Results (Phase 0)
- `Get-FileHash -Algorithm SHA256` computed cleanly for all 9 files in `frontend/`.
- Playwright + headless Chrome (`C:/Program Files/Google/Chrome/Application/chrome.exe`) rendered all 5 screens cleanly at `390×844` and `#Main` at `360×800` with `Page errors: []` and HTTP `200` for all frontend HTML/CSS/JS/image assets (expected `404` on `/api/plan` in static preview mode).

## Key Integration Conflicts & Architectural Findings
1. **Unbacked UI Features (`Recommend`, `Timeline`, `Notifications`):** These 3 features work interactively today using hardcoded data in `frontend/ui.js` (`CROP_SETS`, `ALERTS`) and `localStorage` (`agriveda.land`, `agriveda.tasks`), with zero API calls in `frontend/api.js`. Connecting them to SQLite/API in Phase 7 will require adding non-visual `fetch()` wiring in `api.js`/`ui.js` while leaving `index.html`, `style.css`, and `assets/` untouched.
2. **Gemini vs Groq Routing Inversion From Earlier Prototype:** Earlier removed backend used Groq `gpt-oss-120b` primary for chat/plan; per Phase 0 Step 3, new backend will use **Gemini Flash-Lite** as primary for both Chat and Vision Scan, and **Groq GPT-OSS 20B** as text fallback, plus **Whisper Large V3 Turbo** primary -> **Whisper Large V3** accuracy fallback.
3. **Ephemeral vs Persistent Storage on Render:** SQLite (`agriveda.db`) and embedded ChromaDB (`PersistentClient`) require a mounted Render Persistent Disk (`/var/data`), plus single-worker Uvicorn (`--workers 1`) to avoid SQLite/Chroma lock contention.
4. **Mobile Voice Testing Origin:** `getUserMedia` / `MediaRecorder` require `localhost` (`adb reverse`) or HTTPS (Vercel/Render); plain LAN HTTP URLs disable browser mic capture.

## Exact Next Task
- Start **Phase 1**: Set up `.gitignore`, `.env.example`, `requirements.txt`, `backend/config.py`, `backend/db/sqlite.py`, `backend/main.py` (`GET /api/health` + rate limiter + static `frontend/` mount), and Phase 1 `pytest` tests — only after user approves starting Phase 1.
