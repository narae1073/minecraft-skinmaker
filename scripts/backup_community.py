#!/usr/bin/env python
"""Back up the community data (database, item drawings, key) into one tar.gz.

    .venv/bin/python scripts/backup_community.py [--data DIR] [--out DIR] [--keep N]

The database is copied with SQLite's online backup API, so the site keeps
running; a plain file copy of a WAL database can be torn. The archive holds
community.db, items/ and secret.key; the newest --keep archives are kept.

Restore (on the host): stop skinmaker, move backend/private/community aside,
`tar -xzf <archive> -C backend/private/community`, start skinmaker.
Run daily by deploy/skinmaker-backup.timer.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "backend" / "private" / "community"
DEFAULT_OUT = ROOT / "backend" / "private" / "community-backups"
PREFIX = "community-"


def snapshot_db(src: Path, dst: Path) -> int:
    """Copy a live SQLite database consistently; returns the number of users."""
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    target = sqlite3.connect(dst)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode = DELETE")
        users = target.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        target.close()
        source.close()
    return users


def backup(data: Path, out: Path, keep: int, now: datetime | None = None) -> Path | None:
    db = data / "community.db"
    if not db.exists():
        print(f"nothing to back up: {db} does not exist")
        return None
    out.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    archive = out / f"{PREFIX}{stamp}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "community.db"
        users = snapshot_db(db, copy)
        partial = archive.with_suffix(".part")
        with tarfile.open(partial, "w:gz") as tar:
            tar.add(copy, arcname="community.db")
            items = data / "items"
            if items.is_dir():
                tar.add(items, arcname="items")
            key = data / "secret.key"
            if key.exists():
                tar.add(key, arcname="secret.key")
        os.chmod(partial, 0o600)
        os.replace(partial, archive)
    count = len(list((data / "items").glob("*.png"))) if (data / "items").is_dir() else 0
    print(f"wrote {archive} ({archive.stat().st_size // 1024} KB, {users} users, {count} items)")
    for old in sorted(out.glob(f"{PREFIX}*.tar.gz"))[:-keep]:
        old.unlink()
        print(f"removed {old.name}")
    return archive


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("SKINMAKER_COMMUNITY_DIR") or DEFAULT_DATA))
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--keep", type=int, default=14)
    args = parser.parse_args(argv)
    if args.keep < 1:
        parser.error("--keep must be at least 1")
    backup(args.data, args.out, args.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
