# FRONTEND_LOCK.md

## 1. Protected Files & Baseline SHA-256 Hashes
Recorded on branch `backend-design` (from `5b047d8`) prior to any backend work:

| File | Protection Level | Size (bytes) | SHA-256 |
| :--- | :--- | :---: | :--- |
| `frontend/index.html` | **Strictly Locked** | 47,978 | `6A4CC98F57DC37F58E2DFDEE0530C8A2BCA06C0895DBADDE1CC7F613505D81C2` |
| `frontend/style.css` | **Strictly Locked** | 20,960 | `E61A2DA13C1D847C21347A45A8C04BA72AFFB14202067E77EE0196E4645369F1` |
| `frontend/assets/hero-aerial.jpg` | **Strictly Locked** | 642,148 | `9F13247114870F34F2EE41E8A34F3CDE45E01267B734C01DA5A924DEAEC8B5C7` |
| `frontend/assets/hero-field.jpg` | **Strictly Locked** | 378,313 | `7948973B0B3FEBB3F391185D5466469624C0A5B7544954A6B0BEFA78A3D85E3B` |
| `frontend/assets/hero-leaf.jpg` | **Strictly Locked** | 214,833 | `BDCEA453ED62C5C7F5918C59C6D5B3ADE3476591E372BCC73807516D3ED45E64` |
| `frontend/script.js` | Minimal non-visual integration only | 2,371 | `473AAAD8EBEA30E06716A2543D9CFAA4BF96424B03324837B2AA7F251EF140A6` |
| `frontend/ui.js` | Minimal non-visual integration only | 34,114 | `CB9C118E9701B6CD3980CE2BD68F46017FD81DD808A0AF306E806BADC4559115` |
| `frontend/api.js` | Minimal non-visual integration only (Phase 3 `#Timeline` + Phase 5 Male Voice/TTS + Phase 7 configurable `AGRIVEDA_API_BASE`) | 71,103 | `2420F157485D057497EFAAD88C40ED32F084DAADBE680246F724DF8A8233D707` |
| `frontend/README.md` | Reference | 437 | `798A9876D5135BE7A30248604E4988A644C4C9AE21DDAFF5E382E04413841265` |

## 2. Baseline Visual Snapshots & Deterministic Fixtures
Captured with headless Chrome (`Playwright 1.65.3`, `0` console/page errors) in [`docs/baseline_screenshots/`](baseline_screenshots/):
- `main_390x844.png`, `main_360x800.png`
- `timeline_390x844.png`
- `recommend_390x844.png`
- `scan_390x844.png`
- `ask_390x844.png`

Deterministic API test fixtures live in [`docs/fixtures/`](fixtures/):
- `plan_en.json`, `chat_en.json`, `scan_leaf_en.json`, `scan_unclear_en.json`, `transcribe_te.json`

## 3. Existing Animations & Interaction Behaviours (Must Preserve)
- **Screen Transitions (`script.js` + `style.css`):**
  - `.screen.on` disables background-flashing opacity keyframes (`animation: none !important`).
  - Navigating forward (`dir > 0`) or back (`dir < 0`) animates `.col` horizontally via `.slide-next` (`+20px -> 0`) or `.slide-prev` (`-20px -> 0`) over `190ms cubic-bezier(.22, 1, .36, 1)`.
  - Pre-decodes all `img.bg` images at boot and resets `.col.scrollTop = 0`.
  - Dispatches `screenchange` custom event; stops active Web Speech playback when leaving `#Ask`.
  - Phone keyboard protection: skips `--s` scale recalculation when `isPhoneViewport()` or an input/textarea is focused; hides `<nav>` on `max-height: 520px` while mobile keyboard is open.
- **Swipe Navigation (`ui.js`):**
  - Order: `Home (Main)` ↔ `My Crop (Timeline / Recommend)` ↔ `Scan` ↔ `Ask`.
  - Uses `pointerdown`/`pointerup` (with `touchstart`/`touchend` fallback), `>= 50px` horizontal threshold, `Math.abs(dx) >= 1.2 * Math.abs(dy)`, `<= 1000ms` duration.
  - **Blocked** whenever `#Scan` has `.scanning`, any `.sheet-backdrop.open` modal is open, or gesture starts inside `input`/`textarea`/`select`.
  - `lastSwipeAt` (`300ms` cooldown) prevents accidental clicks on `.tap-row` items right after swiping.
- **Hexagon Scan Animation (`index.html` + `style.css` + `ui.js`):**
  - `#Scan.scanning #scan-overlay` fades in `236px`-tall honeycomb SVG grid (`#hx` + radial fade mask), 4 pulsing circular badges (spore, bug, molecule, drop via `@keyframes pop`), glowing amber & lime dots (`@keyframes glow`), and vertical `#DFF63B` sweep line (`@keyframes sw`, `2.2s` cycle).
  - Never modify `.style`, `.cssText`, or `.className` on `img.bg` or `.screen` when updating scan photo (`#Scan img.bg` updates `img.src` only).
- **Chat Loaders & Voice Wave (`style.css` + `api.js`):**
  - Pending left answer cards show `.typing-dots` (3 staggered `#DFF63B` dots via `@keyframes dotBounce`) and diagonal shimmer (`.chat-a.is-loading::after` via `@keyframes cardShimmer`).
  - Plan rows show `.tap-row.is-loading::after` shimmer while loading.
  - `#wave` drives bar wave (`listening`/`speaking`), pulse (`thinking`), and `#wave[data-state="listening"] ~ #mic` lime halo (`@keyframes micHalo`).
- **Tactile Feedback & Bottom Sheets (`ui.js` + `style.css`):**
  - `.tap-row` scale (`0.985`) & highlight; `.task-row.task-done` check badge (`#DFF63B`) + smooth ring update.
  - `.sheet-backdrop.open` slides `.glass-sheet` from bottom (`translateY(24px) -> 0`, `220ms`), closes on backdrop click, close button, `Escape`, or screen switch.
  - Smooth `0.45s` transitions on `#ring-rain`, `#ring-humidity`, `#ring-wind`, and `#scan-confidence-bar`.
  - `@media (prefers-reduced-motion: reduce)` disables animations and transitions gracefully.
