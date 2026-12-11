# AGENTS.md — AgriVeda Engineering Rules & Guardrails

Permanent instructions for all engineers and coding agents working in this repository.

## 1. Non-Negotiable Frontend Protection Rules
- **UI/UX Is Finalized:** Never redesign any screen, regenerate layouts, replace assets, or migrate away from vanilla HTML/CSS/JS.
- **Locked Files:** Do **NOT** modify:
  - `frontend/index.html`
  - `frontend/style.css`
  - `frontend/assets/*` (`hero-aerial.jpg`, `hero-field.jpg`, `hero-leaf.jpg`)
- **Minimal Integration Files:** `frontend/api.js`, `frontend/script.js`, and `frontend/ui.js` may receive **minimal, non-visual integration edits only** when strictly required to connect a backend endpoint, while preserving all existing function names, event handlers, DOM IDs, translations, and interaction states.
- **Blocker Protocol:** If any backend task appears to require a visual or UX change, **STOP** that change, preserve the UI, and document the conflict in `docs/PROGRESS.md`.
- **SHA-256 Lock Check:** Before committing any backend phase, verify all SHA-256 hashes recorded in `docs/FRONTEND_LOCK.md` remain unchanged.

## 2. Locked Technology Stack
- **Frontend:** Existing vanilla HTML, CSS, JavaScript + Browser Web Speech API (`window.speechSynthesis`).
- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic / `pydantic-settings`, `httpx` (async).
- **Application Database:** SQLite (`sqlite3` / `aiosqlite`).
- **Vector Store & Retrieval:** Embedded `chromadb.PersistentClient`, BM25 lexical scoring, Reciprocal Rank Fusion (`RRF`). Optional `FlashRank` stays **disabled** initially behind a config flag until benchmarked.
- **AI & External Services:**
  - Primary Chat & Vision: Google **Gemini Flash-Lite** (`google-genai`).
  - Text Embeddings: **Gemini multilingual embeddings** (`gemini-embedding-001`).
  - Text Fallback LLM: Groq **GPT-OSS 20B** (`openai/gpt-oss-20b`).
  - Speech-to-Text Primary: Groq **Whisper Large V3 Turbo** (`whisper-large-v3-turbo`).
  - Speech-to-Text Accuracy Fallback: Groq **Whisper Large V3** (`whisper-large-v3`).
  - Weather & Geocoding: **Open-Meteo** + **OpenStreetMap Nominatim** (1 req/s + 24h cache + custom `User-Agent`).
- **Forbidden Stack Choices:** Do **NOT** introduce PostgreSQL, Redis, Celery, LangChain, LangGraph, Sarvam, Ollama servers, heavyweight locally hosted LLMs, React, Next.js, Tailwind, Flutter, or production PyTorch/Transformers dependencies without a documented benchmark proving necessity.

## 3. Data Integrity, Safety & Privacy Constraints
- **No Secrets in Git:** API keys stay exclusively in `.env` (gitignored); document variables only in `.env.example`.
- **Model Names in Config:** Never hardcode AI model strings in route handlers or services; load all model names, thresholds, and timeouts via `Settings`.
- **Agricultural Safety:** Responses must **never** include pesticide or fertiliser dosages, fabricated numbers, or made-up percentages. Ungrounded answers must stay concise, avoid specific numbers, and advise consulting a local agriculture officer in the selected language without mixing languages.
- **No Unverified Citations:** Cite `Source: <friendly name>` only when a retrieved agricultural guide chunk directly covers the user's crop/topic and was used.
- **Stateless Media:** Audio recordings and scanned crop/leaf photos are processed strictly in memory (`max 5 MB`), with image EXIF metadata stripped and images resized (`<= 1024px`) before AI inference; raw media is never persisted unrequested.
- **No Fake Errors or Mocked Live Data:** Never pass off static/sample data as live API data once connected; keep `15 s` (`20 s` for Scan) request timeouts and user-friendly localized error messages.

## 4. Testing & Completion Criteria
- Write deterministic unit and integration tests for every backend route, retrieval threshold, routing fallback, SQLite model, and safety filter using mocked external APIs (`pytest`).
- Run baseline visual/DOM checks against `docs/baseline_screenshots/` and `docs/fixtures/` whenever integrating `frontend/api.js`.
- Update `docs/CHECKLIST.md` and `docs/PROGRESS.md` honestly with exact commands run and observed results after every phase.
- Never perform unrelated refactoring outside the current phase's scope.
