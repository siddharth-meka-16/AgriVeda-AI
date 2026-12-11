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
- [ ] Create `.gitignore`, `.env.example`, `requirements.txt` (pinned, excluding heavyweight/forbidden packages)
- [ ] Create `backend/config.py` (`pydantic-settings` for all model names, timeouts, limits, paths)
- [ ] Implement `backend/db/sqlite.py` WAL initialization and parameterized repository helpers
- [ ] Implement `backend/main.py` with `GET /api/health`, static `frontend/` mount, CORS, rate limiter
- [ ] Write Phase 1 unit tests (`pytest`)

## Phase 2 — Weather & AI Plan (`GET /api/plan`)
- [ ] Implement async Open-Meteo weather service + WMO code localization
- [ ] Implement Nominatim reverse geocoding (`1 req/s`, 24h SQLite/memory cache, custom `User-Agent`, `"Vijayawada"` fallback)
- [ ] Implement Gemini Flash-Lite -> Groq GPT-OSS 20B 3-action weather plan generator + 10-min cache
- [ ] Write Phase 2 unit & integration tests (mocked HTTPX + mocked LLMs)

## Phase 3 — Knowledge Guides & Hybrid RAG (`ChromaDB + BM25 + RRF`)
- [ ] Curate `knowledge/` guides (`.md`/`.txt`/`.pdf`) for tomato, paddy, chilli, cotton, soil/irrigation/spraying
- [ ] Implement incremental `scripts/ingest.py` (`450–500` token chunks, `80` overlap, SHA-256 manifest, `gemini-embedding-001`)
- [ ] Implement embedded `chromadb.PersistentClient` + BM25 + Reciprocal Rank Fusion (`RRF`) retriever (`ENABLE_FLASHRANK=false`)
- [ ] Build & pass multilingual RAG eval (`scripts/eval_rag.py` across `en`/`te`/`hi`)

## Phase 4 — Ask Chatbot (`POST /api/chat`)
- [ ] Implement greeting/small-talk classification bypass
- [ ] Wire Hybrid RAG -> Gemini Flash-Lite primary -> Groq GPT-OSS 20B fallback (`15 s` timeout)
- [ ] Enforce `<= 4` headline words, `<= 45` answer words, zero dosages, strict citation validation, localized officer warning
- [ ] Persist non-sensitive chat turns to SQLite `chat_messages`
- [ ] Write Phase 4 unit & integration tests

## Phase 5 — Vision Crop Scan (`POST /api/scan`)
- [ ] Implement Pillow in-memory EXIF strip, `<= 1024px` resize, `<= 5 MB` check (`413`)
- [ ] Wire Gemini Flash-Lite vision JSON prompt (`20 s` timeout)
- [ ] Handle unclear/non-plant photos (`steps = []`, `issue_type = "unclear"`)
- [ ] Persist metadata-only record to SQLite `scan_logs` (never store raw photo bytes)
- [ ] Write Phase 5 unit & integration tests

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
