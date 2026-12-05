"""Receive prefixed JSONL sensor telemetry and store it in local SQLite."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
import sqlite3
import time
import uuid

import config

LOG = logging.getLogger("digital_bonsai.serial")
PREFIX = "DBONSAI_JSON:"
PROJECT_ROOT = Path(__file__).resolve().parents[1]

SENSOR_SCHEMA = """
CREATE TABLE IF NOT EXISTS audio_features (
 id INTEGER PRIMARY KEY,
 received_at_utc TEXT NOT NULL,
 session_id TEXT NOT NULL,
 device_id TEXT NOT NULL,
 seq INTEGER NOT NULL,
 uptime_ms INTEGER NOT NULL,
 rms REAL NOT NULL CHECK(rms BETWEEN 0 AND 1),
 peak REAL NOT NULL CHECK(peak BETWEEN 0 AND 1),
 intensity REAL NOT NULL CHECK(intensity BETWEEN 0 AND 1),
 variation REAL NOT NULL CHECK(variation BETWEEN 0 AND 1),
 event INTEGER NOT NULL CHECK(event IN (0,1)),
 UNIQUE(session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_audio_received ON audio_features(received_at_utc);
"""

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def resolve_db_path(path=None) -> Path:
    """Resolve relative overrides against the project, never the launch cwd."""
    candidate = Path(path if path is not None else config.DB_PATH).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate.resolve()

def connect_sensor_db(path=None):
    path = resolve_db_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.executescript(SENSOR_SCHEMA)
    db.commit()
    LOG.info("SQLite ready: %s", path)
    return db

def parse_telemetry(line: str) -> dict:
    text = line.strip()
    if text.startswith(PREFIX):
        text = text[len(PREFIX):]
    data = json.loads(text)
    required = {"type", "seq", "uptime_ms", "rms", "peak", "intensity", "variation", "event"}
    missing = required - data.keys()
    if missing:
        raise ValueError(f"missing fields: {sorted(missing)}")
    if data["type"] != "audio" or type(data["event"]) is not bool:
        raise ValueError("invalid type or event")
    for name in ("seq", "uptime_ms"):
        if isinstance(data[name], bool) or not isinstance(data[name], int) or data[name] < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    for name in ("rms", "peak", "intensity", "variation"):
        value = data[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"{name} must be finite and between 0 and 1")
        data[name] = float(value)
    if data["peak"] + 1e-9 < data["rms"]:
        raise ValueError("peak must be greater than or equal to rms")
    return data

def store_audio(db, data: dict, session_id: str, received_at: str | None = None, device_id="esp32c6") -> int:
    cur = db.execute("""INSERT OR IGNORE INTO audio_features
      (received_at_utc,session_id,device_id,seq,uptime_ms,rms,peak,intensity,variation,event)
      VALUES(?,?,?,?,?,?,?,?,?,?)""", (received_at or utc_now(), session_id, device_id, data["seq"],
      data["uptime_ms"], data["rms"], data["peak"], data["intensity"], data["variation"], int(data["event"])))
    db.commit()
    return cur.rowcount

def available_ports():
    from serial.tools import list_ports
    return list(list_ports.comports())

def choose_port(requested: str | None = None) -> str:
    if requested:
        return requested
    ports = available_ports()
    espressif = [p for p in ports if p.vid == 0x303A]
    likely = espressif or [p for p in ports if "USB" in (p.description or "").upper() or p.vid is not None]
    choices = likely or ports
    if len(choices) == 1:
        return choices[0].device
    shown = ", ".join(f"{p.device} ({p.description})" for p in ports) or "none"
    raise RuntimeError(f"could not select one COM port; available: {shown}. Pass --port COMx")

def monitor(port=None, baud=115200, db_path=None, reconnect_seconds=2.0, live=True):
    import serial
    db = connect_sensor_db(db_path)
    try:
        while True:
            try:
                selected = choose_port(port)
                session = str(uuid.uuid4())
                LOG.info("Opening %s at %d baud (session %s)", selected, baud, session)
                with serial.Serial(selected, baud, timeout=1) as stream:
                    LOG.info("Connected to %s; waiting for %s telemetry", selected, PREFIX)
                    while True:
                        raw = stream.readline()
                        if not raw:
                            continue
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line.startswith(PREFIX):
                            LOG.debug("Device log: %s", line)
                            continue
                        try:
                            data = parse_telemetry(line)
                            inserted = store_audio(db, data, session, device_id=f"esp32c6:{selected}")
                            if not inserted:
                                LOG.warning("Ignored duplicate seq=%d in session %s", data["seq"], session)
                            if live:
                                print(f"seq={data['seq']:>8} rms={data['rms']:.3f} peak={data['peak']:.3f} "
                                      f"intensity={data['intensity']:.3f} variation={data['variation']:.3f} event={data['event']}")
                        except (ValueError, json.JSONDecodeError) as exc:
                            LOG.warning("Dropped invalid telemetry: %s (%s)", line, exc)
            except (serial.SerialException, OSError, RuntimeError) as exc:
                LOG.warning("Serial unavailable: %s; rescanning in %.1fs", exc, reconnect_seconds)
                time.sleep(reconnect_seconds)
    except KeyboardInterrupt:
        LOG.info("Stopped")
    finally:
        db.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="Windows COM port; auto-detected when exactly one candidate exists")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--db", help=f"SQLite path (relative paths are based at {PROJECT_ROOT})")
    parser.add_argument("--quiet", action="store_true", help="Store without the live one-line monitor")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    monitor(args.port, args.baud, args.db, live=not args.quiet)

if __name__ == "__main__":
    main()
