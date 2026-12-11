# IMPLEMENTATION_PLAN.md

Phased backend execution plan on branch `backend-design`. **Frontend visual files stay untouched throughout all phases.**

## Phase 0 — Audit, Lock & Documentation *(Current — Complete)*
- Full file/feature audit, SHA-256 lock hashes, Playwright mobile baseline screenshots + fixtures, `AGENTS.md`, `README.md`, and 16 `docs/*.md` blueprints.

## Phase 1 — Backend Foundation, Config & SQLite Core
- Create `backend/` package (`config.py`, `main.py`, `db/sqlite.py`), `.env.example`, `.gitignore`, `requirements.txt`.
- Initialize SQLite WAL schema (`land_profiles`, `crop_timelines`, `daily_tasks`, `chat_messages`, `scan_logs`, `weather_plan_cache`, `geocode_cache`, `notifications`).
- Implement `GET /api/health`, CORS, sliding-window rate limiter, and localized error registry (`en`/`te`/`hi`).

## Phase 2 — Weather & AI Plan (`GET /api/plan`)
- Implement async Open-Meteo current/hourly weather fetcher + WMO condition mapping.
- Implement Nominatim `"City, District"` reverse geocoding with `1 req/s` lock, custom `User-Agent`, 24h SQLite/memory cache, and `"Vijayawada"` fallback.
- Generate 3 localized field actions using Gemini Flash-Lite (Groq GPT-OSS 20B fallback), cached 10 min per `(lat, lon, fallback, language)`.

## Phase 3 — Knowledge Corpus & Hybrid RAG (`BM25 + ChromaDB + RRF`)
- Build curated agricultural knowledge guides (`knowledge/`: tomato, paddy, chilli, cotton, soil/water/spraying).
- Implement `.md`/`.txt`/`.pdf` chunker (`450–500` tokens, `80` overlap) + hash manifest incremental ingestion into embedded `chromadb.PersistentClient` (`gemini-embedding-001`).
- Implement BM25 lexical index + Reciprocal Rank Fusion (`RRF`) retriever + config-gated `ENABLE_FLASHRANK=false`.
- Create multilingual `eval_rag.py` test suite (`en`/`te`/`hi`).

## Phase 4 — Ask Chatbot & Model Routing (`POST /api/chat`)
- Implement greeting/small-talk fast path vs grounded farming RAG pipeline.
- Primary Gemini Flash-Lite -> fallback Groq GPT-OSS 20B under `15 s` route budget.
- Enforce `<= 4` word headline, `<= 45` word answer, zero dosages/fabricated numbers, `Source: <friendly name>` only when retrieved chunk matches topic, localized officer fallback, and SQLite message logging.

## Phase 5 — Vision Crop Scan (`POST /api/scan`)
- In-memory Pillow validation (`<= 5 MB`, EXIF stripped, `<= 1024px`).
- Gemini Flash-Lite structured vision diagnosis (`is_plant`, `crop`, `issue_type`, `problem`, `confidence`, `steps`, `not_sure`) under `20 s` timeout, logging metadata (no raw images) to SQLite.

## Phase 6 — Voice Transcription (`POST /api/transcribe`)
- In-memory `<= 5 MB` audio validation -> Groq Whisper Large V3 Turbo (w/ language hint + agri vocabulary prompt) -> Whisper Large V3 accuracy fallback -> hallucination/gibberish filter.

## Phase 7 — Secondary Endpoints (Optional/Conflict-Reviewed) & Production QA
- Review whether to connect `#Recommend` (`/api/recommend`), `#Timeline` (`/api/timeline`, `/api/tasks/toggle`), and `Notifications` (`/api/alerts`) cleanly without changing protected UI.
- Configure `vercel.json` / `render.yaml` (Persistent Disk `/var/data`), run full `pytest`, SHA-256 lock verification, and Playwright E2E regression before merging `backend-design` -> `main`.
