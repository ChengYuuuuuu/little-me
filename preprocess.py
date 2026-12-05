"""Reproducible cleaning and temporal aggregation for the 15-day analysis window.

This module is read-only with respect to bonsai.db.  It writes derived CSV/JSON
artifacts to data/processed and deliberately performs no filtering, interpolation,
normalisation, cross-source alignment, or feature extraction beyond the requested
aggregations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "bonsai.db"
DEFAULT_OUTPUT = ROOT / "data" / "processed"
START = pd.Timestamp("2026-11-07T00:00:00Z")
END = pd.Timestamp("2026-11-22T00:00:00Z")
LOCAL_ZONE = "Europe/London"
HR_MAX_HOLD_SECONDS = 600
AUDIO_NOMINAL_SECONDS = 0.1
AUDIO_BREAK_MS = 250
WEATHER_FIELDS = [
    "temperature_2m", "relative_humidity_2m", "cloud_cover", "precipitation",
    "sunshine_duration", "weather_code", "wind_speed_10m",
]


def _iso(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True).dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ").str.replace(
        ".000000Z", "Z", regex=False
    )


def _local_iso(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, format="mixed").dt.tz_convert(LOCAL_ZONE).map(
        lambda value: value.isoformat()
    )


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, na_rep="", lineterminator="\n")


def _quality(coverage: float) -> str:
    if coverage <= 0:
        return "missing"
    if coverage >= 0.8:
        return "good"
    return "partial"


def _weather(db: sqlite3.Connection, output: Path, report: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    source = pd.read_sql_query(
        """SELECT * FROM hourly_weather
           WHERE data_type='historical' AND weather_timestamp_utc>=? AND weather_timestamp_utc<?
           ORDER BY weather_timestamp_utc, retrieval_timestamp_utc""",
        db, params=(START.isoformat().replace("+00:00", "Z"), END.isoformat().replace("+00:00", "Z")),
    )
    source["timestamp_utc"] = pd.to_datetime(source["weather_timestamp_utc"], utc=True)
    duplicates = int(source.duplicated(["weather_timestamp_utc"], keep=False).sum())
    invalid = {
        "temperature_2m": int((~source.temperature_2m.between(-90, 60) & source.temperature_2m.notna()).sum()),
        "relative_humidity_2m": int((~source.relative_humidity_2m.between(0, 100) & source.relative_humidity_2m.notna()).sum()),
        "cloud_cover": int((~source.cloud_cover.between(0, 100) & source.cloud_cover.notna()).sum()),
        "precipitation": int(((source.precipitation < 0) & source.precipitation.notna()).sum()),
        "sunshine_duration": int((~source.sunshine_duration.between(0, 3600) & source.sunshine_duration.notna()).sum()),
        "weather_code": int((~source.weather_code.between(0, 99) & source.weather_code.notna()).sum()),
        "wind_speed_10m": int(((source.wind_speed_10m < 0) & source.wind_speed_10m.notna()).sum()),
    }
    index = pd.DataFrame({"timestamp_utc": pd.date_range(START, END, freq="1h", inclusive="left")})
    keep = ["timestamp_utc", "weather_timestamp_utc", "retrieval_timestamp_utc", "source", "data_type",
            *WEATHER_FIELDS, "units_json", "data_quality", "request_id"]
    hourly = index.merge(source[keep], on="timestamp_utc", how="left", validate="one_to_one")
    hourly.insert(1, "timestamp_local", _local_iso(hourly.timestamp_utc))
    hourly["hour_present"] = hourly.weather_timestamp_utc.notna()
    hourly["quality_flag"] = np.where(hourly.hour_present, hourly.data_quality.fillna("partial"), "missing")
    hourly["timestamp_utc"] = _iso(hourly.timestamp_utc)
    daily_base = hourly.copy()
    daily_base["date_utc"] = pd.to_datetime(daily_base.timestamp_utc, utc=True).dt.strftime("%Y-%m-%d")
    daily = daily_base.groupby("date_utc", sort=True).agg(
        mean_temperature_2m=("temperature_2m", "mean"),
        min_temperature_2m=("temperature_2m", "min"),
        max_temperature_2m=("temperature_2m", "max"),
        mean_relative_humidity_2m=("relative_humidity_2m", "mean"),
        mean_cloud_cover=("cloud_cover", "mean"),
        total_precipitation=("precipitation", "sum"),
        total_sunshine_duration=("sunshine_duration", "sum"),
        mean_wind_speed_10m=("wind_speed_10m", "mean"),
        observed_hours=("hour_present", "sum"),
    ).reset_index()
    daily["expected_hours"] = 24
    daily["coverage"] = daily.observed_hours / daily.expected_hours
    daily["quality_flag"] = daily.coverage.map(_quality)
    _write_csv(hourly, output / "weather_hourly.csv")
    _write_csv(daily, output / "weather_daily.csv")
    forecast = pd.read_sql_query(
        """SELECT COUNT(*) records, COUNT(DISTINCT weather_timestamp_utc) distinct_hours,
                  MIN(weather_timestamp_utc) min_time, MAX(weather_timestamp_utc) max_time
           FROM hourly_weather WHERE data_type='forecast'
             AND weather_timestamp_utc>=? AND weather_timestamp_utc<?""", db,
        params=(START.isoformat().replace("+00:00", "Z"), END.isoformat().replace("+00:00", "Z")),
    ).iloc[0].to_dict()
    report["weather"] = {
        "historical_input_records": len(source), "expected_hours": 360,
        "distinct_hours": int(source.weather_timestamp_utc.nunique()),
        "duplicate_timestamp_rows": duplicates,
        "missing_values": {name: int(source[name].isna().sum()) for name in WEATHER_FIELDS},
        "invalid_values": invalid, "forecast_retained_in_database": forecast,
        "hourly_output_records": len(hourly), "daily_output_records": len(daily),
    }
    return hourly, daily


def _weighted_stats(rows: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    subset = rows[(rows.timestamp >= start) & (rows.timestamp < end)]
    if subset.empty:
        return {"sample_mean_bpm": np.nan, "time_weighted_mean_bpm": np.nan,
                "median_bpm": np.nan, "min_bpm": np.nan, "max_bpm": np.nan,
                "std_bpm": np.nan, "sample_count": 0, "coverage": 0.0,
                "covered_seconds": 0.0, "quality_flag": "missing"}
    weighted_sum = 0.0
    covered = 0.0
    all_times = rows.timestamp.tolist()
    all_values = rows.bpm.tolist()
    positions = rows.index[subset.index]
    for pos in positions:
        t0 = max(all_times[pos], start)
        next_time = all_times[pos + 1] if pos + 1 < len(all_times) else end
        t1 = min(next_time, all_times[pos] + pd.Timedelta(seconds=HR_MAX_HOLD_SECONDS), end)
        seconds = max(0.0, (t1 - t0).total_seconds())
        weighted_sum += all_values[pos] * seconds
        covered += seconds
    duration = (end - start).total_seconds()
    return {
        "sample_mean_bpm": float(subset.bpm.mean()),
        "time_weighted_mean_bpm": weighted_sum / covered if covered else np.nan,
        "median_bpm": float(subset.bpm.median()), "min_bpm": int(subset.bpm.min()),
        "max_bpm": int(subset.bpm.max()),
        "std_bpm": float(subset.bpm.std(ddof=1)) if len(subset) > 1 else np.nan,
        "sample_count": len(subset), "coverage": covered / duration,
        "covered_seconds": covered, "quality_flag": _quality(covered / duration),
    }


def _heart_rate(db: sqlite3.Connection, output: Path, report: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = pd.read_sql_query(
        """SELECT * FROM heart_rate WHERE timestamp_utc>=? AND timestamp_utc<? ORDER BY raw_timestamp""",
        db, params=(START.isoformat().replace("+00:00", "Z"), END.isoformat().replace("+00:00", "Z")),
    )
    rows["timestamp"] = pd.to_datetime(rows.timestamp_utc, utc=True)
    rows = rows.reset_index(drop=True)
    invalid = int(((rows.bpm <= 0) | (rows.bpm > 240)).sum())
    intervals = rows.raw_timestamp.diff().dropna()
    hourly_records = []
    for window in pd.date_range(START, END, freq="1h", inclusive="left"):
        hourly_records.append({"timestamp_utc": window, "timestamp_local": window.tz_convert(LOCAL_ZONE).isoformat(),
                               **_weighted_stats(rows, window, window + pd.Timedelta(hours=1))})
    hourly = pd.DataFrame(hourly_records)
    daily_records = []
    for day in pd.date_range(START, END, freq="1D", inclusive="left"):
        daily_records.append({"date_utc": day.strftime("%Y-%m-%d"),
                              **_weighted_stats(rows, day, day + pd.Timedelta(days=1))})
    daily = pd.DataFrame(daily_records)
    hourly["timestamp_utc"] = _iso(hourly.timestamp_utc)
    _write_csv(hourly, output / "heart_rate_hourly.csv")
    _write_csv(daily, output / "heart_rate_daily.csv")
    report["heart_rate"] = {
        "input_records": len(rows), "missing_values": {name: int(rows[name].isna().sum()) for name in rows.columns if name != "timestamp"},
        "invalid_bpm_records": invalid, "bpm_min": int(rows.bpm.min()), "bpm_max": int(rows.bpm.max()),
        "duplicate_timestamps": int(rows.raw_timestamp.duplicated().sum()),
        "raw_type_counts": {str(k): int(v) for k, v in rows.raw_type.value_counts(dropna=False).items()},
        "raw_type_definition": "Source-owned sample-type integer; the available MiFit client does not interpret its values.",
        "interval_seconds_top": {str(int(k)): int(v) for k, v in intervals.value_counts().head(20).items()},
        "gaps_over_10_minutes": int((intervals > HR_MAX_HOLD_SECONDS).sum()),
        "max_gap_seconds": int(intervals.max()), "max_hold_seconds": HR_MAX_HOLD_SECONDS,
        "hourly_output_records": len(hourly), "daily_output_records": len(daily),
        "mean_absolute_difference_sample_vs_weighted_hourly_bpm": float(
            (hourly.sample_mean_bpm - hourly.time_weighted_mean_bpm).abs().mean()
        ),
    }
    return hourly, daily


def _sleep(db: sqlite3.Connection, output: Path, report: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    start_epoch, end_epoch = int(START.timestamp()), int(END.timestamp())
    sessions = pd.read_sql_query(
        """SELECT * FROM sleep_sessions WHERE raw_end_timestamp>? AND raw_start_timestamp<?
           ORDER BY raw_start_timestamp""", db, params=(start_epoch, end_epoch),
    )
    stages = pd.read_sql_query(
        """SELECT st.* FROM sleep_stages st JOIN sleep_sessions ss ON ss.id=st.sleep_session_id
           WHERE ss.raw_end_timestamp>? AND ss.raw_start_timestamp<? ORDER BY st.raw_start_timestamp""",
        db, params=(start_epoch, end_epoch),
    )
    sessions["start_timestamp"] = pd.to_datetime(sessions.start_utc, utc=True)
    sessions["end_timestamp"] = pd.to_datetime(sessions.end_utc, utc=True)
    sessions["start_local"] = _local_iso(sessions.start_timestamp)
    sessions["end_local"] = _local_iso(sessions.end_timestamp)
    sessions["sleep_date_local"] = sessions.end_timestamp.dt.tz_convert(LOCAL_ZONE).dt.strftime("%Y-%m-%d")
    sessions["elapsed_minutes"] = (sessions.raw_end_timestamp - sessions.raw_start_timestamp) / 60
    stage_summary = stages.groupby("sleep_session_id").agg(
        stage_record_count=("id", "count"), stage_duration_seconds=("duration_seconds", "sum")
    ) if len(stages) else pd.DataFrame(columns=["stage_record_count", "stage_duration_seconds"])
    sessions = sessions.merge(stage_summary, left_on="id", right_index=True, how="left")
    sessions[["stage_record_count", "stage_duration_seconds"]] = sessions[["stage_record_count", "stage_duration_seconds"]].fillna(0)
    sessions["stage_data_coverage"] = sessions.stage_duration_seconds / (sessions.elapsed_minutes * 60)
    sessions["duration_consistent"] = (sessions.elapsed_minutes - (sessions.asleep_minutes + sessions.awake_minutes.fillna(0))).abs() <= 1
    sessions["stage_duration_consistent"] = (sessions.stage_duration_seconds - sessions.elapsed_minutes * 60).abs() <= 60
    sessions["sleep_components_consistent"] = (
        (sessions.deep_minutes.fillna(0) + sessions.light_minutes.fillna(0) + sessions.rem_minutes.fillna(0)
         - sessions.asleep_minutes).abs() <= 1
    )
    sessions["session_type"] = "nap"
    main_idx = sessions.groupby("sleep_date_local").asleep_minutes.idxmax()
    sessions.loc[main_idx, "session_type"] = "main_sleep"
    cleaned_columns = [
        "id", "source", "report_date", "sleep_date_local", "session_type", "raw_start_timestamp",
        "raw_end_timestamp", "start_utc", "end_utc", "start_local", "end_local",
        "source_utc_offset_seconds", "elapsed_minutes", "asleep_minutes", "deep_minutes",
        "light_minutes", "rem_minutes", "awake_minutes", "stage_record_count",
        "stage_duration_seconds", "stage_data_coverage", "duration_consistent",
        "stage_duration_consistent", "sleep_components_consistent", "synced_at_utc",
    ]
    cleaned = sessions[cleaned_columns].copy()
    daily_records = []
    for date_value, group in sessions.groupby("sleep_date_local", sort=True):
        main = group[group.session_type == "main_sleep"]
        naps = group[group.session_type == "nap"]
        daily_records.append({
            "sleep_date_local": date_value, "total_sleep_duration_minutes": group.asleep_minutes.sum(),
            "main_sleep_duration_minutes": main.asleep_minutes.sum(), "nap_duration_minutes": naps.asleep_minutes.sum(),
            "deep_sleep_duration_minutes": group.deep_minutes.sum(min_count=1),
            "light_sleep_duration_minutes": group.light_minutes.sum(min_count=1),
            "rem_duration_minutes": group.rem_minutes.sum(min_count=1),
            "awake_duration_minutes": group.awake_minutes.sum(min_count=1),
            "main_sleep_onset_utc": main.start_utc.min(), "main_sleep_wake_utc": main.end_utc.max(),
            "main_sleep_onset_local": main.start_local.min(), "main_sleep_wake_local": main.end_local.max(),
            "session_count": len(group), "main_sleep_session_count": len(main), "nap_session_count": len(naps),
            "sessions_with_stage_data": int((group.stage_record_count > 0).sum()),
            "stage_data_coverage": group.stage_duration_seconds.sum() / (group.elapsed_minutes.sum() * 60),
            "quality_flag": "good" if (group.stage_data_coverage >= 0.8).all() else "partial",
        })
    daily = pd.DataFrame(daily_records)
    _write_csv(cleaned, output / "sleep_sessions_cleaned.csv")
    _write_csv(daily, output / "sleep_daily.csv")
    report["sleep"] = {
        "input_sessions": len(sessions), "input_stage_records": len(stages),
        "main_sleep_sessions": int((sessions.session_type == "main_sleep").sum()),
        "nap_sessions": int((sessions.session_type == "nap").sum()),
        "sessions_without_stage_data": int((sessions.stage_record_count == 0).sum()),
        "rem_missing_sessions": int(sessions.rem_minutes.isna().sum()),
        "duration_inconsistent_sessions": int((~sessions.duration_consistent).sum()),
        "stage_duration_inconsistent_sessions": int((~sessions.stage_duration_consistent).sum()),
        "component_inconsistent_sessions": int((~sessions.sleep_components_consistent).sum()),
        "report_date_differs_from_local_wake_date": int((sessions.report_date != sessions.sleep_date_local).sum()),
        "session_output_records": len(cleaned), "daily_output_records": len(daily),
    }
    return cleaned, daily


def _audio_aggregate(raw: pd.DataFrame, frequency: str, seconds: int) -> pd.DataFrame:
    data = raw.copy()
    data["period_start"] = data.timestamp.dt.floor(frequency)
    grouped = data.groupby(["session_id", "segment_id", "period_start"], sort=True, observed=True)
    result = grouped.agg(
        rms_mean_square=("rms", lambda values: math.sqrt(float(np.mean(np.square(values))))),
        peak_max=("peak", "max"), intensity_mean=("intensity", "mean"),
        variation_mean=("variation", "mean"), event_active_window_count=("event", "sum"),
        sample_count=("id", "count"), first_seq=("seq", "min"), last_seq=("seq", "max"),
        first_uptime_ms=("uptime_ms", "min"), last_uptime_ms=("uptime_ms", "max"),
    ).reset_index()
    result["period_end_utc"] = result.period_start + pd.to_timedelta(seconds, unit="s")
    result["period_start_local"] = _local_iso(result.period_start)
    result["coverage"] = (result.sample_count * AUDIO_NOMINAL_SECONDS / seconds).clip(upper=1)
    result["quality_flag"] = result.coverage.map(_quality)
    result = result.rename(columns={"period_start": "period_start_utc"})
    result["period_start_utc"] = _iso(result.period_start_utc)
    result["period_end_utc"] = _iso(result.period_end_utc)
    return result


def _audio(db: sqlite3.Connection, output: Path, report: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    raw = pd.read_sql_query("SELECT * FROM audio_features ORDER BY session_id, seq", db)
    raw["received_timestamp"] = pd.to_datetime(raw.received_at_utc, utc=True, format="mixed")
    anchors = raw.groupby("session_id", sort=False).agg(
        anchor_received=("received_timestamp", "first"), anchor_uptime_ms=("uptime_ms", "first")
    )
    raw = raw.merge(anchors, left_on="session_id", right_index=True, how="left", validate="many_to_one")
    raw["timestamp"] = raw.anchor_received + pd.to_timedelta(raw.uptime_ms - raw.anchor_uptime_ms, unit="ms")
    raw["receive_offset_ms"] = (raw.received_timestamp - raw.timestamp).dt.total_seconds() * 1000
    raw["previous_seq"] = raw.groupby("session_id").seq.shift()
    raw["previous_uptime_ms"] = raw.groupby("session_id").uptime_ms.shift()
    raw["seq_gap"] = raw.seq - raw.previous_seq
    raw["uptime_gap_ms"] = raw.uptime_ms - raw.previous_uptime_ms
    raw["segment_break"] = raw.previous_seq.isna() | (raw.seq_gap != 1) | (raw.uptime_gap_ms > AUDIO_BREAK_MS) | (raw.uptime_gap_ms <= 0)
    raw["segment_id"] = raw.groupby("session_id").segment_break.cumsum().astype(int)
    raw["device_timestamp_utc_estimated"] = _iso(raw.timestamp)
    raw["timestamp_local"] = _local_iso(raw.timestamp)
    raw["received_at_local"] = _local_iso(raw.received_timestamp)
    raw["nominal_sample_duration_seconds"] = AUDIO_NOMINAL_SECONDS
    columns = ["id", "device_timestamp_utc_estimated", "timestamp_local", "received_at_utc", "received_at_local",
               "receive_offset_ms", "session_id", "segment_id", "device_id", "seq",
               "uptime_ms", "rms", "peak", "intensity", "variation", "event", "seq_gap", "uptime_gap_ms",
               "segment_break", "nominal_sample_duration_seconds"]
    raw_output = raw[columns].copy()
    one_second = _audio_aggregate(raw, "1s", 1)
    one_minute = _audio_aggregate(raw, "1min", 60)
    _write_csv(raw_output, output / "audio_100ms.csv")
    _write_csv(one_second, output / "audio_1s.csv")
    _write_csv(one_minute, output / "audio_1min.csv")
    sessions = {}
    for session_id, group in raw.groupby("session_id", sort=True):
        sessions[session_id] = {
            "records": len(group), "segments": int(group.segment_id.nunique()),
            "first_received_utc": group.received_at_utc.min(), "last_received_utc": group.received_at_utc.max(),
            "first_device_timestamp_utc_estimated": group.device_timestamp_utc_estimated.min(),
            "last_device_timestamp_utc_estimated": group.device_timestamp_utc_estimated.max(),
            "seq_missing_count": int((group.seq_gap.fillna(1).clip(lower=1) - 1).sum()),
            "event_active_windows": int(group.event.sum()),
            "median_uptime_interval_ms": float(group.uptime_gap_ms.dropna().median()),
            "effective_rate_hz_from_uptime": float(1000 / group.uptime_gap_ms.dropna().median()),
            "max_uptime_gap_ms": int(group.uptime_gap_ms.dropna().max()),
            "median_receive_offset_ms": float(group.receive_offset_ms.median()),
            "max_absolute_receive_offset_ms": float(group.receive_offset_ms.abs().max()),
        }
    report["audio"] = {
        "input_records": len(raw), "sessions": sessions,
        "duplicate_session_seq": int(raw.duplicated(["session_id", "seq"]).sum()),
        "invalid_values": {name: int((~raw[name].between(0, 1)).sum()) for name in ["rms", "peak", "intensity", "variation"]},
        "peak_less_than_rms": int((raw.peak < raw.rms).sum()), "event_active_windows": int(raw.event.sum()),
        "feature_ranges": {name: {"min": float(raw[name].min()), "max": float(raw[name].max())}
                           for name in ["rms", "peak", "intensity", "variation"]},
        "raw_output_records": len(raw_output), "one_second_output_records": len(one_second),
        "one_minute_output_records": len(one_minute),
    }
    return raw_output, one_second, one_minute


def _dictionary(output: Path) -> pd.DataFrame:
    rows = []
    def add(dataset, field, dtype, unit, source, resolution, method):
        rows.append({"dataset": dataset, "field_name": field, "data_type": dtype, "unit": unit,
                     "source": source, "time_resolution": resolution, "processing_method": method})
    weather_common = {
        "temperature_2m": ("float", "degC", "Instantaneous at valid time; unchanged"),
        "relative_humidity_2m": ("float", "%", "Instantaneous; unchanged/mean for daily"),
        "cloud_cover": ("float", "%", "Instantaneous; unchanged/mean for daily"),
        "precipitation": ("float", "mm", "Preceding-hour accumulation; unchanged/sum for daily"),
        "sunshine_duration": ("float", "s", "Preceding-hour duration; unchanged/sum for daily"),
        "weather_code": ("integer", "WMO code", "Categorical; retained hourly and not averaged"),
        "wind_speed_10m": ("float", "km/h", "Instantaneous; unchanged/mean for daily"),
    }
    for field, (dtype, unit, method) in weather_common.items():
        add("weather_hourly", field, dtype, unit, "Open-Meteo Historical Weather API", "1 hour", method)
    for field, unit, method in [
        ("timestamp_utc", "ISO-8601 UTC", "Complete left-closed hourly index"),
        ("timestamp_local", "ISO-8601 Europe/London", "UTC converted for presentation"),
        ("retrieval_timestamp_utc", "ISO-8601 UTC", "Preserved API retrieval time"),
        ("source", "text", "Preserved"), ("data_type", "text", "Preserved; historical only in processed series"),
        ("quality_flag", "category", "missing/partial/valid source quality"),
    ]: add("weather_hourly", field, "text", unit, "hourly_weather", "1 hour", method)
    for field, unit, method in [
        ("sample_mean_bpm", "bpm", "Arithmetic mean of samples"),
        ("time_weighted_mean_bpm", "bpm", "Zero-order hold to next sample, capped at 600 s"),
        ("median_bpm", "bpm", "Sample median"), ("min_bpm", "bpm", "Sample minimum"),
        ("max_bpm", "bpm", "Sample maximum"), ("std_bpm", "bpm", "Sample standard deviation, ddof=1"),
        ("sample_count", "count", "Number of original samples"),
        ("coverage", "proportion", "Covered seconds divided by window seconds"),
        ("quality_flag", "category", "good >=80%; partial >0%; missing =0%"),
    ]:
        add("heart_rate_hourly/heart_rate_daily", field, "float", unit, "Xiaomi MiFit heart_rate", "1 hour/1 day", method)
    for field, unit, method in [
        ("sleep_date_local", "date", "Europe/London wake date; overnight sleep belongs to wake date"),
        ("session_type", "category", "Longest asleep duration per local wake date is main_sleep; others nap"),
        ("rem_minutes", "min", "Preserved missing; never replaced by zero"),
        ("stage_data_coverage", "proportion", "Recorded stage seconds / session elapsed seconds"),
    ]: add("sleep_sessions_cleaned/sleep_daily", field, "text", unit, "Xiaomi MiFit sleep", "session/day", method)
    for field, unit, method in [
        ("rms", "full-scale PCM ratio", "sqrt(mean(sample^2))/32768 per 100 ms; aggregate sqrt(mean(RMS^2))"),
        ("peak", "full-scale PCM ratio", "max(abs(sample))/32768 per 100 ms; aggregate maximum"),
        ("intensity", "0-1 calibrated ratio", "clamp((RMS-0.0005)/(0.0200-0.0005)); aggregate mean"),
        ("variation", "0-1 ratio", "abs(current intensity-previous intensity); aggregate mean"),
        ("event", "boolean/count", "peak>=0.015 or variation>=0.20; aggregate active-window count"),
        ("coverage", "proportion", "sample_count*0.1/window duration, capped at 1"),
        ("segment_id", "identifier", "New segment on seq discontinuity or uptime gap >250 ms"),
    ]: add("audio_100ms/audio_1s/audio_1min", field, "float", unit, "ESP32-C6 firmware", "100 ms/1 s/1 min", method)
    templates = pd.DataFrame(rows)
    unit_map = {
        "bpm": "bpm", "temperature": "degC", "humidity": "%", "cloud": "%",
        "precipitation": "mm", "sunshine": "s", "wind_speed": "km/h",
        "duration_minutes": "min", "minutes": "min", "duration_seconds": "s",
        "uptime_ms": "ms", "coverage": "proportion", "count": "count",
        "rms": "full-scale PCM ratio", "peak": "full-scale PCM ratio",
        "intensity": "0-1 calibrated ratio", "variation": "0-1 ratio",
    }
    source_map = {
        "weather_hourly": "Open-Meteo Historical Weather API / hourly_weather",
        "weather_daily": "Derived from weather_hourly",
        "heart_rate_hourly": "Xiaomi MiFit heart_rate",
        "heart_rate_daily": "Xiaomi MiFit heart_rate",
        "sleep_sessions_cleaned": "Xiaomi MiFit sleep_sessions and sleep_stages",
        "sleep_daily": "Derived from sleep_sessions_cleaned",
        "audio_100ms": "ESP32-C6 firmware / audio_features",
        "audio_1s": "Derived from audio_100ms within continuous segments",
        "audio_1min": "Derived from audio_100ms within continuous segments",
    }
    resolution_map = {
        "weather_hourly": "1 hour", "weather_daily": "1 UTC day",
        "heart_rate_hourly": "1 hour", "heart_rate_daily": "1 UTC day",
        "sleep_sessions_cleaned": "session", "sleep_daily": "local sleep day",
        "audio_100ms": "nominal 100 ms", "audio_1s": "1 second",
        "audio_1min": "1 minute",
    }
    actual_rows = []
    for csv_path in sorted(output.glob("*.csv")):
        if csv_path.name == "data_dictionary.csv":
            continue
        dataset = csv_path.stem
        sample = pd.read_csv(csv_path, nrows=100)
        for field in sample.columns:
            match = templates[
                templates.dataset.str.split("/").map(lambda names: dataset in names)
                & (templates.field_name == field)
            ]
            lower = field.lower()
            unit = next((value for key, value in unit_map.items() if key in lower), "none")
            if "timestamp" in lower or lower.endswith("_utc") or lower.endswith("_local"):
                unit = "ISO-8601 timestamp"
            method = match.iloc[0].processing_method if len(match) else (
                "Preserved source field" if dataset in {"weather_hourly", "sleep_sessions_cleaned", "audio_100ms"}
                else "Derived aggregation; see data_quality_report.json rules"
            )
            actual_rows.append({
                "dataset": dataset, "field_name": field,
                "data_type": str(sample[field].dtype), "unit": unit,
                "source": source_map[dataset], "time_resolution": resolution_map[dataset],
                "processing_method": method,
            })
    dictionary = pd.DataFrame(actual_rows)
    _write_csv(dictionary, output / "data_dictionary.csv")
    return dictionary


def _file_manifest(output: Path) -> dict:
    result = {}
    for path in sorted(output.glob("*")):
        if path.is_file() and path.name != "data_quality_report.json":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.suffix == ".csv":
                with path.open("r", encoding="utf-8") as handle:
                    records = max(0, sum(1 for _ in handle) - 1)
            else:
                records = None
            result[path.name] = {"records": records, "sha256": digest}
    return result


def run(db_path: Path = DEFAULT_DB, output: Path = DEFAULT_OUTPUT) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "analysis_window": {"start_inclusive_utc": START.isoformat(), "end_exclusive_utc": END.isoformat(),
                            "duration_days": 15, "expected_hours": 360},
        "time_policy": {
            "storage_and_cross_source_standard": "UTC",
            "local_reference": LOCAL_ZONE,
            "sleep_day_assignment": "Europe/London local wake date; prevents overnight sessions being split at midnight.",
            "event_receive_sync_distinction": "Occurrence timestamps, received_at_utc, retrieval_timestamp_utc and synced_at_utc remain separate.",
        },
        "rules": {"no_interpolation": True, "no_signal_filtering": True, "no_normalisation": True,
                  "no_cross_source_alignment": True},
    }
    db = sqlite3.connect(db_path)
    try:
        _weather(db, output, report)
        _heart_rate(db, output, report)
        _sleep(db, output, report)
        _audio(db, output, report)
    finally:
        db.close()
    _dictionary(output)
    report["outputs"] = _file_manifest(output)
    report_path = output / "data_quality_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = run(args.db, args.output)
    print(json.dumps({"status": "success", "outputs": report["outputs"]}, indent=2))


if __name__ == "__main__":
    main()
