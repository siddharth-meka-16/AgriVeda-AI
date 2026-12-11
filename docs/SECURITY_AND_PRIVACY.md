# SECURITY_AND_PRIVACY.md

## 1. Secret & Configuration Hygiene
- **Zero Secrets in Git:** `GEMINI_API_KEY` and `GROQ_API_KEY` live exclusively in `.env` (gitignored) or Render/Vercel secret environment settings. `.env.example` contains placeholder keys only.
- **Startup Validation:** Backend fails fast or logs clear errors when required keys are missing in non-test environments, without ever printing secrets into logs or HTTP error responses.

## 2. Media Privacy & Upload Hardening
- **In-Memory Processing Only:** Audio blobs (`POST /api/transcribe`) and plant/leaf photos (`POST /api/scan`) are buffered in memory, validated (`<= 5 MB` exact byte limit, HTTP `413` if exceeded), processed, and discarded immediately after inference. Raw farmer photos and audio recordings are **never written to disk**.
- **EXIF Metadata Stripping:** Images uploaded to `/api/scan` are re-encoded in memory via `Pillow` (`RGB` normalization, max dimension `1024px`) so GPS coordinates, device serial numbers, and camera EXIF tags are stripped before forwarding to Gemini Flash-Lite.
- **Input & MIME Validation:**
  - Chat messages bounded to `1..200` characters (`400` on blank/oversized).
  - Coordinates strictly checked for `NaN`, `-90..90` lat, `-180..180` lon.
  - Image & audio MIME/magic checks reject non-media payloads cleanly with HTTP `400`.

## 3. API Protection, Prompt & Agricultural Safety
- **Rate Limiting:** Per-client IP sliding-window rate limiter (`30 req / 60s` configurable) returning HTTP `429` with localized friendly error message.
- **SQL Injection Safety:** All SQLite queries use parameterized bindings (`?`) exclusively; zero string interpolation into SQL.
- **Prompt Injection & Output Sanitization:**
  - System prompts treat user text and retrieved RAG chunks strictly as untrusted data.
  - Server enforces structured JSON output parsing, strips disallowed chemical dosages/mixing quantities, removes hallucinated `Source:` strings not present in retrieved chunks, and caps lengths (`<= 4` headline words, `<= 45` answer words, `<= 8` scan step words).
- **CORS:** Restrict `allow_origins` in production strictly to the deployed Vercel frontend URL and local development origins.
