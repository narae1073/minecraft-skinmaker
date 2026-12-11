"""Sign-in: Google (OpenID Connect, authorization-code flow) and server-side sessions.

The browser holds only a random session token in an HttpOnly cookie; the
database keeps its SHA-256. The Google id_token is read from the token
endpoint's own TLS response (OIDC Core 3.1.3.7 allows skipping the signature
check then), but iss, aud, exp and the nonce are still checked.

Providers are rows (``users.provider``), so another one (Kakao, Discord) is a
second start/callback pair, not a schema change.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
import unicodedata
from urllib.parse import urlencode

import requests

from backend.community import db as DB

SESSION_COOKIE = "skinmaker_session"
OAUTH_COOKIE = "skinmaker_oauth"
SESSION_SECONDS = 60 * 60 * 24 * 30
OAUTH_SECONDS = 600

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
CALLBACK_PATH = "/api/v1/auth/google/callback"

NAME_MIN, NAME_MAX = 2, 20
_NAME_RE = re.compile(r"^[\w가-힣ㄱ-ㅎㅏ-ㅣ .\-]+$")


class AuthError(Exception):
    """A sign-in that must not complete; the code goes into the redirect."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ---- configuration -------------------------------------------------------------

def google_client() -> tuple[str, str] | None:
    cid = (os.environ.get("GOOGLE_CLIENT_ID") or "").strip()
    secret = (os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
    return (cid, secret) if cid and secret else None


def dev_login_on() -> bool:
    return os.environ.get("SKINMAKER_DEV_LOGIN", "0").strip().lower() in ("1", "true", "yes", "on")


def admin_emails() -> frozenset[str]:
    raw = os.environ.get("SKINMAKER_ADMIN_EMAILS") or ""
    return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())


def public_url(request) -> str:
    configured = (os.environ.get("SKINMAKER_PUBLIC_URL") or "").strip().rstrip("/")
    return configured or str(request.base_url).rstrip("/")


def is_https(request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https" \
        or public_url(request).startswith("https://")


def safe_next(value: str | None) -> str:
    """Only same-site paths: '/x' but never '//evil' or '/\\evil'."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    return value[:300]


# ---- users ---------------------------------------------------------------------

def clean_name(value) -> str | None:
    """A display name after trimming, or None when it is not allowed."""
    if not isinstance(value, str):
        return None
    name = unicodedata.normalize("NFC", " ".join(value.split()))
    if not (NAME_MIN <= len(name) <= NAME_MAX) or not _NAME_RE.match(name):
        return None
    return name


def _placeholder_name(conn) -> str:
    while True:
        name = f"user-{secrets.token_hex(3)}"
        if not conn.execute("SELECT 1 FROM users WHERE display_name = ?", (name,)).fetchone():
            return name


def upsert_user(conn, provider: str, sub: str, email: str) -> dict:
    """The user for this provider identity, created on first sign-in."""
    with DB.transaction(conn):
        row = conn.execute("SELECT * FROM users WHERE provider = ? AND provider_sub = ?",
                           (provider, sub)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO users (provider, provider_sub, email, display_name, created_at) VALUES (?, ?, ?, ?, ?)",
                (provider, sub, email, _placeholder_name(conn), int(time.time())))
        elif email and row["email"] != email:
            conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, row["id"]))
        row = conn.execute("SELECT * FROM users WHERE provider = ? AND provider_sub = ?",
                           (provider, sub)).fetchone()
    return dict(row)


def is_admin(user: dict | None) -> bool:
    return bool(user) and (user.get("email") or "").lower() in admin_emails()


# ---- sessions ------------------------------------------------------------------

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with DB.transaction(conn):
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                     (_hash(token), user_id, now + SESSION_SECONDS))
    return token


def session_user(conn, request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 200:
        return None
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ? AND u.banned = 0",
        (_hash(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def end_session(conn, request) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def set_session_cookie(response, request, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, path="/", httponly=True,
                        samesite="lax", secure=is_https(request))


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


# ---- Google --------------------------------------------------------------------

def google_start(request, next_path: str | None) -> tuple[str, str]:
    """(authorization URL, value of the short-lived OAuth state cookie)."""
    client = google_client()
    if client is None:
        raise AuthError("login_disabled")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    params = {
        "client_id": client[0],
        "redirect_uri": public_url(request) + CALLBACK_PATH,
        "response_type": "code",
        "scope": "openid email",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account",
    }
    cookie = base64.urlsafe_b64encode(json.dumps(
        {"state": state, "nonce": nonce, "next": safe_next(next_path)}).encode()).decode()
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}", cookie


def read_oauth_cookie(value: str | None) -> dict:
    try:
        data = json.loads(base64.urlsafe_b64decode((value or "").encode()))
    except (ValueError, TypeError):
        raise AuthError("bad_state") from None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("state", "nonce", "next")):
        raise AuthError("bad_state")
    return data


def _jwt_payload(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError, TypeError):
        raise AuthError("bad_token") from None
    if not isinstance(data, dict):
        raise AuthError("bad_token")
    return data


def exchange_code(request, code: str) -> dict:
    """Swap the code for tokens at Google's token endpoint (the test patches this)."""
    client = google_client()
    if client is None:
        raise AuthError("login_disabled")
    try:
        resp = requests.post(GOOGLE_TOKEN_URL, timeout=10, data={
            "code": code,
            "client_id": client[0],
            "client_secret": client[1],
            "redirect_uri": public_url(request) + CALLBACK_PATH,
            "grant_type": "authorization_code",
        })
    except requests.RequestException:
        raise AuthError("google_unreachable") from None
    if resp.status_code != 200:
        raise AuthError("google_rejected")
    try:
        return resp.json()
    except ValueError:
        raise AuthError("google_rejected") from None


def verify_id_token(tokens: dict, nonce: str, now: float | None = None) -> dict:
    """The checked claims of the id_token in the token response."""
    client = google_client()
    if client is None:
        raise AuthError("login_disabled")
    raw = tokens.get("id_token") if isinstance(tokens, dict) else None
    if not isinstance(raw, str):
        raise AuthError("bad_token")
    claims = _jwt_payload(raw)
    t = time.time() if now is None else now
    aud = claims.get("aud")
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise AuthError("bad_token")
    if aud != client[0] and not (isinstance(aud, list) and client[0] in aud):
        raise AuthError("bad_token")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < t:
        raise AuthError("bad_token")
    if not secrets.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise AuthError("bad_token")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise AuthError("bad_token")
    return claims
