# Agent contract — skinmaker

Read `docs/handover.md` first: it is a short, current-state brief (where the
work is, the mask model, deploy paths, and the traps that have already caused
incidents). Two people work on this repo with coding agents; this file is the
shared contract.

## Commands

```bash
.venv/bin/python -m pytest -q          # full suite (~3.5 min, 907 tests). Never pipe to tail.
cd frontend && npm run lint            # required before frontend commits
cd frontend && npm test                # vitest (vitest run), required before frontend commits
cd frontend && npm run build           # production build (backend serves dist/)
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8002   # NOT 8001
./scripts/editor_dev.sh               # developer mask editor on 127.0.0.1:8765 (token in out/mask_editor/access_token)

.venv/bin/python -m pytest tests/test_attribute_masks.py -q   # 5s: the only mask-content suite
```

Use `.venv/bin/python` (Windows: `.venv\Scripts\python.exe`) — not `python`, not `uv`.

**Port 8001 is the deployed release**, run by `systemd` (`skinmaker.service`) from
`skinmaker-release`. Never start a dev server on it: the dev one fails to bind,
and killing whatever holds 8001 takes production down. systemd then retries
forever with `address already in use` (it reached 101 restarts on 2026-12-03).
Use 8002 for a dev backend.

### Windows

Native Windows is supported for development, **not deployment**.

- Prefer **WSL2** (then all commands in this file work unchanged) or run the
  `.sh` scripts from **Git Bash**; PowerShell/cmd cannot run them directly.
- Native venv: `py -3.12 -m venv .venv`, then `.venv\Scripts\python.exe`.
  `python -m venv .venv` works too if that is the 3.12 interpreter.
- Fetch models in Git Bash: `bash scripts/fetch_assets.sh --yunet-only`
  (add `--schp-only` for the 66 MB parser). All dependencies have Windows wheels.
  If `bash` is not on PATH, use `"C:\Program Files\Git\bin\bash.exe" scripts/fetch_assets.sh --yunet-only`.
- `npm ci` / `npm run lint` / `npm run build` work normally.
- To run the local UI without a Gemini key, put `SKINMAKER_TRANSPORT=mock` in
  `.env`; tests already use the mock transport.
- **Never run** `scripts/deploy.sh` or `scripts/cleanup_static.sh` on Windows;
  deployment and retention are host-only (Linux).
- A Windows CI job (`test-windows`) runs the suite on every PR.

## Codex devbox (second developer)

The trusted collaborator runs the **Codex GUI on Windows** and adds the devbox
as a **remote project over SSH**. See `docs/devbox.md`.

- Workspace inside the container: `/home/dev/workspace` (a separate clone, not the
  production checkout). SSH: `ssh -p 2222 dev@<tailnet-ip>`; key-only.
- The Codex CLI is **not installed in the default image**, but this host runs
  with `INSTALL_CODEX=1` because the GUI's remote-project mode requires the
  remote CLI (`codex-cli 0.164.0`). If the GUI asks for auth, run
  `codex login --device-auth` inside `/home/dev/workspace`. The entrypoint
  starts the managed app-server (`codex app-server daemon bootstrap`/`start`);
  if the GUI reports a missing `app-server-control.sock`, run those two
  commands inside the container.
- GitHub auth is the collaborator's own account (`gh auth login`).
- No production `.env`, Docker socket, systemd, or cloudflared credentials are
  inside the container. Deploy from the host, not the container.
- Production access is allowed for this trusted person via
  `ssh achi@<tailnet-ip>`, but the Codex workspace remains a separate clone.

## Setup

- Fresh clone or worktree: `./scripts/dev_setup.sh` (add `--with-schp` for the 66 MB parser model).
- Models are gitignored: `scripts/fetch_assets.sh` downloads YuNet + SCHP. Tests only need YuNet.
- Copy `.env.example` to `.env` and add `GEMINI_API_KEY` if you need the real VLM; tests use the mock transport.
- `out/` is scratch space and gitignored. Committed test images live in `tests/fixtures/`.

## Branches and PRs

- **Never push to `master`.** Use `feat/<topic>` or `fix/<topic>`, open a PR, get one approval.
- After approval and green CI, enable auto-merge:
  ```bash
  gh pr merge --auto --rebase
  ```
  GitHub merges when the required checks pass; the host's deploy workflow then
  deploys automatically.
- **Owner-approved admin merge (2026-11-21).** When a merge is needed and the
  normal approval is unavailable, the repo owner has authorized
  `gh pr merge --admin --rebase`. Prefer the review path when it is available,
  and only bypass the missing approval — CI must still be green.
- Rebase on `origin/master` before opening/merging. Keep PRs small.
- Same machine, two agents: use separate worktrees and ports.
  ```bash
  git worktree add ../skinmaker-b -b feat/<topic> origin/master
  cd ../skinmaker-b && ./scripts/dev_setup.sh
  # backend 8002 + frontend VITE_API_TARGET=http://localhost:8002
  ```
- Separate machines: clone normally; CI is the source of truth.

## Never commit

`out/`, `backend/static/`, `frontend/dist/`, `.env`, `*.onnx`, `assets/*.task*`,
`__pycache__/`, logs, or generated screenshots. They are gitignored — do not
force-add them.

## Deploying

Deployment is **automatic on merge to `master`**: the self-hosted runner
`skinmaker-home` runs
`/home/achi/Programming/skinmaker-release/scripts/deploy.sh --auto`
(`push: master` → `.github/workflows/deploy.yml`).

`--auto` chooses the path after pulling:

| commits since the last deploy | path | time |
|---|---|---|
| static only: `assets/`, `tools/mask_editor/`, `docs/`, `tests/`, `*.md` (plus `deploy.sh`) | `--masks-only`: no pip, no build, no pytest | ~20 s |
| anything else | full deploy: pip, frontend build, **smoke** tests | ~40 s |

`--masks-only` refuses if the frontend moved since the recorded build
(`.frontend-build-commit`, gitignored) or if `frontend/dist` is missing; `--auto`
then falls back to a full deploy instead of failing.

**A deploy does not re-run the whole suite (2026-12-03).** CI already ran it on
the PR, and repeating it on the host was 240 s of a 260 s deploy. A full deploy
runs only `tests/test_attribute_masks.py` (the asset invariants, ~5 s) plus the
health check; `./scripts/deploy.sh --full-tests` runs everything. Measured
otherwise: `npm ci` 3.0 s, `lint` 2.2 s, `build` 0.9 s, `pip` 0.5 s, restart
0.15 s. CI is ~2-3 minutes and is now the long pole of a ship.

**Bootstrap gotcha — read before changing the deploy script.** The runner
executes `deploy.sh` *before* it pulls, so the version that runs is the one
already on the host. After merging a change to `scripts/deploy.sh` or to the
flags the workflow passes, run **one manual `./scripts/deploy.sh` on the host**;
until then the old script runs and rejects the new flag.

Manual fallback on the host only:

```bash
cd /home/achi/Programming/skinmaker-release
./scripts/deploy.sh                 # full: pull, install, build, smoke tests, restart
./scripts/deploy.sh --full-tests    # same, with the whole pytest suite (~4 min)
./scripts/deploy.sh --masks-only    # static files only: pull, restart, health (~20 s)
./scripts/deploy.sh --skip-tests    # emergency hotfix (frontend still builds)
```

If a deploy ends `cancelled`/`failure` with no failing step, the runner is
probably offline (it has been OOM-killed before — check `free -h`). Inspect with
`gh api repos/narae1073/minecraft-skinmaker/actions/runners` and restart
`actions.runner.narae1073-minecraft-skinmaker.skinmaker-home.service`.

**Wait with `gh pr checks <n> --watch` or `gh run watch <id> --exit-status`, not
a guessed `sleep`.** Fixed sleeps have wasted more session time than any bug.

Never deploy from a dev checkout. The DSH checkout
(`/home/achi/Programming/skinmaker`) and the Codex clone
(`/home/achi/Programming/skinmaker-codex`) are development only. Do not restart
`cloudflared-*` services while debugging the app.

## Publishing masks (developer editor)

`./scripts/editor_dev.sh` serves the standalone editor; the `프로덕션에 반영`
button **only writes the local `assets/attribute_masks.json`**. It is not a
deploy — commit and merge it like any other change.

**저장 keeps the previous draft.** Each save of the dev editor copies the draft
it is about to overwrite to `out/mask_editor/draft_backup/attribute_masks.<UTC>.json`
(newest 30 kept; a save that changes nothing adds none). To roll back an
accidental save, copy one over `out/mask_editor/attribute_masks.json` and reload
the editor tab *before* saving again (an open tab still holds its own state).

Rules, each learned from an incident (details in `docs/attribute-masks.md`):

- **A draft entry is a placeholder until it differs from production.** The editor
  seeds every maskable value and writes all 36 faces, so a key seeded *from*
  production carries production's painted cells **plus zero padding**. Both
  `_defaults` (when loading) and the publish diff use `MP.is_empty_stub`, which
  now means "production's cells, unchanged, plus padding". The stricter
  "all zero" test missed every key that had real cells to begin with, so a tee L2
  edit listed hood/cap as modified, and the hood once rendered as zeros in Draft.
- **A new key cannot show as "changed".** `top_garment.*` masks never shipped, so
  the first publish of any top is *added*, and the dialog reports what it paints
  (`새 키 · L1 736 · L2 64`) via `MP.entry_shape`. Without that an L2-only edit
  looks like nothing happened. New keys are never preselected.
- **A mask can carry hand-drawn art, and it stores BRIGHTNESS ONLY.** Paint lives
  beside the layers (`entry.paint`, int percentages, 0 = unpainted) so a mask
  stays a pure 0/1 grid; the hue always comes from the photo's garment sample at
  render time, which is why one drawing works for every photo. Painting a cell
  also switches its mask bit on; erasing the pixel switches it off (2026-12-03).
  `_normalize_key` must keep `paint` or the drawing dies on the first save.
- **Paint is per layer: `paint: {L1: {face: grid}, L2: {face: grid}}`**
  (2026-12-01). One grid per face shared by both layers made painting L1 shade
  the L2 cell at the same spot (the cap's L2 brim took the L1 art) and an L2 edit
  show up on L1. The legacy flat form is still read (`AM.paint_layers` /
  `paintLayersOf` split it onto the layer whose mask holds each cell, L1 first)
  but is never written. `headwear.*`, `top_garment.*` and `bottom_garment.*` paint
  is rendered (garments since 2026-12-04, `render.apply_garment_paint`: L1 before
  the hair, L2 after the garment L2, kept out of the noise); the editor refuses
  paint on other keys instead of storing invisible art. Garment limb paint must
  MIRROR like the masks: `MP.asymmetric_faces` reports `paint:L1/r_arm.front`.
- **A hat or hood-up L1 clears the head L2 above it** (`_clear_l2_under_l1`), so
  hair L2 never floats over the hat; cells the hat does not cover keep their L2.
  The hat's own L2 cells are exempt (they are part of the hat).
- **The user editor starts a hat from the published mask** (`jobs.hat_entry`),
  not `assets/headwear_*.draft.json`; an overlay that is still the untouched
  draft is upgraded on read, an edited one is kept.
- **Style thumbnails show the garment only, and follow the draft.** Hair/hat/hood
  are framed to the head; a top or bottom is the same skin rendered with `none`
  and diffed, so skin, hands and the bare torso turn transparent and a dress
  brings its legs (`variants.garment_only` / `visible_parts` / `visible_rows`).
  `stylePick.epoch` keys the thumbnail cache and is bumped on every attribute or
  mask change, so the open menu re-renders without a reload.
- **The arm's `bottom` cap is the palm and is always skin.** It used to run the
  shirt path, painting the garment colour on the hand (2026-12-01). The `top` cap
  (the shoulder) does take the shirt, and `bottom` must never be masked.
- **Garment thumbnails clear the box caps.** `variants.clear_caps` erases the
  `top`/`bottom` faces of body/arms/legs for the style thumbnail, so a top reads as
  an open shell instead of a filled block; the real render keeps them.
- **`for (const x of ('#a', '#b'))` is the comma operator, not a list.** It yields
  only `'#b'`, and `for...of` then walks that STRING character by character, so
  `$('#')` throws a SyntaxError. One of these in `bindPixelEditor` aborted
  `boot()` inside `bindButtons()`, so the atlas and the 3D view stayed blank with
  no visible error (2026-12-03, "the skin never loads"). Always use an array
  literal; a test greps for the string-literal form.
- **Every request that reads `/out/` or `/api/` must carry the auth cookie.** The
  editor authenticates by cookie; `/out/` and `/api/` are behind the token gate.
  A plain `<img>` sends same-origin cookies but `THREE.TextureLoader` defaults to
  `withCredentials: false`, so the 3D skin 401'd even after a successful login
  while the 2D atlas worked (2026-12-03). `setSkin` calls `setWithCredentials(true)`
  and both fetch helpers name `credentials: 'same-origin'`.
- **A helper used but not imported throws at the CALL SITE.** `app.js`'s
  `selection.js` import list once lost `OVERLAY_SIZE` / `strokeAllowed` /
  `emptyOverlayGrid` / `hexToRgb` / `rgbToHex` / `overlayCellFor` /
  `sameOverlayCell`, so every pixel-editor stroke threw ReferenceError while the
  mask editor kept working - the page looked fine, the brush was dead (2026-12-03).
  A test cross-checks both directions: imported names exist, and every
  `selection.js` export the code calls is imported.
- **The pixel editor is a full-colour layer, not a mask.** `overlay.grid` holds a
  64x64 `[r,g,b,a]` grid (null = leave the render alone) under the top-level
  `overlay` key - deliberately outside the `attr.value` namespace, because it has
  no ENUM value and the VLM never predicts it. `render.apply_overlay` stamps it
  LAST, so a hand-drawn pixel beats any mask. `_defaults` must copy `overlay`
  through: the MASKABLE loop never sees it, and dropping it lost the drawing on
  the next open. The editor switches with `body[data-editor-mode]`.
- **A left/right pair must MIRROR, not match.** `canvas.put` flips `u` for the
  left part, so `r_arm.left` has to be the horizontal reverse of `l_arm.left`.
  A one-sided edit makes every render of that value fail `validate_image` and the
  site answers **렌더 실패** for the photo (2026-12-03: 8 cells on `l_arm.left`,
  none on `r_arm.left`, which broke every sweater render). `MP.asymmetric_faces`
  reports these; the publish dialog warns before shipping, and a test guards the
  asset. It checks each hair length too (that length's faces over the shared
  ones): a strand on `r_arm` only at `ponytail/medium` passed the top-level check
  and broke every ponytail + medium photo (2026-12-03, ex3.png). Validate masks the
  way generation does: `validate_image` WITH the mirror check, on classic AND slim.
  A 4 px arm grid on a 3 px slim arm keeps the first columns on the right arm and
  the last ones on the left (`apply_limb_hair_masks`), so a mirrored pair stays
  mirrored on slim.
- **Never publish the `시드 없음` keys.** They are all-zero placeholders for keys
  the editor never seeded; publishing one erases the real mask (this wiped the
  hood once).
- **An all-zero face means "clip all", not "no constraint".** Do not "clean up"
  empty faces: removing the 21 in the hair masks changed 24 of 32 renders.
- **Hair is one key.** `hair_style.*` nests a grid set per length under
  `lengths`; there is no `hair_length.*` mask key. Only faces that vary by
  length belong under `lengths` — the head silhouette is stored once at the top
  level (nesting it four times bloated the asset 5x for nothing).
- **Do not reintroduce a second hair key.** The old `AND(hair_style, hair_length)`
  split overlapped on `body.*`, so a style-owned drape could never be shortened
  and an all-zero length grid silently vetoed paint (2026-11-29:
  `long_straight + short` painted 44 torso cells instead of 0).
- **The masks own the drape; the owner edits it by hand** (2026-11-30). A stored
  `body.front` face decides the drape at that length, even all-zero. Never
  "correct" it back toward the procedural render — that is the owner's data.
- **Publish hair per length.** A `hair_style.*` key holds four lengths and
  `merge_masks` replaces a key whole, so publishing after editing one length
  also republished the siblings (including drift the user never touched). The
  dialog sends `length_scopes`; keep it that way when touching the publish path.
- **`body.back` is user data, not a policy field.** The "no hair on the body
  back while a hood is up/down" rule is enforced in `render()` (it skips the
  face), **not** by deleting the mask. The editor used to strip it from loaded
  drafts and assets, which silently discarded the owner's back-hair edit on the
  next reload. Seeds still start bare; only user edits are preserved.
- **Hair masks are read on head, body AND arms** (`apply_limb_hair_masks`). Legs
  are still ignored.
- **A hair edit can land on the SHARED level.** Painting without "이 길이만", or
  editing the silhouette, writes outside `lengths`. Any publish-diff code must
  compare both levels or those edits show as "changed" with no detail (that bug
  hid a `short` body.front edit). See `hair_length_diff`'s `shared` field.

Guarding a change: invariants that read the **asset** must call
`conftest.use_real_attribute_masks()`. A mask test that builds its masks from
`attribute_seeds` validates the seeder forever and can never see a bad publish —
that is exactly how the style-drape leak shipped.

`tests/fixtures/hair_baseline.json` pins all 32 style x length renders; any hair
change that alters one fails `test_hair_renders_match_the_hair_baseline`
with the exact combinations. Regenerate deliberately with
`scripts/hair_baseline.py` only when the pixel change is intended.

## Public site

`https://skin.achijaser.date` is public and has no login. Do not add anything
that exposes the Gemini key client-side, and keep the upload/rate limits in
`backend/app.py` intact. Uploaded files are retained per
`SKINMAKER_RETENTION_DAYS`.

## Where things live

- Pipeline: `skinmaker/format.py` (UV truth) → `colors.py` → `attributes.py`/`classify.py` → `render.py` → `candidates.py`.
- API: `backend/app.py`. UI: `frontend/src/App.jsx` + `components/`.
- Tests: `tests/` (contract-style; `tests/fixtures/` are committed).
- Attribute masks: `skinmaker/attribute_masks.py` (load/validate),
  `skinmaker/attribute_seeds.py` (procedural seeds),
  `skinmaker/mask_publish.py` (selective publish), asset in
  `assets/attribute_masks.json`. Policy and A/B method: `docs/attribute-masks.md`.
- Editors: ONE user editor in the site app (2026-12-12) serves outfits
  (`/create`, `/items/:id/edit`) and photo skins (`/edit/{id}` ->
  `site/pages/SkinEditPage.jsx`, API `GET/PUT /api/v1/jobs/{id}/drawing`); the
  drawing is the job's `overlay` grid over the render without it, styles are
  picture cards (`/variants`). The old vanilla editor `tools/mask_editor/` is
  the developer mask editor and still opens a job at `/edit/{id}?legacy=1`;
  `EDITOR_LIB_FILES` in `backend/app.py` is that route's allowlist.
- Design history: `docs/superpowers/`, `docs/ledger/`.

## Browser QA (headless Chrome)

Used for editor/UI checks (`/edit/{id}`, `tools/mask_editor`, the main page).
Getting this wrong is the biggest time sink in a session — follow the order.

- **Probe first, script second.** `curl /json/version` → create a fresh target
  with `PUT /json/new?<url>` → send `Page.enable` and wait for a reply. Only
  then run the full script. Attaching to an existing `about:blank` tab can hang
  `Page.enable` forever.
- **Fresh port and fresh profile per run** (`--remote-debugging-port=93xx`,
  `--user-data-dir=/tmp/opencode/chrome-<topic>-<n>`). Leftover Chrome causes
  `bind() failed: Address already in use` and connections that go nowhere.
- **Stop exactly the port's PID** (`ss -ltnp | grep :93xx`). A broad
  `pkill -f <pattern>` also matches the shell command you are running.
- **`node --check` the QA script before running it**, and build in-page
  expressions with `JSON.stringify` instead of nested template literals
  (nested backticks silently eat quotes: `ReferenceError: L1 is not defined`).
- **Drive the app's own API instead of mouse coordinates** where possible
  (`window.maskEditor.paintTexel`, `setMobileTab`, `setBrush`, …). Coordinates
  break with zoom, layout and scroll.
- Every CDP wait needs a **timeout and a name**; a script that exits 124 costs
  as much as the bug it was meant to catch.
- The dev mask editor requires auth: `POST /api/auth {token}`, then reload. The
  token lives in `out/mask_editor/access_token`.
- Run the **focused** test files while iterating; run the full `pytest -q`
  (~3.5 min, 907 tests) once before merging. CI (`test`, `test-windows`, `web`)
  is ~2 min; wait on it with `gh pr checks <n> --watch` rather than a sleep.
- **After deploying an editor change, open the real `/edit/{id}` and check it
  boots** (a demo job: `POST /api/v1/jobs/demo`): the photo skin, the style
  cards and the console. For the legacy mask editor (`?legacy=1`) every
  `/edit/lib/*.js` it imports must also return 200 (an allowlist): a single 404
  in that module graph blanks it with no visible error.

## Handoff

At the end of a session update `docs/handover.md` and put evidence (commands +
results, risks) in the PR description. If a policy or constant changes, include
a recorded A/B baseline.

`docs/handover.md` is a **short current-state brief, not a diary**: update the
sections that changed and let git log carry per-session history. Keep it skimmable
— the mask model, the deploy paths and the known traps are the parts a fresh
agent needs.
