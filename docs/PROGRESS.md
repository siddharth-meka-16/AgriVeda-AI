# PROGRESS.md

## Current Phase
- **Phase:** Phase 4 — GenAI Chat & Multimodal Crop Scan (**Complete**)
- **Branch:** `backend-design` (branched from `main` `5b047d8`)

## Completed Work (Phases 0–4)
1. **Phase 0 Complete (`6548f53`):** Deep audit, baseline screenshots, deterministic fixtures, docs, and locked frontend hashes.
2. **Phase 1 Complete:** FastAPI foundation, `Settings`, SQLite WAL + migrations (`001`), embedded ChromaDB (`embedding_function=None`), anonymous session isolation, `/api/health`, `/api/ready`, `/api/session`.
3. **Phase 2 Complete:** 15 official PPQS + TNAU documents ingested into 373 chunks (`corpus_v1.json`) and indexed in `agriveda_knowledge_gemini_embedding_2_v1` (`373/373` `gemini-embedding-2` vectors), BM25 + RRF (`k=60`), grounding/injection/dosage safety filters, and multilingual `eval_rag`.
4. **Phase 3 Complete:** Async Open-Meteo + cached Nominatim (`Asia/Kolkata`, 15-min/24h caches, `stale_fallback` timestamping), cached 3-card suggestions, crop lifecycle & idempotent task toggles (`002_crop_lifecycle_and_tasks.sql`), and minimal `#Timeline` sync in `frontend/api.js`.
5. **Phase 4 Router, Chat & Crop Scan (`backend/services/ai_router.py`, `chat_service.py`, `scan_service.py`, `routes/chat.py`, `routes/scan.py`):**
   - Verified `gemini-3.5-flash-lite` in live Gemini model catalogue & text/vision smoke test (`200 OK`) AND verified `openai/gpt-oss-20b`, `whisper-large-v3-turbo`, `whisper-large-v3` in live Groq catalogue (`200 OK`) plus live `openai/gpt-oss-20b` fallback routing (`used_fallback: True`).
   - Built deterministic `AIRouter` with bounded retries, clamped `Retry-After`, safety-block non-bypass (`SafetyBlockedError`), per-provider circuit breakers, and zero text-fallback on images.
   - Built 13-step grounded Chat (`POST /api/chat`) supporting `en`/`te`/`hi`, greeting bypass, session conversation history, relevant weather/crop/scan context, strict citation validation, dosage stripping, `<= 4` / `<= 45` word caps, and RAG/unavailable fallbacks.
   - Built multimodal Crop Scan (`POST /api/scan`) with in-memory Pillow EXIF stripping & `<= 1024px` resizing (`413` >5 MB, `400` corrupt/undersized), RAG management enrichment, unclear/non-leaf handling, isolated session Ask-about-photo context, and documented `#scan-confidence-bar` qualitative band vs CSS width behavior without altering locked UI.

## Verification & Test Results (Phase 4)
- `.\venv\Scripts\python.exe -m pytest -v`: verified after final Phase 4 edits (`28 passed, 0 failed`).
- Live Playwright E2E check against `http://127.0.0.1:8000/`: verified `#Ask` greeting/crop chat & `#Scan` image upload -> step -> `"Ask about this photo"` with `0` console/page errors.
- Frontend SHA-256 lock check vs `docs/FRONTEND_LOCK.md`: all 9 files unchanged (`checked_files: 9 mismatches: []`).

## Exact Next Task
- Begin **Phase 5/6 — Voice Transcription (`POST /api/transcribe`)** (once `GROQ_API_KEY` is provided in `.env`) and Final QA/Deployment when requested.
