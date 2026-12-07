from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS heart_rate (
 id INTEGER PRIMARY KEY,
 source TEXT NOT NULL,
 raw_timestamp INTEGER NOT NULL,
 timestamp_utc TEXT NOT NULL,
 bpm INTEGER NOT NULL CHECK(bpm > 0),
 raw_type INTEGER,
 synced_at_utc TEXT NOT NULL,
 UNIQUE(source, raw_timestamp, bpm, raw_type)
);
CREATE INDEX IF NOT EXISTS idx_heart_rate_timestamp ON heart_rate(raw_timestamp);

CREATE TABLE IF NOT EXISTS sleep_sessions (
 id INTEGER PRIMARY KEY,
 source TEXT NOT NULL,
 report_date TEXT NOT NULL,
 raw_start_timestamp INTEGER NOT NULL,
 raw_end_timestamp INTEGER NOT NULL,
 start_utc TEXT NOT NULL,
 end_utc TEXT NOT NULL,
 source_utc_offset_seconds INTEGER,
 asleep_minutes INTEGER,
 deep_minutes INTEGER,
 light_minutes INTEGER,
 rem_minutes INTEGER,
 awake_minutes INTEGER,
 synced_at_utc TEXT NOT NULL,
 UNIQUE(source, raw_start_timestamp, raw_end_timestamp)
);
CREATE INDEX IF NOT EXISTS idx_sleep_sessions_start ON sleep_sessions(raw_start_timestamp);

CREATE TABLE IF NOT EXISTS sleep_stages (
 id INTEGER PRIMARY KEY,
 sleep_session_id INTEGER NOT NULL REFERENCES sleep_sessions(id) ON DELETE CASCADE,
 raw_start_timestamp INTEGER NOT NULL,
 raw_end_timestamp INTEGER NOT NULL,
 start_utc TEXT NOT NULL,
 end_utc TEXT NOT NULL,
 raw_stage_code INTEGER,
 stage_name TEXT,
 duration_seconds INTEGER NOT NULL,
 synced_at_utc TEXT NOT NULL,
 UNIQUE(sleep_session_id, raw_start_timestamp, raw_end_timestamp, raw_stage_code)
);
CREATE INDEX IF NOT EXISTS idx_sleep_stages_session ON sleep_stages(sleep_session_id);

CREATE TABLE IF NOT EXISTS daily_activity (
 id INTEGER PRIMARY KEY,
 source TEXT NOT NULL,
 activity_date TEXT NOT NULL,
 raw_timestamp INTEGER,
 steps INTEGER,
 distance_m INTEGER,
 step_calories INTEGER,
 activity_count INTEGER,
 activity_minutes INTEGER,
 active_kcal INTEGER,
 synced_at_utc TEXT NOT NULL,
 UNIQUE(source, activity_date)
);
CREATE INDEX IF NOT EXISTS idx_daily_activity_date ON daily_activity(activity_date);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


@contextmanager
def transaction(db: sqlite3.Connection):
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise

