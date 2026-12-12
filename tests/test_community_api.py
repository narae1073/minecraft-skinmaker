"""Community API: sign-in, owner-only edits, hearts, download counts, reports, looks."""
from __future__ import annotations

import base64
import io
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

import backend.app as A
from backend.community import auth as AUTH
from backend.community import db as DB
from backend.community import images as IM
from backend.community import store as ST
from skinmaker import compose as CO


@pytest.fixture(autouse=True)
def _dev_login(monkeypatch):
    monkeypatch.setenv("SKINMAKER_DEV_LOGIN", "1")


def png_data(size=(64, 64), cells=((8, 8, (200, 30, 30, 255)),), *, fmt="PNG", pnginfo=None) -> str:
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    for x, y, colour in cells:
        image.putpixel((x, y), colour)
    buf = io.BytesIO()
    if fmt == "PNG":
        image.save(buf, format="PNG", pnginfo=pnginfo)
    else:
        image.convert("RGB").save(buf, format=fmt)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def login(sub: str, email: str = "") -> TestClient:
    client = TestClient(A.app)
    r = client.post("/api/v1/auth/dev", json={"sub": sub, "email": email})
    assert r.status_code == 200, r.text
    return client


def make_item(client, name="빨간 모자", category="hat", model="classic", png=None) -> dict:
    r = client.post("/api/v1/items", json={"name": name, "category": category, "model": model,
                                           "png": png or png_data()})
    assert r.status_code == 200, r.text
    return r.json()["data"]["item"]


def item(client, item_id) -> dict:
    return client.get(f"/api/v1/items/{item_id}").json()["data"]["item"]


# ---- sign-in -------------------------------------------------------------------

def test_me_is_anonymous_without_a_session_and_reports_which_logins_exist():
    data = TestClient(A.app).get("/api/v1/me").json()["data"]
    assert data == {"user": None, "login": {"google": False, "dev": True}}


def test_dev_login_is_off_by_default_and_never_through_the_tunnel(monkeypatch):
    client = TestClient(A.app)
    r = client.post("/api/v1/auth/dev", json={"sub": "x"}, headers={"cf-connecting-ip": "1.2.3.4"})
    assert r.status_code == 404
    monkeypatch.setenv("SKINMAKER_DEV_LOGIN", "0")
    assert client.post("/api/v1/auth/dev", json={"sub": "x"}).status_code == 404


def test_session_cookie_is_httponly_and_logout_ends_it():
    client = TestClient(A.app)
    r = client.post("/api/v1/auth/dev", json={"sub": "a"})
    cookie = r.headers["set-cookie"]
    assert AUTH.SESSION_COOKIE in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert client.get("/api/v1/me").json()["data"]["user"]["name"].startswith("user-")
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/me").json()["data"]["user"] is None


def test_the_database_keeps_only_a_hash_of_the_session_token():
    client = login("a")
    token = client.cookies.get(AUTH.SESSION_COOKIE)
    with DB.connect() as conn:
        stored = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert token not in stored and len(stored) == 1


def _google(monkeypatch, *, claims=None, now=None):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "s3cret")
    captured = {}

    def exchange(request, code):
        captured["code"] = code
        body = {"iss": "https://accounts.google.com", "aud": "cid.apps.googleusercontent.com",
                "exp": time.time() + 600, "sub": "g-1", "email": "Owner@Example.com",
                "email_verified": True, "nonce": captured["nonce"]}
        body.update(claims or {})
        payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
        return {"id_token": f"e30.{payload}.sig"}

    monkeypatch.setattr(AUTH, "exchange_code", exchange)
    return captured


def _start(client, captured, next_path="/items/abc"):
    r = client.get("/api/v1/auth/google/start", params={"next": next_path}, follow_redirects=False)
    assert r.status_code == 303
    query = parse_qs(urlparse(r.headers["location"]).query)
    assert query["redirect_uri"] == ["http://testserver/api/v1/auth/google/callback"]
    assert query["scope"] == ["openid email"]
    captured["nonce"] = query["nonce"][0]
    return query["state"][0]


def test_google_login_creates_the_user_and_returns_to_the_page(monkeypatch):
    captured = _google(monkeypatch)
    client = TestClient(A.app)
    state = _start(client, captured)
    r = client.get("/api/v1/auth/google/callback", params={"code": "c0de", "state": state},
                   follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/items/abc"
    assert captured["code"] == "c0de"
    user = client.get("/api/v1/me").json()["data"]["user"]
    assert user["named"] is False and user["admin"] is False
    with DB.connect() as conn:
        row = conn.execute("SELECT provider, provider_sub, email FROM users").fetchone()
    assert tuple(row) == ("google", "g-1", "owner@example.com")


@pytest.mark.parametrize("claims, code", [
    ({"aud": "someone-else"}, "bad_token"),
    ({"iss": "https://evil.example"}, "bad_token"),
    ({"exp": 1}, "bad_token"),
    ({"nonce": "replayed"}, "bad_token"),
    ({"sub": ""}, "bad_token"),
])
def test_google_login_rejects_a_token_that_fails_a_check(monkeypatch, claims, code):
    captured = _google(monkeypatch, claims=claims)
    client = TestClient(A.app)
    state = _start(client, captured, "/")
    r = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert r.headers["location"] == f"/?login_error={code}"
    assert client.get("/api/v1/me").json()["data"]["user"] is None


def test_google_login_rejects_a_forged_state_and_a_missing_cookie(monkeypatch):
    captured = _google(monkeypatch)
    client = TestClient(A.app)
    _start(client, captured, "/")
    r = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": "forged"}, follow_redirects=False)
    assert "login_error=bad_state" in r.headers["location"]
    r = TestClient(A.app).get("/api/v1/auth/google/callback", params={"code": "c", "state": "x"},
                              follow_redirects=False)
    assert "login_error=bad_state" in r.headers["location"]


def test_an_unverified_google_email_never_grants_admin(monkeypatch):
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "owner@example.com")
    captured = _google(monkeypatch, claims={"email_verified": False})
    client = TestClient(A.app)
    state = _start(client, captured, "/")
    client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert client.get("/api/v1/me").json()["data"]["user"]["admin"] is False


@pytest.mark.parametrize("value, expected", [
    ("/me", "/me"), ("//evil.example", "/"), ("https://evil.example", "/"), ("/\\evil", "/"), ("", "/"),
])
def test_login_only_returns_to_same_site_paths(value, expected):
    assert AUTH.safe_next(value) == expected


def test_google_start_without_configuration_says_login_is_off():
    r = TestClient(A.app).get("/api/v1/auth/google/start", params={"next": "/me"}, follow_redirects=False)
    assert r.headers["location"] == "/me?login_error=login_disabled"


def test_rename_checks_shape_and_uniqueness_case_insensitively():
    a, b = login("a"), login("b")
    assert a.put("/api/v1/me", json={"name": "  Pixel   Kim "}).json()["data"]["user"] == \
        {"id": 1, "name": "Pixel Kim", "named": True, "admin": False}
    r = b.put("/api/v1/me", json={"name": "pixel kim"})
    assert r.status_code == 400 and "이미" in r.json()["detail"]["message"]
    for bad in ("x", "a" * 21, "<script>", "널\u0000문자", "zero\u200bwidth"):
        assert b.put("/api/v1/me", json={"name": bad}).status_code == 400, bad
    assert b.put("/api/v1/me", json={"name": "도트장인_2"}).status_code == 200


# ---- items --------------------------------------------------------------------

def test_creating_an_item_needs_a_session_and_a_json_body():
    anon = TestClient(A.app)
    assert anon.post("/api/v1/items", json={"name": "x", "category": "hat", "png": png_data()}).status_code == 401
    client = login("a")
    r = client.post("/api/v1/items", data={"name": "x", "category": "hat", "png": png_data()})
    assert r.status_code == 415


def test_an_item_is_stored_normalized_and_shown_with_its_counts():
    client = login("a")
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "x" * 50)
    created = make_item(client, png=png_data(cells=((8, 8, (200, 30, 30, 255)), (9, 8, (10, 20, 30, 40)),
                                                    (10, 8, (1, 2, 3, 200))), pnginfo=info))
    assert created["category"] == "hat" and created["model"] == "classic" and created["mine"] is True
    assert created["heart_count"] == 0 and created["download_count"] == 0 and created["hidden"] is False
    raw = client.get(f"/api/v1/items/{created['id']}/png")
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(raw.content)) as image:
        assert image.size == (64, 64) and "Comment" not in image.info
        px = image.convert("RGBA")
        assert px.getpixel((8, 8)) == (200, 30, 30, 255)
        assert px.getpixel((9, 8)) == (0, 0, 0, 0)          # faint alpha dropped
        assert px.getpixel((10, 8)) == (1, 2, 3, 255)       # strong alpha made solid
    other = TestClient(A.app).get(f"/api/v1/items/{created['id']}").json()["data"]["item"]
    assert other["mine"] is False and "hidden" not in other and other["owner"]["name"].startswith("user-")


@pytest.mark.parametrize("png, fragment", [
    (png_data(size=(32, 32)), "64x64"),
    (png_data(cells=()), "빈 그림"),
    (png_data(fmt="JPEG").replace("image/png", "image/jpeg"), "PNG"),
    ("data:image/png;base64," + base64.b64encode(b"not a png").decode(), "PNG"),
    ("data:image/png;base64,@@@", "읽지"),
    ("data:image/png;base64," + "A" * 60000, "너무 커요"),
    (None, "없어요"),
])
def test_bad_item_images_are_refused(png, fragment):
    client = login("a")
    r = client.post("/api/v1/items", json={"name": "x", "category": "hat", "png": png})
    assert r.status_code == 400 and fragment in r.json()["detail"]["message"], r.text


@pytest.mark.parametrize("body, fragment", [
    ({"name": "", "category": "hat"}, "이름"),
    ({"name": "x" * 41, "category": "hat"}, "40자"),
    ({"name": "x", "category": "cape"}, "카테고리"),
    ({"name": "x", "category": "hat", "model": "tall"}, "체형"),
])
def test_bad_item_fields_are_refused(body, fragment):
    client = login("a")
    r = client.post("/api/v1/items", json={**body, "png": png_data()})
    assert r.status_code == 400 and fragment in r.json()["detail"]["message"]


def test_names_lose_control_characters_and_extra_spaces():
    client = login("a")
    assert make_item(client, name=" 모자\u0000  ‮하나 ")["name"] == "모자 하나"


def test_only_the_owner_can_edit_or_delete_an_item():
    owner, stranger = login("owner"), login("stranger")
    created = make_item(owner)
    item_id = created["id"]
    assert stranger.put(f"/api/v1/items/{item_id}", json={"name": "mine now"}).status_code == 403
    assert stranger.delete(f"/api/v1/items/{item_id}").status_code == 403
    assert TestClient(A.app).delete(f"/api/v1/items/{item_id}").status_code == 401
    updated = owner.put(f"/api/v1/items/{item_id}", json={"name": "파란 모자",
                                                          "png": png_data(cells=((9, 1, (0, 0, 255, 255)),))})
    data = updated.json()["data"]["item"]
    assert data["name"] == "파란 모자" and data["updated_at"] > created["updated_at"]
    assert data["png_url"] != created["png_url"] and data["thumb_url"] != created["thumb_url"]
    assert owner.delete(f"/api/v1/items/{item_id}").status_code == 200
    assert owner.get(f"/api/v1/items/{item_id}").status_code == 404
    assert not ST.item_png_path(item_id).exists()


def test_the_daily_upload_cap(monkeypatch):
    monkeypatch.setattr(ST, "DAILY_CREATE_MAX", 2)
    client = login("a")
    make_item(client)
    make_item(client)
    r = client.post("/api/v1/items", json={"name": "x", "category": "hat", "png": png_data()})
    assert r.status_code == 400 and "하루에 2개" in r.json()["detail"]["message"]


def test_listing_filters_sorts_and_pages():
    a, b = login("a"), login("b")
    hat = make_item(a, "hat", "hat")
    top = make_item(a, "top", "top")
    hair = make_item(b, "hair", "hair")
    b.post(f"/api/v1/items/{top['id']}/heart", json={})
    b.post(f"/api/v1/items/{hat['id']}/download")
    b.post(f"/api/v1/items/{hair['id']}/download")
    a.post(f"/api/v1/items/{hair['id']}/download")

    def ids(client, **params):
        return [i["id"] for i in client.get("/api/v1/items", params=params).json()["data"]["items"]]

    anon = TestClient(A.app)
    assert set(ids(anon, sort="new")) == {hat["id"], top["id"], hair["id"]}
    assert ids(anon, sort="popular")[0] == top["id"]
    assert ids(anon, sort="downloads")[:2] == [hair["id"], hat["id"]]
    assert ids(anon, category="hat") == [hat["id"]]
    assert set(ids(a, owner="me")) == {hat["id"], top["id"]}
    assert ids(b, hearted=1) == [top["id"]]
    assert ids(anon, hearted=1) == []
    page = anon.get("/api/v1/items", params={"limit": 2}).json()["data"]
    assert len(page["items"]) == 2 and page["next"] == 2
    rest = anon.get("/api/v1/items", params={"limit": 2, "cursor": page["next"]}).json()["data"]
    assert len(rest["items"]) == 1 and rest["next"] is None
    assert anon.get("/api/v1/items", params={"sort": "random"}).status_code == 400
    assert anon.get("/api/v1/items", params={"category": "cape"}).status_code == 400


# ---- hearts -------------------------------------------------------------------

def test_hearts_are_idempotent_per_person_and_need_a_session():
    owner, fan, other = login("owner"), login("fan"), login("other")
    item_id = make_item(owner)["id"]
    url = f"/api/v1/items/{item_id}/heart"
    assert TestClient(A.app).post(url, json={}).status_code == 401
    assert fan.post(url, json={}).json()["data"] == {"hearted": True, "heart_count": 1}
    assert fan.post(url, json={}).json()["data"] == {"hearted": True, "heart_count": 1}
    assert other.post(url, json={}).json()["data"]["heart_count"] == 2
    assert item(fan, item_id)["hearted"] is True and item(owner, item_id)["hearted"] is False
    assert fan.request("DELETE", url, json={}).json()["data"] == {"hearted": False, "heart_count": 1}
    assert fan.request("DELETE", url, json={}).json()["data"] == {"hearted": False, "heart_count": 1}
    assert fan.post("/api/v1/items/000000000000/heart", json={}).status_code == 404
    assert fan.post(f"/api/v1/things/{item_id}/heart", json={}).status_code == 404


# ---- downloads ------------------------------------------------------------------

def test_an_item_download_is_a_wearable_skin_and_counts_once_per_person_per_day():
    owner, fan = login("owner"), login("fan")
    created = make_item(owner, name="빨간 모자")
    url = f"/api/v1/items/{created['id']}/download"
    r = fan.post(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert "attachment" in r.headers["content-disposition"]
    assert "filename*=UTF-8''%EB%B9%A8%EA%B0%84%20%EB%AA%A8%EC%9E%90.png" in r.headers["content-disposition"]
    with Image.open(io.BytesIO(r.content)) as skin:
        skin = skin.convert("RGBA")
        assert skin.size == (64, 64)
        assert skin.getpixel((8, 8)) == (200, 30, 30, 255)   # the drawing
        assert skin.getpixel((8, 9))[3] == 255               # the body underneath
    fan.post(url)
    assert item(fan, created["id"])["download_count"] == 1
    owner.post(url)
    assert item(fan, created["id"])["download_count"] == 2
    anon = TestClient(A.app)
    anon.post(url)
    anon.post(url)
    assert item(fan, created["id"])["download_count"] == 3


def test_viewing_an_item_is_not_a_download():
    owner = login("owner")
    item_id = make_item(owner)["id"]
    anon = TestClient(A.app)
    for path in ("", "/png", "/skin", "/thumb"):
        assert anon.get(f"/api/v1/items/{item_id}{path}").status_code == 200, path
    assert anon.get(f"/api/v1/items/{item_id}/download").status_code in (404, 405)
    assert item(anon, item_id)["download_count"] == 0


def test_the_same_person_counts_again_on_another_day():
    owner = login("owner")
    item_id = make_item(owner)["id"]
    with DB.connect() as conn:
        for day in ("2026-12-10", "2026-12-10", "2026-12-11"):
            ST.count_downloads(conn, [("item", item_id)], "u9", day)
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 2
        # Rows older than yesterday are pruned: only today's keys de-duplicate.
        ST.count_downloads(conn, [("item", item_id)], "u9", "2026-12-14")
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 1
    assert item(owner, item_id)["download_count"] == 3


def test_anonymous_download_keys_never_store_the_ip():
    key = ST.viewer_key(None, "203.0.113.7", "2026-12-11")
    assert "203.0.113.7" not in key and key.startswith("a")
    assert key != ST.viewer_key(None, "203.0.113.7", "2026-12-12")
    assert ST.viewer_key({"id": 3}, "203.0.113.7", "2026-12-11") == "u3"


# ---- outfits (looks) -------------------------------------------------------------

def test_a_look_download_counts_the_look_and_each_item_in_it():
    a, b = login("a"), login("b")
    hat = make_item(a, "모자", "hat")
    top = make_item(b, "셔츠", "top", png=png_data(cells=((20, 20, (0, 200, 0, 255)),)))
    r = a.post("/api/v1/outfits", json={"name": "봄 코디", "base": "a",
                                        "slots": {"hat": hat["id"], "top": top["id"]}})
    assert r.status_code == 200, r.text
    look = r.json()["data"]["outfit"]
    assert look["model"] == "classic" and [i["id"] for i in look["items"]] == [top["id"], hat["id"]]
    skin = b.post(f"/api/v1/outfits/{look['id']}/download")
    assert skin.status_code == 200 and "attachment" in skin.headers["content-disposition"]
    with Image.open(io.BytesIO(skin.content)) as image:
        image = image.convert("RGBA")
        assert image.getpixel((8, 8)) == (200, 30, 30, 255) and image.getpixel((20, 20)) == (0, 200, 0, 255)
    b.post(f"/api/v1/outfits/{look['id']}/download")
    got = b.get(f"/api/v1/outfits/{look['id']}").json()["data"]["outfit"]
    assert got["download_count"] == 1
    assert item(b, hat["id"])["download_count"] == 1 and item(b, top["id"])["download_count"] == 1
    assert b.get(f"/api/v1/outfits/{look['id']}/skin").status_code == 200
    assert b.get(f"/api/v1/outfits/{look['id']}/thumb").status_code == 200
    assert b.get(f"/api/v1/outfits/{look['id']}").json()["data"]["outfit"]["download_count"] == 1


def test_an_unsaved_combination_counts_only_its_items():
    a = login("a")
    hat, top = make_item(a, "모자", "hat"), make_item(a, "셔츠", "top")
    anon = TestClient(A.app)
    r = anon.post("/api/v1/downloads", json={"item_ids": [hat["id"], top["id"]]})
    assert r.json()["data"]["download_counts"] == {hat["id"]: 1, top["id"]: 1}
    anon.post("/api/v1/downloads", json={"item_ids": [hat["id"]]})
    assert item(anon, hat["id"])["download_count"] == 1
    assert anon.post("/api/v1/downloads", json={"item_ids": []}).status_code == 400
    assert anon.post("/api/v1/downloads", json={"item_ids": ["0" * 12]}).status_code == 404
    with DB.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM outfits").fetchone()[0] == 0


@pytest.mark.parametrize("slots, fragment", [
    ({}, "하나 이상"),
    ({"cape": "x"}, "알 수 없는 부위"),
    ({"top": "HAT"}, "다른 부위"),
    ({"onepiece": "DRESS", "top": "TOP"}, "원피스"),
    ({"accessory": ["ACC", "ACC"]}, "액세서리"),
    ({"hat": "000000000000"}, "없거나"),
])
def test_bad_looks_are_refused(slots, fragment):
    a = login("a")
    ids = {"HAT": make_item(a, "h", "hat")["id"], "TOP": make_item(a, "t", "top")["id"],
           "DRESS": make_item(a, "d", "onepiece")["id"], "ACC": make_item(a, "c", "accessory")["id"]}
    resolved = {k: ([ids.get(x, x) for x in v] if isinstance(v, list) else ids.get(v, v)) for k, v in slots.items()}
    r = a.post("/api/v1/outfits", json={"name": "x", "base": "a", "slots": resolved})
    assert r.status_code == 400 and fragment in r.json()["detail"]["message"], r.text


def test_only_the_owner_can_edit_or_delete_a_look_and_a_deleted_item_drops_out():
    a, b = login("a"), login("b")
    hat, top = make_item(a, "h", "hat"), make_item(a, "t", "top")
    look = a.post("/api/v1/outfits", json={"name": "x", "base": "b",
                                           "slots": {"hat": hat["id"], "top": top["id"]}}).json()["data"]["outfit"]
    assert look["model"] == "slim"
    assert b.put(f"/api/v1/outfits/{look['id']}", json={"name": "y"}).status_code == 403
    assert b.delete(f"/api/v1/outfits/{look['id']}").status_code == 403
    a.delete(f"/api/v1/items/{hat['id']}")
    left = b.get(f"/api/v1/outfits/{look['id']}").json()["data"]["outfit"]
    assert [i["id"] for i in left["items"]] == [top["id"]]
    assert b.get(f"/api/v1/outfits/{look['id']}/thumb").status_code == 200
    assert a.delete(f"/api/v1/outfits/{look['id']}").status_code == 200
    assert b.get(f"/api/v1/outfits/{look['id']}").status_code == 404


def test_look_hearts_and_listing():
    a, b = login("a"), login("b")
    hat = make_item(a, "h", "hat")
    look = a.post("/api/v1/outfits", json={"name": "x", "base": "a", "slots": {"hat": hat["id"]}}).json()
    look_id = look["data"]["outfit"]["id"]
    assert b.post(f"/api/v1/outfits/{look_id}/heart", json={}).json()["data"]["heart_count"] == 1
    listed = b.get("/api/v1/outfits", params={"hearted": 1}).json()["data"]["outfits"]
    assert [o["id"] for o in listed] == [look_id] and listed[0]["hearted"] is True


# ---- reports and moderation -----------------------------------------------------

def test_five_reports_hide_an_item_from_everyone_but_its_owner_and_admins(monkeypatch):
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "mod@example.com")
    owner = login("owner")
    item_id = make_item(owner)["id"]
    assert owner.post(f"/api/v1/items/{item_id}/report", json={}).status_code == 400
    reporters = [login(f"r{i}") for i in range(ST.REPORT_HIDE_AT)]
    for i, client in enumerate(reporters):
        client.post(f"/api/v1/items/{item_id}/report", json={"reason": f"spam {i}"})
        client.post(f"/api/v1/items/{item_id}/report", json={"reason": "again"})   # once per person
        assert item(owner, item_id)["hidden"] is (i + 1 >= ST.REPORT_HIDE_AT)
    anon = TestClient(A.app)
    assert anon.get(f"/api/v1/items/{item_id}").status_code == 404
    assert anon.get(f"/api/v1/items/{item_id}/thumb").status_code == 404
    assert anon.post(f"/api/v1/items/{item_id}/download").status_code == 404
    assert anon.get("/api/v1/items").json()["data"]["items"] == []
    assert [i["id"] for i in owner.get("/api/v1/items", params={"owner": "me"}).json()["data"]["items"]] == [item_id]

    assert reporters[0].get("/api/v1/admin/reports").status_code == 403
    mod = login("mod", "mod@example.com")
    queue = mod.get("/api/v1/admin/reports").json()["data"]["reports"]
    assert queue[0]["id"] == item_id and queue[0]["report_count"] == ST.REPORT_HIDE_AT
    assert len(queue[0]["reasons"]) == 5
    assert mod.post(f"/api/v1/admin/items/{item_id}/hidden", json={"hidden": False}).status_code == 200
    assert anon.get(f"/api/v1/items/{item_id}").status_code == 200
    assert item(owner, item_id)["report_count"] == 0


def test_a_ban_ends_sessions_and_hides_the_users_work(monkeypatch):
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "mod@example.com")
    bad = login("bad")
    item_id = make_item(bad)["id"]
    mod = login("mod", "mod@example.com")
    bad_id = bad.get("/api/v1/me").json()["data"]["user"]["id"]
    assert mod.post(f"/api/v1/admin/users/{bad_id}/banned", json={"banned": True}).status_code == 200
    assert bad.get("/api/v1/me").json()["data"]["user"] is None
    assert TestClient(A.app).get(f"/api/v1/items/{item_id}").status_code == 404
    assert TestClient(A.app).post("/api/v1/auth/dev", json={"sub": "bad"}).status_code == 403


def test_deleting_an_account_removes_its_work_and_corrects_counts():
    a, b = login("a"), login("b")
    mine = make_item(a)
    theirs = make_item(b)
    a.post(f"/api/v1/items/{theirs['id']}/heart", json={})
    a.post(f"/api/v1/items/{theirs['id']}/report", json={})
    b.post(f"/api/v1/items/{mine['id']}/heart", json={})
    assert a.request("DELETE", "/api/v1/me", json={}).status_code == 400
    assert a.request("DELETE", "/api/v1/me", json={"confirm": True}).status_code == 200
    assert a.get("/api/v1/me").json()["data"]["user"] is None
    assert b.get(f"/api/v1/items/{mine['id']}").status_code == 404
    assert not ST.item_png_path(mine["id"]).exists()
    left = item(b, theirs["id"])
    assert left["heart_count"] == 0 and left["report_count"] == 0
    with DB.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM hearts").fetchone()[0] == 0


# ---- the page itself --------------------------------------------------------------

def test_client_routes_serve_the_page_and_api_routes_do_not(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    monkeypatch.setattr(A, "FRONTEND_DIST", dist)
    client = TestClient(A.app)
    for path in ("/items/abc", "/outfits/abc/edit", "/create", "/dress", "/me", "/photo", "/outfits"):
        r = client.get(path)
        assert r.status_code == 200 and "<title>app</title>" in r.text, path
    assert client.get("/api/v1/nothing-here").status_code == 404


def test_unknown_pages_get_the_app_page_with_a_404_and_assets_cache_for_a_year(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    monkeypatch.setattr(A, "FRONTEND_DIST", dist)
    client = TestClient(A.app)
    html = {"accept": "text/html,application/xhtml+xml"}
    page = client.get("/no-such-page", headers=html)
    assert page.status_code == 404 and "<title>app</title>" in page.text
    # API, files and non-browser requests keep the JSON answer.
    assert client.get("/api/v1/no-such-thing", headers=html).json() == {"detail": "Not Found"}
    assert client.get("/no-such-page").json() == {"detail": "Not Found"}
    assert client.get("/missing.png", headers=html).json() == {"detail": "Not Found"}
    # Built files are content-named: cacheable for a year. The mount serves the real dist.
    assets = A.REPO_ROOT / "frontend" / "dist" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    probe = assets / "cache-probe-test.js"
    probe.write_text("1")
    try:
        r = client.get("/assets/cache-probe-test.js")
        assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=31536000, immutable"
    finally:
        probe.unlink()
    assert "immutable" not in client.get("/privacy").headers.get("cache-control", "")


def test_the_privacy_page_is_served_without_the_app():
    r = TestClient(A.app).get("/privacy")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    for fact in ("개인정보처리방침", "운영자: achi", "mailto:kuma06050@gmail.com", "Gemini", "skinmaker_session"):
        assert fact in r.text, fact


def test_image_routes_have_no_png_extension():
    # Cloudflare caches *.png at the edge; a hidden or edited item must not linger there.
    from backend.community.routes import router
    paths = [r.path for r in router.routes if r.path.startswith(("/api/v1/items", "/api/v1/outfits"))]
    assert paths and not [p for p in paths if p.endswith(".png")]


def test_normalize_refuses_an_oversized_header_without_decoding():
    image = Image.new("RGBA", (4096, 4096))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    with pytest.raises(IM.BadImage):
        IM.normalize(buf.getvalue()[:IM.MAX_PNG_BYTES])


def test_an_upload_loses_texels_no_face_reads_and_one_with_only_those_is_empty():
    client = login("a")
    created = make_item(client, png=png_data(cells=((8, 8, (1, 1, 1, 255)), (0, 0, (2, 2, 2, 255)))))
    with Image.open(io.BytesIO(client.get(f"/api/v1/items/{created['id']}/png").content)) as image:
        assert image.convert("RGBA").getpixel((0, 0)) == (0, 0, 0, 0)
    r = client.post("/api/v1/items", json={"name": "x", "category": "hat",
                                           "png": png_data(cells=((0, 0, (2, 2, 2, 255)),))})
    assert r.status_code == 400 and "빈 그림" in r.json()["detail"]["message"]


# ---- base characters ---------------------------------------------------------------

def test_the_bases_and_their_layers_are_served():
    client = TestClient(A.app)
    data = client.get("/api/v1/bases").json()["data"]
    assert [(b["id"], b["model"]) for b in data["bases"]] == [("a", "classic"), ("b", "slim")]
    assert data["replaces"]["onepiece"] == ["top", "bottom"] and data["replaces"]["hat"] == []
    for url in data["bases"][1]["layers"].values():
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        with Image.open(io.BytesIO(r.content)) as image:
            assert image.size == (64, 64)
    assert client.get("/api/v1/bases/c/body").status_code == 404
    assert client.get("/api/v1/bases/a/secret").status_code == 404


def test_an_item_is_shown_on_the_base_with_its_arm_width():
    client = login("a")
    slim = make_item(client, "slim hat", "hat", "slim")
    with Image.open(io.BytesIO(client.get(f"/api/v1/items/{slim['id']}/skin").content)) as skin:
        expected = CO.dress(CO.load_base("b"), [("hat", IM.load(ST.read_png(slim["id"])), "slim")])
        assert skin.convert("RGBA").tobytes() == expected.tobytes()


def test_a_look_needs_a_known_base():
    client = login("a")
    hat = make_item(client)
    r = client.post("/api/v1/outfits", json={"name": "x", "base": "c", "slots": {"hat": hat["id"]}})
    assert r.status_code == 400 and "바탕" in r.json()["detail"]["message"]


def test_every_image_url_the_api_hands_out_loads():
    # A look once pointed its 3D view at /skin.png while the route is /skin.
    client = login("a")
    hat = make_item(client)
    look = client.post("/api/v1/outfits", json={"name": "x", "base": "a", "slots": {"hat": hat["id"]}})
    views = [client.get(f"/api/v1/items/{hat['id']}").json()["data"]["item"],
             look.json()["data"]["outfit"],
             client.get("/api/v1/outfits").json()["data"]["outfits"][0],
             client.get("/api/v1/items").json()["data"]["items"][0]]
    urls = {v[k] for v in views for k in ("thumb_url", "png_url", "skin_url") if k in v}
    assert len(urls) == 5
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/png", url


def test_admins_list_and_lift_bans(monkeypatch):
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "mod@example.com")
    bad = login("bad")
    bad.put("/api/v1/me", json={"name": "말썽꾼"})
    item_id = make_item(bad)["id"]
    bad_id = bad.get("/api/v1/me").json()["data"]["user"]["id"]
    mod = login("mod", "mod@example.com")
    assert bad.get("/api/v1/admin/banned").status_code == 403
    assert mod.get("/api/v1/admin/banned").json()["data"]["users"] == []
    mod.post(f"/api/v1/admin/users/{bad_id}/banned", json={"banned": True})
    assert mod.get("/api/v1/admin/banned").json()["data"]["users"] == [{"id": bad_id, "name": "말썽꾼"}]
    assert mod.post(f"/api/v1/admin/users/{bad_id}/banned", json={"banned": False}).status_code == 200
    assert mod.get("/api/v1/admin/banned").json()["data"]["users"] == []
    assert TestClient(A.app).get(f"/api/v1/items/{item_id}").status_code == 200


def test_admins_see_hidden_items_and_can_hide_any(monkeypatch):
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "mod@example.com")
    owner = login("owner")
    item_id = make_item(owner)["id"]
    mod = login("mod", "mod@example.com")
    assert mod.get("/api/v1/me").json()["data"]["user"]["admin"] is True
    assert mod.post(f"/api/v1/admin/items/{item_id}/hidden", json={"hidden": True}).status_code == 200
    seen = mod.get(f"/api/v1/items/{item_id}").json()["data"]["item"]
    assert seen["hidden"] is True and seen["mine"] is False
    assert mod.get(f"/api/v1/items/{item_id}/thumb").status_code == 200
    assert TestClient(A.app).get(f"/api/v1/items/{item_id}").status_code == 404


# ---- link previews (2026-12-12) ------------------------------------------------------

def _app_page(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir(exist_ok=True)
    (dist / "index.html").write_text("<!doctype html><html><head><title>스킨메이커</title></head><body></body></html>",
                                     encoding="utf-8")
    monkeypatch.setattr(A, "FRONTEND_DIST", dist)


def _og(html: str) -> dict:
    import re
    return dict(re.findall(r'<meta (?:property|name)="([^"]+)" content="([^"]*)" />', html))


def test_shared_links_carry_the_outfits_name_author_and_picture(tmp_path, monkeypatch):
    _app_page(tmp_path, monkeypatch)
    owner = login("sharer")
    owner.put("/api/v1/me", json={"name": "도트공방"})
    made = make_item(owner, name='파란 <후드> & "티"', category="top")
    look = owner.post("/api/v1/outfits", json={"name": "주말 룩", "base": "a", "slots": {"top": made["id"]}})
    assert look.status_code == 200, look.text
    look_id = look.json()["data"]["outfit"]["id"]
    # Set after posting: an https address makes the session cookie Secure, which
    # the plain-http test client would no longer send.
    monkeypatch.setenv("SKINMAKER_PUBLIC_URL", "https://skin.example")
    crawler = TestClient(A.app)   # no cookie, no JavaScript
    page = crawler.get(f"/items/{made['id']}")
    assert page.status_code == 200
    og = _og(page.text)
    assert og["og:title"] == '파란 &lt;후드&gt; &amp; &quot;티&quot; · 스킨메이커'
    assert "도트공방님이 그린 상의" in og["og:description"]
    assert og["og:image"].startswith(f"https://skin.example/api/v1/og/items/{made['id']}?v=")
    assert og["og:url"] == f"https://skin.example/items/{made['id']}"
    assert "<title>파란 &lt;후드&gt;" in page.text and "<후드>" not in page.text
    picture = crawler.get(og["og:image"].replace("https://skin.example", "").replace("&amp;", "&"))
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(picture.content)).size == (1200, 630)

    og = _og(crawler.get(f"/outfits/{look_id}").text)
    assert og["og:title"] == "주말 룩 · 스킨메이커" and "도트공방님의 코디" in og["og:description"]
    assert crawler.get(f"/api/v1/og/outfits/{look_id}").status_code == 200


def test_a_hidden_or_missing_outfit_shares_only_the_site_preview(tmp_path, monkeypatch):
    _app_page(tmp_path, monkeypatch)
    monkeypatch.setenv("SKINMAKER_ADMIN_EMAILS", "mod@example.com")
    owner = login("hider")
    item_id = make_item(owner, name="비밀 의상")["id"]
    mod = login("mod2", "mod@example.com")
    assert mod.post(f"/api/v1/admin/items/{item_id}/hidden", json={"hidden": True}).status_code == 200
    crawler = TestClient(A.app)
    for path in (f"/items/{item_id}", "/items/nothing-here", f"/items/{item_id}/edit", "/", "/dress"):
        page = crawler.get(path)
        assert page.status_code == 200, path
        og = _og(page.text)
        assert og["og:title"] == "스킨메이커 · 마크 의상 갤러리", path
        assert og["og:image"].endswith("/api/v1/og/site") and "비밀" not in page.text, path
    assert crawler.get(f"/api/v1/og/items/{item_id}").status_code == 404
    site = crawler.get("/api/v1/og/site")
    assert site.status_code == 200 and Image.open(io.BytesIO(site.content)).size == (1200, 630)
    assert crawler.get("/api/v1/bases/a/thumb").status_code == 200
