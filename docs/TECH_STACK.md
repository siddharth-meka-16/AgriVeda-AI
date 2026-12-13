# TECH_STACK.md

## 1. Selected Production & Development Stack

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Frontend UI** | Vanilla HTML5, CSS3, ES6 JavaScript | Locked UI; zero build overhead; fast initial load on rural mobile networks. |
| **Speech Synthesis (TTS)** | **Microsoft Edge TTS** (`edge-tts==7.4.2`, primary best-effort) + **Browser Web Speech API** (`window.speechSynthesis` male-verified fallback) | Server-side male Indian neural voices (`en-IN-PrabhatNeural`, `te-IN-MohanNeural`, `hi-IN-MadhurNeural`) streamed in memory as MP3, with local strict male-locale fallback. |
| **Web API Framework** | Python 3.11+ **FastAPI** + **Uvicorn** | Async request handling, automatic schema validation, clean multipart & JSON support. |
| **Schemas & Config** | **Pydantic v2** + `pydantic-settings` + `python-dotenv` | Strict typing, environment validation, zero hardcoded model strings. |
| **HTTP Client** | Asynchronous **HTTPX** | Non-blocking external calls to Open-Meteo and Nominatim with strict timeouts. |
| **App Database** | **SQLite** (`sqlite3` / `aiosqlite`) | Zero-ops embedded relational storage for profiles, timelines, tasks, history, and caches on a Render Persistent Disk. |
| **Vector Store** | Embedded **`chromadb.PersistentClient`** | Local file-backed semantic index with zero separate server process. |
| **Hybrid Retrieval** | **BM25** + **ChromaDB** + **Reciprocal Rank Fusion (RRF)** | Combines exact agricultural term matching (crop/pest names) with multilingual semantic retrieval. |
| **Optional Reranker** | **FlashRank** (**disabled initially**) | Config-gated (`ENABLE_FLASHRANK=false`); only enabled if eval benchmarks justify latency/RAM. |
| **Chat & Vision AI** | Google **Gemini Flash-Lite** (`google-genai`) | Low-latency, cost-efficient multimodal reasoning for leaf scans and primary chat. |
| **Embeddings** | **Gemini multilingual embeddings** | Consistent English, Telugu, and Hindi semantic alignment against English/multilingual guides. |
| **Text Fallback LLM** | Groq **GPT-OSS 20B** | Fast fallback chat & plan generation when Gemini Flash-Lite fails or hits quota/timeout. |
| **Voice Transcription** | Groq **Whisper Large V3 Turbo** (primary) + **Whisper Large V3** (fallback) | Fast multilingual ASR for English/Telugu/Hindi field audio, with full V3 fallback for noisy/low-confidence clips. |
| **Weather & Geocode** | **Open-Meteo** + **OSM Nominatim** | Keyless free weather forecast and reverse geocoding (`City, District`) backed by server caches. |
| **Hosting** | **GitHub** (SCM), **Vercel** (optional frontend CDN), **Render** (FastAPI + Persistent Disk) | Simple low-cost deployment fitting a lightweight FastAPI + SQLite + Chroma monolith. |

## 2. Explicitly Excluded Technologies
- **Databases / Queues:** PostgreSQL, Redis, Celery.
- **Orchestration Frameworks:** LangChain, LangGraph (use clean, explicit Python service modules instead).
- **Heavy / Alt AI Stacks:** Sarvam, Ollama servers, local quantized/full LLMs, PyTorch, Transformers in production (unless a documented benchmark proves necessity).
- **Frontend Rewrites:** React, Next.js, Tailwind CSS, Flutter.
