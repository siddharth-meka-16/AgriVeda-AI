# AgriVeda

**AgriVeda** is a mobile-first, multilingual (**English · తెలుగు · हिन्दी**) GenAI agricultural companion built for smallholder farmers. It pairs a zero-framework vanilla mobile web interface with a FastAPI backend, hybrid agricultural RAG, multimodal crop disease/pest scanning, and end-to-end Indian-accent neural voice interaction.

- **Live Web App (Vercel):** https://agriveda-ai-omega.vercel.app
- **Backend API (Render):** https://agriveda-m.onrender.com ([`/api/health`](https://agriveda-m.onrender.com/api/health) · [`/api/ready`](https://agriveda-m.onrender.com/api/ready))

---

## Mobile App Preview

| Home | My Crop | Crop Scan | Ask AgriVeda |
| :---: | :---: | :---: | :---: |
| <img src="docs/screenshots/home.jpg" width="190" alt="Home screen showing live weather, rings, and AI farming suggestions" /> | <img src="docs/screenshots/my-crop.jpg" width="190" alt="My Crop screen showing days since planting, daily tasks, and growth stage" /> | <img src="docs/screenshots/crop-scan.jpg" width="190" alt="Crop Scan screen with leaf upload and visual analysis card" /> | <img src="docs/screenshots/ask.jpg" width="190" alt="Ask AgriVeda multilingual voice and text assistant screen" /> |

---

## Key Capabilities

- **Weather-Aware Home Dashboard (`#Main`):** Live Open-Meteo telemetry (temperature, rain probability, humidity, wind speed), cached OpenStreetMap Nominatim district lookup, and 3 concise AI/rule-grounded daily field suggestions.
- **Data-Driven My Crop & Multi-Plot Tracker (`#Timeline` & `#Recommend`):**
  - Tap-to-configure bottom sheet supporting **17 crops**, multiple plots (`Plot 1`, `Plot 2`, `North Plot`, `South Plot`), **`+ Add 2nd crop`**, and per-plot deletion.
  - Deterministic growth-stage estimation (`Est.`) adjusted by crop calendar, variety hints, and local temperature (`Asia/Kolkata`).
  - Crop- and stage-specific morning/evening daily checklists persisted independently per plot and per local date in SQLite.
- **Smart Field Alerts (`Notifications Bell`):** Generates localized **Suggestions**, **Stage/2nd-Plot Reminders**, and **Weather/Spray Cautions** from active crops and cached weather while automatically pruning stale alerts.
- **Multimodal Crop Scan (`#Scan`):** Validates and normalizes photos in memory (`<= 5 MB`, EXIF stripped, resized `<= 1024px` via Pillow) and diagnoses visible symptoms (`Disease`, `Pest`, `Nutrient`, `Weed`, `Healthy`, `Unclear`) using Gemini Flash-Lite vision + hybrid RAG evidence, with follow-up chat handoff.
- **Voice & Multilingual AI Assistant (`#Ask`):**
  - Automatic silence-detecting voice capture (`Web Audio AnalyserNode`, ~1.5 s silence cutoff, 30 s cap) transcribed via **Groq Whisper Large V3 Turbo** (`whisper-large-v3` accuracy retry).
  - Answers grounded via hybrid RAG and spoken back using **Microsoft Edge TTS** male Indian neural voices (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`) with verified-male browser `speechSynthesis` fallback.
- **Strict Agricultural Safety Guardrails:** Never fabricates pesticide/fertilizer dosages or percentages, cites verified official guides only when directly relevant, and advises consulting a local agriculture officer in the selected language when ungrounded.

---

## System Architecture

```mermaid
flowchart TB
    subgraph FE["VERCEL EDGE — PROTECTED VANILLA FRONTEND (frontend/)"]
        UI["AgriVeda Mobile UI: Home · My Crop · Scan · Ask AI\nVanilla HTML · CSS · JavaScript · Web Speech API"]
    end

    UI <-->|"REST API over HTTPS (/api/* Same-Origin Proxy)"| API

    subgraph BE["RENDER WEB SERVICE — FASTAPI BACKEND (backend/)"]
        API["FastAPI + Security Middleware\nExact CORS · HMAC Sessions · Rate Limits · Deadlines"]
        API --> S1["Weather & Suggestions\nOpen-Meteo + Nominatim Cache"]
        API --> S2["My Crop & Bell Alerts\nLifecycle · Per-Plot Tasks · Cautions"]
        API --> S3["Vision Crop Scan\nPillow EXIF Strip + Gemini Vision"]
        API --> S4["AI Chat & Hybrid RAG\nGrounder + Safety Filters"]
        API --> S5["Voice Assistant\nWhisper STT + Edge TTS MP3"]
        S3 & S4 --> RTR["Deterministic AIRouter\nTimeouts · Jitter Backoff · Circuit Breaker"]
    end

    RTR -->|"Chat · Vision · Embeddings"| GEM["Google Gemini\nFlash-Lite & gemini-embedding-2"]
    RTR & S5 -->|"Text Fallback · STT"| GRQ["Groq\nopenai/gpt-oss-20b & Whisper V3"]
    S1 -->|"Forecast & Reverse Geocode"| OMT["Open-Meteo + Nominatim"]

    subgraph ST["STORAGE LAYER (Local backend/data or Render /var/data)"]
        SQL[("SQLite (WAL Mode)\nCrops · Tasks · Alerts · Chats · Caches")]
        CHR[("ChromaDB PersistentClient\nOfficial Agricultural Vectors (768-d)")]
    end

    S1 & S2 & S3 & S4 --> SQL
    S3 & S4 --> CHR
```

---

## Knowledge Base & Hybrid RAG Pipeline

AgriVeda indexes **373 validated chunks** across **15 official agricultural documents** from **PPQS**, **TNAU Agritech**, and **ICAR** (`knowledge/processed/corpus_v1.json`).

```mermaid
flowchart LR
    A["Verified Agricultural PDFs & Guides\n(PPQS · TNAU · ICAR)"] --> B["Extract & Clean Text\n(scripts/ingest_knowledge.py)"]
    B --> C["Section-Aware Chunking\n(~400 tokens, 60 overlap)"]
    C --> D["Gemini Multilingual Embeddings\n(gemini-embedding-2, 768-d)"]
    C --> E["BM25 Lexical Index\n(Multilingual Aliases)"]
    D --> F["ChromaDB Vector Search\n(Top 10)"]
    E --> G["BM25 Keyword Search\n(Top 10)"]
    F & G --> H["Reciprocal Rank Fusion (RRF)\nDedup · Relevance Gate · Grounding"]
```

- **Local Hybrid RRF Evaluation (`knowledge/eval_report.json`):** `Recall@5 = 1.0`, `MRR@10 = 1.0`, `Citation Validity = 1.0`, and `Unsupported Abstention = 1.0` across 14 curated multilingual test queries (including prompt-injection neutralization and dosage stripping).

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Vanilla HTML5, CSS3, JavaScript (ES6+), Web Audio `AnalyserNode`, Web Speech API |
| **Backend** | Python `3.11.9`, FastAPI, Uvicorn, Pydantic v2 / `pydantic-settings`, async `httpx`, Pillow |
| **Database & Search** | SQLite (`aiosqlite` + WAL mode + versioned SQL migrations), embedded `chromadb.PersistentClient`, `rank-bm25`, Reciprocal Rank Fusion |
| **AI & Speech Providers** | Google `google-genai` (`gemini-3.5-flash-lite`, `gemini-embedding-2`), Groq (`openai/gpt-oss-20b`, `whisper-large-v3-turbo`, `whisper-large-v3`), `edge-tts` |
| **Weather & Geocode** | Open-Meteo Forecast API + OpenStreetMap Nominatim (24 h / 15 min TTL caching) |
| **Testing & Hosting** | `pytest` (`45` automated tests), Playwright visual/DOM regression, Vercel (frontend), Render (backend) |

---

## Project Structure

```text
Agriveda_M/
├── frontend/                   # Protected static mobile UI (HTML/CSS/JS + assets + vercel.json)
│   ├── index.html              # Locked 4-screen mobile layout
│   ├── style.css               # Locked glassmorphic dark-green & #DFF63B lime design
│   ├── ui.js                   # Swipe navigation, hexagon scan overlay, speech UI states
│   ├── script.js               # Screen transitions & viewport scaling
│   ├── api.js                  # Backend integration, My Crop editor sheet, Bell alerts, TTS/STT
│   └── vercel.json             # Security headers + /api/:path* rewrite to Render
├── backend/
│   ├── main.py                 # FastAPI app factory, lifespan, CORS & middleware
│   ├── app/main.py             # Render ASGI entrypoint (uvicorn app.main:app)
│   ├── config.py               # Centralized Pydantic Settings & storage safety validation
│   ├── security.py             # Request bounds, rate limiter, HMAC sessions, cache control
│   ├── adapters/               # Gemini & Groq async HTTP/SDK adapters
│   ├── db/                     # SQLite repository + migrations (001 through 004)
│   ├── routes/                 # /api/health, /ready, /plan, /timeline, /crop(s), /notifications, /chat, /scan, /transcribe, /tts
│   ├── schemas/                # Typed Pydantic request/response models
│   └── services/               # RAG, AI router, crop lifecycle, weather, suggestions, STT/TTS, notifications
├── knowledge/                  # Official source manifest, processed corpus_v1.json & reports
├── scripts/                    # Offline knowledge ingestion, RAG eval & online SQLite/Chroma backup
├── tests/                      # 45 unit/integration tests + RAG eval & UI/fixture baselines
├── docs/                       # Architecture, API contracts, security, frontend lock & screenshots
├── render.yaml                 # Render web service + /var/data persistent disk blueprint
├── requirements.txt            # Production runtime dependencies
└── requirements-dev.txt        # Development & test dependencies
```

---

## Local Setup & Testing

```powershell
# 1. Create virtual environment (Python 3.11) and install dependencies
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Configure environment variables (add GEMINI_API_KEY & GROQ_API_KEY in .env)
Copy-Item .env.example .env

# 3. Apply SQLite migrations (001–004)
.\venv\Scripts\python.exe -m backend.db.migrate

# 4. Run full automated test suite (45 passed)
.\venv\Scripts\python.exe -m pytest -q

# 5. Run FastAPI server locally (serves both frontend & API at http://localhost:8000)
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1
```

### Offline Knowledge & Backup Utilities
```powershell
# Re-run RAG evaluation benchmark
.\venv\Scripts\python.exe -m scripts.eval_rag

# Consistent online SQLite + ChromaDB snapshot backup
.\venv\Scripts\python.exe -m scripts.backup_data backup --dest backups\manual
```

---

## Cloud Deployment (Vercel + Render)

- **Backend (Render Web Service):**
  - Start Command: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` *(from repo root)* or `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` *(with `Root Directory: backend`)*
  - Health Check: `/api/health`
  - Storage: Mount Persistent Disk at `/var/data` (`ALLOW_EPHEMERAL_DEMO=false`), or explicitly set `ALLOW_EPHEMERAL_DEMO=true` + `/tmp/agriveda_demo` paths for free-tier demonstration instances.
- **Frontend (Vercel Static Edge):**
  - Root Directory: `frontend` · Framework Preset: `Other` · Build Command: *(none)*
  - [`frontend/vercel.json`](frontend/vercel.json) proxies `/api/:path*` cleanly to Render so cookies, microphone, camera, and geolocation permissions operate same-origin over HTTPS.

---

## Security, Privacy & Documentation

- **Frontend Protection:** [`AGENTS.md`](AGENTS.md) & [`docs/FRONTEND_LOCK.md`](docs/FRONTEND_LOCK.md) enforce SHA-256 verification on locked UI files (`index.html`, `style.css`, `assets/*`, `script.js`, `ui.js`).
- **Stateless Media & Session Privacy:** Uploaded photos and audio are processed strictly in memory (`max 5 MB`), EXIF metadata is stripped, and anonymous sessions use `HttpOnly`, `SameSite=Lax` HMAC tokens.
- **Full Documentation Index:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) · [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) · [`docs/RAG_PIPELINE.md`](docs/RAG_PIPELINE.md) · [`docs/VOICE_PIPELINE.md`](docs/VOICE_PIPELINE.md) · [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) · [`docs/PROGRESS.md`](docs/PROGRESS.md)
