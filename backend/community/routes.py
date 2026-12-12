"""HTTP API for the community: sign-in, items, outfits (looks), hearts, downloads, reports.

Every write needs a JSON body (``application/json``): a cross-site form cannot
send one without a CORS preflight, and the session cookie is SameSite=Lax, so
the pair keeps writes same-site. Image routes have no file extension on
purpose: Cloudflare caches ``*.png`` by default, and a hidden or edited item
must not linger in an edge cache.
"""
from __future__ import annotations

import json
import secrets
from collections import OrderedDict
from threading import Lock
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from backend import stats as STATS
from backend.community import auth as AUTH
from backend.community import db as DB
from backend.community import images as IM
from backend.community import store as ST
from backend.limits import RateLimiter, client_ip
from skinmaker import compose as CO

router = APIRouter()

MAX_JSON_BYTES = 64 * 1024
MAX_BATCH_DOWNLOADS = 10
# Hearts, reports, downloads and saves share one per-minute budget per user (or IP).
_action_limiter = RateLimiter(limit=60)
_THUMBS: OrderedDict = OrderedDict()
_THUMBS_MAX = 1024
_THUMBS_LOCK = Lock()


def fail(status_code: int, code: str, message: str):
    raise HTTPException(status_code, {"status": "error", "code": code, "message": message})


def ok(data) -> dict:
    return {"status": "success", "data": data}


async def _json(request: Request) -> dict:
    if not (request.headers.get("content-type") or "").startswith("application/json"):
        fail(415, "bad_content_type", "JSON 요청만 받아요.")
    body = await request.body()
    if len(body) > MAX_JSON_BYTES:
        fail(413, "too_large", "요청이 너무 커요.")
    if not body:
        return {}
    try:
        data = json.loads(body)
    except ValueError:
        fail(400, "bad_json", "요청을 읽지 못했어요.")
    if not isinstance(data, dict):
        fail(400, "bad_json", "요청을 읽지 못했어요.")
    return data


def _user(conn, request: Request):
    return AUTH.session_user(conn, request)


def _signed_in(conn, request: Request) -> dict:
    user = _user(conn, request)
    if user is None:
        fail(401, "login_required", "로그인이 필요해요.")
    return user


def _admin(conn, request: Request) -> dict:
    user = _signed_in(conn, request)
    if not AUTH.is_admin(user):
        fail(403, "forbidden", "관리자만 할 수 있어요.")
    return user


def _throttle(request: Request, user) -> None:
    key = f"u{user['id']}" if user else f"ip:{client_ip(request)}"
    if not _action_limiter.allow(key):
        fail(429, "rate_limited", "요청이 너무 잦아요. 잠시 후 다시 시도해주세요.")


def _kind(kind: str) -> str:
    singular = {"items": "item", "outfits": "outfit"}.get(kind)
    if singular is None:
        fail(404, "not_found", "찾을 수 없어요.")
    return singular


def _call(fn, *args, **kwargs):
    """Map store errors onto HTTP answers."""
    try:
        return fn(*args, **kwargs)
    except ST.NotFound:
        fail(404, "not_found", "찾을 수 없어요.")
    except ST.Forbidden:
        fail(403, "forbidden", "내가 올린 것만 고치거나 지울 수 있어요.")
    except ST.Invalid as exc:
        fail(400, "invalid", str(exc))
    except IM.BadImage as exc:
        fail(400, "bad_image", str(exc))


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _png(data: bytes, *, filename: str | None = None) -> Response:
    headers = {"Cache-Control": "private, max-age=60", "X-Content-Type-Options": "nosniff"}
    if filename:
        # ASCII fallback for old clients; modern browsers use filename* (the real name).
        safe = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in filename)
        if not any(c.isalnum() for c in safe):
            safe = "skin"
        headers["Content-Disposition"] = (f'attachment; filename="{safe}.png"; '
                                          f"filename*=UTF-8''{quote(filename + '.png')}")
        headers["Cache-Control"] = "no-store"
    return Response(content=data, media_type="image/png", headers=headers)


# ---- rendering ------------------------------------------------------------------

def _item_layer(row):
    data = ST.read_png(row["id"])
    if data is None:
        fail(404, "not_found", "그림 파일이 없어요.")
    return row["category"], IM.load(data), row["model"]


def _item_base(row) -> CO.Base:
    return CO.load_base(CO.base_for_model(row["model"]))


def _item_skin(row):
    """The item worn by the base character with its arm width."""
    return CO.dress(_item_base(row), [_item_layer(row)])


def _outfit_skin(conn, row, user):
    layers = []
    for item in ST.outfit_items(conn, row, user):
        data = ST.read_png(item["id"])
        if data is not None:
            layers.append((item["category"], IM.load(data), item["model"]))
    return CO.dress(CO.load_base(row["base"]), layers)


def _cached_thumb(key, build) -> bytes:
    with _THUMBS_LOCK:
        if key in _THUMBS:
            _THUMBS.move_to_end(key)
            return _THUMBS[key]
    data = IM.encode(build())
    with _THUMBS_LOCK:
        _THUMBS[key] = data
        while len(_THUMBS) > _THUMBS_MAX:
            _THUMBS.popitem(last=False)
    return data


# ---- base characters -------------------------------------------------------------

@router.get("/api/v1/bases")
def bases_list():
    out = []
    for base_id in CO.base_ids():
        base = CO.load_base(base_id)
        out.append({"id": base.id, "name": base.name, "model": base.model,
                    "layers": {name: f"/api/v1/bases/{base.id}/{name}" for name in ("body",) + CO.DEFAULT_LAYERS}})
    return ok({"bases": out, "categories": list(CO.CATEGORIES), "replaces": {
        c: list(CO.replaced_by(c)) for c in CO.CATEGORIES}})


@router.get("/api/v1/bases/{base_id}/{layer}")
def bases_layer(base_id: str, layer: str):
    if base_id in CO.base_ids() and layer == "thumb":
        # The base in its default clothes, front and back (the gallery's card picture).
        base = CO.load_base(base_id)
        data = _cached_thumb(("base", base_id), lambda: CO.thumbnail(CO.dress(base, []), base.model))
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
    if base_id not in CO.base_ids() or layer not in ("body",) + CO.DEFAULT_LAYERS:
        fail(404, "not_found", "찾을 수 없어요.")
    return Response(content=IM.encode(CO.load_base(base_id).layers[layer]), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=3600"})


# ---- sign-in --------------------------------------------------------------------

@router.get("/api/v1/me")
def me(request: Request):
    with DB.connect() as conn:
        user = _user(conn, request)
    return ok({"user": ST.public_user(user),
               "login": {"google": AUTH.google_client() is not None, "dev": AUTH.dev_login_on()}})


@router.put("/api/v1/me")
async def me_update(request: Request):
    body = await _json(request)
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        user = _call(ST.rename_user, conn, user, body.get("name"))
    return ok({"user": ST.public_user(user)})


@router.delete("/api/v1/me")
async def me_delete(request: Request):
    body = await _json(request)
    if body.get("confirm") is not True:
        fail(400, "confirm_required", "계정 삭제를 한 번 더 확인해주세요.")
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        ST.delete_account(conn, user)
    response = JSONResponse(ok({"deleted": True}))
    AUTH.clear_session_cookie(response)
    return response


def _login_redirect(request: Request, user_id: int, next_path: str) -> RedirectResponse:
    with DB.connect() as conn:
        token = AUTH.create_session(conn, user_id)
    response = RedirectResponse(next_path, status_code=303)
    AUTH.set_session_cookie(response, request, token)
    response.delete_cookie(AUTH.OAUTH_COOKIE, path="/api/v1/auth/")
    return response


def _login_error(code: str, next_path: str = "/") -> RedirectResponse:
    sep = "&" if "?" in next_path else "?"
    response = RedirectResponse(f"{next_path}{sep}login_error={code}", status_code=303)
    response.delete_cookie(AUTH.OAUTH_COOKIE, path="/api/v1/auth/")
    return response


@router.get("/api/v1/auth/google/start")
def google_start(request: Request, next: str = "/"):
    try:
        url, cookie = AUTH.google_start(request, next)
    except AUTH.AuthError as exc:
        return _login_error(exc.code, AUTH.safe_next(next))
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(AUTH.OAUTH_COOKIE, cookie, max_age=AUTH.OAUTH_SECONDS, path="/api/v1/auth/",
                        httponly=True, samesite="lax", secure=AUTH.is_https(request))
    return response


@router.get("/api/v1/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    try:
        pending = AUTH.read_oauth_cookie(request.cookies.get(AUTH.OAUTH_COOKIE))
    except AUTH.AuthError as exc:
        return _login_error(exc.code)
    next_path = AUTH.safe_next(pending["next"])
    if error:
        return _login_error("cancelled", next_path)
    if not code or not state or not secrets.compare_digest(state, pending["state"]):
        return _login_error("bad_state", next_path)
    try:
        claims = AUTH.verify_id_token(AUTH.exchange_code(request, code), pending["nonce"])
    except AUTH.AuthError as exc:
        return _login_error(exc.code, next_path)
    email = claims.get("email") if claims.get("email_verified") is True else ""
    with DB.connect() as conn:
        user = AUTH.upsert_user(conn, "google", claims["sub"], (email or "").strip().lower())
    if user["banned"]:
        return _login_error("banned", next_path)
    return _login_redirect(request, user["id"], next_path)


@router.post("/api/v1/auth/dev")
async def dev_login(request: Request):
    """Local and test sign-in without Google. Off unless SKINMAKER_DEV_LOGIN=1, and
    never through the tunnel (cloudflared always adds cf-connecting-ip)."""
    proxied = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    if not AUTH.dev_login_on() or proxied:
        fail(404, "not_found", "Not Found")
    body = await _json(request)
    sub = str(body.get("sub") or "dev")[:64]
    email = str(body.get("email") or "").strip().lower()[:200]
    with DB.connect() as conn:
        user = AUTH.upsert_user(conn, "dev", sub, email)
        if user["banned"]:
            fail(403, "banned", "이용이 제한된 계정이에요.")
        token = AUTH.create_session(conn, user["id"])
    response = JSONResponse(ok({"user": ST.public_user(user)}))
    AUTH.set_session_cookie(response, request, token)
    return response


@router.post("/api/v1/auth/logout")
def logout(request: Request):
    with DB.connect() as conn:
        AUTH.end_session(conn, request)
    response = JSONResponse(ok({"logged_out": True}))
    AUTH.clear_session_cookie(response)
    return response


# ---- items ----------------------------------------------------------------------

@router.get("/api/v1/items")
def items_list(request: Request, category: str = "", sort: str = "new", owner: str = "",
               hearted: int = 0, limit: int = 24, cursor: str = ""):
    with DB.connect() as conn:
        user = _user(conn, request)
        owner_id = (user["id"] if user else -1) if owner == "me" else (_int(owner, -1) if owner else None)
        return ok(_call(ST.list_items, conn, user, category=category or None, sort=sort, owner_id=owner_id,
                        hearted_only=bool(hearted), limit=limit, offset=_int(cursor, 0)))


@router.post("/api/v1/items")
async def items_create(request: Request):
    body = await _json(request)
    png = _call(IM.decode_data, body.get("png"))
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _throttle(request, user)
        item = _call(ST.create_item, conn, user, name=body.get("name"), category=body.get("category"),
                     model=body.get("model", "classic"), png=png)
    return ok({"item": item})


@router.get("/api/v1/items/{item_id}")
def items_get(item_id: str, request: Request):
    with DB.connect() as conn:
        return ok({"item": _call(ST.get_item, conn, item_id, _user(conn, request))})


@router.put("/api/v1/items/{item_id}")
async def items_update(item_id: str, request: Request):
    body = await _json(request)
    png = _call(IM.decode_data, body["png"]) if "png" in body else None
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        item = _call(ST.update_item, conn, user, item_id, name=body.get("name"),
                     category=body.get("category"), model=body.get("model"), png=png)
    return ok({"item": item})


@router.delete("/api/v1/items/{item_id}")
def items_delete(item_id: str, request: Request):
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _call(ST.delete_item, conn, user, item_id)
    return ok({"deleted": True})


@router.get("/api/v1/items/{item_id}/png")
def items_png(item_id: str, request: Request):
    """The bare layer, for the editor. Not a download: it is not counted."""
    with DB.connect() as conn:
        row = _call(ST.item_row, conn, item_id, _user(conn, request))
    data = ST.read_png(row["id"])
    if data is None:
        fail(404, "not_found", "그림 파일이 없어요.")
    return _png(data)


@router.get("/api/v1/items/{item_id}/skin")
def items_skin(item_id: str, request: Request):
    """The item worn on the base, for the 3D view. Not counted."""
    with DB.connect() as conn:
        row = _call(ST.item_row, conn, item_id, _user(conn, request))
    return _png(IM.encode(_item_skin(row)))


@router.get("/api/v1/items/{item_id}/thumb")
def items_thumb(item_id: str, request: Request):
    with DB.connect() as conn:
        row = _call(ST.item_row, conn, item_id, _user(conn, request))
    data = _cached_thumb(("item", row["id"], row["updated_at"]),
                         lambda: CO.thumbnail(_item_skin(row), row["model"]))
    return _png(data)


@router.post("/api/v1/items/{item_id}/download")
def items_download(item_id: str, request: Request):
    with DB.connect() as conn:
        user = _user(conn, request)
        row = _call(ST.item_row, conn, item_id, user)
        _throttle(request, user)
        skin = _item_skin(row)
        day = STATS.today()
        ST.count_downloads(conn, [("item", row["id"])], ST.viewer_key(user, client_ip(request), day), day)
    return _png(IM.encode(skin), filename=row["name"])


# ---- outfits --------------------------------------------------------------------

@router.get("/api/v1/outfits")
def outfits_list(request: Request, sort: str = "new", owner: str = "", hearted: int = 0,
                 limit: int = 24, cursor: str = ""):
    with DB.connect() as conn:
        user = _user(conn, request)
        owner_id = (user["id"] if user else -1) if owner == "me" else (_int(owner, -1) if owner else None)
        return ok(_call(ST.list_outfits, conn, user, sort=sort, owner_id=owner_id,
                        hearted_only=bool(hearted), limit=limit, offset=_int(cursor, 0)))


@router.post("/api/v1/outfits")
async def outfits_create(request: Request):
    body = await _json(request)
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _throttle(request, user)
        outfit = _call(ST.create_outfit, conn, user, name=body.get("name"), base=body.get("base"),
                       slots=body.get("slots"))
    return ok({"outfit": outfit})


@router.get("/api/v1/outfits/{outfit_id}")
def outfits_get(outfit_id: str, request: Request):
    with DB.connect() as conn:
        return ok({"outfit": _call(ST.get_outfit, conn, outfit_id, _user(conn, request))})


@router.put("/api/v1/outfits/{outfit_id}")
async def outfits_update(outfit_id: str, request: Request):
    body = await _json(request)
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        outfit = _call(ST.update_outfit, conn, user, outfit_id, name=body.get("name"),
                       base=body.get("base"), slots=body.get("slots"))
    return ok({"outfit": outfit})


@router.delete("/api/v1/outfits/{outfit_id}")
def outfits_delete(outfit_id: str, request: Request):
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _call(ST.delete_outfit, conn, user, outfit_id)
    return ok({"deleted": True})


@router.get("/api/v1/outfits/{outfit_id}/skin")
def outfits_skin(outfit_id: str, request: Request):
    """The composed skin for the 3D view. Not counted."""
    with DB.connect() as conn:
        user = _user(conn, request)
        row = _call(ST.outfit_row, conn, outfit_id, user)
        return _png(IM.encode(_outfit_skin(conn, row, user)))


@router.get("/api/v1/outfits/{outfit_id}/thumb")
def outfits_thumb(outfit_id: str, request: Request):
    with DB.connect() as conn:
        user = _user(conn, request)
        row = _call(ST.outfit_row, conn, outfit_id, user)
        items = ST.outfit_items(conn, row, user)
        # An item edit changes the look, so its version is part of the key.
        key = ("outfit", row["id"], row["updated_at"], tuple((i["id"], i["updated_at"]) for i in items))
        model = ST.base_model(row["base"])
        return _png(_cached_thumb(key, lambda: CO.thumbnail(_outfit_skin(conn, row, user), model)))


@router.post("/api/v1/outfits/{outfit_id}/download")
def outfits_download(outfit_id: str, request: Request):
    """Counts the look once and every item in it once (per person per day)."""
    with DB.connect() as conn:
        user = _user(conn, request)
        row = _call(ST.outfit_row, conn, outfit_id, user)
        _throttle(request, user)
        skin = _outfit_skin(conn, row, user)
        targets = [("outfit", row["id"])] + [("item", i["id"]) for i in ST.outfit_items(conn, row, user)]
        day = STATS.today()
        ST.count_downloads(conn, targets, ST.viewer_key(user, client_ip(request), day), day)
    return _png(IM.encode(skin), filename=row["name"])


@router.post("/api/v1/downloads")
async def downloads_batch(request: Request):
    """An unsaved combination from the dress-up page was downloaded: count its items.
    The skin itself is composed in the browser."""
    body = await _json(request)
    ids = body.get("item_ids")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_BATCH_DOWNLOADS:
        fail(400, "invalid", f"의상은 1~{MAX_BATCH_DOWNLOADS}개를 보내주세요.")
    with DB.connect() as conn:
        user = _user(conn, request)
        _throttle(request, user)
        rows = [_call(ST.item_row, conn, i, user) for i in ids if isinstance(i, str)]
        if len(rows) != len(ids):
            fail(400, "invalid", "의상 번호가 올바르지 않아요.")
        day = STATS.today()
        ST.count_downloads(conn, [("item", r["id"]) for r in rows],
                           ST.viewer_key(user, client_ip(request), day), day)
        counts = {r["id"]: conn.execute("SELECT download_count FROM items WHERE id = ?", (r["id"],)).fetchone()[0]
                  for r in rows}
    return ok({"download_counts": counts})


# ---- hearts and reports (both kinds) ---------------------------------------------

@router.post("/api/v1/{kind}/{target_id}/heart")
async def heart_on(kind: str, target_id: str, request: Request):
    return await _heart(kind, target_id, request, True)


@router.delete("/api/v1/{kind}/{target_id}/heart")
async def heart_off(kind: str, target_id: str, request: Request):
    return await _heart(kind, target_id, request, False)


async def _heart(kind: str, target_id: str, request: Request, on: bool):
    singular = _kind(kind)
    await _json(request)
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _throttle(request, user)
        return ok(_call(ST.set_heart, conn, user, singular, target_id, on))


@router.post("/api/v1/{kind}/{target_id}/report")
async def report(kind: str, target_id: str, request: Request):
    singular = _kind(kind)
    body = await _json(request)
    with DB.connect() as conn:
        user = _signed_in(conn, request)
        _throttle(request, user)
        return ok(_call(ST.report, conn, user, singular, target_id, body.get("reason")))


# ---- moderation -------------------------------------------------------------------

@router.get("/api/v1/admin/reports")
def admin_reports(request: Request):
    with DB.connect() as conn:
        _admin(conn, request)
        return ok({"reports": ST.reported(conn)})


@router.get("/api/v1/admin/banned")
def admin_banned(request: Request):
    with DB.connect() as conn:
        _admin(conn, request)
        return ok({"users": ST.banned_users(conn)})


@router.post("/api/v1/admin/{kind}/{target_id}/hidden")
async def admin_hide(kind: str, target_id: str, request: Request):
    singular = _kind(kind)
    body = await _json(request)
    with DB.connect() as conn:
        _admin(conn, request)
        _call(ST.set_hidden, conn, singular, target_id, bool(body.get("hidden")))
    return ok({"hidden": bool(body.get("hidden"))})


@router.post("/api/v1/admin/users/{user_id}/banned")
async def admin_ban(user_id: int, request: Request):
    body = await _json(request)
    with DB.connect() as conn:
        admin = _admin(conn, request)
        if admin["id"] == user_id:
            fail(400, "invalid", "자기 자신은 차단할 수 없어요.")
        _call(ST.set_banned, conn, user_id, bool(body.get("banned")))
    return ok({"banned": bool(body.get("banned"))})

