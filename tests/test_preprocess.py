import hashlib
from pathlib import Path

import pandas as pd
import pytest

from preprocess import run


def hashes(directory: Path):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in directory.iterdir() if path.is_file()}


@pytest.fixture(scope="module")
def processed(tmp_path_factory):
    database = Path(__file__).parents[1] / "data" / "bonsai.db"
    output = tmp_path_factory.mktemp("preprocess") / "processed"
    first = run(database, output)
    return database, output, first


def test_pipeline_outputs_are_complete_and_repeatable(processed):
    database, output, first = processed
    first_hashes = hashes(output)
    second = run(database, output)
    assert hashes(output) == first_hashes
    assert first["weather"]["distinct_hours"] == 360
    assert second["weather"]["hourly_output_records"] == 360
    assert len(pd.read_csv(output / "heart_rate_hourly.csv")) == 360
    assert len(pd.read_csv(output / "weather_daily.csv")) == 15
    assert pd.read_csv(output / "audio_100ms.csv").shape[0] == 257466


def test_missing_rem_and_audio_segments_are_preserved(processed):
    _, output, report = processed
    sleep = pd.read_csv(output / "sleep_sessions_cleaned.csv")
    assert sleep.rem_minutes.isna().all()
    assert report["sleep"]["nap_sessions"] > 0
    audio = pd.read_csv(output / "audio_100ms.csv")
    assert audio.segment_id.nunique() > 1
    assert "device_timestamp_utc_estimated" in audio
    assert report["audio"]["event_active_windows"] == int(audio.event.sum())
    assert pd.read_csv(output / "audio_1s.csv").sample_count.max() <= 12
