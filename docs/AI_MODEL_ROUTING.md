# AI_MODEL_ROUTING.md

## 1. Model Allocation Matrix (Step 3 Locked Stack)

| Task | Primary Model | Fallback / Secondary | Output Format | Timeout |
| :--- | :--- | :--- | :--- | :---: |
| **Chat Advisory (`POST /api/chat`)** | Google **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`) | Groq **GPT-OSS 20B** (`openai/gpt-oss-20b`) | Strict JSON (`headline`, `answer`, `used_guide`, `cited_sources`) | `15 s` |
| **Weather Plan Actions (`GET /api/plan`)** | Deterministic rules + optional **Gemini 3.5 Flash-Lite** (cached 15 min) | Localized verified agronomic rules | Strict JSON (`actions[3]`) | `15 s` |
| **Crop/Leaf Vision Scan (`POST /api/scan`)** | Google **Gemini 3.5 Flash-Lite** (multimodal) | Graceful HTTP `502`/`503`/`504` localized error (no text-only guess on images) | Strict JSON (`is_plant`, `is_plant_leaf`, `crop`, `issue_type`, `problem`, `confidence`, `steps`, `not_sure`) | `20 s` |
| **Multilingual Embeddings** | Google **Gemini Embeddings** (`gemini-embedding-2`) | Cached index (`PersistentClient`) + Okapi BM25 fallback | Float vector (`768` dim) | `15 s` |
| **Voice Transcription (`POST /api/transcribe`)** | Groq **Whisper Large V3 Turbo** | Groq **Whisper Large V3** (accuracy fallback) | JSON (`text`, `language`, `segments`) | `15 s` |
| **Text-to-Speech (TTS)** | **Browser Web Speech API** (`window.speechSynthesis`) | Silent text fallback (always readable in chat bubble) | Audio on device | Client |

*(Optional FlashRank reranker stays **disabled** initially via `ENABLE_FLASHRANK=false`.)*

## 2. Routing & Resilience Rules
1. **Config-Driven IDs:** All model identifiers (`GEMINI_FLASH_LITE_MODEL`, `GEMINI_EMBED_MODEL`, `GROQ_FALLBACK_MODEL`, `WHISPER_TURBO_MODEL`, `WHISPER_ACCURACY_MODEL`) live strictly in `backend/config.py` / `.env.example`.
2. **Primary -> Fallback Triggering (`Chat` / `Plan`):**
   - Trigger Groq GPT-OSS 20B automatically if Gemini Flash-Lite raises a rate-limit (`429`), transient `5xx`, timeout within budget, or invalid/unparseable JSON after 1 clean parse retry.
   - Budget total latency under the `15 s` (`REQUEST_TIMEOUT_MS`) route budget (e.g. `8 s` primary budget + `6 s` fallback budget) so `api.js`'s `AbortController` does not prematurely abort before fallback returns.
3. **Speech-to-Text Escalation (`Whisper Turbo` -> `Whisper V3`):**
   - Run **Whisper Large V3 Turbo** first for sub-second latency.
   - Escalate to **Whisper Large V3** if Turbo fails/times out OR returns empty/high `no_speech_prob` / suspiciously fragmented non-empty audio on a valid clip (`>= 2 KB`) before rejecting as unintelligible.
4. **Strict Post-Processing Guardrails:**
   - Validate JSON strictly via helper (`strip fences`, parse JSON object).
   - Enforce word caps (`<= 4` headline, `<= 45` answer, `<= 4` scan problem, `<= 8` per scan step), strip dosages/numbers from ungrounded answers, and verify `selected` UI language wins.
