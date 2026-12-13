# DEPLOYMENT.md

## 1. Vercel Static Frontend Configuration (`frontend/`)
- **Root Directory:** `frontend`
- **Framework Preset:** `Other` (no React/Next/Vite framework, zero build step)
- **Output Directory:** `.` (existing vanilla static frontend root)
- **Config File ([`frontend/vercel.json`](../frontend/vercel.json)):**
  - Proxies `/api/:path*` to the public Render backend URL (`https://<your-render-service>.onrender.com/api/:path*`), keeping session cookies same-origin (`SameSite=Lax`) over HTTPS so camera (`getUserMedia`), microphone (`MediaRecorder`), and geolocation permissions work reliably on Android Chrome & iOS Safari.
  - Attaches strict edge security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy: camera=(self), microphone=(self), geolocation=(self)`).
  - Alternatively, setting `window.AGRIVEDA_API_BASE = "https://<your-render-service>.onrender.com"` at runtime routes `frontend/api.js` directly to Render without modifying any locked UI files (`index.html`, `style.css`, `assets/*`).
  - Zero API keys, server credentials, or database metadata live inside `frontend/`.

## 2. Render Backend Configuration (`render.yaml` + `backend/`)
- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt` (uses [`backend/requirements.txt`](../backend/requirements.txt))
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (single instance, single worker via [`backend/app/main.py`](../backend/app/main.py))
- **Health Check:** `/api/health` (`GET /api/ready` checks SQLite WAL + schema version + ChromaDB status)
- **Blueprint:** [`render.yaml`](../render.yaml) configures `plan: starter`, `python 3.11.9`, and secret environment placeholders (`sync: false` for `GEMINI_API_KEY`, `GROQ_API_KEY`, `ALLOWED_ORIGINS`; `generateValue: true` for `SESSION_SECRET`). Do **NOT** provision multiple workers or multiple independent instances writing to embedded SQLite/Chroma files.

## 3. Persistent Storage vs Ephemeral Free Demo Mode
### Preferred Reliable Deployment (Paid Render Service + `/var/data` Disk)
1. Mount a Render Persistent Disk at `/var/data` (minimum `1–2 GB`).
2. Store operational & knowledge state under:
   - `DATA_DIR=/var/data`
   - `SQLITE_PATH=/var/data/app.sqlite3`
   - `CHROMA_PATH=/var/data/chroma/`
   - `KNOWLEDGE_DIR=/var/data/knowledge/`
3. On startup, FastAPI runs idempotent SQLite schema migrations (`CREATE TABLE IF NOT EXISTS ...`) without overwriting existing user profiles, tasks, or chat logs, syncs bundled `sources_manifest.json` + `corpus_v1.json` non-destructively to `/var/data/knowledge/`, and reconstructs ChromaDB in the background from `corpus_v1.json` if the collection is brand new/empty (`RECONSTRUCT_CHROMA_ON_EMPTY=true`).

### Explicit Free Demonstration Mode (`ALLOW_EPHEMERAL_DEMO=true`)
- Only permitted when explicitly opted in (`ALLOW_EPHEMERAL_DEMO=true`, e.g., `DATA_DIR=/tmp/agriveda_demo`); production refuses missing `/var/data` or relative paths unless this flag is set.
- **Cold Starts & Ephemeral Data Caveats:** Free Render instances spin down on inactivity (~15 min), wipe `/tmp` SQLite user profiles/crops/tasks/chats on every sleep or redeploy, and rely on background Chroma reconstruction from bundled `knowledge/processed/corpus_v1.json` (while BM25 serves immediately from startup). Never promise durable user data in demo mode.

## 4. Measured Runtime Profile & Online Backup/Restore
- **Local Footprint (Python 3.11.9):** Startup `~1,020 ms`, RSS `84.65 MB` -> `116.14 MB` post-Chroma/BM25 (`+31.49 MB`), peak `120.40 MB`, Chroma disk `8.01 MB` (`373` chunks), SQLite `0.152 MB`.
- **Online Backup & Verification (`scripts/backup_data.py`):**
  - Never raw-copy an active SQLite WAL directory.
  - Create consistent online snapshot: `python -m scripts.backup_data backup --dest backups/<stamp>`
  - Verify integrity & restore: `python -m scripts.backup_data restore --src backups/<stamp> --force`
- **External Provider Caveats:** Enable Google Cloud Paid Billing for Gemini (`no training / no human review`) and Groq Console Zero Data Retention (ZDR) for farmer uploads. Outbound `edge-tts` availability from hosted Render remains unverified until live deployment.

## 5. Required Environment Variables
| Variable | Local Default | Production (Render) |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | `production` |
| `ALLOW_EPHEMERAL_DEMO` | `false` | `false` (`true` only for explicit ephemeral demo) |
| `DATA_DIR` / `SQLITE_PATH` / `CHROMA_PATH` / `KNOWLEDGE_DIR` | `backend/data` / `backend/data/agriveda.db` / `backend/data/chroma` / `knowledge` | `/var/data` / `/var/data/app.sqlite3` / `/var/data/chroma` / `/var/data/knowledge` |
| `RECONSTRUCT_CHROMA_ON_EMPTY` / `TRUST_PROXY_HEADERS` | `true` / `false` | `true` / `true` |
| `SERVE_STATIC_FRONTEND` | `true` | `false` (served via Vercel `frontend/`) |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | *(in `.env`, gitignored)* | Render secret env vars |
| `SESSION_SECRET` | *(dev placeholder in local `.env`)* | Generated strong random 32+ char secret |
| `ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Exact `https://<your-vercel-app>.vercel.app` |
| `GEMINI_FLASH_LITE_MODEL` / `GEMINI_VISION_MODEL` | `gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` |
| `GEMINI_EMBED_MODEL` / `GEMINI_EMBED_DIM` | `gemini-embedding-2` / `768` | `gemini-embedding-2` / `768` |
| `GROQ_FALLBACK_MODEL` / `WHISPER_TURBO_MODEL` / `WHISPER_ACCURACY_MODEL` | `openai/gpt-oss-20b` / `whisper-large-v3-turbo` / `whisper-large-v3` | Same via env |
| `TTS_VOICE_EN` / `_TE` / `_HI` | `en-IN-PrabhatNeural` / `te-IN-MohanNeural` / `hi-IN-MadhurNeural` | Same via env |
| `WEATHER_CACHE_TTL_SECONDS` / `RATE_LIMIT_REQUESTS` | `900` / `60` | Env vars |
