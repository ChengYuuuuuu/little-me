import sqlite3
import pytest

from sensors.serial_receiver import PREFIX, PROJECT_ROOT, connect_sensor_db, parse_telemetry, resolve_db_path, store_audio

VALID = PREFIX + '{"type":"audio","seq":123,"uptime_ms":123456,"rms":0.12,"peak":0.31,"intensity":0.24,"variation":0.05,"event":false}'

def test_parse_prefixed_audio_telemetry():
    row = parse_telemetry(VALID)
    assert row["seq"] == 123 and row["event"] is False and row["peak"] == .31

@pytest.mark.parametrize("line", [
    '{}',
    '{"type":"imu"}',
    PREFIX + '{"type":"audio","seq":1,"uptime_ms":1,"rms":2,"peak":.2,"intensity":.1,"variation":0,"event":false}',
    PREFIX + '{"type":"audio","seq":1,"uptime_ms":1,"rms":.5,"peak":.2,"intensity":.1,"variation":0,"event":false}',
])
def test_invalid_messages_are_rejected(line):
    with pytest.raises((ValueError, KeyError)):
        parse_telemetry(line)

def test_sensor_table_is_separate_and_deduplicates_session_sequence(tmp_path):
    path = tmp_path / "bonsai.db"; db = connect_sensor_db(path); row = parse_telemetry(VALID)
    assert store_audio(db, row, "session-1", "2026-11-08T10:00:00Z") == 1
    assert store_audio(db, row, "session-1", "2026-11-08T10:00:01Z") == 0
    assert store_audio(db, row, "session-2", "2026-11-08T10:00:02Z") == 1
    assert db.execute("select count(*) from audio_features").fetchone()[0] == 2
    assert not db.execute("select name from sqlite_master where name='hourly_weather'").fetchone()

def test_relative_database_path_is_project_relative():
    assert resolve_db_path("data/bonsai.db") == (PROJECT_ROOT / "data" / "bonsai.db").resolve()
