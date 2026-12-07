"""Causal physical-activity features for the Living Pond.

The source table is read without mutation.  A row represents one Mi Fitness
calendar-day summary; it must never be expanded into invented hourly samples.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
from .ecosystem import activity_index


ACTIVITY_FEATURES = ["P01", "P02", "P03", "P04", "P05", "P06"]


def _robust_unit(series: pd.Series, baseline: pd.Series) -> pd.Series:
    """Map values to [0, 1] with baseline median/MAD and a smooth logistic."""
    b = pd.to_numeric(baseline, errors="coerce").dropna()
    x = pd.to_numeric(series, errors="coerce")
    if b.empty:
        return pd.Series(np.nan, index=series.index)
    median = float(b.median())
    mad = float((b - median).abs().median())
    scale = max(1.4826 * mad, float(b.std(ddof=0)) * 0.25, 1e-9)
    z = (x - median) / scale
    return 1.0 / (1.0 + np.exp(-np.clip(z, -20, 20)))


def load_daily_activity(db_path: str | Path) -> pd.DataFrame:
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        frame = pd.read_sql_query(
            """SELECT source, activity_date, raw_timestamp, steps, distance_m,
                      step_calories, activity_count, activity_minutes,
                      active_kcal, synced_at_utc
                 FROM daily_activity ORDER BY activity_date""",
            connection,
        )
    frame["activity_date"] = pd.to_datetime(frame["activity_date"], errors="coerce")
    return frame


def extract_activity_features(
    daily: pd.DataFrame,
    as_of: str | pd.Timestamp | None = None,
    baseline_fraction: float = 0.70,
) -> pd.DataFrame:
    """Return P01-P06 using only information available on or before each day.

    P02/P04/P05 use three completed days. P06 is seven-day step regularity,
    expressed as 1 - robust coefficient of dispersion. Missing inputs stay
    missing and every feature has an explicit quality/coverage column.
    """
    d = daily.copy().sort_values("activity_date").drop_duplicates(
        ["source", "activity_date"], keep="last"
    )
    for column in ("steps","distance_m","activity_minutes","activity_count","active_kcal"):
        if column not in d:d[column]=np.nan
    as_of_day = pd.Timestamp(as_of).normalize() if as_of is not None else None
    d["is_completed_day"] = True if as_of_day is None else d.activity_date < as_of_day
    completed = d.where(d.is_completed_day)
    d["P01_raw"] = completed.steps
    d["P02_raw"] = completed.steps.rolling(3, min_periods=3).mean()
    d["P03_raw"] = completed.activity_minutes
    d["P04_raw"] = completed.activity_count.rolling(3, min_periods=3).mean()
    d["P05_raw"] = completed.active_kcal.rolling(3, min_periods=3).mean()
    med7 = completed.steps.rolling(7, min_periods=7).median()
    mad7 = completed.steps.rolling(7, min_periods=7).apply(
        lambda x: np.median(np.abs(x - np.median(x))), raw=True
    )
    d["P06_raw"] = 1 - (1.4826 * mad7 / med7.replace(0, np.nan)).clip(0, 1)
    split = max(1, int(np.floor(len(d) * baseline_fraction)))
    for key in ACTIVITY_FEATURES:
        raw = d[f"{key}_raw"]
        if key == "P06":
            d[key] = raw.clip(0, 1)
        else:
            d[key] = _robust_unit(raw, raw.iloc[:split])
        required = 7 if key == "P06" else (3 if key in {"P02", "P04", "P05"} else 1)
        source = {"P01": "steps", "P02": "steps", "P03": "activity_minutes",
                  "P04": "activity_count", "P05": "active_kcal", "P06": "steps"}[key]
        coverage = completed[source].notna().rolling(required, min_periods=1).sum() / required
        d[f"{key}_quality"] = np.where(raw.notna(), coverage.clip(0, 1), 0.0)
    d["active_calories_score"]=_robust_unit(completed.active_kcal,completed.active_kcal.iloc[:split])
    d["steps_score"]=_robust_unit(completed.steps,completed.steps.iloc[:split])
    d["activity_duration_score"]=_robust_unit(completed.activity_minutes,completed.activity_minutes.iloc[:split])
    d["activity_count_score"]=_robust_unit(completed.activity_count,completed.activity_count.iloc[:split])
    d["distance_score"]=_robust_unit(completed.distance_m,completed.distance_m.iloc[:split])
    composite=[];composite_quality=[]
    for _,r in d.iterrows():
        value,q=activity_index(r.active_calories_score,r.steps_score,r.activity_duration_score,r.activity_count_score,r.distance_score);composite.append(value);composite_quality.append(q)
    d["activity_index"]=composite;d["activity_index_quality"]=composite_quality
    d["quality_note"] = np.select(
        [~d.is_completed_day, d.activity_minutes.isna()],
        ["current day incomplete; excluded", "activity_minutes missing; not treated as zero"],
        default="complete historical daily summary",
    )
    return d


def latest_activity_payload(features: pd.DataFrame) -> tuple[dict, dict]:
    row = features.loc[features.is_completed_day].tail(1)
    if row.empty:
        return {}, {}
    r = row.iloc[0]
    values = {k: (None if pd.isna(r[k]) else float(r[k])) for k in ACTIVITY_FEATURES}
    quality = {k: float(r[f"{k}_quality"]) for k in ACTIVITY_FEATURES}
    return values, quality
