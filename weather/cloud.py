"""Migrate, inspect, and synchronize Digital Bonsai cloud weather storage."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import sqlite3

import config
from weather.cloud_database import PostgresDatabase
from weather.database import connect, insert_current, insert_hourly

TABLES = ("hourly_weather", "current_weather")

def _iso(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value

def _units(value):
    return json.loads(value) if isinstance(value, str) else value

def sqlite_rows(db: sqlite3.Connection, table: str, start=None, end=None):
    where, params = [], []
    if start:
        where.append("weather_timestamp_utc >= ?"); params.append(start)
    if end:
        where.append("weather_timestamp_utc < ?"); params.append(end)
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    return [dict(row) for row in db.execute(
        f"SELECT * FROM {table}{clause} ORDER BY weather_timestamp_utc", params)]

def _request_row(db, request_id):
    if request_id is None:
        return None
    marker = "%s" if getattr(db, "is_postgres", False) else "?"
    row = db.connection.execute(f"SELECT * FROM api_requests WHERE id={marker}", (request_id,)).fetchone() \
        if getattr(db, "is_postgres", False) else db.execute(
            f"SELECT * FROM api_requests WHERE id={marker}", (request_id,)).fetchone()
    return dict(row) if row else None

def _json_text(value):
    if isinstance(value, str):
        return json.dumps(json.loads(value), sort_keys=True, separators=(",", ":"))
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

def _ensure_request(destination, row):
    """Return a database-local ID for an identical audit record."""
    if row is None:
        return None
    values = (_iso(row["requested_at_utc"]), _iso(row["completed_at_utc"]), row["endpoint"],
              row["request_type"], _json_text(row["parameters_json"]), row["status"],
              row["response_count"], row["error_message"])
    if getattr(destination, "is_postgres", False):
        sql = """SELECT id FROM api_requests WHERE requested_at_utc=%s AND
          completed_at_utc IS NOT DISTINCT FROM %s AND endpoint=%s AND request_type=%s AND
          parameters_json=%s::jsonb AND status=%s AND response_count=%s AND
          error_message IS NOT DISTINCT FROM %s ORDER BY id LIMIT 1"""
        found = destination.connection.execute(sql, values).fetchone()
        if found:
            return int(found["id"] if isinstance(found, dict) else found[0])
        inserted = destination.connection.execute("""INSERT INTO api_requests
          (requested_at_utc,completed_at_utc,endpoint,request_type,parameters_json,status,response_count,error_message)
          VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s) RETURNING id""", values).fetchone()
        destination.connection.commit()
        return int(inserted["id"] if isinstance(inserted, dict) else inserted[0])
    found = destination.execute("""SELECT id FROM api_requests WHERE requested_at_utc=? AND
      completed_at_utc IS ? AND endpoint=? AND request_type=? AND parameters_json=? AND status=? AND
      response_count=? AND error_message IS ? ORDER BY id LIMIT 1""", values).fetchone()
    if found:
        return int(found[0])
    cur = destination.execute("""INSERT INTO api_requests
      (requested_at_utc,completed_at_utc,endpoint,request_type,parameters_json,status,response_count,error_message)
      VALUES (?,?,?,?,?,?,?,?)""", values)
    destination.commit()
    return int(cur.lastrowid)

def copy_weather(source, destination, start=None, end=None) -> dict[str, int]:
    """Idempotently copy a weather window and map audit IDs into destination-local IDs."""
    result = {}
    request_map = {}
    for table in TABLES:
        if getattr(source, "is_postgres", False):
            rows = source.weather_rows(table, start=start, end=end)
        else:
            rows = sqlite_rows(source, table, start=start, end=end)
        inserted = 0
        for raw in rows:
            row = dict(raw)
            row["weather_timestamp_utc"] = _iso(row["weather_timestamp_utc"])
            row["retrieval_timestamp_utc"] = _iso(row["retrieval_timestamp_utc"])
            units = _units(row["units_json"])
            source_request_id = row.get("request_id")
            if source_request_id not in request_map:
                request_map[source_request_id] = _ensure_request(
                    destination, _request_row(source, source_request_id))
            request_id = request_map[source_request_id]
            if table == "hourly_weather":
                inserted += insert_hourly(destination, [row], units, request_id)
            else:
                inserted += insert_current(destination, row, units, request_id)
        result[table] = inserted
        result[f"{table}_examined"] = len(rows)
    return result

def upload(sqlite_path, database_url: str, start=None, end=None):
    local = connect(sqlite_path); cloud = PostgresDatabase(database_url)
    try:
        return copy_weather(local, cloud, start, end)
    finally:
        local.close(); cloud.close()

def download(database_url: str, sqlite_path, start=None, end=None):
    cloud = PostgresDatabase(database_url); local = connect(sqlite_path)
    try:
        return copy_weather(cloud, local, start, end)
    finally:
        cloud.close(); local.close()

def status(database_url: str):
    cloud = PostgresDatabase(database_url)
    try:
        counts = {}
        for table in (*TABLES, "api_requests"):
            row = cloud.connection.execute(f"SELECT count(*) AS count FROM {table}").fetchone()
            counts[table] = int(row["count"] if isinstance(row, dict) else row[0])
        rows = cloud.connection.execute("""SELECT requested_at_utc,completed_at_utc,status,response_count,
            error_message FROM api_requests ORDER BY id DESC LIMIT 5""").fetchall()
        counts["recent_requests"] = [dict(row) if not isinstance(row, dict) else row for row in rows]
        return counts
    finally:
        cloud.close()

def _url(args):
    url = args.database_url or os.getenv("SUPABASE_DB_URL") or os.getenv("BONSAI_DATABASE_URL")
    if not url:
        raise SystemExit("Set SUPABASE_DB_URL or pass --database-url")
    return url

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("migrate", "upload", "download", "status"))
    parser.add_argument("--database-url", help="Prefer the SUPABASE_DB_URL environment variable")
    parser.add_argument("--db", default=str(config.DB_PATH), help="Local SQLite path")
    parser.add_argument("--start", help="Inclusive UTC timestamp")
    parser.add_argument("--end", help="Exclusive UTC timestamp")
    args = parser.parse_args(); url = _url(args)
    if args.command == "migrate":
        db = PostgresDatabase(url); db.close(); result = {"migration": "complete"}
    elif args.command == "upload": result = upload(args.db, url, args.start, args.end)
    elif args.command == "download": result = download(url, args.db, args.start, args.end)
    else: result = status(url)
    print(json.dumps(result, default=str, indent=2))

if __name__ == "__main__":
    main()
