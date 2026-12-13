# DATABASE_SCHEMA.md

## 1. Separation of Responsibilities
AgriVeda strictly separates **operational application data** from **agricultural knowledge retrieval**:

| Store | Engine | Purpose | Persistence |
| :--- | :--- | :--- | :--- |
| **Application DB** | **SQLite** (`sqlite3` / `aiosqlite`) | Anonymous sessions, crop profiles, growth schedules, daily tasks, chat messages, scan metadata, weather/suggestion/geocode caches, notifications. | Single file (`agriveda.db`) on Render Persistent Disk (`/var/data/agriveda.db` in prod, `backend/data/agriveda.db` local). |
| **Knowledge Vector Store** | **Embedded ChromaDB** (`PersistentClient`) | Versioned agricultural guide collection (`agriveda_knowledge_v1`), `embedding_function=None` (explicit `gemini-embedding-001` vectors only), corpus checksum & source metadata. | Directory (`backend/data/chroma` local, `/var/data/chroma` in prod), strictly separated from SQLite and never seeded with fabricated data. |
| **Lexical Retrieval Index** | **BM25** (`rank-bm25` / lightweight tokenized index) | Fast keyword matching over guide chunks alongside Chroma semantic vectors for RRF fusion. | Built/refreshed in sync with Chroma chunks from `knowledge/`. |

**Why keep them separate:** SQLite excels at transactional, structured user/session queries (`SELECT`/`UPDATE` with ACID guarantees and zero operational overhead), while ChromaDB + BM25 handle high-dimensional embeddings and top-K hybrid retrieval over document chunks without bloating SQLite rows.

---

## 2. Implemented SQLite Relational Schema (`backend/db/migrations/001_initial.sql`)

All connections enforce `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and parameterized SQL with short per-operation transactions (zero shared global cursors). Applied migrations are tracked in `schema_migrations(version, name, checksum, applied_at)`.

Implemented tables in `001_initial.sql`:
- `sessions (session_id PK, token_hash UNIQUE, preferred_lang, created_at, last_seen_at)` — opaque HMAC-SHA256 hashed anonymous browser session tokens (zero login UI, no cross-device recovery).
- `crop_profiles (id PK, session_id FK, crop_name, variety, soil_type, growth_stage, location_label, lat, lon, is_active, created_at, updated_at, UNIQUE(session_id, crop_name))`
- `growth_schedules (id PK, session_id FK, crop_profile_id FK, stage_key, stage_name, day_start, day_end, guidance_summary, created_at, UNIQUE(session_id, crop_profile_id, stage_key))`
- `daily_tasks (id PK, session_id FK, crop_profile_id FK, task_date, task_key, title, subtitle, category, done, created_at, updated_at, UNIQUE(session_id, task_date, task_key))`
- `chat_messages (id PK, session_id FK, role, headline, body, source_label, lang, used_fallback, created_at)`
- `scan_metadata (id PK, session_id FK, crop_name, issue_type, problem_label, confidence_level, confidence_score, steps_json, lang, created_at)` — metadata only; raw photo bytes are never persisted.
- `weather_cache (cache_key PK, lat_round, lon_round, location_label, payload_json, fetched_at, expires_at)`
- `farming_suggestion_cache (cache_key PK, lat_round, lon_round, crop_name, lang, payload_json, fetched_at, expires_at)`
- `geocode_cache (cache_key PK, lat_round, lon_round, location_label, fetched_at, expires_at)`
- `notifications (id PK, session_id FK, title, body, category, is_read, created_at)`

Every user-owned query filters explicitly on `session_id = ?` so cross-session reads or mutations fail isolation checks cleanly.

## 3. ChromaDB Collection Layout (`PersistentClient`)
- **Collection name:** `agriveda_knowledge_v1` (`embedding_function=None`, explicit vectors only)
- **Collection Metadata Recorded at Init:** `collection_version` (`v1`), `embedding_model` (`gemini-embedding-001`), `embedding_dim` (`768`), `default_embedding_disabled` (`true`), `corpus_checksum` (`empty` initially until verified guides are ingested), `source_metadata` (`[]` initially).
- **Document (Phase 3+ ingestion):** Cleaned verified text chunk (`400–500` tokens, `80`-token overlap).
- **ID:** `{filename_stem}_p{page}_c{chunk_idx}`
- **Chunk Metadata fields:**
  - `filename` (e.g. `tomato_care_guide.md`)
  - `friendly_name` (e.g. `Tomato care guide`)
  - `crop` (e.g. `tomato`, `paddy`, `chilli`, `cotton`, `general`)
  - `topic` (`disease`, `pest`, `irrigation`, `soil`, `spraying`)
  - `page` (`int`)
  - `content_hash` (`sha256` of source file for incremental rebuild detection)
