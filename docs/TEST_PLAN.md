# TEST_PLAN.md

## 1. Frontend Protection & Visual Regression Checks
Run on every phase before merging or pushing:
1. **SHA-256 Protected File Verification:** Compare `frontend/index.html`, `frontend/style.css`, and `frontend/assets/*` against [`docs/FRONTEND_LOCK.md`](FRONTEND_LOCK.md).
2. **JS & Asset Integrity:**
   - `node --check frontend/script.js`
   - `node --check frontend/ui.js`
   - `node --check frontend/api.js`
   - Verify all `data-i18n` / `data-i18n-ph` keys exist in `ui.js` and all JS-referenced DOM IDs exist in `index.html`.
3. **Playwright Mobile Baseline Visual & Functional Audit:**
   - Capture `390×844` and `360×800` screenshots via headless Chrome against [`docs/baseline_screenshots/`](baseline_screenshots/) using [`docs/fixtures/`](fixtures/).
   - Verify `0` `pageerror` / console errors, single-line `#home-temp`, scrollable `#ask-chat` (`flex: none` bubbles), active `#scan-overlay` during `.scanning`, swipe locked during scan, and full `en`/`te`/`hi` translation switching.

## 2. Backend Unit & Integration Suite (`pytest`)
All external AI/HTTP APIs mocked cleanly for fast deterministic CI runs:
- **Health & Static Serving:** `GET /api/health` returns `{"status": "ok"}` (`application/json`).
- **Chat (`POST /api/chat`):**
  - Greetings/small talk skip RAG & disclaimer, 1-sentence localized reply.
  - Grounded queries cite `Source: <friendly name>` only when `used_guide=true` & chunk retrieved.
  - Off-guide queries (e.g., saffron, tea in red soil, strawberry) cite zero sources, strip specific numbers, refer to local agriculture officer in selected language.
  - Selected language always overrides typed script language.
  - Gemini Flash-Lite -> Groq GPT-OSS 20B fallback verified on Gemini `429`/`502`/timeout/bad JSON.
  - `<= 4` headline words and `<= 45` answer words caps enforced.
- **Vision Scan (`POST /api/scan`):**
  - EXIF stripping & `<= 1024px` resizing verified via Pillow.
  - Issue types (`disease`, `pest`, `nutrient`, `weed`, `healthy`, `unclear`) normalized cleanly.
  - `is_plant=false` / `not_sure=true` returns `steps=[]` and truncated `problem` (`<= 4` words).
  - `20 s` timeout returns HTTP `504` localized error; `> 5 MB` returns `413`.
- **Voice (`POST /api/transcribe` & `POST /api/tts`):**
  - Whisper Large V3 Turbo primary call verified with language hint + agri vocabulary prompt across `en`/`te`/`hi` and code-mixed speech.
  - Whisper Large V3 accuracy retry triggered ONCE on Turbo transient failure / hallucination (`"Thank you for watching."`), rejecting empty/<1KB clips, bad MIME, `>35s` duration (`400`), and `>5 MB` (`413`).
  - Edge TTS tested for exact allowlisted male voices (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`), valid `audio/mpeg` + `no-store` headers, empty/oversized (`>2500` chars)/unsupported language rejection (`400`), concurrency semaphore, timeout (`504`), `NoAudioReceived` (`502`), zero privacy leakage, and browser Web Speech verified-male fallback + object URL revocation.
- **Weather & Plan (`GET /api/plan`):**
  - Nominatim `"City, District"` parsing, `1 req/s` throttling, 24h SQLite/memory cache, and `"Vijayawada"` fallback.
  - Open-Meteo current/hourly rain parsing + 10-min cache per `(lat, lon, fallback, language)`.
- **Hybrid RAG Pipeline:**
  - Incremental `.md`/`.txt`/`.pdf` ingestion hash check (rebuild only on diff).
  - Dense ChromaDB + BM25 + RRF fusion ranking tests across English, Telugu, and Hindi queries (`>= 9/10` precision on `rag_questions.json`).
- **SQLite Layer & Rate Limiter:**
  - Parameterized CRUD & schema migrations for `land_profiles`, `crop_timelines`, `daily_tasks`, `chat_messages`, `scan_logs`, caches, and alerts; `429` enforcement verified.
