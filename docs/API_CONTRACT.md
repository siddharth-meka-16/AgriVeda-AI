# API_CONTRACT.md

All endpoints currently wired inside [`frontend/api.js`](../frontend/api.js) plus planned Phase 2/3 endpoints for currently client-only UI flows.

---

## A. Contracts Already Wired in `frontend/api.js`

### 1. `GET /api/health`
- **Called by:** `hasLiveBackend()` inside `frontend/api.js` before multipart Scan uploads (`timeout = 2000ms`).
- **Response (`200 OK`, `application/json`):**
  ```json
  { "status": "ok" }
  ```
- **Contract Note:** Must return `Content-Type: application/json` so `api.js` switches out of static preview mode into live backend mode.

---

### 2. `GET /api/plan`
- **Screen:** Home (`#Main`) — called immediately on load without blocking on GPS (`lat`/`lon` omitted), then re-called with coordinates if geolocation resolves, and on `langchange`.
- **Timeout in `api.js`:** `15000 ms` (`REQUEST_TIMEOUT_MS`).
- **Query Params:**
  - `language` (required by `api.js`): `"en" | "te" | "hi"`
  - `lat` (optional `float`, `-90..90`)
  - `lon` (optional `float`, `-180..180`)
- **Response (`200 OK`):**
  ```json
  {
    "location": "Vijayawada, NTR District",
    "is_fallback_location": false,
    "weather": {
      "temp_c": 29,
      "condition": "Partly cloudy",
      "rain_pct": 20,
      "humidity_pct": 64,
      "wind_kmh": 12
    },
    "actions": [
      { "title": "Check soil moisture", "reason": "Moderate humidity and mild wind today" },
      { "title": "Inspect lower leaves", "reason": "Humid nights favor early leaf spots" },
      { "title": "Avoid midday spray", "reason": "Spray before 9 AM in calm wind" }
    ]
  }
  ```
- **Frontend Mapping (`api.js`):**
  - `#home-location` <- `data.location || "Vijayawada"`
  - `#home-temp` <- `${data.weather.temp_c}°C`
  - `#weather-note` <- `data.weather.condition`
  - `#ring-rain` / `#ring-rain-val` <- `rain_pct` (`%`)
  - `#ring-humidity` / `#ring-humidity-val` <- `humidity_pct` (`%`)
  - `#ring-wind` / `#ring-wind-val` <- `wind_kmh` (fill `Math.round((wind_kmh / 40) * 100)%`)
  - `#plan-1..3-title`, `#plan-1..3-sub` <- `data.actions[0..2]`
- **Errors:** `400` invalid coords, `502` upstream weather unavailable, `504` timeout, `429` rate limited -> `{"detail": "<localized message>"}`.

---

### 3. `POST /api/chat`
- **Screen:** Ask (`#Ask`) — called from typed submit and after voice transcription.
- **Timeout in `api.js`:** `15000 ms`.
- **Request (`application/json`):**
  ```json
  {
    "message": "string (1..200 chars)",
    "language": "en | te | hi"
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "headline": "Remove spotted leaves",
    "answer": "Remove spotted lower leaves safely and water near the roots. Source: Tomato care guide",
    "language": "en",
    "grounded": true,
    "sources": ["Tomato care guide"]
  }
  ```
- **Frontend Expectations & Caps:**
  - `api.js` truncates `headline` to **4 words** (`…`) and `answer` to **45 words** (`…`); backend must enforce the exact same limits cleanly without cutting off source attribution mid-token.
  - `data.language` is stored on `.chat-a[data-lang]` for Web Speech `.speak-btn` pronunciation.
- **Errors:** `400` empty / >200 chars, `429` rate limited, `502` LLM failure, `504` timeout -> `{"detail": "<localized message>"}`.

---

### 4. `POST /api/transcribe`
- **Screen:** Ask (`#Ask`) — called after `MediaRecorder` stops (or `1.5s` silence / `30s` cap).
- **Timeout in `api.js`:** `15000 ms`.
- **Request (`multipart/form-data`):**
  - `audio`: Blob (`recording.webm`, `recording.m4a`, or `recording.ogg`; max `5 MB` / `5,242,880` bytes)
  - `language`: `"en" | "te" | "hi"`
  - `duration_ms` (optional `int`): validated `<= 35000`
- **Response (`200 OK`):**
  ```json
  {
    "text": "టమాటా ఆకులపై మచ్చలు ఉన్నాయి",
    "language": "te",
    "model_used": "whisper-large-v3-turbo"
  }
  ```
- **Frontend Checks:** Rejects transcript if `< 3` letters (`[A-Za-z\u0900-\u097F\u0C00-\u0C7F]`).
- **Errors:** `400` unreadable/silent/gibberish (`"I didn't catch that, please try again"` localized) or unsupported audio/excess duration, `413` >5 MB, `502`/`503` Whisper error, `504` timeout.

---

### 4B. `POST /api/tts`
- **Screen:** Ask (`#Ask`) — called when `.speak-btn` is clicked or automatically after a voice-originated answer.
- **Request (`application/json`):**
  ```json
  {
    "text": "Your agricultural advisory text",
    "language": "en | te | hi"
  }
  ```
- **Validation:** Rejects empty text, oversized text (`> 2500` chars), and unsupported languages (`HTTP 400`).
- **Response (`200 OK`):** `Content-Type: audio/mpeg`, `Cache-Control: no-store, no-cache, must-revalidate, max-age=0`, streamed in bounded `16 KB` chunks after complete in-memory MP3 synthesis via `edge-tts` (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`).
- **Fallback:** On non-200 response, timeout, or audio playback error, client falls back only to a verified matching-locale male browser voice via `window.speechSynthesis`, or preserves the readable text response silently if none can be verified.

---

### 5. `POST /api/scan`
- **Screen:** Scan (`#Scan`) — called after `hasLiveBackend()` returns `true`.
- **Timeout in `api.js`:** `20000 ms` (`SCAN_TIMEOUT_MS`).
- **Request (`multipart/form-data`):**
  - `image`: File (`image/*`, max `5 MB`)
  - `language`: `"en" | "te" | "hi"`
- **Response (`200 OK`):**
  ```json
  {
    "is_plant": true,
    "is_plant_leaf": true,
    "crop": "Tomato",
    "issue_type": "disease | pest | nutrient | weed | healthy | unclear",
    "problem": "Early blight leaf spot",
    "confidence": "high | medium | low",
    "steps": [
      "Remove heavily spotted lower leaves safely",
      "Ask local agriculture officer before spraying"
    ],
    "not_sure": false
  }
  ```
- **Frontend Mapping (`api.js`):**
  - Unclear trigger: `issue_type === "unclear" || is_plant === false || is_plant_leaf === false || Boolean(not_sure)` -> hides `#scan-type`, displays `"Please photo a single plant leaf in daylight"`, hides `#scan-step-2`.
  - Clear result: sets `#scan-type` via `AgriUI.t("t_" + issue_type)`, `#scan-crop`, `#scan-problem` (`<= 4` words), `#scan-confidence-label` via `AgriUI.t("conf_" + confidence)`, bar width (`85%`/`55%`/`25%`), and `#scan-step-1/2` (`<= 8` words each).
- **Documented Confidence Indicator Limitation (No UI Change):** The locked `#scan-confidence-bar` component in `frontend/api.js` renders fixed decorative CSS widths (`85%` / `55%` / `25%` / `20%`) mapped from qualitative strings (`"high" | "medium" | "low"`). The backend strictly supplies qualitative uncertainty bands (`not_sure=true`, `"low"` when uncertain/corrupt/unclear) and stores `confidence_score=0.0` in SQLite `scan_metadata` rather than fabricating statistical percentages or redesigning the UI bar.

---

## B. Planned Backend Endpoints for Currently Client-Only Features

| Feature | Proposed Endpoint | Notes / Conflicts |
| :--- | :--- | :--- |
| **Crops For You (`#Recommend`)** | `GET /api/recommend?soil=black&season=rabi&language=en` | Currently uses hardcoded `CROP_SETS` in `ui.js`. Connecting requires non-visual wiring in `ui.js` or `api.js` without changing `Recommend` DOM structure. |
| **My Crop Timeline (`#Timeline`)** | `GET /api/timeline?language=en`, `POST /api/crop`, `POST /api/tasks/toggle` | **Implemented (Phase 3):** Computes deterministic days/stage (`Asia/Kolkata`) and persists tasks in SQLite `daily_tasks`; returns `has_profile: false` until a real crop profile is supplied (documented limitation: locked `#Timeline` UI has no crop creation form). |
| **Notifications (`Alerts`)** | `GET /api/alerts?language=en&lat=...&lon=...` | Currently uses hardcoded `ALERTS` in `ui.js` (`3` items). |
