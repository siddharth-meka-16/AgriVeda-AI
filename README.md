# AgriVeda

**AgriVeda** is a mobile-first, multilingual (English, తెలుగు, हिन्दी) GenAI agricultural companion designed for smallholder farmers on Android and iOS phones.

## Current Status (`backend-design` branch)
- **Phase 0 Complete:** Deep codebase audit, protected UI lock (`SHA-256` hashes + mobile baseline screenshots + fixtures), and full architectural documentation.
- **Frontend:** Finalized and locked in [`frontend/`](frontend/). Currently operates in graceful static preview mode when `/api/health` is absent, while preserving full live API wiring in [`frontend/api.js`](frontend/api.js).
- **Backend:** Next phases will build the Python FastAPI + SQLite + Embedded ChromaDB + Gemini/Groq/Open-Meteo backend on `backend-design`.

## Locked Stack
- **UI:** Vanilla HTML, CSS, JavaScript + Browser Web Speech API (`speechSynthesis`)
- **API:** FastAPI + Uvicorn + Pydantic + Async HTTPX
- **Storage:** SQLite (`sqlite3`/`aiosqlite`) for app state + Embedded `chromadb.PersistentClient` for agricultural RAG
- **Retrieval:** BM25 + Gemini multilingual semantic vectors fused via Reciprocal Rank Fusion (optional FlashRank off initially)
- **Models:** Gemini Flash-Lite (chat & vision), Groq GPT-OSS 20B (text fallback), Groq Whisper Large V3 Turbo + V3 (voice)
- **Weather:** Open-Meteo + OpenStreetMap Nominatim (cached)
- **Hosting:** GitHub, Vercel (optional static edge), Render (FastAPI + Persistent Disk)

## Quick Static Preview (No Backend Yet)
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
