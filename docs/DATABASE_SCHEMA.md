# DATABASE_SCHEMA.md

## 1. Separation of Responsibilities
AgriVeda strictly separates **operational application data** from **agricultural knowledge retrieval**:

| Store | Engine | Purpose | Persistence |
| :--- | :--- | :--- | :--- |
| **Application DB** | **SQLite** (`sqlite3` / `aiosqlite`) | Land profiles, crop timelines, daily tasks, chat turn logs, scan metadata logs, weather/geocode caches, alerts. | Single file (`agriveda.db`) on Render Persistent Disk (`/var/data/agriveda.db` in prod, `data/agriveda.db` local). |
| **Knowledge Vector Store** | **Embedded ChromaDB** (`PersistentClient`) | Agricultural guide chunks + Gemini multilingual embeddings (`gemini-embedding-001`) + source/crop/topic metadata. | Directory (`data/index/` local, `/var/data/chroma` in prod), rebuildable from `knowledge/`. |
| **Lexical Retrieval Index** | **BM25** (`rank-bm25` / lightweight tokenized index) | Fast keyword matching over guide chunks alongside Chroma semantic vectors for RRF fusion. | Built/refreshed in sync with Chroma chunks from `knowledge/`. |

**Why keep them separate:** SQLite excels at transactional, structured user/session queries (`SELECT`/`UPDATE` with ACID guarantees and zero operational overhead), while ChromaDB + BM25 handle high-dimensional embeddings and top-K hybrid retrieval over document chunks without bloating SQLite rows.

---

## 2. SQLite Relational Schema (`agriveda.db`)

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- 1. Farmer Land Profiles (supports #Recommend soil & season persistence)
CREATE TABLE IF NOT EXISTS land_profiles (
    id TEXT PRIMARY KEY,              -- client UUID or "default"
    soil_type TEXT NOT NULL DEFAULT 'black',   -- black | red | loamy
    season TEXT NOT NULL DEFAULT 'rabi',       -- rabi | kharif | zaid
    location_label TEXT DEFAULT 'Vijayawada',
    lat REAL,
    lon REAL,
    preferred_lang TEXT NOT NULL DEFAULT 'en', -- en | te | hi
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Crop Timelines (supports #Timeline growth stages)
CREATE TABLE IF NOT EXISTS crop_timelines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL REFERENCES land_profiles(id) ON DELETE CASCADE,
    crop_name TEXT NOT NULL,
    plot_label TEXT NOT NULL DEFAULT 'Plot 1',
    sowing_date TEXT NOT NULL,        -- ISO YYYY-MM-DD
    stage_index INTEGER NOT NULL DEFAULT 2,    -- 0..4 (seedling..harvest)
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Daily Tasks (supports #Timeline task checklist)
CREATE TABLE IF NOT EXISTS daily_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timeline_id INTEGER NOT NULL REFERENCES crop_timelines(id) ON DELETE CASCADE,
    task_key TEXT NOT NULL,           -- e.g. "t0", "t1"
    task_date TEXT NOT NULL,          -- ISO YYYY-MM-DD
    title_key TEXT NOT NULL,
    window_label TEXT NOT NULL,       -- morning | evening
    completed INTEGER NOT NULL DEFAULT 0,
    completed_at TEXT,
    UNIQUE(timeline_id, task_key, task_date)
);

-- 4. Chat Sessions & Messages (supports #Ask history & analytics without storing raw audio)
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL DEFAULT 'default',
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    language TEXT NOT NULL,
    input_mode TEXT NOT NULL DEFAULT 'text',   -- text | voice
    headline TEXT,
    content TEXT NOT NULL,
    grounded INTEGER NOT NULL DEFAULT 0,
    sources_json TEXT NOT NULL DEFAULT '[]',
    model_used TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 5. Crop Scan Logs (metadata only; raw photo bytes are NEVER stored)
CREATE TABLE IF NOT EXISTS scan_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL DEFAULT 'default',
    language TEXT NOT NULL,
    is_plant INTEGER NOT NULL,
    crop TEXT,
    issue_type TEXT NOT NULL,         -- disease | pest | nutrient | weed | healthy | unclear
    problem TEXT NOT NULL,
    confidence TEXT NOT NULL,
    steps_json TEXT NOT NULL DEFAULT '[]',
    model_used TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 6. Weather Plan Cache (10-min TTL, avoids repeated Open-Meteo / LLM calls)
CREATE TABLE IF NOT EXISTS weather_plan_cache (
    cache_key TEXT PRIMARY KEY,       -- "{round_lat}:{round_lon}:{fallback}:{lang}"
    payload_json TEXT NOT NULL,
    expires_at REAL NOT NULL          -- epoch seconds
);

-- 7. Reverse Geocode Cache (24h TTL, enforces Nominatim 1 req/s fairness)
CREATE TABLE IF NOT EXISTS geocode_cache (
    cache_key TEXT PRIMARY KEY,       -- "{round_lat}:{round_lon}:{lang}"
    location_label TEXT NOT NULL,
    expires_at REAL NOT NULL
);

-- 8. Field Alerts / Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL DEFAULT 'default',
    language TEXT NOT NULL DEFAULT 'en',
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'weather',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

## 3. ChromaDB Collection Layout (`PersistentClient`)
- **Collection name:** `agriveda_knowledge` (`metadata={"hnsw:space": "cosine"}`)
- **Document:** Cleaned text chunk (`400–500` tokens, `80`-token overlap).
- **ID:** `{filename_stem}_p{page}_c{chunk_idx}`
- **Metadata fields:**
  - `filename` (e.g. `tomato_care_guide.md`)
  - `friendly_name` (e.g. `Tomato care guide`)
  - `crop` (e.g. `tomato`, `paddy`, `chilli`, `cotton`, `general`)
  - `topic` (`disease`, `pest`, `irrigation`, `soil`, `spraying`)
  - `page` (`int`)
  - `content_hash` (`sha256` of source file for incremental rebuild detection)
