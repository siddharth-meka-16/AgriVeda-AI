# ARCHITECTURE.md

## 1. High-Level Architecture
AgriVeda uses a **single lightweight FastAPI service** paired with the locked static mobile frontend (`frontend/`). External AI inference uses managed APIs (**Gemini** and **Groq**); operational state lives in **SQLite**; agricultural reference knowledge lives in **embedded ChromaDB + BM25**.

```text
+-------------------------------------------------------------------+
|                   Farmer Phone Browser (HTTPS)                    |
|  frontend/index.html + style.css + script.js + ui.js + api.js     |
|  - MediaRecorder + Web Audio AnalyserNode (1.5s silence stop)     |
|  - Browser Web Speech API (speechSynthesis TTS)                   |
|  - localStorage (lang, land profile, task toggles)                |
+---------------------------------+---------------------------------+
                                  | JSON / Multipart (REST)
                                  v
+-------------------------------------------------------------------+
|                  FastAPI + Uvicorn Application                    |
|  Routes: /api/health, /api/plan, /api/chat, /api/transcribe,      |
|          /api/scan (+ future /api/recommend, /api/timeline)       |
|  Middleware: Rate Limiter, Timeout Guards (15s / 20s), CORS       |
+----+--------------------+---------------------+-------------------+
     |                    |                     |
     v                    v                     v
+-----------+   +-------------------+   +---------------------------+
|  SQLite   |   |  Hybrid RAG Core  |   | External Managed Services |
| (App Data)|   | Chroma Persistent |   | - Gemini Flash-Lite       |
| - Users/  |   | + BM25 + RRF      |   |   (Chat + Vision)         |
|   Land    |   | + Gemini Embed    |   | - Gemini Embeddings       |
| - Tasks   |   | (FlashRank OFF)   |   | - Groq GPT-OSS 20B        |
| - History |   +-------------------+   |   (Text/Plan Fallback)    |
| - Caches  |                           | - Groq Whisper Turbo / V3 |
+-----------+                           | - Open-Meteo & Nominatim  |
                                        +---------------------------+
```

## 2. Core Request Flows
1. **Home Weather & Plan (`GET /api/plan`):**
   - Checks SQLite/in-memory cache keyed by `(lat_round, lon_round, is_fallback, language)`.
   - Reverse-geocodes via Nominatim (`1 req/s` rate limit, 24h cache, `"Vijayawada"` fallback), fetches Open-Meteo current & hourly precipitation data, generates 3 concise localized field actions via Gemini Flash-Lite (with Groq GPT-OSS 20B fallback).
2. **Ask Chat (`POST /api/chat`):**
   - Classifies greeting/small talk vs farming query.
   - Runs Hybrid RAG (`ChromaDB` multilingual dense vectors + `BM25` lexical search fused via `RRF`).
   - Synthesizes a <= 4-word headline and <= 45-word answer strictly in the selected language via Gemini Flash-Lite (Groq GPT-OSS 20B fallback), enforcing no-dosage and citation guardrails, and logging sanitized turn metadata to SQLite.
3. **Voice Ask (`POST /api/transcribe` -> `POST /api/chat`):**
   - Audio blob (`<= 5 MB`) validated in memory -> Groq `whisper-large-v3-turbo` (fallback to `whisper-large-v3` on low confidence/error) -> hallucination/gibberish filter -> returns transcript & detected language -> client chains to `POST /api/chat` and auto-speaks via browser `speechSynthesis`.
4. **Crop Scan (`POST /api/scan`):**
   - Image upload (`<= 5 MB`) decoded via Pillow in memory, EXIF stripped, resized `<= 1024px` -> Gemini Flash-Lite multimodal prompt -> returns structured plant check, crop, `issue_type`, `problem` (<= 4 words), `confidence`, and `steps` (<= 8 words each, empty if unclear/non-plant).
