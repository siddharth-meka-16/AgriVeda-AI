-- Migration 001: Initial AgriVeda Phase 1 Foundation Schema
-- Strict anonymous session ownership, normalized constraints, zero raw media blobs.

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    preferred_lang TEXT NOT NULL DEFAULT 'English',
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crop_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_name TEXT NOT NULL,
    variety TEXT NOT NULL DEFAULT '',
    soil_type TEXT NOT NULL DEFAULT '',
    growth_stage TEXT NOT NULL DEFAULT '',
    location_label TEXT NOT NULL DEFAULT 'Vijayawada',
    lat REAL,
    lon REAL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    UNIQUE (session_id, crop_name)
);

CREATE TABLE IF NOT EXISTS growth_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_profile_id INTEGER NOT NULL,
    stage_key TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    day_start INTEGER NOT NULL CHECK (day_start >= 0),
    day_end INTEGER NOT NULL CHECK (day_end >= day_start),
    guidance_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    FOREIGN KEY (crop_profile_id) REFERENCES crop_profiles(id) ON DELETE CASCADE,
    UNIQUE (session_id, crop_profile_id, stage_key)
);

CREATE TABLE IF NOT EXISTS daily_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_profile_id INTEGER,
    task_date TEXT NOT NULL,
    task_key TEXT NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'general',
    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    FOREIGN KEY (crop_profile_id) REFERENCES crop_profiles(id) ON DELETE SET NULL,
    UNIQUE (session_id, task_date, task_key)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    headline TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    source_label TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT 'English',
    used_fallback INTEGER NOT NULL DEFAULT 0 CHECK (used_fallback IN (0, 1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scan_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_name TEXT NOT NULL DEFAULT '',
    issue_type TEXT NOT NULL DEFAULT 'unclear',
    problem_label TEXT NOT NULL DEFAULT '',
    confidence_level TEXT NOT NULL DEFAULT 'low',
    confidence_score REAL NOT NULL DEFAULT 0.0 CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0),
    steps_json TEXT NOT NULL DEFAULT '[]',
    lang TEXT NOT NULL DEFAULT 'English',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS weather_cache (
    cache_key TEXT PRIMARY KEY,
    lat_round REAL NOT NULL,
    lon_round REAL NOT NULL,
    location_label TEXT NOT NULL DEFAULT 'Vijayawada',
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS farming_suggestion_cache (
    cache_key TEXT PRIMARY KEY,
    lat_round REAL NOT NULL,
    lon_round REAL NOT NULL,
    crop_name TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT 'English',
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS geocode_cache (
    cache_key TEXT PRIMARY KEY,
    lat_round REAL NOT NULL,
    lon_round REAL NOT NULL,
    location_label TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'advisory',
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_crop_profiles_session ON crop_profiles(session_id, is_active);
CREATE INDEX IF NOT EXISTS idx_growth_schedules_session ON growth_schedules(session_id, crop_profile_id);
CREATE INDEX IF NOT EXISTS idx_daily_tasks_session_date ON daily_tasks(session_id, task_date);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session_created ON chat_messages(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_scan_metadata_session_created ON scan_metadata(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_session_read ON notifications(session_id, is_read);
