# DEPLOYMENT.md

## 1. Deployment Topology (GitHub + Vercel + Render)
- **Source of Truth:** GitHub repository (`main` / `backend-design` feature branch).
- **Backend API & Knowledge Store (`Render`):** Python FastAPI + Uvicorn web service.
- **Frontend Delivery (`Vercel` or Render unified origin):**
  - *Option A (Split Vercel + Render):* Vercel serves static `frontend/` with CDN caching & HTTPS; `frontend/api.js` targets the Render backend URL (or Vercel `rewrites` proxy `/api/:path*` -> `https://<render-app>.onrender.com/api/:path*`, keeping same-origin requests in `frontend/api.js` without modifying `/api/...` paths!).
  - *Option B (Single Render Origin):* FastAPI serves both `/api/*` and static `frontend/` under one HTTPS Render URL.
  - **Recommended:** **Vercel `rewrites` proxying `/api/:path*` to Render** gives edge CDN speed for `frontend/`, HTTPS for mobile `getUserMedia` + `geolocation`, **and zero URL changes inside locked `frontend/` files**.

## 2. Render Ephemeral Filesystem & Persistent Disk Requirements
**CRITICAL LIMITATION:** Render web services run on an **ephemeral container filesystem**. Any files written to `./data/agriveda.db` or `./data/index/` inside the container root are **wiped on every deploy, restart, or sleep cycle**.

Therefore, on Render:
1. **Mount a Render Persistent Disk** (e.g., mount path `/var/data`, minimum 1 GB).
2. Configure environment paths to write exclusively inside the persistent mount:
   - `SQLITE_DB_PATH=/var/data/agriveda.db`
   - `RAG_INDEX_DIR=/var/data/chroma`
3. **Startup Index Resilience:** On startup, FastAPI ensures SQLite schema (`CREATE TABLE IF NOT EXISTS ...`) and checks `RAG_INDEX_DIR`. If the Persistent Disk is brand new/empty, `ensure_index_on_startup()` automatically ingests `knowledge/` into `/var/data/chroma` and builds the BM25 index before serving traffic (or exposes readiness cleanly).
4. **Cold Starts & Workers:** Run a single Uvicorn worker (`--workers 1`) on starter Render instances so in-memory rate limits, SQLite WAL locks, and embedded `chromadb.PersistentClient` do not contend across multiple processes.

## 3. Environment Variables Checklist
| Variable | Local Default | Production (Render) |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(from `.env`)* | Secret env var |
| `GROQ_API_KEY` | *(from `.env`)* | Secret env var |
| `GEMINI_FLASH_LITE_MODEL` | `gemini-2.5-flash-lite` (or configured Flash-Lite ID) | Env var |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Env var |
| `GROQ_FALLBACK_MODEL` | `openai/gpt-oss-20b` | Env var |
| `WHISPER_TURBO_MODEL` | `whisper-large-v3-turbo` | Env var |
| `WHISPER_ACCURACY_MODEL` | `whisper-large-v3` | Env var |
| `SQLITE_DB_PATH` | `data/agriveda.db` | `/var/data/agriveda.db` |
| `RAG_INDEX_DIR` | `data/chroma` | `/var/data/chroma` |
| `ENABLE_FLASHRANK` | `false` | `false` |
| `ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | `https://<vercel-domain>` |
