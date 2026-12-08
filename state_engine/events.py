from __future__ import annotations
import sqlite3
from pathlib import Path
from .config import ROOT

DB=ROOT/"data"/"bonsai.db"
SCHEMA="""
CREATE TABLE IF NOT EXISTS acoustic_game_events(
 event_key TEXT PRIMARY KEY,timestamp_utc TEXT NOT NULL,event_type TEXT NOT NULL,
 intensity REAL NOT NULL,confidence REAL NOT NULL,score_name TEXT NOT NULL,score_change REAL NOT NULL);
CREATE TABLE IF NOT EXISTS feeding_events(
 submission_id TEXT PRIMARY KEY,timestamp_utc TEXT NOT NULL,estimated_calories REAL NOT NULL,
 confirmed_calories REAL NOT NULL,corrected INTEGER NOT NULL CHECK(corrected IN(0,1)));
CREATE INDEX IF NOT EXISTS idx_acoustic_game_time ON acoustic_game_events(timestamp_utc);
CREATE INDEX IF NOT EXISTS idx_feeding_time ON feeding_events(timestamp_utc);
"""

def _connect():
    db=sqlite3.connect(DB,timeout=30);db.executescript(SCHEMA);return db

def add_acoustic(event):
    with _connect() as db:
        return db.execute("INSERT OR IGNORE INTO acoustic_game_events VALUES(?,?,?,?,?,?,?)",(
          event["key"],event["timestamp_utc"],event["event_type"],event["intensity"],event["confidence"],
          event["score_name"],event["score_change"])).rowcount==1

def add_feeding(submission_id,timestamp,estimated,confirmed):
    with _connect() as db:
        db.execute("INSERT INTO feeding_events VALUES(?,?,?,?,?)",(submission_id,timestamp,estimated,confirmed,int(abs(estimated-confirmed)>.01)))

def recent_events(limit=20):
    with _connect() as db:
        db.row_factory=sqlite3.Row
        acoustic=[dict(x) for x in db.execute("SELECT * FROM acoustic_game_events ORDER BY timestamp_utc DESC LIMIT ?",(limit,))]
        feeding=[dict(x) for x in db.execute("SELECT * FROM feeding_events ORDER BY timestamp_utc DESC LIMIT ?",(limit,))]
        totals=[dict(x) for x in db.execute("SELECT substr(timestamp_utc,1,10) date,round(sum(confirmed_calories),1) calories FROM feeding_events GROUP BY date ORDER BY date DESC LIMIT 14")]
    return acoustic,feeding,totals
