"""
Lightweight SQLite persistence (stdlib sqlite3, no ORM) for uploaded-video
processing jobs and the per-person events detected within them.

Live-camera sessions are intentionally NOT persisted here (see
services/live_processor.py) - they're a real-time view, kept in memory.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

from app.config.settings import get_config

_local = threading.local()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',   -- queued | processing | completed | failed
    progress REAL NOT NULL DEFAULT 0,
    message TEXT,
    input_path TEXT,
    input_preview_path TEXT,                 -- browser-playable (H.264) copy of the upload
    output_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS person_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    global_id INTEGER NOT NULL,
    cap_color TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(job_id)
);
"""


def _db_path() -> str:
    return get_config()["_resolved"]["database_path"]


def get_connection() -> sqlite3.Connection:
    """One connection per thread (FastAPI background tasks run in a threadpool)."""
    if not hasattr(_local, "conn"):
        conn = sqlite3.connect(_db_path(), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _local.conn = conn
    return _local.conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript(_SCHEMA)
    conn.commit()
    _migrate_missing_columns(conn)


def _migrate_missing_columns(conn: sqlite3.Connection) -> None:
    """
    `CREATE TABLE IF NOT EXISTS` (above) only creates the table the very
    first time - it does NOT add new columns to a table that already
    exists from an older version of this app (e.g. an `events.db` left
    over from before `input_preview_path` was added). Without this, every
    request touching a missing column crashes with
    `sqlite3.OperationalError: no such column: ...` - which, because it's
    an unhandled exception, also strips the CORS header from the error
    response and shows up in the browser as a confusing "CORS blocked"
    error instead of the real problem.

    This runs a tiny self-healing migration on every startup: for each
    column the current schema expects, add it if it's missing. Safe to
    run every time - ALTER TABLE ADD COLUMN is skipped if already present.
    """
    expected_columns = {
        "jobs": {
            "input_preview_path": "TEXT",
        },
    }

    for table, columns in expected_columns.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for col_name, col_type in columns.items():
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
    conn.commit()


@contextmanager
def cursor() -> Iterator[sqlite3.Cursor]:
    conn = get_connection()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    finally:
        cur.close()


# ---------------------------------------------------------------- jobs ----
def create_job(job_id: str, filename: str, input_path: str) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO jobs (job_id, filename, status, input_path) VALUES (?, ?, 'queued', ?)",
            (job_id, filename, input_path),
        )


def update_job(job_id: str, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = None  # placeholder, replaced below with SQL now()
    set_clauses = []
    values = []
    for key, val in fields.items():
        if key == "updated_at":
            set_clauses.append("updated_at = datetime('now')")
            continue
        set_clauses.append(f"{key} = ?")
        values.append(val)
    values.append(job_id)
    with cursor() as cur:
        cur.execute(f"UPDATE jobs SET {', '.join(set_clauses)} WHERE job_id = ?", values)


def get_job(job_id: str) -> dict | None:
    with cursor() as cur:
        cur.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,))
        row = cur.fetchone()
        return dict(row) if row else None


# --------------------------------------------------------- person_events --
def replace_person_events(job_id: str, events: list[dict]) -> None:
    """events: [{global_id, cap_color, first_seen, last_seen, duration_seconds}, ...]"""
    with cursor() as cur:
        cur.execute("DELETE FROM person_events WHERE job_id = ?", (job_id,))
        cur.executemany(
            """INSERT INTO person_events
               (job_id, global_id, cap_color, first_seen, last_seen, duration_seconds)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [
                (job_id, e["global_id"], e["cap_color"], e["first_seen"], e["last_seen"], e["duration_seconds"])
                for e in events
            ],
        )


def get_person_events(job_id: str) -> list[dict]:
    with cursor() as cur:
        cur.execute(
            "SELECT global_id, cap_color, first_seen, last_seen, duration_seconds "
            "FROM person_events WHERE job_id = ? ORDER BY global_id ASC",
            (job_id,),
        )
        return [dict(row) for row in cur.fetchall()]