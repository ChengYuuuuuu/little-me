from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from health.database import connect
from health.sync import most_recent_scheduled_time
from health.daemon import next_schedule


def test_health_schema_is_additive(tmp_path):
    path = tmp_path / "bonsai.db"
    db = connect(path)
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"heart_rate", "sleep_sessions", "sleep_stages", "daily_activity"} <= tables
    assert "hourly_weather" not in tables


def test_health_unique_constraints_are_idempotent(tmp_path):
    db = connect(tmp_path / "bonsai.db")
    values = ("xiaomi_mifit", 1000, "1970-01-01T00:16:40Z", 70, 0, "2026-01-01T00:00:00Z")
    sql = """INSERT INTO heart_rate
      (source,raw_timestamp,timestamp_utc,bpm,raw_type,synced_at_utc) VALUES(?,?,?,?,?,?)
      ON CONFLICT(source,raw_timestamp,bpm,raw_type) DO UPDATE SET synced_at_utc=excluded.synced_at_utc"""
    db.execute(sql, values)
    db.execute(sql, values)
    assert db.execute("SELECT COUNT(*) FROM heart_rate").fetchone()[0] == 1


def test_daily_activity_is_additive_and_idempotent(tmp_path):
    db = connect(tmp_path / "bonsai.db")
    values = ("xiaomi_mifit", "2026-11-01", 1793491200, 8381, 4794, 283, 10, 24, 522, "2026-12-06T00:00:00Z")
    sql = """INSERT INTO daily_activity
      (source,activity_date,raw_timestamp,steps,distance_m,step_calories,activity_count,activity_minutes,active_kcal,synced_at_utc)
      VALUES(?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(source,activity_date) DO UPDATE SET steps=excluded.steps,synced_at_utc=excluded.synced_at_utc"""
    db.execute(sql, values)
    db.execute(sql, values)
    row = db.execute("SELECT * FROM daily_activity").fetchone()
    assert row["steps"] == 8381
    assert row["activity_minutes"] == 24
    assert db.execute("SELECT COUNT(*) FROM daily_activity").fetchone()[0] == 1


def test_most_recent_uk_schedule_handles_before_noon_and_dst():
    assert most_recent_scheduled_time(datetime(2026, 11, 22, 10, tzinfo=UTC)) == datetime(
        2026, 11, 21, 23, tzinfo=UTC
    )
    # July is BST: UK noon is 11:00 UTC.
    assert most_recent_scheduled_time(datetime(2026, 7, 4, 11, 30, tzinfo=UTC)) == datetime(
        2026, 7, 4, 11, tzinfo=UTC
    )


def test_daemon_next_schedule_uses_uk_wall_clock():
    assert next_schedule(datetime(2026, 7, 4, 10, tzinfo=UTC)).isoformat() == (
        "2026-07-04T12:00:00+01:00"
    )
    assert next_schedule(datetime(2026, 11, 22, 23, 1, tzinfo=UTC)).isoformat() == (
        "2026-11-23T12:00:00+00:00"
    )
