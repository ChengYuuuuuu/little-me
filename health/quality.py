from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from health.sync import DEFAULT_DB


UTC = ZoneInfo("UTC")
LONDON = ZoneInfo("Europe/London")
SHANGHAI = ZoneInfo("Asia/Shanghai")


def iso(epoch_s: int, zone: ZoneInfo) -> str:
    return datetime.fromtimestamp(epoch_s, zone).isoformat(timespec="seconds")


def analyse(db_path: Path | str = DEFAULT_DB) -> dict:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    heart = list(db.execute("SELECT * FROM heart_rate ORDER BY raw_timestamp"))
    stamps = [row["raw_timestamp"] for row in heart]
    intervals = [b - a for a, b in zip(stamps, stamps[1:]) if b > a]
    median = statistics.median(intervals) if intervals else None
    expected = 600
    missing_slots = sum(max(0, round(delta / expected) - 1) for delta in intervals)
    expected_slots = len(heart) + missing_slots

    bins = Counter()
    for delta in intervals:
        if delta <= 60:
            bins["<=1m"] += 1
        elif delta <= 300:
            bins["1-5m"] += 1
        elif delta <= 600:
            bins["5-10m"] += 1
        elif delta <= 1200:
            bins["10-20m"] += 1
        elif delta <= 1800:
            bins["20-30m"] += 1
        elif delta <= 21600:
            bins["30m-6h"] += 1
        else:
            bins[">6h"] += 1

    sample = []
    for row in heart[:100]:
        timestamp = row["raw_timestamp"]
        sample.append(
            {
                "raw_timestamp": timestamp,
                "utc": iso(timestamp, UTC),
                "europe_london": iso(timestamp, LONDON),
                "asia_shanghai": iso(timestamp, SHANGHAI),
                "bpm": row["bpm"],
            }
        )

    session_summary = db.execute(
        """SELECT COUNT(*) sessions,
                  COALESCE(SUM(rem_minutes IS NULL),0) rem_null,
                  COALESCE(SUM(rem_minutes = 0),0) rem_zero,
                  COALESCE(SUM(rem_minutes > 0),0) rem_positive
           FROM sleep_sessions"""
    ).fetchone()
    stage_counts = dict(
        db.execute(
            "SELECT COALESCE(CAST(raw_stage_code AS TEXT),'null'),COUNT(*) "
            "FROM sleep_stages GROUP BY raw_stage_code ORDER BY raw_stage_code"
        )
    )
    result = {
        "heart_rate": {
            "records": len(heart),
            "coverage_start_utc": iso(stamps[0], UTC) if stamps else None,
            "coverage_end_utc": iso(stamps[-1], UTC) if stamps else None,
            "intervals": len(intervals),
            "min_interval_seconds": min(intervals) if intervals else None,
            "median_interval_seconds": median,
            "max_interval_seconds": max(intervals) if intervals else None,
            "interval_distribution": {
                name: bins[name]
                for name in (
                    "<=1m", "1-5m", "5-10m", "10-20m",
                    "20-30m", "30m-6h", ">6h",
                )
            },
            "estimated_expected_interval_seconds": expected,
            "estimated_missing_slots": missing_slots,
            "estimated_missing_rate": missing_slots / expected_slots if expected_slots else None,
            "duplicate_rate": (len(heart) - len(set(stamps))) / len(heart) if heart else None,
        },
        "sleep": {
            "sessions": session_summary["sessions"],
            "sessions_rem_null": session_summary["rem_null"],
            "sessions_rem_zero": session_summary["rem_zero"],
            "sessions_rem_positive": session_summary["rem_positive"],
            "raw_stage_code_counts": stage_counts,
        },
        "continuous_100": sample,
    }
    db.close()
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--sample-output", type=Path)
    args = parser.parse_args()
    result = analyse(args.db)
    if args.sample_output:
        args.sample_output.parent.mkdir(parents=True, exist_ok=True)
        lines = ["raw_timestamp\tutc\teurope_london\tasia_shanghai\tbpm"]
        for row in result["continuous_100"]:
            lines.append(
                "\t".join(
                    str(row[key])
                    for key in (
                        "raw_timestamp", "utc", "europe_london", "asia_shanghai", "bpm"
                    )
                )
            )
        args.sample_output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

