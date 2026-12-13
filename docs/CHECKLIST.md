# CHECKLIST.md

## Phase 0 — Project Audit, Frontend Protection & Documentation
- [x] Deep audit of every file in `frontend/` (`index.html`, `style.css`, `script.js`, `ui.js`, `api.js`, `assets/*`, `README.md`)
- [x] Verify feature-to-function-to-API mapping and placeholder inventory
- [x] Record SHA-256 hashes of all protected UI files and assets (`docs/FRONTEND_LOCK.md`)
- [x] Capture mobile baseline screenshots (`390×844` all 5 screens + `360×800` Main, `0` page errors)
- [x] Create deterministic API fixtures (`docs/fixtures/*.json`)
- [x] Document existing animations and interaction states
- [x] Generate `AGENTS.md`, `README.md`, and all 16 `docs/*.md` files
- [x] Commit Phase 0 checkpoint safely to `backend-design` branch

## Phase 1 — Backend Foundation & SQLite Setup
- [x] Create `.gitignore`, `.env.example`, `requirements.txt`, `requirements-dev.txt` (pinned for Python 3.11.9, excluding heavyweight/forbidden packages)
- [x] Create `backend/config.py` (`pydantic-settings` for all model names, timeouts, limits, persistent storage validation)
- [x] Implement `backend/db/` (`001_initial.sql`, `migrations.py`, `migrate.py`, `sqlite.py`) with WAL, FKs, busy timeout, short transactions, and session-scoped parameterized repository helpers
- [x] Implement `backend/services/chroma_service.py` (embedded `PersistentClient`, `embedding_function=None`, versioned metadata, zero fabricated data)
- [x] Implement `backend/adapters/gemini.py`, `backend/adapters/groq.py`, and `backend/security.py` (anonymous sessions, sanitized logs, size bounds, rate limiter)
- [x] Implement `backend/routes/health.py` and `backend/main.py` with `GET /api/health`, `GET /api/ready`, `GET /api/session`, static `frontend/` mount, and exact-origin CORS
- [x] Write and verify Phase 1 unit & integration tests (`pytest` — 12/12 passing)

## Phase 2 — Agricultural Knowledge Base & Hybrid RAG (`ChromaDB + BM25 + RRF`)
- [x] Curate traceable manifest [`knowledge/sources_manifest.json`](../knowledge/sources_manifest.json) (15 official PPQS + TNAU Agritech sources across tomato, paddy, chilli, cotton, maize, groundnut, irrigation & nutrients, plus explicit record of missing/404 sources)
- [x] Implement idempotent offline ingestion [`scripts/ingest_knowledge.py`](../scripts/ingest_knowledge.py) (~400-token chunks, 60-token overlap, NFC normalization, deduplication, deterministic chunk IDs, BM25 corpus preparation -> 373 chunks)
- [x] Enforce model-bound ChromaDB collections (`gemini-embedding-2` default, `embedding_function=None`, refuses switching models inside an existing collection)
- [x] Implement runtime multilingual RAG (`backend/services/rag_text.py`, `bm25.py`, `grounding.py`, `rag_service.py`) with `RRF (k=60)`, `ENABLE_FLASHRANK=false`, prompt-injection scrubbing, citation validation, dosage safety stripping, and BM25 fallback
- [x] Create multilingual 12-category eval fixture & harness (`tests/fixtures/rag_eval_set.json`, `scripts/eval_rag.py`) reporting actual measured BM25 & safety metrics (and honest `NOT_EXECUTED` status for live dense embeddings without `GEMINI_API_KEY`)
- [x] Run live dense embedding indexing (`python -m scripts.ingest_knowledge`) and live Hybrid vs Dense comparison benchmark once `GEMINI_API_KEY` is configured in `.env` (`373/373` vectors indexed in `agriveda_knowledge_gemini_embedding_2_v1`)

## Phase 3 — Home & My Crop Backend (`GET /api/plan`, `GET /api/timeline`, `POST /api/crop`, `POST /api/tasks/toggle`)
- [x] Implement async Open-Meteo weather service + WMO localization (`Asia/Kolkata`, consistent units, 15-min SQLite cache, timestamped `stale_fallback` during provider outages, zero fabricated data)
- [x] Implement compliant Nominatim reverse geocoding (`1 req/s` fairness lock, 24h SQLite cache, custom `User-Agent`, `"Vijayawada"` fallback when GPS omitted/denied, coordinates-only fallback on outage)
- [x] Implement cached AI farming suggestion service (weather + crop/stage context + Phase 2 verified guidance + deterministic rules + optional Gemini phrasing cached 15 min)
- [x] Implement deterministic crop lifecycle (`backend/services/crop_lifecycle.py`), SQLite migration `002`, daily task generation with unique `(session_id, task_date, task_key)` constraints, `Asia/Kolkata` date rollover, and honest `has_profile=false` limit
- [x] Add minimal non-visual `#Timeline` SQLite sync in `frontend/api.js` preserving strictly locked `index.html`, `style.css`, `ui.js`, `script.js`, and `assets/*`
- [x] Write Phase 3 unit & integration tests + Playwright E2E browser verification (`pytest` + live browser check)

## Phase 4 — GenAI Chatbot & Multimodal Crop Scan (`POST /api/chat`, `POST /api/scan`)
- [x] Validate primary Gemini model (`gemini-3.5-flash-lite`) via live provider catalogue & smoke test (`text` + `vision`), with configurable Settings and Groq `openai/gpt-oss-20b` fallback
- [x] Implement deterministic `AIRouter` (`backend/services/ai_router.py`) with bounded retries, clamped `Retry-After` handling, safety-block non-bypass, per-provider circuit breakers, and zero text-fallback on images
- [x] Implement 13-step grounded Chat pipeline (`backend/services/chat_service.py`, `backend/routes/chat.py`) with greeting bypass, `en`/`te`/`hi` preservation, session conversation history, relevant weather/crop/scan context, strict citation check, dosage stripping, and SQLite persistence
- [x] Implement multimodal Crop Scan (`backend/services/scan_service.py`, `backend/routes/scan.py`) with Pillow in-memory EXIF stripping & `<= 1024px` resize, `<= 5 MB` (`413`), corrupt/tiny image rejection (`400`), RAG enrichment, unclear/non-leaf handling, isolated session Ask-about-photo context, and zero raw photo persistence
- [x] Document qualitative vs bar-width confidence indicator limitation without modifying locked UI
- [x] Write Phase 4 unit/integration tests + live Playwright E2E browser test (`#Ask` + `#Scan`)

## Phase 6 — Voice Transcription (`POST /api/transcribe`)
- [ ] Implement `<= 5 MB` in-memory audio validation
- [ ] Wire Groq Whisper Large V3 Turbo primary + Whisper Large V3 accuracy fallback (with language hint + agri prompt)
- [ ] Filter Whisper hallucinations/gibberish -> `400` `"I didn't catch that, please try again"`
- [ ] Write Phase 6 unit & integration tests

## Phase 7 — Final QA, E2E Verification & Deployment Config
- [ ] Review & decide on optional endpoints (`/api/recommend`, `/api/timeline`, `/api/alerts`) without modifying locked UI
- [ ] Add `vercel.json` proxy config & Render deployment spec (Persistent Disk `/var/data`)
- [ ] Verify SHA-256 hashes in `docs/FRONTEND_LOCK.md` match 100%
- [ ] Run full `pytest` + Playwright E2E regression against live FastAPI + `docs/fixtures/`
