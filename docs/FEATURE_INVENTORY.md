# FEATURE_INVENTORY.md

Complete audit of `frontend/` source code (`index.html`, `style.css`, `script.js`, `ui.js`, `api.js`). Nothing is marked implemented unless verified in actual source.

## 1. Feature-to-Function-to-API Mapping

| Feature / UI Element | Status | Source Location | Handler / Function | Backend API Expected |
| :--- | :--- | :--- | :--- | :--- |
| **Multilingual UI (`en`/`te`/`hi`)** | **Implemented (Client)** | `ui.js`, `style.css` | `AgriUI.setLang`, `paint`, `apply`, `setBrandTitle`, `t`, `set`, `reset` (`localStorage` `"agriveda.lang"`) | `language` param sent to all APIs; `langchange` event refreshes Home/Ask/Scan |
| **Brand Title Lime Accent (`Veda`)** | **Implemented (Client)** | `index.html`, `ui.js`, `style.css` | `setBrandTitle` + `.brand-veda` (`brand_title` on `#Main`, `ask_title` on `#Ask`) | None (UI) |
| **Screen Nav & Swipe** | **Implemented (Client)** | `script.js`, `ui.js` | `show(id, dir)`, `fit()`, swipe `startSwipe`/`endSwipe` (`disabled` during `.scanning` or `.sheet-backdrop.open`) | None (UI) |
| **Home Weather & Location (`#Main`)** | **Wired w/ Static Fallback** | `api.js` (`initMainScreen`), `index.html` | `loadPlan(null)` then `geolocation.getCurrentPosition`, `renderPlan` / `renderPreviewState` / `renderWeatherError` | `GET /api/plan?language=&lat=&lon=` |
| **Home 3 AI Suggestions (`#plan-1..3`)** | **Wired w/ Static Fallback** | `api.js`, `ui.js` | `renderPlan` populates `#plan-1..3-title/-sub`; `handlePlanTap` routes Row 2 / leaf checks -> `#Scan`, others -> `#Ask` prefilled | `GET /api/plan` |
| **Crop Scan (`#Scan`)** | **Wired w/ Static Fallback** | `api.js` (`initScanScreen`), `index.html`, `style.css` | `#scan-btn` -> hidden `<input accept="image/*">`, previews on `#Scan img.bg` (`src` only), `AgriUI.scan(true)` + `hasLiveBackend()` check, renders `#scan-type`/`#scan-crop`/`#scan-problem`/`#scan-confidence-*`/`#scan-step-1/2` | `GET /api/health`, `POST /api/scan` |
| **Scan Steps → Ask (`#scan-step-1/2`)** | **Implemented (Client)** | `ui.js` | `handleStepTap` clicks `#scan-btn` if idle, else opens `#Ask` prefilled with scan context | None (navigates to `#Ask`) |
| **Ask Chat History (`#Ask`)** | **Wired w/ Static Fallback** | `api.js` (`initAskScreen`), `index.html`, `style.css` | Multi-turn `#ask-chat` (`.chat-q` right, `.chat-a` left), `beginTurn`, `setCardLoading` (`.typing-dots`), `sendChatQuestion`, `200`-char limit | `POST /api/chat` |
| **Voice Recording & Silence Stop** | **Wired w/ Static Fallback** | `api.js` (`mic.click`, `handleRecordedAudio`) | `getUserMedia` + `MediaRecorder` + Web Audio `AnalyserNode` (`SPEECH_RMS_THRESHOLD=3.5`, `1500ms` pause, `30s` max, `600ms`/`1500B` min) | `POST /api/transcribe` -> `POST /api/chat` |
| **Answer Speaker Button & Auto-TTS** | **Implemented (Client)** | `api.js`, `index.html`, `style.css` | `.speak-btn` delegated click on `#ask-chat`, `speakAnswer` (`speechSynthesis` w/ `en-IN`/`te-IN`/`hi-IN` fallback), silent primer on mic tap auto-speaks voice answers | None (Browser Web Speech API) |
| **My Crop Timeline (`#Timeline`)** | **Hardcoded Client Demo** | `index.html`, `ui.js` | Static `"My tomato crop"`, `"Plot 1, sample data"`, `"46"` days, `"Flowering stage"` + interactive 2-task checklist persisted in `localStorage` (`agriveda.tasks`), boosts ring `42% -> 54%` | **None wired** (`#Timeline` uses hardcoded sample data + `localStorage`) |
| **Crops For You (`#Recommend`)** | **Hardcoded Client Matrix** | `index.html`, `ui.js` | `Change land details` bottom sheet (`SOILS` × `SEASONS` -> `CROP_SETS`), updates `#Recommend` cards & water bars (`localStorage` `"agriveda.land"`) | **None wired** (3×3 crop matrix in `ui.js`) |
| **Notifications Bell (All 5 Screens)** | **Hardcoded Client Drawer** | `ui.js`, `style.css` | `.has-unread` dot cleared on tap; opens frosted bottom sheet with 3 hardcoded `ALERTS` (`en`/`te`/`hi`) | **None wired** (static array in `ui.js`) |

## 2. Hardcoded, Mock & Placeholder Inventory
1. **`frontend/index.html`:** Default text (`Finding your location…`, `29°C`, `Checking weather…`, `Loading today’s plan…`, `My tomato crop`, `Plot 1, sample data`, `46`, `Black soil, Rabi season`, `Black gram`, `Maize`, `Green gram`, `Paddy`).
2. **`frontend/api.js` (`UI_STRINGS` / `renderPreviewState`):** Activated when `hasLiveBackend()` returns `false` or `/api/*` returns `404`/`405`/`501`:
   - Home renders `"Vijayawada"`, `29°C`, `"Sample preview"`, `20%`/`64%`/`12`, and 3 translated preview plan rows.
   - Ask renders `"Sample preview"` + `"Sample preview — live AI chat & voice connect in the next step."` after a `650 ms` loader pause (and `"Voice message"` bubble if mic was triggered without backend).
   - Scan renders `"Sample preview"` (`Disease`, `High confidence`, 2 preview steps) after a `2200 ms` hex sweep animation.
3. **`frontend/ui.js`:**
   - `ALERTS` (3 hardcoded alerts per language).
   - `SOILS` × `SEASONS` -> `CROP_SETS` (9 static agronomic crop presets).
   - `Timeline` 2 daily tasks (`t0`, `t1`) stored only in browser `localStorage`.

## 3. LocalStorage & Client State Keys
- `agriveda.lang`: `"en" | "te" | "hi"`
- `agriveda.land`: JSON `{"soil": "black|red|loamy", "season": "rabi|kharif|zaid"}`
- `agriveda.tasks`: JSON `{"t0": boolean, "t1": boolean}`
- Session-only in-memory state: `#ask-chat` conversation turns, `#Scan` preview blob URL (`URL.createObjectURL`) & last scan state, `lastCoords` for geolocation refresh on `langchange`.
