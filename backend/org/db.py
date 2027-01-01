"""SQLite persistence for the organisation agent."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from backend.org.config import settings

_LOCK = threading.RLock()
_CONN: Optional[sqlite3.Connection] = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS media_files (
    id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    rel_path TEXT NOT NULL,
    folder TEXT NOT NULL,
    event_name TEXT,
    event_date TEXT,
    filename TEXT NOT NULL,
    media_type TEXT NOT NULL,
    clip_kind TEXT,
    duration REAL,
    width INTEGER,
    height INTEGER,
    has_audio INTEGER DEFAULT 0,
    analysis_status TEXT DEFAULT 'pending',
    analysis_source TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS clip_analysis (
    media_id TEXT PRIMARY KEY,
    summary TEXT,
    tags_json TEXT,
    quality TEXT,
    transcript_json TEXT,
    segments_json TEXT,
    voiceover_lines_json TEXT,
    keep_audio INTEGER DEFAULT 0,
    suggested_uses_json TEXT,
    video_type TEXT,
    analyzed_at REAL,
    provider TEXT,
    FOREIGN KEY (media_id) REFERENCES media_files(id)
);

CREATE TABLE IF NOT EXISTS usage_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id TEXT NOT NULL,
    content_id TEXT,
    action TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS calendars (
    id TEXT PRIMARY KEY,
    week_start TEXT NOT NULL,
    goal TEXT,
    items_json TEXT NOT NULL,
    run_id TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS content_items (
    id TEXT PRIMARY KEY,
    calendar_id TEXT,
    calendar_item_id TEXT,
    format TEXT NOT NULL,
    status TEXT NOT NULL,
    event_name TEXT,
    media_id TEXT,
    caption TEXT,
    hashtags_json TEXT,
    headline TEXT,
    reason TEXT,
    output_path TEXT,
    rejection_comment TEXT,
    scheduled_date TEXT,
    job_id TEXT,
    revision_of TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    calendar_id TEXT,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_spend (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    purpose TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    estimated_usd REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def db_path() -> Path:
    path = settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    global _CONN
    with _LOCK:
        if _CONN is None:
            conn = sqlite3.connect(str(db_path()), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            conn.commit()
            _CONN = conn
        return _CONN


def reset_connection() -> None:
    global _CONN
    with _LOCK:
        if _CONN is not None:
            _CONN.close()
            _CONN = None


def execute(sql: str, params: tuple = ()) -> sqlite3.Cursor:
    with _LOCK:
        cur = connect().execute(sql, params)
        connect().commit()
        return cur


def query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with _LOCK:
        rows = connect().execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> Optional[dict[str, Any]]:
    rows = query(sql, params)
    return rows[0] if rows else None


def kv_get(key: str, default: Optional[str] = None) -> Optional[str]:
    row = query_one("SELECT value FROM kv WHERE key = ?", (key,))
    return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    execute(
        "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def loads(raw: Optional[str], default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def now() -> float:
    return time.time()
