# Handover — skinmaker

Two people work on this repo with coding agents. Read this before touching
anything; the shared rules are in `AGENTS.md`.

This file is a **short, current-state brief**. Per-session history lives in git
log (and in `docs/attribute-masks.md` for mask policy). Keep it short: when a
session ends, update the sections that changed rather than appending a diary.

## Where the work is right now (2026-11-29)

- Production: <https://skin.achijaser.date>, deployed from
  `/home/achi/Programming/skinmaker-release` on merge to `master`.
- Dev checkouts (`~/Programming/skinmaker`, `~/Programming/skinmaker-codex`) are
  **never** deployed from.
- The hair masks are live: 17 keys in `assets/attribute_masks.json`, hair only
  for style + length. Everything below reflects that state.

## Hair masks: the model that matters

`apply_head_masks` computes `AND(hair_style.X, hair_length.Y)`. That single fact
explains nearly every bug we have had, so learn it before editing masks.

**Ownership is split, and the split is load-bearing:**

| key | owns | must not touch |
|---|---|---|
| `hair_style.*` | head silhouette (`head.top/front/left/right/back`) | body, nape |
| `hair_length.*` | torso drape (`body.*`) + nape (`head.bottom`) | rest of the head |

Consequences that have already caused outages:

1. **A missing face means "no constraint"; an all-zero face means "clip
   everything".** They are not the same, and the difference is invisible in the
   editor. Stripping the 21 all-zero faces from the hair masks changed **24 of
   32** style x length renders.
2. **The nape (`head.bottom`) is length-owned.** The renderer ignores a style's
   copy of that face, so painting it on `hair_style.*` looks fine in the atlas and
   renders nothing. The editor shows a banner; believe it.
3. **Hair masks must be published as a set.** Publishing `hair_length.*` without
   the matching `hair_style.*` leaks a drape onto no-drape styles (measured:
   `ponytail`/`short`/`bun` + `medium` went 4 -> 14 torso cells).
4. `head.bottom` is stored in texture rows and Minecraft flips that face
   (`bottom_row`): texture row 7 touches the chin. Rows 6-7 therefore paint the
   **back** of the head, not the chin. The atlas does not compensate.
5. **A style-owned `body.*` grid cannot be clipped by any length**, because
   style ∩ length is ANDed and the style side has no length to shrink. The
   2026-11-29 incident was the mirror of trap 3: `long_straight`/`long_wavy`
   shipped `body.front` grids, so `long_straight + short` painted **44** torso
   cells instead of 0 (a cape over a short haircut), and `hair_style.bob` added
   6 cells at *every* length instead of clipping. Both are fixed; the guard is
   `test_published_hair_masks_do_not_leak_a_drape`.

**Test the asset, not the seeder.** `test_hair_masks_reproduce_the_procedural_
coverage` builds its masks from `attribute_seeds`, so it validates the seeder
forever and never sees what was published — that is how trap 5 shipped. Any new
hair-mask invariant must call `use_real_attribute_masks()`.

Read `docs/attribute-masks.md` for the full policy and the A/B method
(`scripts/render_photo_sheet.py`).

## Publishing masks from the developer editor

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
| `assets/` only | `--masks-only` (no pip, no build, no pytest) | ~30s |
| anything else | full deploy | ~4 min |

The `--masks-only` guard falls back to a full deploy rather than failing, and it
refuses if the frontend moved since the recorded build
(`.frontend-build-commit`, gitignored).

**Measured cost of a full deploy:** `pytest` **230s** dominates; `npm ci` 3.0s,
`lint` 2.2s, `build` 0.9s, `pip` 0.5s, restart 0.15s. So `--skip-tests` still
takes 3-4 minutes — there is no one-minute full deploy.

**Bootstrap gotcha.** The runner executes `deploy.sh` *before* pulling, so a
change to that script (or to the flags the workflow passes) needs **one manual
`./scripts/deploy.sh` on the host** after merging. Otherwise the old script runs
and rejects the new flag.

Manual fallback, host only:

```bash
cd /home/achi/Programming/skinmaker-release
./scripts/deploy.sh              # full
./scripts/deploy.sh --masks-only # assets only
```

If the deploy is `cancelled` with no failing step, the runner is probably offline
(usually OOM-killed). Check `gh api repos/narae1073/minecraft-skinmaker/actions/runners`
and restart `actions.runner.narae1073-minecraft-skinmaker.skinmaker-home.service`.

**Wait with `gh pr checks <n> --watch` / `gh run watch <id> --exit-status`, not a
guessed `sleep`.** CI is ~2 minutes; a full deploy ~3.5-4.

## Tests

- `.venv/bin/python -m pytest -q` — full suite, ~3.5 min, 851 tests. Never pipe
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

Open the real `/edit/{id}` and confirm it boots: every `/edit/lib/*.js` must
return 200 and the console must be clean. The job route serves an **allowlist**,
so a new editor module that is not added to `EDITOR_LIB_FILES` in
`backend/app.py` blanks the atlas and attribute panel with no visible error.
`npm` and the standalone dev server do not catch this.
