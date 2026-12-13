# VOICE_PIPELINE.md

## 1. End-to-End Voice Architecture (STT + TTS + Fallbacks)

AgriVeda separates Speech-to-Text (`POST /api/transcribe`), server-side Speech Synthesis (`POST /api/tts`), and client browser fallbacks:

| Capability | Primary Provider | Fallback / Retry | Important Distinction |
| :--- | :--- | :--- | :--- |
| **Speech-to-Text (STT)** | Groq **Whisper Large V3 Turbo** (`whisper-large-v3-turbo`) | Accuracy retry ONCE with Groq **Whisper Large V3** (`whisper-large-v3`) on empty/unclear/transient error; optional browser `SpeechRecognition` on Groq outage | Two Groq models share the same provider and are NOT independent outage fallbacks |
| **Text-to-Speech (TTS)** | **Microsoft Edge TTS** (`edge-tts==7.4.2`) via FastAPI `POST /api/tts` | Browser Web Speech API (`window.speechSynthesis` strict locale matching `en-IN`/`te-IN`/`hi-IN`) | `edge-tts` is a best-effort community package, not a guaranteed SLA Microsoft Azure API |

### Fixed Allowlisted Male Indian Edge TTS Voices
Configured in `backend/config.py` and restricted by `TTS_ALLOWED_VOICES`:
- **English (`en`):** `en-IN-PrabhatNeural` (`Male`)
- **Telugu (`te`):** `te-IN-MohanNeural` (`Male`)
- **Hindi (`hi`):** `hi-IN-MadhurNeural` (`Male`)

---

## 2. Speech-to-Text Flow (`POST /api/transcribe`)
1. Farmer taps `#mic` -> client primes `speechSynthesis` inside direct user gesture, requests `navigator.mediaDevices.getUserMedia({ audio: true })`, selects supported MIME (`audio/webm` -> `audio/mp4` -> `audio/ogg`), and polls `AnalyserNode` RMS (`1.5s` silence stop, `30s` max).
2. Validates `duration >= 600ms`, `blob >= 1500B`, `<= 5 MB` (`413` on oversized, `400` on invalid/unsupported MIME or `> 35s` duration) strictly in memory (zero disk storage).
3. Calls Groq `whisper-large-v3-turbo` with selected `language` hint (`en`, `te`, `hi`) + agricultural vocabulary prompt (`STT_VOCAB_PROMPT`).
4. Retries ONCE with `whisper-large-v3` only if the first call returns empty/hallucinated/unclear output or fails transiently.
5. Filters hallucinations (`"Thank you for watching."`, `< 3` alphabetic/Indic characters) -> returns `400` (`"I didn't catch that, please try again."` localized).
6. If Groq returns `>= 500`, `frontend/api.js` tries `window.SpeechRecognition || webkitSpeechRecognition` only if supported and permitted; otherwise displays the error card and leaves `#q` text input available.

---

## 3. Server-Side Edge TTS & Browser Fallback (`POST /api/tts`)
1. `.speak-btn` (or voice-query auto-play) sends ONLY `{ "text": "...", "language": "en|te|hi" }` to `POST /api/tts`.
2. `EdgeTTSService` (`backend/services/tts.py` + `backend/app/services/tts.py`) strips only speech-inappropriate Markdown syntax (preserving numbers, measurements, agricultural units, warnings, and script), rejects empty/oversized (`> 2500` chars) or unsupported languages (`400`), enforces `asyncio.Semaphore(4)` concurrency and `12s` timeout, and synthesizes the full MP3 buffer in memory via `edge_tts.Communicate.stream()` before returning `StreamingResponse` (`Content-Type: audio/mpeg`, `Cache-Control: no-store`).
3. Client validates `Content-Type: audio/mpeg` & non-empty Blob, creates an object URL into a single reusable `Audio()` element, updates `.speak-btn.speaking` and `#wave[data-state="speaking"]` ONLY after `audio.play()` succeeds, and revokes old object URLs cleanly on finish/stop/replace.
4. On `POST /api/tts` failure/timeout/rejection, `speakWithBrowserFallback()` waits briefly for `voiceschanged` and selects **only** a matching-locale voice (`en-IN`/`en-*`, `te-IN`/`te-*`, `hi-IN`/`hi-*`) verified against known male voice names/labels (browser APIs do not expose reliable gender metadata). If no matching male browser voice can be verified, it preserves the readable text response cleanly instead of unexpectedly speaking in a female voice.
5. **Known Player Limitation:** The locked `#Ask` UI provides play/stop via `.speak-btn` and `#mic` without a seek/duration scrubber, and browser `speechSynthesis` has no audio progress percentage; no fake duration/progress controls are added or fabricated.
