-- Migration 003: Extensible multi-plot crop support, stage-aware daily tasks, and persistent reminders.

PRAGMA foreign_keys=OFF;

CREATE TABLE IF NOT EXISTS crop_profiles_v3 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_name TEXT NOT NULL,
    variety TEXT NOT NULL DEFAULT '',
    soil_type TEXT NOT NULL DEFAULT '',
    growth_stage TEXT NOT NULL DEFAULT '',
    location_label TEXT NOT NULL DEFAULT 'Vijayawada',
    lat REAL,
    lon REAL,
    planted_date TEXT,
    plot_label TEXT NOT NULL DEFAULT 'Plot 1',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    UNIQUE (session_id, crop_name, plot_label)
);

INSERT INTO crop_profiles_v3 (
    id, session_id, crop_name, variety, soil_type, growth_stage,
    location_label, lat, lon, planted_date, plot_label, is_active, created_at, updated_at
)
SELECT
    id, session_id, crop_name, variety, soil_type, growth_stage,
    location_label, lat, lon, planted_date, COALESCE(NULLIF(plot_label, ''), 'Plot 1'),
    is_active, created_at, updated_at
FROM crop_profiles;

DROP TABLE crop_profiles;
ALTER TABLE crop_profiles_v3 RENAME TO crop_profiles;
CREATE INDEX IF NOT EXISTS idx_crop_profiles_session ON crop_profiles(session_id, is_active);

PRAGMA foreign_keys=ON;

ALTER TABLE daily_tasks ADD COLUMN stage_key TEXT NOT NULL DEFAULT '';
ALTER TABLE notifications ADD COLUMN dedup_key TEXT NOT NULL DEFAULT '';
ALTER TABLE notifications ADD COLUMN event_date TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_notifications_dedup ON notifications(session_id, event_date, dedup_key);
