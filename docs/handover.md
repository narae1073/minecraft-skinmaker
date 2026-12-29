# Handover — skinmaker

Two people work on this repo with coding agents. Read this before touching
anything; the shared rules are in `AGENTS.md`.

This file is a **short, current-state brief**. Per-session history lives in git
log (and in `docs/attribute-masks.md` for mask policy). Keep it short: when a
session ends, update the sections that changed rather than appending a diary.

## Direction: community outfit site (2026-12-11)

The owner is turning the site into a place to **draw, combine and share outfit
items** (pixel layers only, no masks for users); the gallery becomes the main
page and photo conversion moves behind its own button. Google sign-in, hearts,
download counts and reports. Stages: 1 backend (done: `backend/community/`,
`skinmaker/compose.py`, contract in `docs/community.md`), 2 base characters +
composition (done: `assets/bases/`, `compose.dress`, browser twin
`frontend/src/community/compose.js` pinned by `compose_parity.json`), 3 new
frontend shell and gallery (done: `frontend/src/site/`), 4 pixel editor (done:
`/create`, `/items/:id/edit`, `frontend/src/site/editor/`; since 2026-12-12 also
darken/lighten/recolour brushes, brush sizes 1-3 kept inside a face, a texture
toggle, a 3D hover cursor and a fixed phone toolbar `.quickbar`; the same editor
now opens photo skins at `/edit/{id}` in the old mask editor's layout (flat skin |
tool rail | 3D | side panel, `editor/Workspace.jsx` + `usePaint.js`), with picture-card
styles, body type, part toggles and "back to the photo estimate" instead of the
attribute dropdowns; the old editor stays at `/edit/{id}?legacy=1`), 5 dress-up and
looks (done: `/dress`, `frontend/src/site/dress/`), 6 admin page and backups
(done: `/admin`, `skinmaker-backup.timer` daily, `/privacy`). Traps already met: the site and the photo page are
**separate entries** (`main.jsx` picks `site/main.jsx` or `photoMain.jsx` by path,
and they link with full page loads) because the photo page's CSS is global and
would restyle the site; **user text must carry `data-i18n-skip`** (or a pattern
with a function replacement) or the English locale rewrites words inside names
("네이비 줄Pattern 티"); free drawing crosses UV gaps
(`compose.clear_unused`), and image routes must not end in `.png` (Cloudflare
edge cache). The site's look (2026-12-29, `site/site.css`) is a **tailor's room for pixel clothes**: a skin file is a sewing pattern, so the first page opens on a cutting mat with a paper doll whose hair, top, bottom and shoes change with arrows (`components/FittingRoom.jsx`, drawing in `community/paperdoll.js`), a tape measure (`site/tape.svg`) runs under the top bar, and gallery cards are cloth swatches: each category has its own weave and is framed to its part (`.cut-*` in site.css, `Figure cut=`), so shoes show feet and hair shows the head. The mat is the loud part; keep the rest paper and ink. Headings are Gasoek One (OFL), split into `GasoekOne-core.woff2` (the syllables the site's own copy uses) and `-rest` (fetched only for other names); if you add copy with a new syllable it still renders, from `-rest`. No game art and no Minecraft GUI. `public/dirt-dark.png` is unused by the site. Shared links carry previews (2026-12-12, `backend/community/share.py`): the server writes Open Graph tags into index.html for every app page and draws 1200x630 pictures at `/api/v1/og/...`; a hidden or missing outfit falls back to the site preview, so keep `_meta` reading as an anonymous viewer. The tags' absolute URLs come from `SKINMAKER_PUBLIC_URL`. An empty outfit gallery shows a getting-started panel (`Gallery.jsx` `StartPanel`) instead of a bare message. Login needs `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` and
`SKINMAKER_PUBLIC_URL` in the release `.env`; without them it is simply off.

## Where the work is right now (2026-11-29)

- Production: <https://skin.achijaser.date>, deployed from
  `/home/achi/Programming/skinmaker-release` on merge to `master`.
- Dev checkouts (`~/Programming/skinmaker`, `~/Programming/skinmaker-codex`) are
  **never** deployed from.
- The hair masks are live: **13 keys** in `assets/attribute_masks.json`. Hair is
  **one key** — `hair_style.*` (8 values) nests a grid set per length under
  `lengths`, so a style carries its own drape (2026-11-29). There is no
  `hair_length.*` mask key. Everything below reflects that state.

## Hair masks: the model that matters

`AM.get_hair_mask` looks up `hair_style.X.lengths.Y` and falls back to the
style's shared head grid. One key decides the hair; that single fact explains
nearly every bug we have had, so learn it before editing masks.

**One key owns the hair** (`hair_style.*`), with lengths nested inside it:

| level | owns |
|---|---|
| `hair_style.X` (top level) | head silhouette, identical at every length |
| `hair_style.X.lengths.Y` | faces that vary by length: `body.*` and `head.bottom` |

`AM.get_hair_mask` resolves per-length → shared → legacy. The old
`AND(hair_style, hair_length)` model is gone; it made two keys overlap on
`body.*`, so no style-owned drape could be shortened and an all-zero length grid
silently vetoed paint. `tests/fixtures/hair_baseline.json` pins all 32 style x
length renders so this cannot drift again.

Consequences that have already caused outages:

1. **A missing face means "no constraint"; an all-zero face means "clip
   everything".** They are not the same, and the difference is invisible in the
   editor. Stripping the 21 all-zero faces from the hair masks changed **24 of
   32** style x length renders.
2. **The nape (`head.bottom`) is a per-length face.** It is stored under
   `lengths.{length}`, not at the entry's top level; a top-level nape would make
   every length identical.
3. **Hair is one key, so publishing it is atomic.** The old "publish as a set"
   rule existed because two keys were ANDed; it no longer applies.
4. `head.bottom` is stored in texture rows and Minecraft flips that face
   (`bottom_row`): texture row 7 touches the chin. Rows 6-7 therefore paint the
   **back** of the head, not the chin. The atlas does not compensate.
5. **The drape is owner-edited data, not a derivation** (2026-11-30). A stored
   `body.front` at a length decides the drape there, all-zero included. Do not
   "fix" it toward the procedural render. The guards that remain: every
   style x length must render a *valid* skin, and a length with no stored
   `body.front` must match the rule render.
6. **Drape depth belongs to the length, not to the style's shared grid.** The
   2026-11-29 incident: `long_straight`/`long_wavy` shipped shared `body.front`
   grids, so `long_straight + short` painted **44** torso cells instead of 0 (a
   cape over a short haircut), and `bob` added 6 cells at *every* length. Both
   are fixed by the per-length nesting; the guards are
   `test_published_hair_masks_do_not_leak_a_drape` and the 32-render baseline.

**Test the asset, not the seeder.** `test_hair_masks_reproduce_the_procedural_
coverage` builds its masks from `attribute_seeds`, so it validates the seeder
forever and never sees what was published — that is how trap 5 shipped. Any new
hair-mask invariant must call `use_real_attribute_masks()`.

Read `docs/attribute-masks.md` for the full policy and the A/B method
(`scripts/render_photo_sheet.py`).

### Refined styles (2026-12-04)

pixie / curly / ponytail / bun were redrawn as masks (owner request):
- **pixie:** a side-swept crop.
- **curly:** a dotted L2 curl texture, with drapes that end unevenly.
- **ponytail:** every length uses the owner's medium head. The shoulder tail
  grows with length, and short is a nape tuft.
- **bun:** pulled back, with a round bun whose size grows with length.

`ponytail/medium` is the owner's drawing and the reference: never redraw it.
The bun's colour comes from `render.shade_bun` (a dark rim and a light middle,
after the masks), not the old flat bright block. The masks own every body face at
every length for these styles, so the procedural ponytail strip and curly drape
never show through.

### Photo hair fixes (2026-12-28)

Owner request, after the gallery hair items were redrawn:
- **Lighten hair with `render.hair_shade`, never `shade`.** `shade` mixes in
  white for factors above 1, which is grey on dark hair (dusty crown, grey bun).
  `hair_shade` keeps the hue and caps the gain (`HAIR_LIFT_GAIN`); strand tones
  scale the same way and stop at `HAIR_TONE_FLOOR` (they used to reach black).
- Masks: pixie has a full hairline and a fringe swept from a parting (the old
  diagonal bared the forehead up to the crown); bob and curly lost the skin
  notches over the eyes; bun has a lower hairline and side locks; long_wavy lost
  its loose cells; short/pixie show length at the nape (`body.back`), not as a
  strip under the chin. `ponytail` and `long_straight` masks are untouched.
- Cells a mask adds take the same strand tones as the rest of the head.
- The base characters were regenerated: the generator took a hair cell under each
  ear for an eyebrow, which left a dark dot on the body.
- The gallery's hair items are separate drawings in the community store; they do
  not follow these masks.

## Top garment styling: `skinmaker/garments.py` (2026-12-03)

Every top used to be one flat block with the generic structure tags (one
zipper/button line/collar/pocket pair, same place on every garment), and
vest/overalls/apron were drawn as full shirts. `garments.dress_top` now styles
each top after the arms, inside its own mask, skipping hair cells, and places
the tags where that garment has them:

- tee/sweater/dress: crew or V neckline with ribbing; sweater ribbed hem/cuffs;
  dress waist seam and a knee-length skirt (`dress_top_legs`, after the legs).
- shirt: collar points (a crew/V tag gets a neckline), placket on u4, one chest
  pocket. jacket: lapels when open, a suit V when worn over a shirt/tie, stand
  collar otherwise; hem band, cuffs, flap pockets.
- vest/uniform: V with the shirt and tie (tie from row 1, the approved layout);
  vest armholes/pointed hem, blazer buttons, pockets and back vent.
- overalls/apron: the inner top shows round the bib/apron (skin when there is no
  inner top and no sleeves); straps cross on the back; the apron ties with a bow
  and runs down the thighs. `SLEEVELESS_OVER` tops take their sleeves from the
  inner top.
- **hoodie is the owner's**: it keeps `structure.apply_structure` unchanged.
- Cuffs: only an inner shirt/knit shows a cuff at the wrist (a tee does not).
- The dress mask's leg faces were a seeding artefact (only the hem row); they
  now cover rows 0-5 in the asset and the local draft.

All 28,160 top x sleeve x closure x collar x pocket x inner x tie x model
renders pass `validate_image` with the mirror check. Sheets: `out/tops_*.png`.

## Classification crop (2026-12-03)

The VLM sees `classify.prepare`'s crop, not the photo. Full-body crops now reach
`FULLBODY_SIDE` = 5 face widths past the face (portraits keep 1.7): at 1.7,
arms held out left the sleeves outside the crop, and an oversized sweatshirt
(image101) was classified tee + short because only its dropped shoulders were
visible. The `top_garment`/`sleeve_len` hints also define tee vs sweater
(맨투맨 = sweater) and judge sleeves by the forearm. Labelled check (30 photos):
sleeves 27 -> 29/30, sweaters 2 -> 4/4; the remaining miss has no detectable face.

## Complex patterns: floral / plaid / graphic (2026-12-03)

`texture.top_fabric` replaced the old central-square BOX downsample for the top
(`crop_fabric` still serves the bottom/skirt). What it does and why:

- **Samples the whole torso, aligned to the 8x12 body front** (centred under the
  face, `TORSO_FACE_WIDTHS` wide). The old central square hit the white tee under
  an open plaid shirt, and the plain gap between a sparse floral's flowers.
- **Palette first, then one colour per cell by vote** (`_vote_tile`, accent colours
  boosted). Clustering is in Lab with chroma weighted 2x, and blend clusters are
  dropped. In RGB a blurry plaid's red never got its own cluster.
- **plaid/check are drawn, not sampled** (`plaid_tile` from `plaid_colors`):
  an 8 px downsample of a real plaid aliases into blotches ("blood stains").
- **Sparse florals** keep big blobs and give them a contrasting centre; 2-4 cell
  blobs become a plus-shaped pixel flower (`flower_tile`). Dense prints are left
  as voted.
- **Graphics** get their own ink palette (pixels far from the fabric) with a
  lower vote threshold and boosted contrast, on the body front only.
- `effective_pattern` keeps a complex VLM pattern when the fabric sample is
  usable, even if no single colour is "confident": a busy print never has one
  (image20 was folded to plain grey). On those, `colors["top"]` is the fabric's
  base colour.

Before/after on `out/people_photos_original/test_images/` (image17 plaid,
image600/image20 floral, image101 graphic) is in the PR. Jobs saved before this
have no `palette`; their plaid falls back to the stored tile.

## English locale (2026-12-04)

Both UIs are written in Korean and translated **where they are shown**: one
engine (`tools/mask_editor/i18n.js`, copied verbatim to
`frontend/src/i18n/engine.js`) walks text nodes and title / aria-label /
placeholder / alt, with a MutationObserver for everything added later (React
re-renders, editor notices, server errors). Lookup: exact dictionary →
patterns (numbers / names, recursive) → phrase substitution. Each node keeps
its Korean original, so the toggle switches live. Language: `skinmaker.lang`
in localStorage, else the browser (Korean → 한국어, anything else → English).

- Dictionaries: `frontend/src/i18n/en.js` (page), `tools/mask_editor/i18n_en.js`
  (editors), `i18n_server_en.js` (server messages; copied verbatim to the
  frontend). A test keeps the copies equal and `EDITOR_LIB_FILES` lists the three
  editor modules (a missing one blanks `/edit/{id}`).
- **Adding UI text:** write it in Korean as before, then add the English. The
  node test fails on any Korean text/tooltip in the editor HTML without one;
  dynamic strings show up in `window.maskEditorI18n.missing` /
  `window.skinmakerI18n.missing` in English mode.
- JSX that mixes words and values splits into several text nodes; build such a
  sentence as one template string so a pattern can translate it.
- `confirm()` / `prompt()` are not in the DOM: wrap their text in `I18N.t()`.

## Web page: '스킨 에디터' entry (2026-12-04)

The yellow button under 스킨 변환하기 opens the browser's newest skin that the
server can still edit (checked with `GET /api/v1/jobs/{id}`); without one it
calls `POST /api/v1/jobs/demo`, which copies `assets/demo_job.json` into a new
job owned by this browser (same per-IP limit as a conversion, 404 when the job
editor is off). No pipeline runs. The template is a job record minus id/owner,
built once with `scripts/make_demo_job.py out/people_photos_original/2/image138.jpeg`
(one VLM call); regenerate it the same way. The hair-volume option is gone from
the page (the server default `hair_overlay=on` applies).

## Editor: pixel paint and hats (2026-12-01)

- `entry.paint` is **per layer** (`{L1: {face: grid}, L2: {...}}`). The asset was
  migrated (cap -> L1, beanie -> L2); legacy flat paint is still read, never
  written. A dev editor started before this change drops per-layer paint on save:
  restart it.
- Pixel-mode undo restores the paint grid and the mask bit separately (it used to
  write the brightness into the 0/1 mask). Pixel mode works in 3D and honours
  mirror; 3D strokes are committed to undo (they never were).
- Pixel paint is accepted only on `headwear.*` — the only key the renderer reads
  paint for.
- Hats/hood-up clear head L2 under their L1 (`_clear_l2_under_l1`).
- The job editor's hat starts from the published `headwear.*` mask, not the old
  L1-only drafts.

## Editor: instant erase in 3D (2026-12-04)

The 3D view is composed in the browser (`overlayPreview`) on top of the last
server render. That render already contained the drawn pixel and the masked
garment cell, so an ERASE showed only after the next server render (throttle +
600 KB upload + render, 0.5-1 s); painting looked instant because it stamps on top.
The editor now asks `/preview` with `split: true` (and `target: key.value` in mask
mode) and gets `base` (the render without the pixel drawing; `skin` is `base` with
the drawing stamped on, still one render) and `under` (the render with the target
mask cleared, one extra render). Erasing a drawn pixel reveals `base`; erasing a
mask cell that was on in the sent mask reveals `under` (`revealErasedMaskCells`).
Painting a NEW mask cell still waits for the server.

## Editor: 3D style switch and the edit target (2026-12-01)

- Under the 3D layer button: 헤어 · 모자 · 후드 · 상의 · 하의. Each opens a column
  of 45-degree thumbnails of THIS skin with that value (`/api/variants`, job:
  `/api/v1/jobs/{id}/variants`, one rate-limit token, nothing saved). Parts come
  from `skinmaker/variants.py`: hair/hat = head (framed with the L2 shell),
  top = torso + arms minus `THUMB_HAND_PX` (+ legs when the render changes the
  legs vs a tee, i.e. dress), bottom = legs. A pick goes through the attribute
  panel's own select, so it saves exactly like the panel.
- **Both editors** (dev and `/edit/{id}`) open with **no mask selected**; paint,
  fill, clear and seed-restore are refused until one is picked, and Mask view
  falls back to Final. The 3D layer defaults to **L2**.
- The edit-target bar is loud (gold; red stripes when nothing is selected) and is
  mirrored as a badge inside the 3D viewer, because on mobile the atlas is on
  another tab.
- `/edit/lib/*.js` is served `no-cache`: the modules import names from each other,
  and the old `max-age=3600` could pair a new `app.js` with a stale
  `selection.js` for an hour after a deploy (blank editor).

### Sunglasses: `eyewear` field (2026-12-04)

- New VLM field `eyewear` (`none` / `sunglasses`); clear glasses are `none` on
  purpose: a rim round a 2x2 eye filled the lower half of the 8x8 face and the
  owner rejected it.
- `skinmaker/eyewear.py` draws on head **L2 only**: dark lenses over the eye
  cells, row 5 joined into one bar, temples on the sides, a glint per lens.
  L1 is untouched, so the eyes come back when they are off. Drawn after the
  hood/hats, before the scarf. `eyewear.sunglasses` is maskable (seeded with
  this shape).
- Panel: 액세서리 → 아이웨어. Style menu: 아이웨어, rendered with a frontal
  camera (`thumbs.js` `VIEWS.face`) - from the 45-degree top view the lenses hid
  behind the crown.

### "이 길이만" on a head face forks a COPY (2026-12-04)

`lengthOnly` is on by default, so the first stroke on a shared head face
(`head.right` ...) creates that length's own grid, and the renderer then reads
only that grid. It used to start all-zero: one click left one cell and the whole
face went bald (62 -> 0 cells on long_wavy/medium). `selection.forkHairFace` now
seeds it from the shared grid; the nape/drape (no shared grid) still start blank.

### Panel trims and the 넥웨어 menu (2026-12-04)

- The attribute panel (both editors) no longer shows 수염 / 후드 핏, and the
  넥웨어 select hides 타이 (`panel.js` `ATTR_HIDDEN_VALUES`; a skin that already
  wears a tie still shows it). Hidden fields are still estimated and rendered; a
  change sends only the shown fields and `set_attributes` merges them.
- The 3D style menu has a 넥웨어 category: 없음 / 목도리, rendered like a garment
  (scarf pixels only, head + body). `variants.HIDDEN_VALUES` keeps the tie out
  of the server's thumbnail renders.
- `#stylePicker` follows the width of `#styleCats` (a `ResizeObserver`): the
  English "Neckwear" made the buttons wider than the old fixed `left: 74px`.

### Pixel editor drawings in the job API (2026-12-03)

The drawing travels as the top-level `overlay` key (`{grid: 64x64 [r,g,b,a]|null}`),
which is not a `kind.value` mask key. Three job paths treated it as one, so a
drawn pixel could never be previewed or saved in `/edit/{id}`:
`validate_masks` rejected it (400 `unknown mask key: 'overlay'`), and
`diff_against_baseline` / `effective_masks` would have normalised it into an
empty `{L1, L2}`. All three now pass it through;
`test_pixel_editor_drawing_previews_saves_and_reloads` covers the round trip.
Undo/redo replays overlay entries too (`applyCommand` had no branch for them).

### Pixel editor eyedropper (2026-12-03)

- `/edit/{id}` opens in the pixel editor (`editorMode: JOB ? 'pixel' : 'mask'`);
  the dev editor still opens on masks.
- A face is several tones (shading + per-cell noise), so a single texel was
  often a little lighter/darker than the skin. The eyedropper now returns the
  face's most frequent tone in the clicked colour's family (`baseTone`);
  **Shift+click** takes the exact texel. Hand-drawn pixels are taken as drawn.
- The 3D eyedropper tries the L2 shell, then the L1 under it. It used to read
  only the 3D paint layer (L2 by default), which is transparent on bare skin.

### Editor tools: hand by default (2026-12-03)

- The atlas has its own icon bar (`#atlasTools`): hand / pencil / eraser,
  brush 1-2-4 (squares), mirror. The 3D viewer column (`#pixelTools`, shown in
  BOTH modes) has hand / pencil / eraser (+ eyedropper and colour in pixel mode)
  and the camera. Two tool states: `state.atlasTool`, `state.pixelTool`; both
  start on `hand`, so a touch never paints by accident.
- Atlas hand: drag pans `#atlasWrap`, wheel or pinch zooms (`touch-action:
  none`; pinch works with any tool). 3D hand: `viewer.setOrbitPrimary(true)`
  maps a left / one-finger drag to orbit.
- A stroke's value decides paint vs erase (`paintOverlay` no longer reads the
  3D tool), so the atlas and 3D tools cannot interfere.
- Touch devices: `body[data-input="touch"]` swaps `.forMouse`/`.forTouch` text.

### 3D picks use format.py's face names (2026-12-03)

`format.py` names the ±x sides per part: head/body (`_cuboid_faces`) call the
rect at `x` "right", limbs (`_limb_faces`) call the `x+d+w` rect "right".
`viewer.js` used one table for every part, so a 3D click on the head's left side
painted `head.right` (body sides too). `PART_FACE_NAME` is now per part, and
`tests/test_mask_editor_viewer_faces.py` checks every viewer rect against the
format rect of the same name.

### Two blank-editor traps (both 2026-12-03, both cost a session)

Both looked identical from the outside - the atlas and the 3D view empty, no
visible error - and both were in `app.js`'s front matter, not in the server:

1. **A comma operator in a `for...of`.** `for (const id of ('#a', '#b'))`
   evaluates to the single string `'#b'`; the loop then walks it character by
   character and `$('#')` throws `SyntaxError`. Thrown inside `bindButtons()`, it
   aborted `boot()` before the first draw, so *everything* after it never ran.
   Use an array literal. A test greps the string-literal form.
2. **A helper used but not imported.** Seven `selection.js` names went missing
   from `app.js`'s import list; every pixel-editor stroke threw `ReferenceError`
   while the mask editor kept working. A test cross-checks both directions
   (imported names exist; every export called is imported).

The lesson that matters more than either bug: **HTTP 200 on every endpoint does
not mean the page works.** Both times the API was healthy and the boot had died
client-side. Diagnose with a real page - generate a job, open `/edit/<token>`
with the owner cookie, and read `Runtime.exceptionThrown`. The dev editor at
`127.0.0.1:8765` freezes this environment's headless renderer; the job editor
does not, so use that one.

## Editor: classic / slim switch

Both editors can switch body type (`classic` 4px arm / `slim` 3px arm). The job
editor shows it as `체형` buttons above the candidate tabs. For a job the stored
record keeps its own `model`; the switch is a **render-time override**, passed as
`model` on `/preview` and `/render`, so a user can check the same skin on either
body without changing what the job is. `JOBS.render_candidate(..., model=...)`
and `JOBS.preview_png(..., model=...)` take the override; `SKIN_MODELS` is
defined in `backend/jobs.py` (not imported from `app.py`, which would cycle).

The editor's payload reports `models` = both types and `model` = the one the job
used, so it opens on the right body.

## Publishing masks from the developer editor

### Per-length publishing (hair)

A `hair_style.*` entry holds four lengths, and `merge_masks` replaces a key
**whole**. Publishing after editing only `long_straight`'s `medium` therefore
also republished its short/long/very_long — including any drift the user never
touched (the editor strips `body.back` on load, so production-vs-draft drift on
that face shows up as a phantom "changed" key).

The publish dialog now lists the changed keys first, and for a hair style shows
one checkbox per length that actually differs, all preselected, sending
`length_scopes` to `/api/publish`. The merge splices only those lengths over
production's copy; the siblings keep their production value.



`./scripts/editor_dev.sh` serves <http://127.0.0.1:8765> (token in
`out/mask_editor/access_token`).

The `프로덕션에 반영` button **only writes the local asset**. It is not a deploy.
Until it is committed and merged, nothing is live.

Two traps in that dialog:

- **Placeholder keys.** The editor seeds every maskable value, so keys without a
  procedural seed (`hood.*`, `headwear.*`, `beard.*`, garment keys) sit in the
  draft as 34 faces of zeros. They compare as "changed" against production.
  They are now labelled `시드 없음` and left unchecked — never publish them, or
  the real masks are erased.
- **Hair is a set.** See above.

`mask_publish.merge_masks` refuses to replace a populated mask with an empty
stub as a backstop.

## Deploying

Automatic on merge to `master`: the self-hosted runner `skinmaker-home` runs
`/home/achi/Programming/skinmaker-release/scripts/deploy.sh --auto`.

`--auto` picks the path after the pull:

| commits since last deploy | path | time |
|---|---|---|
| static only: `assets/`, `tools/mask_editor/`, `docs/`, `tests/`, `*.md` | `--masks-only` (no pip, no build, no pytest) | ~20s |
| anything else | full deploy (pip, frontend build, smoke tests) | ~40s |

The `--masks-only` guard falls back to a full deploy rather than failing, and it
refuses if the frontend moved since the recorded build
(`.frontend-build-commit`, gitignored).

**Deploys run smoke tests, not the suite (2026-12-03).** The full `pytest` on the
host was 240s of a 260s deploy and repeated what CI had just passed; a deploy now
runs `tests/test_attribute_masks.py` (~5s) and the health check.
`--full-tests` restores the whole suite. CI (~2-3 min) is now the long pole.

**Bootstrap gotcha.** The runner executes `deploy.sh` *before* pulling, so a
change to that script (or to the flags the workflow passes) needs **one manual
`./scripts/deploy.sh` on the host** after merging. Otherwise the old script runs
and rejects the new flag.

Manual fallback, host only:

```bash
cd /home/achi/Programming/skinmaker-release
./scripts/deploy.sh              # full (smoke tests)
./scripts/deploy.sh --full-tests # full, whole pytest suite
./scripts/deploy.sh --masks-only # static files only
```

If the deploy is `cancelled` with no failing step, the runner is probably offline
(usually OOM-killed). Check `gh api repos/narae1073/minecraft-skinmaker/actions/runners`
and restart `actions.runner.narae1073-minecraft-skinmaker.skinmaker-home.service`.

**Wait with `gh pr checks <n> --watch` / `gh run watch <id> --exit-status`, not a
guessed `sleep`.** CI is ~2-3 minutes; a deploy well under a minute.

## Tests

- `.venv/bin/python -m pytest -q` — full suite, ~3.5 min, 907 tests. Never pipe
  to `tail` when judging a result.
- `tests/test_attribute_masks.py` (16 tests, ~6s) is the **only** suite that
  inspects mask contents, and it includes the production-asset invariants.
- `tests/conftest.py` hides every non-`hood`/`headwear`/`hood_fit` mask key so
  shape tests stay stable. A test that must see the real asset has to call
  `conftest.use_real_attribute_masks()` — forgetting this makes an invariant pass
  vacuously against an empty dict, which is exactly how a bad publish slipped
  through once.
- Frontend: `cd frontend && npm run lint && npm test` before committing.

## After deploying an editor change

Open the real `/edit/{id}` (the site editor) and confirm the photo skin, the
style cards and a clean console. The legacy mask editor at `/edit/{id}?legacy=1`
is served from an **allowlist**: a module not added to `EDITOR_LIB_FILES` in
`backend/app.py` blanks it with no visible error, and `npm` and the standalone
dev server do not catch this.
