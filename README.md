# AgriVeda

**AgriVeda** is a mobile-first, multilingual (English, తెలుగు, हिन्दी) GenAI agricultural companion designed for smallholder farmers on Android and iOS phones.

## Current Status (`backend-design` branch — Phases 0–7 Ready)
- **Phases 0–6 Complete Locally:** Locked vanilla mobile frontend ([`frontend/`](frontend/)), FastAPI backend (`backend/`), SQLite WAL + idempotent migrations, embedded ChromaDB + BM25 RRF RAG (`373` official chunks & live vectors), Open-Meteo weather + Nominatim geocoding, deterministic crop lifecycle & daily tasks, Gemini `gemini-3.5-flash-lite` + Groq `openai/gpt-oss-20b` chat & Pillow leaf scan, Groq Whisper STT, allowlisted male Edge TTS + verified-male browser `speechSynthesis` fallback, Phase 6 request deadlines/deduplication/security hardening, and online SQLite+Chroma backup/restore ([`scripts/backup_data.py`](scripts/backup_data.py)).
- **Phase 7 Deployment Config Ready:** Added [`frontend/vercel.json`](frontend/vercel.json) (static `frontend/` root, security + `Permissions-Policy` headers, `/api/:path*` proxy rewrite), [`render.yaml`](render.yaml) (single-worker Python 3.11.9 service with `/var/data` Persistent Disk), [`backend/app/main.py`](backend/app/main.py) (`uvicorn app.main:app`), [`backend/requirements.txt`](backend/requirements.txt), and startup knowledge reconstruction ([`backend/services/knowledge_bootstrap.py`](backend/services/knowledge_bootstrap.py)). Hosting provisioning on Vercel & Render remains unexecuted until deployed.

## Local Backend Execution
```powershell
# 1. Create virtual environment (Python 3.11+ / tested on 3.11.9) and install dependencies
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Configure local environment variables
Copy-Item .env.example .env

# 3. Apply SQLite migrations (stored in backend/data/agriveda.db)
.\venv\Scripts\python.exe -m backend.db.migrate

# 4. Run full automated suite (42/42 passing)
.\venv\Scripts\python.exe -m pytest -v

# 5. Start the FastAPI server using the Render backend/ entrypoint
Set-Location backend
..\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```
Open `http://localhost:8000/` and check `http://localhost:8000/api/health` and `http://localhost:8000/api/ready`.

## Locked Stack
- **UI:** Vanilla HTML, CSS, JavaScript + Browser Web Speech API (`speechSynthesis`)
- **API:** FastAPI + Uvicorn + Pydantic + Async HTTPX
- **Storage:** SQLite (`sqlite3`/`aiosqlite`) for app state + Embedded `chromadb.PersistentClient` for agricultural RAG
- **Retrieval:** BM25 + Gemini multilingual semantic vectors fused via Reciprocal Rank Fusion (optional FlashRank off initially)
- **Models:** Gemini Flash-Lite (chat & vision), Groq GPT-OSS 20B (text fallback), Groq Whisper Large V3 Turbo + V3 (voice)
- **Weather:** Open-Meteo + OpenStreetMap Nominatim (cached)
- **Hosting:** GitHub, Vercel (optional static edge), Render (FastAPI + Persistent Disk)

## Quick Static Preview (Frontend Only)
```powershell
python -m http.server 8000 --directory frontend
```
Open `http://localhost:8000/` (or test in phone device mode `390×844` / `360×800`).

## Documentation Index
- Rules & Guardrails: [`AGENTS.md`](AGENTS.md)
- Frontend Protection & Hashes: [`docs/FRONTEND_LOCK.md`](docs/FRONTEND_LOCK.md)
- Verified Feature Audit: [`docs/FEATURE_INVENTORY.md`](docs/FEATURE_INVENTORY.md)
- Exact API Contracts: [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md)
- Architecture & Stack: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/TECH_STACK.md`](docs/TECH_STACK.md)
- Data & AI Pipelines: [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md), [`docs/RAG_PIPELINE.md`](docs/RAG_PIPELINE.md), [`docs/AI_MODEL_ROUTING.md`](docs/AI_MODEL_ROUTING.md), [`docs/VOICE_PIPELINE.md`](docs/VOICE_PIPELINE.md)
- Operations & Execution: [`docs/SECURITY_AND_PRIVACY.md`](docs/SECURITY_AND_PRIVACY.md), [`docs/TEST_PLAN.md`](docs/TEST_PLAN.md), [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)
- Planning & Tracking: [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md), [`docs/CHECKLIST.md`](docs/CHECKLIST.md), [`docs/PROGRESS.md`](docs/PROGRESS.md)
