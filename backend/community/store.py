"""Community data operations: items, outfits (looks), hearts, downloads, reports.

Callers pass an open connection (``db.connect()``) and the signed-in user (or
None). Visibility is decided here: a hidden item or outfit exists only for its
owner and for admins.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
import unicodedata
from datetime import datetime, timedelta

from backend import stats as STATS
from backend.community import auth as AUTH
from backend.community import db as DB
from backend.community import images as IM
from skinmaker import compose as CO

KINDS = ("item", "outfit")
TABLE = {"item": "items", "outfit": "outfits"}
SORTS = {
    "popular": "t.heart_count DESC, t.created_at DESC, t.id",
    "downloads": "t.download_count DESC, t.created_at DESC, t.id",
    "new": "t.created_at DESC, t.id",
}
NAME_MAX = 40
REASON_MAX = 200
REPORT_HIDE_AT = 5
DAILY_CREATE_MAX = 30
PAGE_MAX = 60


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


class Invalid(ValueError):
    """Bad input; the message is shown to the user."""


# ---- small helpers ------------------------------------------------------------

def new_id() -> str:
    return secrets.token_hex(6)


def valid_id(value: str) -> bool:
    return isinstance(value, str) and len(value) == 12 and all(c in "0123456789abcdef" for c in value)


def clean_title(value) -> str:
    """An item/outfit name: NFC, single spaces, no control characters, 1-40 chars."""
    if not isinstance(value, str):
        raise Invalid("이름을 입력해주세요.")
    text = "".join(ch for ch in unicodedata.normalize("NFC", value)
                   if unicodedata.category(ch)[0] != "C")
    text = " ".join(text.split())
    if not text:
        raise Invalid("이름을 입력해주세요.")
    if len(text) > NAME_MAX:
        raise Invalid(f"이름은 {NAME_MAX}자까지 쓸 수 있어요.")
    return text


def is_admin(user) -> bool:
    return AUTH.is_admin(user)


def can_see(row, user) -> bool:
    return not row["hidden"] or (user is not None and (row["owner_id"] == user["id"] or is_admin(user)))


def item_png_path(item_id: str):
    return DB.items_dir() / f"{item_id}.png"


def _write_png(item_id: str, data: bytes) -> None:
    folder = DB.items_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{item_id}.{secrets.token_hex(4)}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, item_png_path(item_id))


def read_png(item_id: str) -> bytes | None:
    try:
        return item_png_path(item_id).read_bytes()
    except FileNotFoundError:
        return None


def _created_today(conn, kind: str, owner_id: int) -> int:
    since = int(time.time()) - 86400
    return conn.execute(f"SELECT COUNT(*) FROM {TABLE[kind]} WHERE owner_id = ? AND created_at > ?",
                        (owner_id, since)).fetchone()[0]


def _hearted(conn, user, kind: str, ids: list[str]) -> set[str]:
    if user is None or not ids:
        return set()
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT target_id FROM hearts WHERE user_id = ? AND target_type = ? "
                        f"AND target_id IN ({marks})", (user["id"], kind, *ids)).fetchall()
    return {r[0] for r in rows}


def _base_view(kind: str, row, user, hearted: set[str]) -> dict:
    mine = user is not None and row["owner_id"] == user["id"]
    view = {
        "id": row["id"],
        "name": row["name"],
        "owner": {"id": row["owner_id"], "name": row["owner_name"]},
        "heart_count": row["heart_count"],
        "download_count": row["download_count"],
        "hearted": row["id"] in hearted,
        "mine": mine,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "thumb_url": f"/api/v1/{TABLE[kind]}/{row['id']}/thumb?v={row['updated_at']}",
    }
    if mine or is_admin(user):
        view["hidden"] = bool(row["hidden"])
        view["report_count"] = row["report_count"]
    return view


def _fetch(conn, kind: str, target_id: str, user):
    if not valid_id(target_id):
        raise NotFound
    row = conn.execute(f"SELECT t.*, u.display_name AS owner_name FROM {TABLE[kind]} t "
                       f"JOIN users u ON u.id = t.owner_id WHERE t.id = ?", (target_id,)).fetchone()
    if row is None or not can_see(row, user):
        raise NotFound
    return row


def _owned(conn, kind: str, target_id: str, user):
    row = _fetch(conn, kind, target_id, user)
    if user is None or row["owner_id"] != user["id"]:
        raise Forbidden
    return row


def _list(conn, kind: str, user, *, sort: str, owner_id: int | None, hearted_only: bool,
          where: list[str], args: list, limit: int, offset: int) -> tuple[list, int | None]:
    if sort not in SORTS:
        raise Invalid("정렬 방식이 올바르지 않아요.")
    limit = max(1, min(int(limit), PAGE_MAX))
    offset = max(0, int(offset))
    where, args = list(where), list(args)
    if owner_id is not None:
        where.append("t.owner_id = ?")
        args.append(owner_id)
    if hearted_only:
        if user is None:
            return [], None
        where.append("t.id IN (SELECT target_id FROM hearts WHERE user_id = ? AND target_type = ?)")
        args += [user["id"], kind]
    # Hidden rows show only in the owner's own list (and to admins).
    if user is None:
        where.append("t.hidden = 0")
    elif not is_admin(user):
        where.append("(t.hidden = 0 OR t.owner_id = ?)")
        args.append(user["id"])
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(
        f"SELECT t.*, u.display_name AS owner_name FROM {TABLE[kind]} t JOIN users u ON u.id = t.owner_id "
        f"{clause} ORDER BY {SORTS[sort]} LIMIT ? OFFSET ?", (*args, limit + 1, offset)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    return rows, (offset + limit if more else None)


# ---- items --------------------------------------------------------------------

def item_view(row, user, hearted: set[str] = frozenset()) -> dict:
    view = _base_view("item", row, user, hearted)
    view.update(category=row["category"], model=row["model"],
                png_url=f"/api/v1/items/{row['id']}/png?v={row['updated_at']}",
                skin_url=f"/api/v1/items/{row['id']}/skin?v={row['updated_at']}")
    return view


def _check_category(value) -> str:
    if value not in CO.CATEGORIES:
        raise Invalid("카테고리를 골라주세요.")
    return value


def _check_model(value) -> str:
    if value not in CO.MODELS:
        raise Invalid("체형은 classic 또는 slim이어야 해요.")
    return value


def create_item(conn, user, *, name, category, model, png: bytes) -> dict:
    """``png`` is the uploaded file; it is normalized for ``model`` before it is stored."""
    name, category, model = clean_title(name), _check_category(category), _check_model(model)
    png = IM.normalize(png, model)
    if _created_today(conn, "item", user["id"]) >= DAILY_CREATE_MAX:
        raise Invalid(f"의상은 하루에 {DAILY_CREATE_MAX}개까지 올릴 수 있어요.")
    item_id = new_id()
    _write_png(item_id, png)
    now = int(time.time())
    conn.execute("INSERT INTO items (id, owner_id, name, category, model, created_at, updated_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (item_id, user["id"], name, category, model, now, now))
    return get_item(conn, item_id, user)


def get_item(conn, item_id: str, user) -> dict:
    row = _fetch(conn, "item", item_id, user)
    return item_view(row, user, _hearted(conn, user, "item", [row["id"]]))


def item_row(conn, item_id: str, user):
    return _fetch(conn, "item", item_id, user)


def list_items(conn, user, *, category: str | None = None, sort: str = "new", owner_id: int | None = None,
               hearted_only: bool = False, limit: int = 24, offset: int = 0) -> dict:
    where, args = [], []
    if category:
        where.append("t.category = ?")
        args.append(_check_category(category))
    rows, nxt = _list(conn, "item", user, sort=sort, owner_id=owner_id, hearted_only=hearted_only,
                      where=where, args=args, limit=limit, offset=offset)
    hearted = _hearted(conn, user, "item", [r["id"] for r in rows])
    return {"items": [item_view(r, user, hearted) for r in rows], "next": nxt}


def update_item(conn, user, item_id: str, *, name=None, category=None, model=None, png: bytes | None = None) -> dict:
    row = _owned(conn, "item", item_id, user)
    fields = {
        "name": clean_title(name) if name is not None else row["name"],
        "category": _check_category(category) if category is not None else row["category"],
        "model": _check_model(model) if model is not None else row["model"],
    }
    if png is not None:
        _write_png(item_id, IM.normalize(png, fields["model"]))
    # Strictly increasing, so the ?v= on image URLs always changes.
    now = max(int(time.time()), row["updated_at"] + 1)
    conn.execute("UPDATE items SET name = ?, category = ?, model = ?, updated_at = ? WHERE id = ?",
                 (fields["name"], fields["category"], fields["model"], now, item_id))
    return get_item(conn, item_id, user)


def _forget_target(conn, kind: str, target_id: str) -> None:
    for table in ("hearts", "reports", "downloads"):
        conn.execute(f"DELETE FROM {table} WHERE target_type = ? AND target_id = ?", (kind, target_id))


def delete_item(conn, user, item_id: str) -> None:
    _owned(conn, "item", item_id, user)
    with DB.transaction(conn):
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        _forget_target(conn, "item", item_id)
    item_png_path(item_id).unlink(missing_ok=True)


# ---- outfits ------------------------------------------------------------------

def _slot_ids(slots: dict) -> list[str]:
    ids = []
    for category in CO.CATEGORIES:
        value = slots.get(category)
        if isinstance(value, list):
            ids.extend(value)
        elif value:
            ids.append(value)
    return ids


def clean_slots(conn, user, slots) -> dict:
    """{category: item id} (accessory: a list of up to 3), every item visible and in its own slot."""
    if not isinstance(slots, dict):
        raise Invalid("코디에 넣을 의상을 골라주세요.")
    unknown = [k for k in slots if k not in CO.CATEGORIES]
    if unknown:
        raise Invalid(f"알 수 없는 부위: {unknown[0]}")
    out: dict = {}
    for category in CO.CATEGORIES:
        value = slots.get(category)
        if value in (None, "", []):
            continue
        if category == "accessory":
            if not isinstance(value, list) or len(value) > CO.MAX_ACCESSORIES or len(set(value)) != len(value):
                raise Invalid(f"액세서리는 서로 다른 {CO.MAX_ACCESSORIES}개까지 고를 수 있어요.")
            ids = value
        else:
            if not isinstance(value, str):
                raise Invalid("의상 번호가 올바르지 않아요.")
            ids = [value]
        for item_id in ids:
            try:
                row = _fetch(conn, "item", item_id, user)
            except NotFound:
                raise Invalid("없거나 숨겨진 의상이 들어 있어요.") from None
            if row["category"] != category:
                raise Invalid("의상이 다른 부위 칸에 들어 있어요.")
        out[category] = list(ids) if category == "accessory" else ids[0]
    if not out:
        raise Invalid("코디에 넣을 의상을 하나 이상 골라주세요.")
    if "onepiece" in out and ("top" in out or "bottom" in out):
        raise Invalid("원피스는 상의·하의와 함께 입을 수 없어요.")
    return out


def base_model(base_id: str) -> str:
    return CO.load_base(base_id).model


def _check_base(value) -> str:
    if value not in CO.base_ids():
        raise Invalid("바탕 캐릭터를 골라주세요.")
    return value


def outfit_items(conn, row, user) -> list:
    """The outfit's item rows that still exist and are visible, in slot order."""
    slots = json.loads(row["slots"])
    out = []
    for item_id in _slot_ids(slots):
        try:
            out.append(_fetch(conn, "item", item_id, user))
        except NotFound:
            continue
    return out


def outfit_view(conn, row, user, hearted: set[str] = frozenset(), *, with_items: bool = False) -> dict:
    view = _base_view("outfit", row, user, hearted)
    view.update(base=row["base"], model=base_model(row["base"]), slots=json.loads(row["slots"]),
                skin_url=f"/api/v1/outfits/{row['id']}/skin?v={row['updated_at']}")
    if with_items:
        view["items"] = [item_view(r, user) for r in outfit_items(conn, row, user)]
    return view


def create_outfit(conn, user, *, name, base, slots) -> dict:
    name, base = clean_title(name), _check_base(base)
    slots = clean_slots(conn, user, slots)
    if _created_today(conn, "outfit", user["id"]) >= DAILY_CREATE_MAX:
        raise Invalid(f"코디는 하루에 {DAILY_CREATE_MAX}개까지 올릴 수 있어요.")
    outfit_id = new_id()
    now = int(time.time())
    conn.execute("INSERT INTO outfits (id, owner_id, name, base, slots, created_at, updated_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (outfit_id, user["id"], name, base, json.dumps(slots), now, now))
    return get_outfit(conn, outfit_id, user)


def get_outfit(conn, outfit_id: str, user) -> dict:
    row = _fetch(conn, "outfit", outfit_id, user)
    return outfit_view(conn, row, user, _hearted(conn, user, "outfit", [row["id"]]), with_items=True)


def outfit_row(conn, outfit_id: str, user):
    return _fetch(conn, "outfit", outfit_id, user)


def list_outfits(conn, user, *, sort: str = "new", owner_id: int | None = None, hearted_only: bool = False,
                 limit: int = 24, offset: int = 0) -> dict:
    rows, nxt = _list(conn, "outfit", user, sort=sort, owner_id=owner_id, hearted_only=hearted_only,
                      where=[], args=[], limit=limit, offset=offset)
    hearted = _hearted(conn, user, "outfit", [r["id"] for r in rows])
    return {"outfits": [outfit_view(conn, r, user, hearted) for r in rows], "next": nxt}


def update_outfit(conn, user, outfit_id: str, *, name=None, base=None, slots=None) -> dict:
    row = _owned(conn, "outfit", outfit_id, user)
    name = clean_title(name) if name is not None else row["name"]
    base = _check_base(base) if base is not None else row["base"]
    slots_json = json.dumps(clean_slots(conn, user, slots)) if slots is not None else row["slots"]
    now = max(int(time.time()), row["updated_at"] + 1)
    conn.execute("UPDATE outfits SET name = ?, base = ?, slots = ?, updated_at = ? WHERE id = ?",
                 (name, base, slots_json, now, outfit_id))
    return get_outfit(conn, outfit_id, user)


def delete_outfit(conn, user, outfit_id: str) -> None:
    _owned(conn, "outfit", outfit_id, user)
    with DB.transaction(conn):
        conn.execute("DELETE FROM outfits WHERE id = ?", (outfit_id,))
        _forget_target(conn, "outfit", outfit_id)


# ---- hearts -------------------------------------------------------------------

def set_heart(conn, user, kind: str, target_id: str, on: bool) -> dict:
    """Idempotent: hearting twice counts once; un-hearting what was never hearted is a no-op."""
    row = _fetch(conn, kind, target_id, user)
    table = TABLE[kind]
    with DB.transaction(conn):
        if on:
            cur = conn.execute("INSERT OR IGNORE INTO hearts (user_id, target_type, target_id, created_at) "
                               "VALUES (?, ?, ?, ?)", (user["id"], kind, row["id"], int(time.time())))
            if cur.rowcount:
                conn.execute(f"UPDATE {table} SET heart_count = heart_count + 1 WHERE id = ?", (row["id"],))
        else:
            cur = conn.execute("DELETE FROM hearts WHERE user_id = ? AND target_type = ? AND target_id = ?",
                               (user["id"], kind, row["id"]))
            if cur.rowcount:
                conn.execute(f"UPDATE {table} SET heart_count = MAX(heart_count - 1, 0) WHERE id = ?",
                             (row["id"],))
        count = conn.execute(f"SELECT heart_count FROM {table} WHERE id = ?", (row["id"],)).fetchone()[0]
    return {"hearted": on, "heart_count": count}


# ---- downloads ----------------------------------------------------------------

def viewer_key(user, ip: str, day: str) -> str:
    """Who downloaded: the account when signed in, else a daily-salted IP hash (never the IP)."""
    if user is not None:
        return f"u{user['id']}"
    digest = hmac.new(DB.secret(), f"{day}|{ip}".encode(), hashlib.sha256).hexdigest()
    return "a" + digest[:32]


def _yesterday(day: str) -> str:
    return (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")


def count_downloads(conn, targets: list[tuple[str, str]], key: str, day: str | None = None) -> None:
    """One download per (target, viewer, day): a re-download or a reload adds nothing."""
    day = day or STATS.today()
    with DB.transaction(conn):
        # Only today's keys matter for de-duplication; older rows are dead weight.
        conn.execute("DELETE FROM downloads WHERE day < ?", (_yesterday(day),))
        for kind, target_id in dict.fromkeys(targets):
            cur = conn.execute("INSERT OR IGNORE INTO downloads (target_type, target_id, viewer_key, day) "
                               "VALUES (?, ?, ?, ?)", (kind, target_id, key, day))
            if cur.rowcount:
                conn.execute(f"UPDATE {TABLE[kind]} SET download_count = download_count + 1 WHERE id = ?",
                             (target_id,))


# ---- reports and moderation ----------------------------------------------------

def report(conn, user, kind: str, target_id: str, reason) -> dict:
    row = _fetch(conn, kind, target_id, user)
    if row["owner_id"] == user["id"]:
        raise Invalid("내가 올린 것은 신고할 수 없어요.")
    text = reason if isinstance(reason, str) else ""
    text = " ".join("".join(ch for ch in text if unicodedata.category(ch)[0] != "C").split())[:REASON_MAX]
    table = TABLE[kind]
    with DB.transaction(conn):
        cur = conn.execute("INSERT OR IGNORE INTO reports (user_id, target_type, target_id, reason, created_at) "
                           "VALUES (?, ?, ?, ?, ?)", (user["id"], kind, row["id"], text, int(time.time())))
        if cur.rowcount:
            conn.execute(f"UPDATE {table} SET report_count = report_count + 1, "
                         f"hidden = CASE WHEN report_count + 1 >= ? THEN 1 ELSE hidden END WHERE id = ?",
                         (REPORT_HIDE_AT, row["id"]))
    return {"reported": True}


def set_hidden(conn, kind: str, target_id: str, hidden: bool) -> None:
    if not valid_id(target_id):
        raise NotFound
    cur = conn.execute(f"UPDATE {TABLE[kind]} SET hidden = ? WHERE id = ?", (int(hidden), target_id))
    if not cur.rowcount:
        raise NotFound
    if not hidden:
        # A restore is a moderator's verdict: start the report count over.
        conn.execute(f"UPDATE {TABLE[kind]} SET report_count = 0 WHERE id = ?", (target_id,))
        conn.execute("DELETE FROM reports WHERE target_type = ? AND target_id = ?", (kind, target_id))


def reported(conn, limit: int = 100) -> list[dict]:
    out = []
    for kind in KINDS:
        rows = conn.execute(
            f"SELECT t.id, t.name, t.hidden, t.report_count, t.owner_id, u.display_name AS owner_name "
            f"FROM {TABLE[kind]} t JOIN users u ON u.id = t.owner_id WHERE t.report_count > 0 "
            f"ORDER BY t.report_count DESC LIMIT ?", (limit,)).fetchall()
        for r in rows:
            reasons = [x[0] for x in conn.execute(
                "SELECT reason FROM reports WHERE target_type = ? AND target_id = ? AND reason != '' "
                "ORDER BY created_at DESC LIMIT 5", (kind, r["id"])).fetchall()]
            out.append({"type": kind, "id": r["id"], "name": r["name"], "hidden": bool(r["hidden"]),
                        "report_count": r["report_count"],
                        "owner": {"id": r["owner_id"], "name": r["owner_name"]}, "reasons": reasons})
    return out


def banned_users(conn) -> list[dict]:
    rows = conn.execute("SELECT id, display_name FROM users WHERE banned = 1 ORDER BY display_name").fetchall()
    return [{"id": r["id"], "name": r["display_name"]} for r in rows]


def set_banned(conn, user_id: int, banned: bool) -> None:
    with DB.transaction(conn):
        cur = conn.execute("UPDATE users SET banned = ? WHERE id = ?", (int(banned), user_id))
        if not cur.rowcount:
            raise NotFound
        conn.execute("UPDATE items SET hidden = ? WHERE owner_id = ?", (int(banned), user_id))
        conn.execute("UPDATE outfits SET hidden = ? WHERE owner_id = ?", (int(banned), user_id))
        if banned:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


# ---- accounts -----------------------------------------------------------------

def rename_user(conn, user, value) -> dict:
    name = AUTH.clean_name(value)
    if name is None:
        raise Invalid(f"닉네임은 {AUTH.NAME_MIN}~{AUTH.NAME_MAX}자의 글자, 숫자, 공백, '.', '-', '_'만 쓸 수 있어요.")
    clash = conn.execute("SELECT id FROM users WHERE display_name = ? AND id != ?", (name, user["id"])).fetchone()
    if clash:
        raise Invalid("이미 쓰고 있는 닉네임이에요.")
    conn.execute("UPDATE users SET display_name = ?, named = 1 WHERE id = ?", (name, user["id"]))
    return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())


def delete_account(conn, user) -> None:
    """The user and everything they made or marked; counts on others' work are corrected."""
    uid = user["id"]
    item_ids = [r[0] for r in conn.execute("SELECT id FROM items WHERE owner_id = ?", (uid,)).fetchall()]
    with DB.transaction(conn):
        for kind in KINDS:
            table = TABLE[kind]
            conn.execute(f"UPDATE {table} SET heart_count = MAX(heart_count - 1, 0) WHERE id IN "
                         f"(SELECT target_id FROM hearts WHERE user_id = ? AND target_type = ?)", (uid, kind))
            conn.execute(f"UPDATE {table} SET report_count = MAX(report_count - 1, 0) WHERE id IN "
                         f"(SELECT target_id FROM reports WHERE user_id = ? AND target_type = ?)", (uid, kind))
            for (target_id,) in conn.execute(f"SELECT id FROM {table} WHERE owner_id = ?", (uid,)).fetchall():
                _forget_target(conn, kind, target_id)
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
    for item_id in item_ids:
        item_png_path(item_id).unlink(missing_ok=True)


def public_user(user) -> dict | None:
    if user is None:
        return None
    return {"id": user["id"], "name": user["display_name"], "named": bool(user["named"]),
            "admin": is_admin(user)}
