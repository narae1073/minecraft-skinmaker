"""Selectively promote mask-editor draft entries into the production asset.

The standalone editor writes a full draft (every maskable value is seeded).
Promoting the whole draft would add dozens of keys to the production asset at
once, so this module merges only the keys the reviewer selected, backups the
previous asset, and writes the matching approval record.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
from pathlib import Path

from . import attribute_masks as AM

ROOT = Path(__file__).resolve().parent.parent


def load_masks_file(path: str | Path) -> dict:
    """Read a mask asset/draft and return its ``masks`` mapping."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    masks = data.get("masks", data) if isinstance(data, dict) else None
    if not isinstance(masks, dict):
        raise ValueError("masks must be an object")
    return masks


def entry_shape(entry) -> dict:
    """A compact summary of what a mask entry paints: face/one counts per layer.

    Exists because a key absent from production is reported as "added", which
    hides *what* it does. Editing a tee's L2 then looks like nothing happened:
    the whole key is new, so it cannot be a "change". Showing the painted cells
    per layer makes that edit visible in the dialog.
    """
    out = {}
    if not isinstance(entry, dict):
        return out
    for layer in ("L1", "L2"):
        grids = entry.get(layer)
        if not isinstance(grids, dict):
            continue
        ones = sum(1 for g in grids.values() for row in (g or []) for bit in row if bit)
        out[layer] = {"faces": len(grids), "cells": ones}
    for length, layers in (entry.get("lengths") or {}).items():
        if not isinstance(layers, dict):
            continue
        ones = sum(1 for l in layers.values() if isinstance(l, dict)
                   for g in l.values() for row in (g or []) for bit in row if bit)
        out[f"lengths.{length}"] = ones
    return out


def diff_masks(draft: dict, production: dict) -> dict[str, list[str]]:
    """Key-level diff between a draft and the current production asset."""
    draft_keys = set(draft)
    prod_keys = set(production)
    common = draft_keys & prod_keys
    return {
        "added": sorted(draft_keys - prod_keys),
        "changed": sorted(k for k in common if draft[k] != production[k]),
        "same": sorted(k for k in common if draft[k] == production[k]),
        "production_only": sorted(prod_keys - draft_keys),
    }


def absorb_hair_lengths(masks: dict) -> dict:
    """Collapse ``hair_style`` ∩ ``hair_length`` into per-style length grids.

    The hair model used to be two keys ANDed together. They overlapped on
    ``body.*``, so a style-owned drape could never be shortened by a length and
    an all-zero length grid silently vetoed every style's paint (the confusion
    behind several mask incidents). Lengths now live inside the style:

        "hair_style.X": {"lengths": {"short": {...}, "medium": {...}, ...}}

    Each grid is exactly ``AND(style, length)``, so the rendered result of every
    style x length pair is unchanged — ``scripts/hair_baseline.py --check``
    proves it. The ``hair_length.*`` keys are dropped from the result.
    """
    from . import attribute_masks as AM

    styles = [k for k in masks if k.startswith("hair_style.")]
    lengths = [k.split(".", 1)[1] for k in masks if k.startswith("hair_length.")]
    from .attributes import ENUMS
    known = [v for v in ENUMS["hair_length"] if v in lengths]
    if not styles or not known:
        return masks

    out: dict = {}
    for name, entry in masks.items():
        if name.startswith("hair_length."):
            continue  # absorbed into every style below
        if not name.startswith("hair_style."):
            out[name] = entry
            continue
        style = name.split(".", 1)[1]
        if AM.hair_lengths(entry):
            out[name] = entry  # already migrated
            continue
        # Build the full grid set per length, then keep only the faces that
        # actually differ by length. The head silhouette is identical across all
        # four lengths, so nesting it four times would bloat the asset 5x for
        # nothing; the shared faces stay at the entry's top level.
        full: dict = {}
        for length in known:
            grid_set: dict = {}
            for layer in AM.LAYERS:
                faces: dict = {}
                faces_on_layer = set((entry.get(layer) or {}))
                faces_on_layer |= set(((masks.get(f"hair_length.{length}") or {}).get(layer) or {}))
                for face in sorted(faces_on_layer):
                    part, short = face.split(".", 1)
                    grid = AM.get_hair_mask(
                        {**masks, f"hair_style.{style}": entry}, style, length,
                        layer, part, short,
                    )
                    if grid is not None:
                        faces[face] = grid
                grid_set[layer] = faces
            full[length] = grid_set

        resolved = {k: v for k, v in entry.items() if k != AM.LENGTHS_KEY}
        per_length: dict = {}
        for length in known:
            grid_set: dict = {}
            for layer in AM.LAYERS:
                varying: dict = {}
                for face, grid in full[length][layer].items():
                    if any(full[o][layer].get(face) != grid for o in known):
                        varying[face] = grid
                if varying:
                    grid_set[layer] = varying
            per_length[length] = grid_set
        # Only faces that are IDENTICAL at every length belong at the top level.
        # Copying a per-length face up as well would store the same grid twice;
        # the per-length value wins on read, so it looked harmless while making
        # the asset disagree with the seeder and doubling the nape grid.
        for layer in AM.LAYERS:
            shared = dict(resolved.get(layer) or {})
            for face, grid in full[known[0]][layer].items():
                if face in shared:
                    continue
                if all(full[o][layer].get(face) == grid for o in known):
                    shared[face] = grid
            if shared:
                resolved[layer] = shared
        resolved[AM.LENGTHS_KEY] = per_length
        out[name] = resolved
    return out


def hair_length_diff(draft: dict, production: dict) -> dict[str, dict[str, object]]:
    """Which lengths of each hair_style key differ, plus any shared change.

    Applying a whole key replaces *every* length inside it, so a user who edited
    only `long_straight`'s medium would also overwrite its short/long/very_long
    (and any unrelated length that merely drifted). Reporting the diff per length
    lets the publish dialog offer the granularity the data actually has.

    A hair entry also has a **shared** level (the head silhouette, and any face the
    user painted without choosing "이 길이만"). A change there is not tied to one
    length, and reporting only ``lengths`` made those edits look like they had no
    per-length detail at all.

    Returns ``{key: {"changed": [...], "added": [...], "same": [...],
    "shared": [face, ...]}}`` for hair styles that differ; other keys are omitted.
    """
    from . import attribute_masks as AM

    out: dict[str, dict[str, object]] = {}
    for key, entry in draft.items():
        if not key.startswith("hair_style."):
            continue
        d_len = AM.hair_lengths(entry)
        if not d_len:
            continue
        prod_entry = production.get(key)
        p_len = AM.hair_lengths(prod_entry)
        changed, added, same = [], [], []
        for length in AM.ENUMS["hair_length"]:
            if length not in d_len:
                continue
            if length not in p_len:
                added.append(length)
            elif d_len[length] != p_len[length]:
                changed.append(length)
            else:
                same.append(length)
        # Faces stored outside `lengths`: the silhouette plus anything painted
        # without a length scope. Compare them too, or such edits are reported as
        # "changed" with no explanation in the dialog.
        shared: list[str] = []
        for layer in AM.LAYERS:
            mine = (entry.get(layer) or {})
            theirs = ((prod_entry or {}).get(layer) or {})
            for face in sorted(set(mine) | set(theirs)):
                if mine.get(face) != theirs.get(face):
                    shared.append(f"{layer}/{face}")
        if changed or added or shared:
            out[key] = {"changed": changed, "added": added, "same": same,
                        "shared": shared}
    return out


def scoped_entry(entry: dict, lengths: list[str]):
    """A hair_style entry carrying only ``lengths`` from ``entry``.

    Used to merge one length without touching its siblings: the other lengths are
    taken from production by the caller, so they cannot be overwritten by a draft
    that merely drifted.
    """
    from . import attribute_masks as AM

    per = AM.hair_lengths(entry)
    return {**{k: v for k, v in entry.items() if k != AM.LENGTHS_KEY},
            AM.LENGTHS_KEY: {L: per[L] for L in lengths if L in per}}


def is_all_zero(entry) -> bool:
    """True when a mask entry paints no cells at all."""
    if not isinstance(entry, dict):
        return True
    for grids in entry.values():
        if not isinstance(grids, dict):
            continue
        for grid in grids.values():
            for row in grid or ():
                if any(row):
                    return False
    return True


def is_empty_stub(entry, reference=None) -> bool:
    """True when a draft entry is a zero-filled placeholder, not a real edit.

    The standalone editor seeds every maskable value, so its draft holds entries
    for keys the user never touched: all-zero grids for *every* face. Those look
    "changed" against production and default to checked in the publish dialog,
    which silently wiped the hood.

    A deliberate clear (the user empties a mask production also defines) is not
    a stub: it keeps production's face set. A stub is empty *and* pads in faces
    production never had. Without a reference, "empty" is enough.
    """
    if not isinstance(entry, dict):
        return True
    if not isinstance(reference, dict):
        # Without production there is nothing to compare: only a wholly empty
        # entry is certainly a placeholder.
        return is_all_zero(entry)

    # A stub is "production's picture, plus zero-filled padding": the editor writes
    # every one of the 36 faces, so a key it seeded from production (hood, cap)
    # carries production's painted cells AND 30-odd faces of zeros. That is not an
    # edit, and reporting it as "changed" (and preselecting it) is how the hood got
    # wiped. Compare only the painted cells against production.
    padded_only = False
    for layer, grids in entry.items():
        if not isinstance(grids, dict):
            continue
        known = (reference.get(layer) or {}) if isinstance(reference.get(layer), dict) else {}
        for face, grid in grids.items():
            cells = sum(1 for row in (grid or []) for bit in row if bit)
            if not cells:
                if face not in known:
                    padded_only = True
                continue
            # A face with painted cells must match production exactly, else the
            # entry carries a real edit.
            if known.get(face) != grid:
                return False
        # Faces production paints but the draft omits are a real (clearing) edit.
        for face in known:
            if face not in grids:
                return False
    return padded_only


def stub_keys(draft: dict, production: dict) -> list[str]:
    """Keys whose draft entry is a placeholder rather than a real edit.

    A key absent from production is a stub only when it is entirely empty, since
    there is no reference to tell a deliberate blank from an untouched seed.
    """
    out = []
    for name, entry in draft.items():
        if is_empty_stub(entry, production.get(name)):
            out.append(name)
    return sorted(out)


def merge_masks(asset_path: str | Path, approval_path: str | Path,
                draft_path: str | Path, keys: list[str], *,
                backup_dir: str | Path, approved_by: str = "editor",
                drop_keys: list[str] | None = None,
                length_scopes: dict[str, list[str]] | None = None) -> dict:
    """Merge ``keys`` from the draft into the production asset.

    ``drop_keys`` removes entries that no longer exist (the hair-length key was
    absorbed into hair_style, so it has to disappear rather than linger as dead
    data the renderer ignores).

    ``length_scopes`` narrows a hair_style key to specific lengths: the draft's
    grids for those lengths are merged and every other length keeps production's
    value. Without it a whole-key merge replaces all four lengths, so editing one
    length silently republished the others.

    Returns a summary with the previous/next key counts, the backup path and the
    approval SHA. Raises ``ValueError`` for an invalid selection or asset.
    """
    drop_keys = list(drop_keys or [])
    overlap = sorted(set(drop_keys) & set(keys))
    if overlap:
        raise ValueError("key both merged and dropped: " + ", ".join(overlap[:5]))
    if not isinstance(keys, list) or not keys:
        raise ValueError("select at least one mask key")
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate mask key")
    asset_path = Path(asset_path)
    approval_path = Path(approval_path)
    draft = load_masks_file(draft_path)
    missing = [key for key in keys if key not in draft]
    if missing:
        raise ValueError("not in the draft: " + ", ".join(sorted(missing)[:5]))
    previous = {}
    if asset_path.is_file():
        previous = load_masks_file(asset_path)

    # Refuse to overwrite a real mask with an empty stub. The editor seeds every
    # maskable value, so the draft carries all-zero entries for keys the user
    # never touched; those look "changed" against production and default to
    # checked in the publish dialog, which silently wiped the hood.
    wiped = [key for key in keys
             if key in previous and not is_empty_stub(previous[key])
             and is_empty_stub(draft[key], previous[key])]
    if wiped:
        raise ValueError(
            "refusing to replace a populated mask with an empty stub: "
            + ", ".join(sorted(wiped)[:5]))

    merged = dict(previous)
    for key in keys:
        lengths = (length_scopes or {}).get(key)
        if lengths and key.startswith("hair_style."):
            # Splice only the chosen lengths over production's copy.
            base = merged.get(key) or previous.get(key) or {}
            per_prod = AM.hair_lengths(base)
            per_draft = AM.hair_lengths(draft[key])
            splice = {**{k: v for k, v in base.items() if k != AM.LENGTHS_KEY},
                      AM.LENGTHS_KEY: {**per_prod,
                                       **{L: per_draft[L] for L in lengths if L in per_draft}}}
            merged[key] = splice
        else:
            merged[key] = draft[key]
    dropped = sorted(k for k in drop_keys if k in merged)
    for key in drop_keys:
        merged.pop(key, None)
    payload = {
        "version": 1,
        "source": "mask_editor",
        "policy": AM.POLICY,
        "note": "Approved attribute-value shape masks (selected editor keys).",
        "masks": merged,
    }
    errors = AM.validate_asset(payload)
    if errors:
        raise ValueError("invalid mask asset: " + "; ".join(errors[:8]))

    backup_path = None
    if asset_path.is_file():
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = backup_dir / f"attribute_masks.{stamp}.json"
        shutil.copy2(asset_path, backup_path)

    asset_path.parent.mkdir(parents=True, exist_ok=True)
    asset_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sha = hashlib.sha256(asset_path.read_bytes()).hexdigest()
    artifact = str(asset_path.relative_to(ROOT)) if asset_path.is_relative_to(ROOT) else str(asset_path)
    record = {
        "approved": True,
        "approved_by": approved_by,
        "approved_at": datetime.date.today().isoformat(),
        "policy": AM.POLICY,
        "sha256": sha,
        "artifact": artifact,
    }
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    approval_path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    diff = diff_masks(draft, previous)
    return {
        "sha256": sha,
        "keys": sorted(keys),
        "added": [k for k in diff["added"] if k in keys],
        "changed": [k for k in diff["changed"] if k in keys],
        "previous_entries": len(previous),
        "entries": len(merged),
        "dropped": dropped,
        "backup": str(backup_path) if backup_path else None,
        "artifact": artifact,
        "approval": str(approval_path),
    }


# Paired parts whose faces the renderer draws from one grid. `canvas.put` flips
# `u` for the left part, so the two faces print the same picture only when the
# RIGHT grid is the horizontal mirror of the left one.
MIRROR_PARTS = {"r_arm": "l_arm", "r_leg": "l_leg"}
MIRROR_LAYERS = ("L1", "L2")


def asymmetric_faces(entry) -> list[str]:
    """Faces of a mask entry whose left/right grids would not mirror.

    A one-sided edit is legal in the asset but makes every render of that value
    fail `validate_image` (the mirror invariant), and the site then reports
    렌더 실패 for the whole photo. Publishing one is almost always a mistake: the
    editor paints the twin only when 좌우 미러 is on. Returns ``["L2/r_arm.left"]``
    style labels so the message points at a face.
    """
    if not isinstance(entry, dict):
        return []
    out = _asymmetric_layers(entry)
    # Hand-drawn shading renders on garments too (2026-12-04), so a one-sided
    # shade breaks the mirror check exactly like a one-sided mask cell.
    if AM.PAINT_KEY in entry:
        paint = AM.paint_layers(entry)
        out.extend(f"paint:{label}" for label in _asymmetric_layers(
            {layer: paint.get(layer) or {} for layer in MIRROR_LAYERS}))
    # A hair style keeps per-length grids under `lengths`, and a length renders
    # with its own faces over the shared ones. Checking the top level alone
    # missed a one-sided strand at a single length: ponytail/medium had hair on
    # r_arm only, and every ponytail + medium photo answered 렌더 실패
    # (2026-12-03). Labels carry the length: "medium:L1/r_arm.top".
    lengths = entry.get(AM.LENGTHS_KEY)
    if isinstance(lengths, dict):
        for length, per in sorted(lengths.items()):
            if not isinstance(per, dict):
                continue
            merged = {}
            for layer in MIRROR_LAYERS:
                shared = entry.get(layer) if isinstance(entry.get(layer), dict) else {}
                own = per.get(layer) if isinstance(per.get(layer), dict) else {}
                merged[layer] = {**shared, **own}
            out.extend(f"{length}:{label}" for label in _asymmetric_layers(merged)
                       if label not in out)
    return out


def _asymmetric_layers(entry: dict) -> list[str]:
    out: list[str] = []
    for layer in MIRROR_LAYERS:
        grids = entry.get(layer)
        if not isinstance(grids, dict):
            continue
        for right, left in MIRROR_PARTS.items():
            # Both sides count: a face present only on the left has no right
            # counterpart at all, which is the most lopsided case of all.
            sides = {k.split(".", 1)[1] for k in grids
                     if k.startswith(f"{right}.") or k.startswith(f"{left}.")}
            for face in sorted(sides):
                r_grid = grids.get(f"{right}.{face}")
                l_grid = grids.get(f"{left}.{face}")
                if r_grid is None and l_grid is None:
                    continue
                # Missing ("no constraint") beside all-zero ("clip all") paints
                # nothing on either limb - limb hair comes only from masks - so
                # the render is symmetric (long_wavy/very_long ships this pair).
                lone = l_grid if r_grid is None else (r_grid if l_grid is None else None)
                if lone is not None and not any(any(row) for row in lone):
                    continue
                r_grid = r_grid or []
                l_grid = l_grid or []
                want_rows = max(len(r_grid), len(l_grid))
                differs = False
                for v in range(want_rows):
                    r_row = r_grid[v] if v < len(r_grid) else []
                    l_row = l_grid[v] if v < len(l_grid) else []
                    want = list(reversed(l_row))
                    if list(r_row) != want:
                        differs = True
                        break
                if differs:
                    out.append(f"{layer}/{right}.{face}")
    return out
