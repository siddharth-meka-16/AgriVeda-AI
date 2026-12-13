# AgriVeda

**AgriVeda** is a mobile-first, multilingual (English, తెలుగు, हिन्दी) GenAI agricultural companion designed for smallholder farmers on Android and iOS phones.

## Current Status (`backend-design` branch)
- **Phase 0 Complete:** Deep codebase audit, protected UI lock (`SHA-256` hashes + mobile baseline screenshots + fixtures), and full architectural documentation.
- **Phase 1 Complete:** Modular monolithic FastAPI backend foundation (`backend/`), Central `Settings` (`backend/config.py`), SQLite WAL + idempotent versioned migrations (`backend/db/`), embedded `chromadb.PersistentClient` (`embedding_function=None`, empty `agriveda_knowledge_v1`), Gemini & Groq async HTTPX adapters, anonymous session isolation, `/api/health`, `/api/ready`, and `/api/session`.
- **Frontend:** Finalized and locked in [`frontend/`](frontend/). Serves at `/` through FastAPI when running locally, while still gracefully supporting static preview mode.

## Local Backend Execution
```powershell
# 1. Create virtual environment (Python 3.11+ / tested on 3.11.9) and install dependencies
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Configure local environment variables
Copy-Item .env.example .env

# 3. Apply SQLite migrations (stored in backend/data/agriveda.db)
.\venv\Scripts\python.exe -m backend.db.migrate

# 4. Run Phase 1 tests
.\venv\Scripts\python.exe -m pytest -v

# 5. Start the FastAPI server (single worker required for SQLite/ChromaDB)
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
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
