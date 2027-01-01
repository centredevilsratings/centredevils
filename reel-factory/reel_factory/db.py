"""SQLite store: trends seen at intake, and the reels made from them."""
import sqlite3
from datetime import timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS trends (
    id INTEGER PRIMARY KEY,
    page TEXT NOT NULL,             -- our page this trend is for
    account TEXT NOT NULL,          -- reference account it came from
    media_id TEXT NOT NULL,
    permalink TEXT NOT NULL,
    caption TEXT NOT NULL,
    posted_at TEXT,
    views INTEGER, likes INTEGER, comments INTEGER,
    score INTEGER NOT NULL,         -- views when the API exposes them, else likes + comments
    length INTEGER NOT NULL,        -- caption length in words; the API exposes no video duration
    topic TEXT, hook_pattern TEXT, format TEXT,
    seen_at TEXT NOT NULL,
    UNIQUE (page, permalink)
);
CREATE TABLE IF NOT EXISTS reels (
    id INTEGER PRIMARY KEY,
    page TEXT NOT NULL,
    trend_id INTEGER NOT NULL UNIQUE REFERENCES trends(id),
    status TEXT NOT NULL,           -- rendered | qa_passed | approved | rejected | published | failed
    reason TEXT,
    topic TEXT, hook_pattern TEXT, format TEXT,
    hook TEXT, caption TEXT, sources TEXT,      -- sources: JSON list of research URLs
    render TEXT, r2_key TEXT, media_id TEXT,
    created_at TEXT NOT NULL, published_at TEXT,
    views INTEGER, reach INTEGER, watch_time INTEGER, shares INTEGER, metrics_at TEXT
);
"""


def connect(cfg):
    file = config.path(cfg["db"])
    file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(file, isolation_level=None, timeout=30)  # autocommit: every status change is durable at once
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def iso(dt):
    """UTC ISO string, so timestamps compare correctly as text."""
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def insert(db, table, **cols):
    db.execute(f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))
