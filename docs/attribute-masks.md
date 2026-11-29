# Attribute-value shape masks — Phase 1a

## Goal

Make the 3D mask editor edit the **drawn shape** of attribute enum values, not
only hood up/down. A mask is binary occupancy; colours/patterns/shadows stay in
the render pipeline.

## Current scope (Phase 1a)

- New general asset: `assets/attribute_masks.json` + SHA approval.
- Migrated `hood.up` / `hood.down` 1:1 from `assets/hood_masks.json`.
- Seeded `headwear.cap`, `headwear.beanie`, `hood_fit.shallow` from the
  procedural renderer.
- Renderer accepts `mask_override` for the editor preview; production loads the
  approved asset. Missing mask → existing procedural path.
- Editor: key/value tree (`hood`, `headwear`, `hood_fit`), head L1/L2 faces,
  final/mask preview, save to `out/mask_editor/attribute_masks.json`.
- Gate reads the general asset/approval (policy `attribute-masks-2026-11-02`).

## Schema

```json
{"version": 1, "masks": {
  "hood.up": {"L1": {"head.front": [[0,1,...]]}, "L2": {"head.front": [...]}},
  "headwear.cap": {"L1": {"head.front": [[...]]}},
  "hood_fit.shallow": {"L1": {"head.right": [[...]], "head.left": [[...]]}}
}}
```

Face keys are `<part>.<face>`; grid dims come from `skinmaker/format.py`; only
`L1`/`L2`.

## Remaining (Phase 1b+)

- Hair (`hair_style`, `hair_length`), beard — head masks.
- Body/arms/legs: top_garment, bottom_garment, sleeve_len, inner_top,
  closure_type, collar_type, pocket_type, neckwear.
- `pattern`/`symmetry` are not shape masks (colour/pattern rules).
- Editor 3D picking/atlas for all parts; seed exporter; approval CLI.
- Paired benchmark remains deferred; gate `ready=false`.

## Run

```bash
.venv/bin/python -m uvicorn --app-dir tools/mask_editor app:app --host 0.0.0.0 --port 10483
```

Open `http://<tailnet-ip>:10483/`. Save writes the draft; production asset
approval is a separate human step.

## Phase 1b — hair + beard keys

Added editor keys with a head post-pass:

- `hair_style` (8 values): **one key owns the hair.** L1 hair cells outside the
  mask are restored to skin; L1 mask cells are painted with the hair colour; L2
  is clipped to the same mask (falls back to the L1 grid when L2 is absent).
  Each entry nests a grid set per length under `lengths`:

  ```json
  "hair_style.long_straight": {
    "L1": {"head.*": "..."},            // shared head silhouette
    "lengths": {"short": {"L1": {"body.front": "..."}}, "very_long": {...}}
  }
  ```

  Only faces that differ by length live under `lengths`; the head silhouette is
  stored once at the top level. `AM.get_hair_mask` resolves
  per-length → shared → legacy. There is no `hair_length.*` mask key any more
  (2026-11-29): the old `AND(hair_style, hair_length)` split made both keys
  overlap on `body.*`, so a style-owned drape could never be shortened and an
  all-zero length grid silently vetoed every style's paint.
- `beard` (`stubble`, `full`): mask cells add hair-shaded beard cells on the
  head front (there is no procedural beard).
- Editor preview uses `hood=none` for hair/beard so cells are visible; hood up
  for hood/headwear/hood_fit.
- These masks are **empty by default**; the user paints them. A procedural seed
  exporter and the all-part 3D/atlas remain Phase 2/3.

### Hair seed (2026-11-02)

`/api/defaults` now seeds `hair_style.*`/`hair_length.*` from the current
procedural `render_head` hair cells (L1); L2 falls back to L1 in the renderer.
`beard.*` stays blank because there is no procedural beard. This gives the
editor a real starting silhouette instead of an empty grid. The seed is
editor-only (draft); production approval is still separate.

## Phase 2a — all-part editor + sleeve_len

- Editor data model is now all 6 parts (head, body, both arms, both legs) and
  all 36 part.faces with their real dimensions from `skinmaker/format.py`.
- 3D picking is generalized (`viewer.pick(part, layer, x, y)`) to the body, arm
  and leg meshes (the UVs already existed); L2 mesh visibility is coordinated
  across all parts.
- First body key: `sleeve_len` (`none`/`short`/`three_quarter`/`long`).
  - `render_arms` accepts the sleeve mask and clips each arm cell to it
    (mask cell → sleeve/pattern colour; outside → skin).
  - Editor seeds sleeve masks from the procedural row ranges (short 192 cells,
    long 384 across both arms); `none` blank.
- Production asset/approval unchanged (no sleeve masks yet); the editor seed is
  draft-only. Body/legs keys beyond sleeve remain Phase 2b.

## Phase 2b — bottom_garment

- `render_legs` is followed by `apply_bottom_masks`: if a `bottom_garment.<value>`
  mask exists, leg garment rows 0–8 are clipped (mask → sampled bottom colour,
  outside → skin). Shoes rows 9–11 stay procedural.
- Editor seeds `bottom_garment` masks by diffing the procedural render against
  `bottom=none` (jeans/shorts/skirt/pants 352 cells; none blank). The seed is a
  starting silhouette; shorts/skirt row boundaries may need painting because the
  current diff covers the same garment rows.
- Production asset/approval unchanged; masks are editor drafts.

## Phase 2c — structure keys

- Editor keys: `closure_type` (none/zipper/buttons/open), `collar_type`
  (none/crew/v_neck/shirt/hood), `pocket_type` (none/patch), `neckwear`
  (none/tie).
- `structure.draw_*` accepts a body.front mask; `apply_structure` clips zipper,
  buttons, collar, open-front and patch pockets to the mask.
- `render_body` clips the neckwear tie to the `neckwear.tie` mask (inner-top
  throat cells remain).
- Seeds: zipper 11, buttons 16, crew 2, patch 6, tie 2 cells (neckwear uses the
  known tie cells because the synthetic QA tie/inner colours can match).
- Production asset unchanged; editor drafts.

## Phase 2d — inner_top + approval CLI

- `inner_top` (none/shirt/tee/knit): body-front throat cells and arm sleevecuff
  cells are clipped to the mask; editor seeds by diffing the procedural render
  against `inner_top=none` (38 cells for shirt/tee/knit).
- `scripts/approve_attribute_masks.py` promotes the editor draft to
  `assets/attribute_masks.json` and writes `attribute_masks_approval.json` with
  the policy + SHA. It requires an explicit `--yes` (human gate) and validates
  the schema first.
  - `python scripts/approve_attribute_masks.py --draft out/mask_editor/attribute_masks.json --yes`
- The gate reads the promoted asset; the paired baseline stays stale.

## Phase 2e — top_garment (final shape key)

- `top_garment` (tee/hoodie/jacket/shirt/sweater/vest/uniform/apron/overalls/
  dress/none) participates in body, arm and leg masks.
- Body: the top mask clips body garment cells (outside → skin), preserving the
  pattern/texture inside.
- Arms: the top mask combines with `sleeve_len` (vest etc. can have no sleeves).
- Legs: `apply_top_leg_masks` clips dress/top garment rows 0–8; shoes stay.
- Editor seeds top masks from the `top_garment=none` diff across body/arms/legs
  (tee/vest 550, dress 582 cells).
- All 14 shape keys are now editable; `pattern`/`symmetry` are colour/pattern
  rules, not shape masks.

## Load / troubleshooting

- The editor boot requests `/api/defaults` (about 0.6 s on the host; it seeds
  the masks), then renders one preview. Expect a few seconds, not a minute.
- A module-level error before `boot()` leaves the status at “불러오는 중…” and
  no `/api/defaults` request appears in the server log. The viewer's TDZ
  (`PART_UV2` before `HEAD2`) caused exactly that and is fixed; `index.html`
  now has an error handler that prints the error into the status.

## Body hair masks (2026-11-03)

medium/long/very_long hair draws a body drape on the L1 body front/back/sides
(reference pack `l1_depth`, or legacy `body_rows`/front locks) and an L2 body
overlay. The hair mask seed now includes those body cells:

- `hair_style.long_wavy` seed: body L1 186 cells, L2 50 cells (example).
- `apply_body_hair_masks` clips/adds L1 body hair to the mask and restores the
  top colour for removed cells; L2 body hair is clipped/added on the L2 layer.
- The hood-down body-back policy wins (back skipped when hidden).
- The 3D Mask view now paints body hair blue for hair_style/hair_length, and the
  body part atlas shows the mask cells to edit.

## Head L2 hair masks (2026-11-03)

The head L2 hair is the procedural hair overlay. It was not seeded, so the L2
layer showed no mask cells (and no blue in the Mask view). Seed it by diffing the
overlay-on target against an `hair_overlay=False` baseline:

- head L2 seed: 72 cells for long_wavy/long; body L2 remains the body drape.
- `apply_head_masks` clips L2 head hair to the same mask.
- 3D Mask view + head L2 atlas now expose these cells for editing.

## hair_length preview base style (2026-11-03)

The length preview previously always used `hair_style=long_straight`, so
`hair_length=short` showed a long_straight head (only the body drape became 0).
This was a preview base-state bug, not a mask-data bug.

`hair_length` now maps to a matching base style:
`short → short`, `medium → bob`, `long/very_long → long_straight`.

Head L1 seed counts: short 146, medium 212, long 272, very_long 328;
body L1: 0/0/186/186. There is no `hair_length=normal` value (hood_fit normal is
unrelated).

## Saved-draft migration for hair_length bodies

Drafts saved before the length→style fix can carry the old long_straight body
drape on `hair_length.short`/`medium`. `/api/defaults` now preserves the user's
head edits but replaces the **body faces** with the length-matched seed:

- short/medium body L1 = 0, long/very_long body L1 = 186
- L2 body likewise 0/0/50/50
- head cells remain from the saved draft.

Reload the editor to pick up the migration.

## Other bugs found (2026-11-03)

1. **Saved drafts override new seeds.** `/api/defaults` prefers
   `out/mask_editor/attribute_masks.json`, so a key saved before a seed fix
   keeps the old shape (e.g. top_garment saved 166 vs seed 550, hair_style 278
   vs seed 328). Added `GET /api/seed?key=&value=` + **Seed로 되돌리기** button
   to reset only the selected key/value.
2. **hair_style masks clipped very_long.** Style masks were seeded at length
   `long`; intersecting with `hair_length=very_long` clipped it back to long.
   Style masks/previews now use `very_long` as their base, so style+length
   intersection no longer cuts the longest length.
3. The editor process was running stale code for the saved-draft migration;
   restart the editor after pulling.

## Combo preview (P0, 2026-11-03)

The editor now previews a **16-key combination** (14 shape keys + pattern + symmetry)
without a photo:

- `/api/defaults` exposes `enums` (16), `defaults`, `models` (classic/slim), `combo`.
- `/api/preview` accepts `{combo, model, masks, mode, key, value}`; `A.validate`
  applies cross rules (`top_garment=none` → sleeve/pattern/closure/collar/pocket
  none) and returns `effective` + `warnings`.
- Mask key/value tabs auto-sync the matching combo value (14 maskable keys);
  pattern/symmetry are combo-only. `symmetry` is metadata (no visual effect yet).
- Combo/model persist in the URL hash and localStorage.
- P0 renders classic/slim **2D**; 3D is classic front. Slim 3D, presets, 3D back/
  overlay are P1.

## Editor UI — 2D atlas (2026-11-04)

- The 2D editor is a canvas drawn on the real 64×64 classic atlas. Rects come from
  `/api/defaults` → `atlas.rects` (one box per face per layer; L1 and L2 never overlap).
- Masked texels are hatched: L1 `\` in blue, L2 `/` in orange. Boxes that contain
  mask pixels are bright; empty boxes are dimmed and light up as soon as a pixel is drawn.
- Draw by clicking/dragging on the atlas (Shift = erase). Ctrl+wheel, +/−, or the
  zoom buttons change zoom (2×–24×). Clear/Fill act on the active box only.
- 3D: left-drag paints on whichever part is under the cursor (nearest hit across parts).
  Edits show in 3D immediately (a client-side tint on the last render); the exact
  server render replaces it when it arrives.
- Pure helpers live in `tools/mask_editor/atlas.js`; `atlas.test.mjs` runs from
  `tests/test_mask_editor_atlas.py` when Node is installed.
- Known limits: slim-model masks still use the classic grid (3-px arm faces are not
  separate in the editor); the whole mask set is still sent on each preview.

## Editor UI — history, base skin, reset (2026-11-04)

- Base skin (on by default): the atlas shows the real final render (the same image as
  the 3D Final view), with empty boxes veiled. The base is always the final render,
  even in Mask view. It refreshes from the server after each edit (about 30 ms render).
- Undo/Redo: strokes, fill and clear are per-cell diffs (small). Seed and reset are
  whole-mask snapshots. History is capped at 100 commands. Shortcuts: Ctrl+Z, Ctrl+Y,
  Ctrl+Shift+Z.
- 초기 상태로 (Reset): every mask goes back to the procedural seed (`GET /api/seed-all`,
  the same hood-policy zeroing as the defaults). Combo settings are not changed. Reset
  is an undoable step, and nothing is written to disk until Save.
- Plain wheel zooms the atlas (2×–24×) around the cursor. Right-drag erases.

## Editor fixes — seeds, hair intersection, preview source (2026-11-04)

- Hair seeds are taken from the same pipeline the renderer uses (`render(head_hair_out=...)`),
  not from the rule stencil. Seeding from the rule stencil cut the side hair whenever the
  style and length masks were intersected (short hair: sides 48/64 bare vs 7/64 procedural).
- Masked hair cells keep the pipeline's strand shading; flat colour only for added cells.
- Reset (`/api/seed-all`) and the per-value seed (`/api/seed`) now share `_finalize_seed`
  with the saved-draft defaults, so the top body is refilled (back torso no longer bare).
- Preview `source`: `draft` (editor masks, default) or `production` (approved asset, what
  generation uses). The base skin follows the source; the instant tint is draft-only.
- Advisory combo warning for contradictory hair pairs (e.g. short style + long length).
- Viewer `dispose()` releases the loop, listeners and GPU resources.
- Draft schema 3: the first load of a draft saved before this fix backs the file up to
  `out/mask_editor/attribute_masks.pre-v3-<stamp>.json`, re-seeds the hair keys, and refills
  legacy top bodies. Later loads do nothing. Editor tests run against a temp OUT and never
  touch the real draft.
- Slim-specific masks: slim arm faces that are narrower than classic (front, back, top,
  bottom: 3 px vs 4 px) can carry a per-entry `"slim"` sub-dict with grids of the slim width.
  `attribute_masks.resolve_model(masks, model)` swaps those in for slim renders only; classic
  renders ignore them. The editor's model select switches the atlas to the slim layout; a
  slim override starts as a copy of the classic columns on first edit, so the visible cells
  do not jump. Existing assets have no slim sub-dicts and are unchanged.
- Photo-driven seeds: `POST /api/photo` observes an uploaded photo (colours, SCHP hair
  silhouette; no VLM) and the seeds and preview use it until `DELETE /api/photo`. Without a
  photo the fixture is used. Uploading does not overwrite drafts; 초기 상태로 or 이 값만 seed로
  re-seed from the photo (undoable). Process-wide state: one photo at a time for everyone
  who can reach the editor.
  Upload also runs the production VLM classification (`classify`, transport from `.env`).
  Its garment and hair attributes become the seed base (`_seed_base`), so garment seeds
  follow the photo too. A classification failure returns 503/502 and stores nothing.
  Tests fake the classification; the response reports `attributes_source` and `attributes`.
  The uploaded image is never kept: it goes to a private temp file for observation and is
  deleted (`out/` is served at `/out`, so a stored photo would be downloadable). Only the
  derived colours and attributes stay in memory. The preview combo takes the photo's
  attributes; clearing the photo restores the defaults. The editor has no auth, like its
  The shared editor is gated by an access token: set `SKINMAKER_EDITOR_TOKEN` and every
  `/api/*` and `/out/*` request needs it (header `X-Editor-Token`, or the cookie set by
  `POST /api/auth`). The page and static files stay open. The page asks once for the token
  on a 401 and stores it as a cookie. On the shared host the token lives in
  `out/mask_editor/access_token` (mode 600, gitignored); read it there to log in.
  The tailnet is the network boundary; the token is the application boundary. Over
  plain HTTP the token travels inside WireGuard, not TLS.

## Phase 3 — selective production publish (2026-11-22)

The standalone editor (`tools/mask_editor`) can promote selected draft keys into
`assets/attribute_masks.json` instead of replacing the whole asset.

- Enable it on the local dev server only:
  `SKINMAKER_EDITOR_ALLOW_PUBLISH=1`
  (optionally point tests at other files with `SKINMAKER_MASKS_ASSET` /
  `SKINMAKER_MASKS_APPROVAL`).
- Header `프로덕션에 반영` opens a diff dialog: changed keys are checked, new keys
  start unchecked, production-only keys are shown as context.
- `POST /api/publish` merges only the selected keys, validates the result, copies
  the previous asset to `out/mask_editor/backup/attribute_masks.<timestamp>.json`,
  and rewrites `attribute_masks_approval.json` with the new SHA.
- It updates the checkout only. Run tests, commit, open a PR, and let the normal
  deploy restart the service to make it production.

`skinmaker/mask_publish.py` holds the diff/merge logic; `tests/test_mask_publish.py`
and `tests/test_mask_editor.py` cover validation, backups and the opt-in gate.

## Value memory and per-value restore (2026-11-28)

- Switching the mask **key** no longer resets the **value** to the key's first
  entry. `tools/mask_editor/selection.js` implements the order: keep a value
  shared by the new key (e.g. `short`), else that key's last chosen value, else
  the first value. `selection.test.mjs` covers the rules.
- The value row gained **`사진 추정값으로`**, which restores only the selected
  `key.value` mask from the photo-derived seed (`GET /api/seed`) as a single
  undoable step. It is standalone-only; per-skin `/edit/{id}` rows have their
  own attribute `↩` instead.
- The per-attribute `마스크` button now reports when a key only masks a subset of
  its values (e.g. `hood_fit.shallow`) instead of switching silently.

### Hair is style ∩ length, not 8 × 4 assets

`render.py::_hair_mask_grid` ANDs the style mask with the length mask, for the
head and for the body drape (`apply_body_hair_masks`). There is no per-combination
mask, so:

- editing one style affects every length of that style,
- editing one length affects every style at that length,
- an impossible pair (short style + very_long) is clipped by the intersection.

Seeds follow the same rule: `hair_style.*` is seeded at `very_long` so it can be
cut by any length, and `hair_length.*` is seeded with `LENGTH_STYLE`
(`short→short, medium→bob, long/very_long→long_straight`).

**Reference-drape caveat:** when a photo supplies a real drape
(`HS.REF_DRAPE_STYLES`: `long_straight`, `long_wavy`, `curly`), `render_body`
draws that per-column drape first and only then applies the masks, so a style
mask cannot *extend* body hair — it can only cut it. To shorten the body drape
for those styles the cap lives in
`hairstencil.STYLE_DRAPE` (`body.front`, `body.back` rows), which is render
policy, not a mask; changing it changes production for everyone and needs a
paired baseline.

## hair_length seeds must use a draping style (2026-11-28)

**Symptom.** A style with body hair (long_straight / long_wavy / curly) rendered
**0 torso rows at `medium`** once the hair masks were applied, while the
unmasked render produced 2. It also meant the dev editor and production
disagreed (production has no hair masks yet).

**Cause.** `hair_length.medium` was seeded with `LENGTH_STYLE["medium"] = "bob"`.
`bob` has no body drape (`STYLE_DRAPE["bob"] == (0, 0)`), so the seed stored
**all-zero body faces**. Style and length masks are ANDed
(`_combine_mask_grids`), so `long_straight ∩ medium = ∅` → no drape at all.

An all-zero grid is *not* the same as a missing face: missing means "no
constraint", all-zero means "clip everything".

**Fix.** `LENGTH_STYLE["medium"] = "long_straight"` (already the seed style for
`long`/`very_long`). The length cap (`style_drape(style, length)`) then produces
2 rows, which is what the procedural render does.

**A/B** — body rows (front) with the hair masks applied, per style × length:

| style | short | medium | long | very_long |
|---|---|---|---|---|
| long_straight / long_wavy / curly | 0 | **2** (was 0) | 6 | 10 |
| bob / ponytail / short / pixie / bun | 0 | 0 | 0 | 0 |

`tests/test_attribute_masks.py` now asserts that every style × length renders the
same torso depth with and without the hair masks, so a seed style that cannot
express its own length fails loudly.

**Draft note.** Existing drafts keep the old all-zero `hair_length.medium` until
it is reseeded (`사진 추정값으로` on that value, or the migration when the schema
is bumped). Backup made before the local reseed:
`out/mask_editor/attribute_masks.before-hair-reseed2.json`.

## Hair mask split: style owns the head, length owns the drape (2026-11-28)

**Symptom.** `out/theme/125-photo-sheet.png` (7 photos × 3 styles × 4 lengths)
showed the draft masks changing 63 of 84 torso cells versus production: only
`short` matched.

**Cause.** Both `hair_style.*` and `hair_length.*` seeds carried the *whole* hair
silhouette (head + body drape), and style seeds used a `very_long` body. The
renderer ANDs them (`_combine_mask_grids`), so the style mask alone restored a
waist-length cape at every length, and every entry looked "edited" to the job
layer (which padded missing faces with zeros).

**Fix — one responsibility per key:**

| key | owns | leaves alone |
|---|---|---|
| `hair_style.*` | head silhouette (`head.top/front/left/right/back`) | body, nape |
| `hair_length.*` | torso drape (`body.*`) + nape (`head.bottom`) | rest of the head |

- A missing face means "no constraint"; only no-drape styles (`short`, `pixie`,
  `bob`, `ponytail`, `bun`) write an all-zero body grid, so an AND with any
  length clips the cape.
- `_normalize_key(..., fill_missing=False)` preserves that sparseness in
  `attribute_seeds._finalize_seed`, `tools/mask_editor._defaults` and
  `backend.jobs._normalized`.
- `_zero_body_back_hair` now deletes `body.back` instead of zeroing it.

**Verification.** Hair masks are now an identity on the drape: the hair
footprint (body faces) and the rendered torso depth are identical with and
without masks for 8 styles × 4 lengths, on the fixture and on all 7 photos
(`tests/test_attribute_masks.py::test_hair_masks_reproduce_the_procedural_coverage`).
Remaining pixel deltas after the split are ≤16 per channel and come from the
pre-existing "masked cells are repainted flat instead of keeping reference
strand shading" behaviour (`apply_head_masks`), not from this change; the old
masks had the same property.

Regenerate the visual sheet with:

```bash
.venv/bin/python scripts/render_photo_sheet.py --out out/theme/photo-sheet.png
```

It prints the max per-channel delta per cell and draws a gold box when the
production and draft body crops differ by more than 2.

## Published: hair masks in the production asset (2026-11-28)

Published 12 hair keys (8 styles + 4 lengths) via the dev editor's selective
publish. Production went from 5 keys to 17; `hood.*`, `headwear.*` and
`hood_fit.shallow` are byte-identical to before.

**Trap found while publishing: hair masks are a matched set.** Publishing only
the edited keys (`hair_style.bob`, `hair_length.medium`) made no-drape styles
gain a drape — `ponytail`/`short`/`bun` at `medium` rendered 14 torso cells
instead of 4, because a `hair_length` mask without the matching `hair_style`
clips leaks the drape. Rolled back immediately (backup
`out/mask_editor/backup/attribute_masks.20261122T130242325251Z.json`) and
republished the whole hair set.

**Also note:** the dev draft's copies of `hood.*` / `headwear.*` are all-zero
(the editor never seeded them; production has the real masks). Publishing those
would erase the hood, so they must stay out of any selective publish.

**After publishing** (`out/theme/129-prod-published.png`, 7 photos × 3 styles ×
4 lengths): max channel delta **0** between production and draft, i.e. the
published asset renders exactly what the editor showed.

Torso front hair cells with the published asset (photo 1):

| style | short | medium | long | very_long |
|---|---|---|---|---|
| long_straight | 4 | 14 | 30 | 46 |
| bob (edited) | 10 | 10 | 10 | 10 |
| short / pixie / ponytail / bun | 4 | 4 | 4 | 4 |

Publish command (dev editor API, token gated):

```bash
curl -X POST -H "X-Editor-Token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"keys":["hair_style.short",...,"hair_length.very_long"]}' \
  http://127.0.0.1:8765/api/publish
```

## The nape (`head.bottom`) belongs to hair_length (2026-11-28)

> **Correction:** the cause paragraph below was wrong — see "Nape: corrected
> diagnosis and the real fix" at the end of this file. Production never carried
> the all-zero `bob` nape; that zero came from a polluted local asset. The design
> conclusion (nape is length-owned) still holds, and the guard that enforces it
> is real.

**Symptom.** Painting the chin/nape in the editor did nothing in the preview.

**Cause.** `apply_head_masks` does `AND(hair_style.X.head.bottom, hair_length.Y.head.bottom)`.
`hair_style.bob` had been published with an **all-zero** `head.bottom`, which is
an explicit "no hair here" constraint: `0 ∩ anything = 0`. Every other style had
no `head.bottom` at all (no constraint) and therefore inherited the length's
nape normally.

That zero came from an old draft: `bob` was edited and published before the
style/length split, and the split only removed `head.bottom` from freshly
generated seeds. (In fact production was clean; the zero lived in the local
draft and asset. The renderer fix below makes it impossible regardless.)

**Fix.** Remove `head.bottom` from every `hair_style.*` entry, and make the
renderer ignore any style copy that survives stale data. With that, the
`hair_length.*` mask is the single owner of the nape:

| mask | nape cells (seed) |
|---|---|
| `hair_style.*` | none — never constrains the nape |
| `hair_length.short` | 1 row |
| `hair_length.medium` | 2 rows |
| `hair_length.long` | 3 rows |
| `hair_length.very_long` | 4 rows |

**What this enables.** Painting `head.bottom` on any `hair_length.*` mask reaches
**every** style at that length. Verified: setting the full 8 rows on each length
gives 64/64 nape cells for all 8 styles × 4 lengths.

**Guard.** `tests/test_attribute_masks.py` now fails if any style mask (seed or
committed asset) contains `head.bottom`, and asserts that a length's nape reaches
every style.

Note: the mask key must match the attributes' length (`hair_length.medium` only
applies when `hair_length=medium`), so a mask painted on one length does not
affect the others by design.

## Nape: corrected diagnosis and the real fix (2026-11-28)

The earlier note above was **wrong about production**. It claimed the published
asset carried an all-zero `hair_style.bob.head.bottom`. It did not: the deployed
release clone and `HEAD` both have that face `ABSENT` for all 8 styles. The
zeroes were an artifact of a **polluted local asset**, which had been rewritten
by a publish that merged all-zero draft stubs over the real hood/headwear masks
(105 KB → 288 KB, hood wiped).

Two independent bugs were behind the "can't paint the chin" report:

1. **Stale style nape vetoes the length nape.** Old drafts still carry
   `hair_style.bob.head.bottom` as an all-zero grid. Style ∩ length is ANDed, so
   `0 ∩ anything = 0`: painting the whole nape on `hair_length.*` produced 0/64
   cells. The renderer now treats `head.bottom` as length-owned and ignores the
   style's copy (`_hair_mask_grid`), so stale data cannot veto a length edit.
   Fresh seeds already omit the face, so this only matters for old saves.

2. **Publishing all-zero stubs wipes real masks.** The standalone editor seeds
   every maskable value, so the draft holds all-zero entries for keys nobody
   touched. They read as "changed" and are checked by default in the publish
   dialog. `mask_publish.merge_masks` now raises instead of replacing a populated
   mask with a stub — a stub being empty *and* padding in faces production never
   defined, so a deliberate clear still works.

Local asset rebuilt from `HEAD` with only the intended 1px `bob` edit
(`L1.head.front` row 7 → `11000001`); all hood/headwear cell counts restored.

**Result.** Painting the full nape on any `hair_length.*` reaches **every** style:
8 styles × 4 lengths → 64/64 cells. With the shipped asset unchanged, the nape
still matches the unmasked render exactly (no regression).

## Publishing: placeholder keys must not be preselected (2026-11-28)

**Symptom.** `프로덕션에 반영 → 선택 반영` failed with:

```
refusing to replace a populated mask with an empty stub:
headwear.beanie, headwear.cap, hood.down, hood.up, hood_fit.shallow
```

None of those keys had been edited.

**Cause.** `_seed_for` returns `{}` for `hood.*`, `headwear.*`, `hood_fit.*`,
`beard.*`, `top_garment.*` and ~30 other keys (there is no procedural seed for
them). `_defaults` then runs `_normalize_key(..., fill_missing=True)`, which pads
every face with zeros — 34 faces of zeros per untouched key. Those placeholders
differ from production's real masks, so `diff_masks` reported them as `changed`,
and the dialog **checked them by default**. The merge guard (added earlier that
day) then refused, which is why the publish failed instead of wiping the hood.

Note this is unrelated to the default combo being `hoodie` + `hood: up`; that
only affects which skin the preview shows.

**Fix — two layers:**

1. `mask_publish.stub_keys(draft, production)` classifies placeholder entries.
   A stub is all-zero **and** pads in faces production never defined, so a
   deliberate clear (emptying a mask production also defines) is still a real
   edit. `/api/publish/diff` removes stubs from `diff.changed` and lists them in
   a new `stubs` field; the dialog leaves them unchecked and badges them
   `시드 없음`. They stay selectable for an intentional wipe.
2. The merge guard stays as the backstop.

**Result.** The dialog now preselects only real edits:

```
before: changed = [hair_style.bob, headwear.beanie, headwear.cap,
                   hood.down, hood.up, hood_fit.shallow]
after:  changed = [hair_style.bob]      stubs = 15 (unchecked)
```

## Painting the nape: which key, and why nothing appeared (2026-11-28)

`head.bottom` is length-owned (see the previous section), so the renderer
discards a style's copy of that face. Painting it on `hair_style.*` therefore
looked broken: the atlas drew the cells but the render ignored them. Measured on
the saved draft — painting 8 nape cells on `hair_style.bob` changed the render by
**exactly zero** pixels.

The editor now says so: selecting `head.bottom` while a `hair_style.*` key is
active shows a gold banner and a `hair_length로 전환` button. The banner is
driven by `syncNapeHint()` and appears only for that key/face pair.

`head.bottom` is also stored in texture rows, and Minecraft flips the bottom face
(`bottom_row`: texture row 7 touches the chin). Rows 6–7 therefore paint the
**back** of the head, not the chin. This is unchanged and still mirrored in the
atlas; painting on `hair_length.*` is the supported path either way.

## The nape warning was below the fold (2026-11-29)

The nape banner shipped inside the controls sidebar, **after** every control:
measured `top=1457px` in a 900px viewport. So the one thing meant to stop
"paint the chin, see nothing" was itself invisible — the user painted on the
atlas, saw no warning, published, and the mask had zero render effect.

Fixes:

- The banner now lives inside the **viewer pane** as an absolutely positioned
  overlay (`left/right/bottom: 8px`), so it is on screen without scrolling.
  Measured after the change: `top=764, bottom=872` in a 900px viewport.
- `paintFaceCell()` (the 3D-viewer paint path) now refreshes and raises the
  warning too; previously only the atlas path (`paintTexel`) did, so painting in
  3D gave no signal at all.
- `tests/test_mask_editor.py::test_nape_hint_lives_in_the_always_visible_viewer_pane`
  pins the placement: the element must sit between `<div id="viewer">` and the
  controls sidebar, and the CSS must be `position: absolute`.

## Test isolation was hiding the hair masks (2026-11-29)

`tests/conftest.py` replaces `attribute_masks.load_masks` with a view that keeps
only `hood.*`, `headwear.*` and `hood_fit.*`, so shape tests stay stable when the
user promotes new masks. That filter also applied to the **production-asset
invariants**, which therefore read an empty dict and passed without checking
anything:

```
pytest    -> test_production_asset_has_no_style_owned_nape PASSED  (0.06s)
direct    -> FAILED: hair_style.bob.L1.head.bottom (8 cells)
```

A published asset with an 8-cell style nape went through unnoticed.

`conftest.use_real_attribute_masks()` opts a single test out of the filter, and
the asset invariant calls it (plus asserts hair keys are present, so it can never
pass vacuously again). Verified by injecting the exact bad payload: the test now
fails with the offending key.

## Owner-edited hair drape (2026-11-30)

The owner now edits the drape and head silhouettes by hand, per style and per
length. **The masks are authoritative for the drape**: a `body.front` face that
exists at a length decides it, even when it is all-zero ("clip everything").
Only a face absent at both the per-length and the shared level falls back to the
rule renderer.

That retires the earlier "masks must not change the procedural drape" check.
What replaces it, in `test_published_hair_masks_drape_is_independent_and_renders`:

- every style x length still renders a **valid** skin (`validate_image`), so a
  hand edit cannot ship a broken texture;
- when a length stores no `body.front` face, the drape must equal the procedural
  render — the assertion that would have caught the original bob leak.

`tests/fixtures/hair_baseline.json` was regenerated for these edits. Regenerate
it with `scripts/hair_baseline.py` whenever a pixel change is intended; a test
failure there lists the exact combinations that moved.
