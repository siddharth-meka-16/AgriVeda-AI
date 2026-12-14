-- Migration 004: Scope daily_tasks per crop_profile_id (0 when no crop) so multi-crop plots retain independent checkmarks.

PRAGMA foreign_keys=OFF;

CREATE TABLE IF NOT EXISTS daily_tasks_v4 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    crop_profile_id INTEGER,
    profile_scope_id INTEGER NOT NULL DEFAULT 0,
    task_date TEXT NOT NULL,
    task_key TEXT NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'general',
    stage_key TEXT NOT NULL DEFAULT '',
    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
    FOREIGN KEY (crop_profile_id) REFERENCES crop_profiles(id) ON DELETE SET NULL,
    UNIQUE (session_id, profile_scope_id, task_date, task_key)
);

INSERT OR IGNORE INTO daily_tasks_v4 (
    id, session_id, crop_profile_id, profile_scope_id, task_date, task_key,
    title, subtitle, category, stage_key, done, created_at, updated_at
)
SELECT
    id, session_id, crop_profile_id, COALESCE(crop_profile_id, 0), task_date, task_key,
    title, subtitle, category, COALESCE(stage_key, ''), done, created_at, updated_at
FROM daily_tasks;

DROP TABLE daily_tasks;
ALTER TABLE daily_tasks_v4 RENAME TO daily_tasks;

CREATE INDEX IF NOT EXISTS idx_daily_tasks_session_date ON daily_tasks(session_id, profile_scope_id, task_date);

PRAGMA foreign_keys=ON;
