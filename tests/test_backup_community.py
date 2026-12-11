"""scripts/backup_community.py: a consistent, restorable copy of the community data."""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import backend.app as A
from backend.community import db as DB

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("backup_community", ROOT / "scripts" / "backup_community.py")
BK = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BK)


def _seed(monkeypatch):
    monkeypatch.setenv("SKINMAKER_DEV_LOGIN", "1")
    from tests.test_community_api import login, make_item
    client = login("a")
    return make_item(client)["id"]


def test_the_backup_restores_the_database_and_the_drawings(monkeypatch, tmp_path):
    item_id = _seed(monkeypatch)
    key = DB.secret()               # made on the first anonymous download
    out = tmp_path / "backups"
    archive = BK.backup(DB.DATA_DIR, out, keep=3)
    restored = tmp_path / "restored"
    with tarfile.open(archive) as tar:
        tar.extractall(restored, filter="data")
    assert (restored / "items" / f"{item_id}.png").read_bytes() == (DB.DATA_DIR / "items" / f"{item_id}.png").read_bytes()
    assert (restored / "secret.key").read_bytes() == key
    conn = sqlite3.connect(restored / "community.db")
    assert conn.execute("SELECT id FROM items").fetchall() == [(item_id,)]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(DB.MIGRATIONS)
    conn.close()
    if os.name != "nt":
        assert archive.stat().st_mode & 0o777 == 0o600


def test_the_backup_runs_while_the_site_writes(monkeypatch, tmp_path):
    _seed(monkeypatch)
    with DB.connect() as conn:      # an open connection, as the running site has
        archive = BK.backup(DB.DATA_DIR, tmp_path / "b", keep=3)
        conn.execute("SELECT 1")
    assert archive.exists()
    assert TestClient(A.app).get("/api/v1/items").status_code == 200


def test_only_the_newest_archives_are_kept(monkeypatch, tmp_path):
    _seed(monkeypatch)
    out = tmp_path / "b"
    for day in range(1, 6):
        BK.backup(DB.DATA_DIR, out, keep=2, now=datetime(2026, 12, day, tzinfo=timezone.utc))
    assert sorted(p.name for p in out.iterdir()) == ["community-20261204T000000Z.tar.gz", "community-20261205T000000Z.tar.gz"]


def test_no_database_means_nothing_to_do(tmp_path):
    assert BK.backup(tmp_path / "none", tmp_path / "out", keep=2) is None
    assert not (tmp_path / "out").exists()
