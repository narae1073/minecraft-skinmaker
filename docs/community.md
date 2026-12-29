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
- **Base characters** (`assets/bases/<id>/`, `bases.json`): `a` 기본 A (classic,
  short hair, tee, jeans) and `b` 기본 B (slim, long hair, blouse, knee skirt).
  Each is a `body` layer (skin, face, a plain vest and shorts so nothing is ever
  bare) plus one default layer per category in `DEFAULT_LAYERS`
  (`hair`, `top`, `bottom`, `shoes`).
- **Wearing = replacing** (`compose.dress`): an item drops the default layer of
  its category (`replaced_by`), then everything is stacked. Erasing part of a new
  hair item therefore shows the body, not the default hair. An item shown alone
  (gallery thumbnail, `/items/{id}/skin`) is worn by the base with its arm width
  (`base_for_model`).
- **Stacking is overwrite, not blending**: a texel with alpha >= 128 replaces
  what is below. Uploads are snapped to 0/255 anyway; this keeps Python and the
  browser byte-identical.
- **Arm width**: an item drawn for classic is moved onto slim arms (and back) by
  `compose.convert`: narrowing keeps the first columns on the right arm and the
  last on the left (`arm_columns`, the rule `render.apply_limb_hair_masks`
  uses), so a mirrored drawing stays mirrored.

### The base characters are generated

`scripts/make_base_characters.py` renders each base with our renderer and splits
the layers by rendering twice and keeping what changed (garment on/off; hair and
shoe colour swapped for two sentinels). Traps it handles:

- With `bottom_garment=none` the renderer draws measured trousers unless the
  observed colours say the legs are bare (`lower_body_bare`).
- Eyebrows take the hair colour: they are the hair-coloured head cells of the
  short-haired bare render that are not hair, and stay on the body. Front face
  only: a mask-added hair cell under each ear once passed for an eyebrow and left
  a dark dot (2026-12-28).
- A long style draws the face around its strands, so the body takes its face
  from the short-haired render.
- A skirt without a measured hem is a 2-row band; `skirt_hem_rows: 6` makes it
  knee length.

It writes `out/bases_sheet.png` (composite, then each layer, front and back) for
review. Regenerate deliberately; tests check that each base is a valid skin
with and without its clothes.

### Python and the browser

`frontend/src/community/compose.js` is a line-for-line copy of `compose.py`
(layout, `clearUnused`, `stack`, `convert`, `dress`).
`scripts/make_compose_fixture.py` writes `tests/fixtures/compose_parity.json`
(random inputs, Python's SHA-256 answers); vitest checks the JS against it and
pytest checks the file against Python. Change both, regenerate, commit.

## The web page (`frontend/src/site/`)

- `/admin` (admins only, `SKINMAKER_ADMIN_EMAILS`): reported items and looks with
  their reasons, hide / show again (clears the reports), ban the author, lift
  bans. On anyone else's item or look page an admin also gets "관리: 숨기기".
- `/` opens on the fitting room (a paper doll dressed in posted items; its button
  goes to `/dress?base=<id>&wear=<id>,<id>`), then a line of looks, then the items.
  A link with `?category=` skips both and lands on the list.
- `/` and `/outfits` galleries (category chips, sort popular / downloads / new,
  "더 보기" paging), `/items/:id`, `/outfits/:id` (one 3D view per page), `/me`
  (my items and looks, hearted ones, nickname, sign out, delete account).
- **Dress-up** (`/dress`; `site/dress/wardrobe.js`): a base and one item per
  category (accessories up to 3; a one-piece and a top/bottom exclude each
  other); empty parts wear the base's defaults. Composed in the browser with
  `compose.js`, shown in the 3D viewer (`PaintViewer paintable={false}`).
  `?item=<id>` puts an item on (the item page's "입혀보기"),
  `?wear=<ids>&base=<id>` starts over with those items (the fitting room), `?outfit=<id>` opens
  a look. The wardrobe is kept in localStorage (`skinmaker.dress`), so it
  survives the item pages and the sign-in redirect.
  - "스킨 PNG 받기": an opened look that is unchanged downloads through
    `POST /outfits/{id}/download` (counts the look and its items); anything else
    is saved from the browser and reports its items to `POST /downloads`.
  - "코디 올리기" posts a new look; on my own look "이 코디에 저장" updates it.
- **Pixel editor** (`/create`, `/items/:id/edit`; `site/editor/`): name,
  category and background (base A/B or one of my looks) in the top bar; pen,
  eraser, fill (within one face), eyedropper, left/right mirror, undo/redo;
  paint on the flat skin or on the 3D model (left button / one finger paints,
  right button / two fingers turn). In 3D you choose the inner or the outer
  layer; the outer one stays visible but faint while painting the inner one.
  Other clothes can be shown, faded or hidden.
  - A new item starts from the base's own layer for its category
    (`scene.startingLayer`; a one-piece from top + bottom; hat/accessory empty),
    and the base's default for that category is dropped from the picture
    (`scene.compose`), so erasing shows the body.
  - Switching to a base with the other arm width converts the drawing
    (`compose.convert`) and clears the undo history.
  - Work in progress is autosaved per item in localStorage
    (`skinmaker.editor.<id|new>`) once something was drawn or named; it
    survives the sign-in redirect and is cleared on save. Saving is
    `POST/PUT /api/v1/items` with the drawing trimmed to used texels.
  - Pure logic (mirror map, fill, lines, history, 3D hit to texel, scene) lives
    in `pixels.js` / `scene.js` with vitest coverage.
- Cards are cloth swatches in the category's dye colour (`categories.js`), framed
  to the part the category is about; the thumbnail strip is front | gap | back
  and hovering or focusing a card shows the back. An item page also shows its bare
  texture (옷본) and other items of the category.
- The photo converter is the old page, unchanged, on `/photo` (its own entry,
  `photoMain.jsx`). Its '스킨 에디터' button was removed: the mask editor is a
  developer tool now; `/edit/{id}` still works.
- A visitor who is not signed in and hearts or reports is sent to Google sign-in
  and back. The first sign-in asks for a nickname (once per visit).

## Storage

`backend/private/community/` (gitignored, never mounted; outside the
`cleanup_static.sh` retention): `community.db` (SQLite, WAL), `items/<id>.png`,
`secret.key` (salts anonymous download keys). Backed up daily by `skinmaker-backup.timer` (`scripts/backup_community.py`,
see `docs/deployment.md`). Schema changes are appended to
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
| `GET /items/{id}/png` · `/skin` · `/thumb` | anyone | bare layer · worn by the base · front+back thumbnail |
| `GET /bases`, `GET /bases/{id}/{body\|hair\|top\|bottom\|shoes}` | anyone | base characters, categories and what each replaces |
| `POST /items/{id}/download` | anyone | counted |
| `GET /outfits`, `POST /outfits {name, base, slots}`, `GET/PUT/DELETE /outfits/{id}` | | same rules |
| `GET /outfits/{id}/skin` · `/thumb`, `POST /outfits/{id}/download` | anyone | download counts the look and its items |
| `POST /downloads {item_ids}` | anyone | unsaved combination, at most 10 |
| `POST/DELETE /{items\|outfits}/{id}/heart`, `POST /{items\|outfits}/{id}/report {reason}` | session | |
| `GET /admin/reports`, `GET /admin/banned`, `POST /admin/{items\|outfits}/{id}/hidden {hidden}`, `POST /admin/users/{id}/banned {banned}` | admin | `SKINMAKER_ADMIN_EMAILS` |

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
