# SECURITY_AND_PRIVACY.md

## 1. Secret & Configuration Hygiene
- **Zero Secrets in Git:** `GEMINI_API_KEY` and `GROQ_API_KEY` live exclusively in `.env` (gitignored) or Render/Vercel secret environment settings. `.env.example` contains placeholder keys only.
- **Startup Validation:** Backend fails fast or logs clear errors when required keys are missing in non-test environments, without ever printing secrets into logs or HTTP error responses.

## 2. Media Privacy & Upload Hardening
- **In-Memory Processing Only:** Audio blobs (`POST /api/transcribe`), Edge TTS MP3 streams (`POST /api/tts`), and plant/leaf photos (`POST /api/scan`) are buffered strictly in bounded memory (`<= 5 MB` upload limit, HTTP `413` if exceeded) and discarded immediately after inference. Raw farmer photos, voice recordings, and generated MP3 bytes are **never written to disk**.
- **Edge TTS Data Minimization:** Requests to `POST /api/tts` transmit **only** the explicit cleaned text string requested for playback to Microsoft's Edge online speech service (`edge-tts`); user profiles, coordinates, conversation history, scan metadata, and RAG passages are never sent. Voice IDs are strictly enforced against an internal male Indian neural allowlist (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`).
- **EXIF Metadata Stripping:** Images uploaded to `/api/scan` are re-encoded in memory via `Pillow` (`RGB` normalization, max dimension `1024px`) so GPS coordinates, device serial numbers, and camera EXIF tags are stripped before forwarding to Gemini Flash-Lite.
- **Input & MIME Validation:**
  - Chat messages bounded to `1..200` characters (`400` on blank/oversized).
  - Coordinates strictly checked for `NaN`, `-90..90` lat, `-180..180` lon.
  - Image & audio MIME/magic checks reject non-media payloads cleanly with HTTP `400`.

## 3. API Protection, Prompt & Agricultural Safety
- **Multi-Scope Rate Limiting & Memory Bound:** `InMemoryRateLimiter` + `RequestProtectionMiddleware` enforce per-IP (`60 req/60s`), per-session (`60 req/60s`), and global API (`600 req/60s`) sliding-window limits with bounded bucket eviction (`RATE_LIMIT_MAX_BUCKETS=5000`), returning HTTP `429` with `Retry-After`.
- **Streamed Body Size & Decompression Guard:** `RequestProtectionMiddleware` enforces `MAX_REQUEST_BYTES` (`6 MB`) both on `Content-Length` and while streaming chunked request bodies before downstream parsing; `scan_service.py` enforces `PIL.Image.MAX_IMAGE_PIXELS` (`25,000,000`) against decompression bombs.
- **SQL Injection Safety:** All SQLite queries use parameterized bindings (`?`) exclusively; zero string interpolation into SQL.
- **Prompt Injection & Boundary Sanitization:**
  - System prompts treat user text and retrieved RAG chunks strictly as untrusted data.
  - `neutralize_prompt_delimiters()` escapes `<evidence_doc>` / `</evidence_doc>` XML delimiter spoofing in both user inputs and retrieved chunks.
  - Server enforces structured JSON output parsing, strips disallowed chemical dosages/mixing quantities, removes hallucinated `Source:` strings not present in retrieved chunks, and caps lengths (`<= 4` headline words, `<= 45` answer words, `<= 8` scan step words).
- **Security Headers & CORS:** Restrict `allow_origins` in production strictly to the deployed Vercel frontend URL and local development origins. Responses include `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: SAMEORIGIN`, and `Permissions-Policy`.
- **Sanitized Logs & Retention:** `SanitizingLogFilter` scrubs Gemini (`AIza...`, `AQ....`), Groq (`gsk_...`), `Bearer` tokens, `agriveda_session` cookies, `apikey` params, and `lat`/`lon` query coordinates before emission. `purge_retention_data()` prunes aged `chat_messages` / `scan_metadata` (`30` days default) and stale expired caches (`> 24h`).

## 4. Upstream AI Provider Data-Handling Terms (Gemini & Groq)
- **Google Gemini API (`google-genai` / REST `v1beta`) for Scan Images & Chat Text:**
  - Under **Unpaid (Free Tier)** Gemini API quotas, Google's Additional Terms permit using submitted prompts, uploaded leaf images, and outputs for model training/product improvement and human quality review. **Production deployments handling real farmer uploads must attach a Cloud Billing account (Paid Tier)**, under which prompts/images are **not** used to train models or reviewed by humans and are only logged transiently for abuse monitoring under the Cloud DPA.
  - AgriVeda further reduces exposure by stripping GPS/device EXIF metadata via Pillow before transmission and holding zero raw image files on disk.
- **Groq Cloud API (`openai/gpt-oss-20b`, `whisper-large-v3-turbo`, `whisper-large-v3`) for STT Audio & Text Fallback:**
  - Per the Groq Services Agreement, Groq does not train models on customer inputs/outputs. Under default settings, inference inputs/outputs may be retained transiently for up to `30 days` for abuse/debugging unless **Zero Data Retention (ZDR)** is toggled on in Groq Console Data Controls. Enable ZDR for production farmer voice uploads so audio recordings are processed statelessly in transit.
