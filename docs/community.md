# Community: outfit items, looks, hearts, downloads

The site is becoming a place where people draw Minecraft outfit items, combine
them into looks (코디), and share both. Photo-to-skin conversion stays, as a
separate button. This file is the backend contract; the plan and its stages are
in the PR history (stage 1 = this backend).

## Model

- **Item (의상)**: one 64x64 RGBA PNG plus a name, a category and a body model
  (`classic` / `slim`). Users draw anywhere on the atlas; the category does not
  limit the area. It decides the stack order and which default layer of the base
  character it replaces.
- **Categories**, bottom of the stack first (`skinmaker/compose.py`):
  `bottom`, `shoes`, `top`, `onepiece`, `hair`, `hat`, `accessory`.
  A one-piece replaces top and bottom; hat and accessory replace nothing
  (up to 3 accessories).
- **Look (코디)**: a name, a base (`a` = classic, `b` = slim) and slots
  `{category: item id}` (`accessory`: a list). A look references items: an edited
  item changes every look that wears it; a deleted or hidden one drops out.
- **Stage 1 wears items on a grey mannequin** (`compose.mannequin`). Base
  characters with default hair/top/bottom/shoes layers, and classic/slim arm
  conversion, are stage 2.

## Storage

`backend/private/community/` (gitignored, never mounted; outside the
`cleanup_static.sh` retention): `community.db` (SQLite, WAL), `items/<id>.png`,
`secret.key` (salts anonymous download keys). Schema changes are appended to
`db.MIGRATIONS` (tracked by `PRAGMA user_version`); never edit a shipped one.
Tests point `db.DATA_DIR` at a temp dir (`conftest._isolate_community_store`).

## Uploads

`images.normalize`: header size must be 64x64 before decoding (no
decompression bombs), at most 32 KB, re-encoded from raw pixels (no ICC, text or
EXIF survives), alpha snapped to 0/255, colour dropped from transparent texels,
texels no face of the model reads cleared (`compose.clear_unused`; otherwise a
stroke across a UV gap fails `validate_image` as bleed). An image with nothing
left is refused.

## Sign-in

- Google OIDC, authorization-code flow (`backend/community/auth.py`). The
  id_token comes straight from Google's token endpoint over TLS; iss, aud, exp,
  nonce and sub are checked. Only a **verified** email is stored.
- Session: random token in an HttpOnly, SameSite=Lax cookie
  (`skinmaker_session`, 30 days); the DB keeps its SHA-256.
- First sign-in gets a placeholder name `user-xxxxxx` (`named: false`); the page
  should ask for a nickname. Google's own name is never shown.
- Every write needs `Content-Type: application/json` (a cross-site form cannot
  send it without a preflight).
- Without `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` the login is off:
  `/api/v1/me` reports `login.google: false` and `/auth/google/start` redirects
  back with `?login_error=login_disabled`.
- `SKINMAKER_DEV_LOGIN=1` enables `POST /api/v1/auth/dev {sub, email}` for local
  QA. It refuses any request carrying `cf-connecting-ip`/`x-forwarded-for`, so it
  never works through the tunnel, but **never set it in the release `.env`**.

## Counts

- **Hearts**: one per user per item/look; idempotent POST/DELETE.
- **Downloads**: only `POST .../download` counts (it returns the skin as an
  attachment). `GET .../png`, `/skin`, `/thumb` are views and never count, so
  crawlers, link previews and the gallery do not inflate them.
  - One count per (target, person, day, KST). A person is the account when signed
    in, else `HMAC(secret, day|IP)`; the IP itself is never stored. Rows older
    than yesterday are pruned.
  - A saved look's download counts the look **and each item in it**.
  - An unsaved dress-up combination is composed in the browser and reports its
    items through `POST /api/v1/downloads {item_ids}` (items only).
- **Reports**: one per user per target; at 5 the target is hidden from everyone
  but its owner and admins. An admin restore clears the reports.

## API (`/api/v1`)

| route | who | notes |
|---|---|---|
| `GET /me`, `PUT /me {name}`, `DELETE /me {confirm: true}` | session | delete removes the user's items, looks, hearts, reports, and corrects counts |
| `GET /auth/google/start?next=/path`, `GET /auth/google/callback` | anyone | `next` must be a same-site path |
| `POST /auth/logout`, `POST /auth/dev` | | |
| `GET /items?category&sort=new\|popular\|downloads&owner=me\|<id>&hearted=1&limit&cursor` | anyone | `next` is the cursor for the next page |
| `POST /items {name, category, model, png: data URL}` | session | 30 per user per day |
| `GET/PUT/DELETE /items/{id}` | owner for PUT/DELETE | 403 for anyone else |
| `GET /items/{id}/png` · `/skin` · `/thumb` | anyone | bare layer · worn skin · front+back thumbnail |
| `POST /items/{id}/download` | anyone | counted |
| `GET /outfits`, `POST /outfits {name, base, slots}`, `GET/PUT/DELETE /outfits/{id}` | | same rules |
| `GET /outfits/{id}/skin` · `/thumb`, `POST /outfits/{id}/download` | anyone | download counts the look and its items |
| `POST /downloads {item_ids}` | anyone | unsaved combination, at most 10 |
| `POST/DELETE /{items\|outfits}/{id}/heart`, `POST /{items\|outfits}/{id}/report {reason}` | session | |
| `GET /admin/reports`, `POST /admin/{items\|outfits}/{id}/hidden {hidden}`, `POST /admin/users/{id}/banned {banned}` | admin | `SKINMAKER_ADMIN_EMAILS` |

Image routes have **no `.png` extension** on purpose: Cloudflare caches `*.png`
at the edge, and a hidden or edited item must not linger there (a test guards it).

Client routes (`/create`, `/dress`, `/me`, `/photo`, `/admin`,
`/outfits`, `/items/*`, `/outfits/*`) serve `frontend/dist/index.html`
(`app.SPA_PATHS`). `/privacy` is a plain server page
(`backend/pages/privacy.html`): Google's consent screen links to it. Update it
when what we collect changes.

## Configuration (release `.env`)

```
GOOGLE_CLIENT_ID=...apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
SKINMAKER_PUBLIC_URL=https://skin.achijaser.date
SKINMAKER_ADMIN_EMAILS=owner@example.com
```

Google Cloud console → OAuth client (Web). Authorized redirect URIs:
`https://skin.achijaser.date/api/v1/auth/google/callback` and, for local QA,
`http://localhost:8002/api/v1/auth/google/callback`.
