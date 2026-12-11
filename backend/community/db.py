"""The community SQLite store: connection, schema and migrations.

One connection per call (``connect()``): FastAPI runs sync handlers in a thread
pool, and a short-lived connection per request is simpler than sharing one
across threads. WAL lets readers run while one writer commits.
"""
from __future__ import annotations

import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SKINMAKER_COMMUNITY_DIR") or ROOT / "private" / "community")
DB_NAME = "community.db"
SECRET_NAME = "secret.key"

# Each entry upgrades user_version N to N+1. Append only; never edit a shipped one.
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        provider TEXT NOT NULL,
        provider_sub TEXT NOT NULL,
        email TEXT NOT NULL DEFAULT '',
        display_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        named INTEGER NOT NULL DEFAULT 0,
        banned INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        UNIQUE (provider, provider_sub)
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL
    );
    CREATE INDEX sessions_user ON sessions(user_id);
    CREATE TABLE items (
        id TEXT PRIMARY KEY,
        owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        model TEXT NOT NULL,
        heart_count INTEGER NOT NULL DEFAULT 0,
        download_count INTEGER NOT NULL DEFAULT 0,
        report_count INTEGER NOT NULL DEFAULT 0,
        hidden INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    );
    CREATE INDEX items_owner ON items(owner_id, created_at);
    CREATE INDEX items_new ON items(hidden, created_at);
    CREATE TABLE outfits (
        id TEXT PRIMARY KEY,
        owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        base TEXT NOT NULL,
        slots TEXT NOT NULL,
        heart_count INTEGER NOT NULL DEFAULT 0,
        download_count INTEGER NOT NULL DEFAULT 0,
        report_count INTEGER NOT NULL DEFAULT 0,
        hidden INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    );
    CREATE INDEX outfits_owner ON outfits(owner_id, created_at);
    CREATE INDEX outfits_new ON outfits(hidden, created_at);
    CREATE TABLE hearts (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        target_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        PRIMARY KEY (user_id, target_type, target_id)
    );
    CREATE INDEX hearts_target ON hearts(target_type, target_id);
    CREATE TABLE downloads (
        target_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        viewer_key TEXT NOT NULL,
        day TEXT NOT NULL,
        PRIMARY KEY (target_type, target_id, viewer_key, day)
    );
    CREATE INDEX downloads_day ON downloads(day);
    CREATE TABLE reports (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        target_type TEXT NOT NULL,
        target_id TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL,
        PRIMARY KEY (user_id, target_type, target_id)
    );
    CREATE INDEX reports_target ON reports(target_type, target_id);
    """,
)


def items_dir() -> Path:
    return DATA_DIR / "items"


def _migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for index in range(version, len(MIGRATIONS)):
        conn.executescript("BEGIN;" + MIGRATIONS[index] + f"PRAGMA user_version = {index + 1}; COMMIT;")


_ready: set[Path] = set()


def _open() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / DB_NAME
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if path not in _ready:
        conn.execute("PRAGMA journal_mode = WAL")
        _migrate(conn)
        _ready.add(path)
    return conn


@contextmanager
def connect():
    """A connection in autocommit mode; wrap writes in ``transaction(conn)``."""
    conn = _open()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def secret() -> bytes:
    """A per-install random key (salts the anonymous download keys)."""
    path = DATA_DIR / SECRET_NAME
    try:
        return path.read_bytes()
    except FileNotFoundError:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        value = secrets.token_bytes(32)
        try:
            with open(path, "xb") as fh:
                fh.write(value)
            os.chmod(path, 0o600)
        except FileExistsError:
            return path.read_bytes()
        return value
