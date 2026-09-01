"""Tiny SQLite-backed job store. One connection per call keeps it thread-safe enough
for a single-user local service."""
import sqlite3
import time
import uuid
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id           TEXT PRIMARY KEY,
    status       TEXT NOT NULL,          -- queued|processing|downloading|transcribing|done|error
    source_type  TEXT NOT NULL,          -- url|file
    source       TEXT NOT NULL,          -- the url, or the local upload path
    model        TEXT,
    language     TEXT,                   -- requested language hint (nullable)
    title        TEXT,
    duration     REAL,
    detected_language TEXT,
    text         TEXT,
    error        TEXT,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL
);
"""


def _conn(db_path: str) -> sqlite3.Connection:
    c = sqlite3.connect(db_path, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init_db(db_path: str) -> None:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with _conn(db_path) as c:
        c.executescript(_SCHEMA)


def create_job(db_path, source_type, source, model=None, language=None) -> str:
    jid = uuid.uuid4().hex
    now = time.time()
    with _conn(db_path) as c:
        c.execute(
            "INSERT INTO jobs (id,status,source_type,source,model,language,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (jid, "queued", source_type, source, model, language, now, now),
        )
    return jid


def update_job(db_path, jid, **fields) -> None:
    fields["updated_at"] = time.time()
    cols = ", ".join(f"{k}=?" for k in fields)
    with _conn(db_path) as c:
        c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), jid))


def get_job(db_path, jid):
    with _conn(db_path) as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    return dict(r) if r else None


def list_jobs(db_path, limit=50):
    with _conn(db_path) as c:
        rs = c.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rs]


def next_queued(db_path):
    with _conn(db_path) as c:
        r = c.execute(
            "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
    return dict(r) if r else None


def reset_stuck(db_path) -> None:
    """On startup, anything left mid-flight from a previous run goes back in the queue."""
    with _conn(db_path) as c:
        c.execute(
            "UPDATE jobs SET status='queued', updated_at=? "
            "WHERE status IN ('processing','downloading','transcribing')",
            (time.time(),),
        )
