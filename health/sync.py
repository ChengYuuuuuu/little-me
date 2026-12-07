from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import asdict, fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import keyring
from mifit import MiFit
from mifit.auth.session import Session
from mifit.chunks import merge_chunks

from health.database import connect, transaction


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "data" / "bonsai.db"
SOURCE = "xiaomi_mifit"
CN = ZoneInfo("Asia/Shanghai")
UK = ZoneInfo("Europe/London")
CREDENTIAL_SERVICE = "little-me-mi-fitness"
CREDENTIAL_ACCOUNT = "session_json"
STAGE_NAMES = {2: "deep", 3: "light", 4: "rem", 5: "awake"}


def utc_iso(epoch_s: int) -> str:
    return datetime.fromtimestamp(epoch_s, UTC).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def load_session_from_keyring() -> Session:
    raw = keyring.get_password(CREDENTIAL_SERVICE, CREDENTIAL_ACCOUNT)
    if not raw:
        raise RuntimeError("Mi Fitness session is not available in Windows Credential Manager")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("Stored Mi Fitness session is invalid JSON") from None
    allowed = {field.name for field in fields(Session)}
    try:
        return Session(**{name: value for name, value in payload.items() if name in allowed})
    except (TypeError, ValueError):
        raise RuntimeError("Stored Mi Fitness session has an invalid shape") from None


def save_session_to_keyring(session: Session) -> None:
    keyring.set_password(
        CREDENTIAL_SERVICE,
        CREDENTIAL_ACCOUNT,
        json.dumps(asdict(session), separators=(",", ":"), sort_keys=True),
    )


def _range(db: sqlite3.Connection, today: date) -> tuple[str, str]:
    latest = db.execute("SELECT MAX(raw_timestamp) FROM heart_rate").fetchone()[0]
    if latest is None:
        start = today - timedelta(days=29)
    else:
        latest_day = datetime.fromtimestamp(int(latest), CN).date()
        start = min(today, latest_day) - timedelta(days=2)
    return start.isoformat(), today.isoformat()


def _activity_range(db: sqlite3.Connection, today: date) -> tuple[str, str]:
    latest = db.execute("SELECT MAX(activity_date) FROM daily_activity").fetchone()[0]
    if latest:
        start = min(today, date.fromisoformat(latest)) - timedelta(days=2)
    else:
        epochs = [
            db.execute("SELECT MIN(raw_timestamp) FROM heart_rate").fetchone()[0],
            db.execute("SELECT MIN(raw_start_timestamp) FROM sleep_sessions").fetchone()[0],
        ]
        earliest = min((value for value in epochs if value is not None), default=None)
        start = datetime.fromtimestamp(int(earliest), CN).date() if earliest else today - timedelta(days=29)
    return start.isoformat(), today.isoformat()


def last_successful_sync(db_path: Path | str = DEFAULT_DB) -> datetime | None:
    """Return the newest successful row update, or None before the first sync."""
    db = connect(db_path)
    try:
        values = [
            db.execute(f"SELECT MAX(synced_at_utc) FROM {table}").fetchone()[0]
            for table in ("heart_rate", "sleep_sessions", "sleep_stages", "daily_activity")
        ]
    finally:
        db.close()
    latest = max((value for value in values if value), default=None)
    return None if latest is None else datetime.fromisoformat(latest.replace("Z", "+00:00"))


def most_recent_scheduled_time(now: datetime | None = None) -> datetime:
    """Most recent UK-local 12:00 or 23:00 converted to UTC."""
    now = now or datetime.now(UK)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(UK)
    candidates = []
    for day_delta in (0, -1):
        day = local.date() + timedelta(days=day_delta)
        for hour in (12, 23):
            candidates.append(datetime(day.year, day.month, day.day, hour, tzinfo=UK))
    return max(candidate for candidate in candidates if candidate <= local).astimezone(UTC)


def login_sync_is_due(
    db_path: Path | str = DEFAULT_DB, *, now: datetime | None = None
) -> tuple[bool, datetime | None, datetime]:
    last = last_successful_sync(db_path)
    scheduled = most_recent_scheduled_time(now)
    return last is None or last < scheduled, last, scheduled


def _raw_stage_rows(sleep_result: Any) -> dict[tuple[int, int], list[dict[str, Any]]]:
    rows: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for raw in sleep_result.raw:
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            continue
        try:
            key = (int(raw["bedtime"]), int(raw["wake_up_time"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        rows.setdefault(key, []).extend(item for item in raw["items"] if isinstance(item, dict))
    return rows


def sync_health(db_path: Path | str = DEFAULT_DB, *, today: date | None = None) -> dict[str, int | str]:
    today = today or datetime.now(CN).date()
    db = connect(db_path)
    start, end = _range(db, today)
    activity_start, _ = _activity_range(db, today)
    session = load_session_from_keyring()
    client = MiFit(session)
    synced_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    counts = {"heart_rate": 0, "sleep_sessions": 0, "sleep_stages": 0, "daily_activity": 0}
    try:
        heart = merge_chunks(list(client.read_chunks("heart_rate", start, end, size="week")))
        sleep = client.sleep(start, end)
        steps = merge_chunks(list(client.read_chunks("steps", activity_start, end, size="month")))
        activity = merge_chunks(list(client.read_chunks("activity_daily", activity_start, end, size="month")))
        raw_stages = _raw_stage_rows(sleep)
        steps_by_date = {str(record.date): record for record in steps.records}
        activity_by_date = {str(record.date): record for record in activity.records}
        with transaction(db):
            for activity_date in sorted(set(steps_by_date) | set(activity_by_date)):
                step = steps_by_date.get(activity_date)
                active = activity_by_date.get(activity_date)
                cur = db.execute(
                    """INSERT INTO daily_activity
                       (source,activity_date,raw_timestamp,steps,distance_m,step_calories,
                        activity_count,activity_minutes,active_kcal,synced_at_utc)
                       VALUES(?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(source,activity_date) DO UPDATE SET
                        raw_timestamp=COALESCE(excluded.raw_timestamp,daily_activity.raw_timestamp),
                        steps=COALESCE(excluded.steps,daily_activity.steps),
                        distance_m=COALESCE(excluded.distance_m,daily_activity.distance_m),
                        step_calories=COALESCE(excluded.step_calories,daily_activity.step_calories),
                        activity_count=COALESCE(excluded.activity_count,daily_activity.activity_count),
                        activity_minutes=COALESCE(excluded.activity_minutes,daily_activity.activity_minutes),
                        active_kcal=COALESCE(excluded.active_kcal,daily_activity.active_kcal),
                        synced_at_utc=excluded.synced_at_utc""",
                    (
                        SOURCE, activity_date,
                        getattr(step, "epoch_s", None) or getattr(active, "epoch_s", None),
                        getattr(step, "steps", None), getattr(step, "distance_m", None),
                        getattr(step, "step_calories", None), getattr(active, "activity_count", None),
                        getattr(active, "activity_min", None), getattr(active, "active_kcal", None), synced_at,
                    ),
                )
                counts["daily_activity"] += cur.rowcount

            for point in heart.records:
                cur = db.execute(
                    """INSERT INTO heart_rate
                       (source,raw_timestamp,timestamp_utc,bpm,raw_type,synced_at_utc)
                       VALUES(?,?,?,?,?,?)
                       ON CONFLICT(source,raw_timestamp,bpm,raw_type) DO UPDATE SET
                         timestamp_utc=excluded.timestamp_utc,
                         synced_at_utc=excluded.synced_at_utc""",
                    (SOURCE, point.epoch_s, utc_iso(point.epoch_s), point.bpm, point.kind, synced_at),
                )
                counts["heart_rate"] += cur.rowcount

            for report in sleep.records:
                for item in report.sessions:
                    cur = db.execute(
                        """INSERT INTO sleep_sessions
                           (source,report_date,raw_start_timestamp,raw_end_timestamp,start_utc,end_utc,
                            source_utc_offset_seconds,asleep_minutes,deep_minutes,light_minutes,
                            rem_minutes,awake_minutes,synced_at_utc)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(source,raw_start_timestamp,raw_end_timestamp) DO UPDATE SET
                            report_date=excluded.report_date,start_utc=excluded.start_utc,
                            end_utc=excluded.end_utc,source_utc_offset_seconds=excluded.source_utc_offset_seconds,
                            asleep_minutes=excluded.asleep_minutes,deep_minutes=excluded.deep_minutes,
                            light_minutes=excluded.light_minutes,rem_minutes=excluded.rem_minutes,
                            awake_minutes=excluded.awake_minutes,synced_at_utc=excluded.synced_at_utc""",
                        (
                            SOURCE, report.date, item.start_epoch_s, item.end_epoch_s,
                            utc_iso(item.start_epoch_s), utc_iso(item.end_epoch_s), item.utc_offset_s,
                            item.asleep_min, item.deep_min, item.light_min, item.rem_min,
                            item.awake_min, synced_at,
                        ),
                    )
                    counts["sleep_sessions"] += cur.rowcount
                    session_id = db.execute(
                        """SELECT id FROM sleep_sessions
                           WHERE source=? AND raw_start_timestamp=? AND raw_end_timestamp=?""",
                        (SOURCE, item.start_epoch_s, item.end_epoch_s),
                    ).fetchone()[0]
                    for stage in raw_stages.get((item.start_epoch_s, item.end_epoch_s), []):
                        try:
                            stage_start = int(stage.get("start_time", stage.get("start")))
                            stage_end = int(stage.get("end_time", stage.get("end")))
                        except (TypeError, ValueError, OverflowError):
                            continue
                        raw_code = stage.get("state")
                        raw_code = raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else None
                        name = STAGE_NAMES.get(raw_code, "unknown")
                        stage_cur = db.execute(
                            """INSERT INTO sleep_stages
                               (sleep_session_id,raw_start_timestamp,raw_end_timestamp,start_utc,end_utc,
                                raw_stage_code,stage_name,duration_seconds,synced_at_utc)
                               VALUES(?,?,?,?,?,?,?,?,?)
                               ON CONFLICT(sleep_session_id,raw_start_timestamp,raw_end_timestamp,raw_stage_code)
                               DO UPDATE SET start_utc=excluded.start_utc,end_utc=excluded.end_utc,
                                stage_name=excluded.stage_name,duration_seconds=excluded.duration_seconds,
                                synced_at_utc=excluded.synced_at_utc""",
                            (
                                session_id, stage_start, stage_end, utc_iso(stage_start), utc_iso(stage_end),
                                raw_code, name, max(0, stage_end - stage_start), synced_at,
                            ),
                        )
                        counts["sleep_stages"] += stage_cur.rowcount
        save_session_to_keyring(client.session)
        return {"status": "success", "start": start, "end": end, **counts}
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize Xiaomi health data into bonsai.db")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument(
        "--login-check",
        action="store_true",
        help="sync only when the latest UK 12:00/23:00 run was missed",
    )
    args = parser.parse_args()
    if args.login_check:
        due, last, scheduled = login_sync_is_due(args.db)
        if not due:
            print(
                json.dumps(
                    {
                        "status": "not_due",
                        "last_success_utc": last.isoformat() if last else None,
                        "last_scheduled_utc": scheduled.isoformat(),
                    },
                    sort_keys=True,
                )
            )
            return
    result = sync_health(args.db)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

