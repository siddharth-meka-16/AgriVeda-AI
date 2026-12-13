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

## Phase 5 — Multilingual Voice Assistant (`POST /api/transcribe` + `POST /api/tts`)
- [x] Install and pin `edge-tts==7.4.2` in `requirements.txt` and configure allowlisted male Indian voices (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`)
- [x] Implement in-memory `STTService` (`backend/services/stt.py`, `POST /api/transcribe`) with `<= 5 MB` (`413`), duration (`<= 35s`) & MIME checks, Groq Whisper Large V3 Turbo primary + Whisper Large V3 accuracy retry ONCE, and hallucination filtering
- [x] Implement `EdgeTTSService` (`backend/services/tts.py` + `backend/app/services/tts.py`, `POST /api/tts`) with strict `en`/`te`/`hi` allowlist, Markdown cleanup preserving numbers/warnings, `<= 2500` char limit, semaphore concurrency, complete in-memory MP3 synthesis -> chunked `StreamingResponse` (`audio/mpeg`, `no-store`)
- [x] Upgrade `frontend/api.js` non-visually to consume `POST /api/tts` Blob + object URL cleanup into existing player controls, with strict-locale `window.speechSynthesis` fallback and `SpeechRecognition` fallback on STT `5xx`
- [x] Write Phase 5 unit/integration tests + live English/Telugu/Hindi STT/TTS smoke tests + Playwright E2E browser check
- [ ] Smoke-test live `edge-tts` outbound connectivity from deployed Render container once hosted (`Render` not yet deployed)

## Phase 6 — Production Hardening & Quality Audit
- [x] Enforce single overall request deadlines (`RequestDeadline`), HTTP-date + numeric `Retry-After` parsing, bounded exponential backoff with jitter, and concurrency semaphores (`llm`, `scan`, `stt`, `tts`)
- [x] Add singleflight/double-tap deduplication (`InFlightDeduplicator`) and pooled lifespan `httpx.AsyncClient` cleanup
- [x] Harden stream-bounded body limits (`413` on chunked floods), Pillow `MAX_IMAGE_PIXELS` guard, XML `<evidence_doc>` delimiter escaping, multi-scope rate limiting (IP + session + global), security headers, and expanded secret/coordinate log scrubbing
- [x] Review Gemini & Groq uploaded audio/image data-handling terms (`docs/SECURITY_AND_PRIVACY.md`) and add SQLite data-retention pruning (`purge_retention_data`)
- [x] Implement consistent SQLite online `backup()` + ChromaDB snapshot/restore verification (`scripts/backup_data.py`)
- [x] Profile cold startup, RSS memory, ChromaDB disk/RAM delta, BM25 & concurrent ASGI load (`1,020 ms` startup, `120.4 MB` peak RSS)
- [x] Run full `pytest` (`39/39` passed), live Hybrid RAG eval (`1.0` Recall@5 / `1.0` MRR@10), SHA-256 lock (`9/9`), and Playwright visual/mobile regression (`0.0–2.72` MAD vs `docs/baseline_screenshots/`)

## Phase 7 — Final Deployment & End-to-End Verification
- [x] Configure static Vercel frontend deployment (`frontend/vercel.json`, Root `frontend`, Preset `Other`, security + `Permissions-Policy` headers, `/api/:path*` proxy rewrite, configurable `AGRIVEDA_API_BASE` in `frontend/api.js`)
- [x] Create Render backend entrypoint & blueprint (`render.yaml`, `backend/requirements.txt`, `backend/app/main.py` for `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, `/api/health` probe)
- [x] Implement `/var/data` Persistent Disk paths (`/var/data/app.sqlite3`, `/var/data/chroma/`, `/var/data/knowledge/`) + non-destructive knowledge artifact sync & empty Chroma reconstruction (`backend/services/knowledge_bootstrap.py`) and complete `.env.example`
- [x] Verify SHA-256 hashes in `docs/FRONTEND_LOCK.md` (`9/9` matched, `0` mismatches on strictly locked files)
- [x] Run full `pytest` (`42/42` passed), live local `smoke_phase7.py` against `uvicorn app.main:app`, and Playwright visual/voice regression (`visual_regression.py` + `playwright_p5.py`)
- [ ] Execute live smoke checks on hosted Vercel + Render production URLs (`https://...`) & physical Android/iOS devices after cloud provisioning (unexecuted locally — requires Render/Vercel account deploy)
