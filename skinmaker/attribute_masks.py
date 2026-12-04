"""General attribute-value shape stencils (2026-11-02).

The mask editor edits binary occupancy for shape-defining attribute values:
``hood.up``, ``hood.down``, later ``headwear.cap``, ``hair_style.bob``, etc.
Colors/patterns/shadows remain in the render pipeline; a mask only decides
which cells of a part/layer/face are drawn for that value.

Asset shape::

    {"version": 1, "masks": {
        "hood.up": {"L1": {"head.front": [[0,1,...], ...]}, "L2": {...}},
        "hair_style.bob": {"L1": {"head.front": [...]}}
    }}

Extra keys (headwear, hair, body) are added by the editor. Values without a mask
keep the procedural renderer (fallback).

Policy (2026-11-04): the renderer uses the asset file as it is. The SHA-pinned
human approval in ``attribute_masks_approval.json`` is checked only by
``production_status`` for the release report; it does not gate rendering.
"""
from __future__ import annotations

import json
from pathlib import Path

from .attributes import ENUMS
from .format import TEXTURE_SIZE

ROOT = Path(__file__).resolve().parent.parent
ASSET_PATH = ROOT / "assets" / "attribute_masks.json"
APPROVAL_PATH = ROOT / "assets" / "attribute_masks_approval.json"
POLICY = "attribute-masks-2026-11-02"
LAYERS = ("L1", "L2")
# Hand-painted pixels live beside the layers, not inside them.
#
# The owner wanted to draw the actual art for a mask (a beanie's band, a cap's
# brim) instead of only carving its silhouette. Two decisions make that cheap and
# portable:
#
#   * A painted cell stores BRIGHTNESS only (an int percentage of the garment
#     colour), never an RGB triple. The colour comes from the photo's own sample
#     at render time, so one drawing works for every photo and every palette -
#     which is what the owner asked for ("tint follows the photo").
#   * Paint is a separate key so a mask stays a pure 0/1 grid: nothing that reads
#     the mask needs to learn a third value, and the "all-zero face clips
#     everything" rule keeps its meaning.
PAINT_KEY = "paint"
PAINT_SHADE = (round(0.55 * 100), round(1.0 * 100))  # clamped brightness range (%)
SHADE_MIN, SHADE_MAX = PAINT_SHADE


def load_asset(path: str | Path | None = None) -> dict:
    try:
        data = json.loads(Path(path or ASSET_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_masks(path: str | Path | None = None) -> dict:
    """Return ``{attribute.value: {L1/L2: {part.face: grid}}}``.

    Legacy hood assets (``{up:..., down:...}``) are converted to
    ``hood.up``/``hood.down`` for the migration path.
    """
    data = load_asset(path)
    masks = data.get("masks", data)
    if not isinstance(masks, dict):
        return {}
    if ("up" in masks or "down" in masks) and not any(k.startswith("hood.") for k in masks):
        masks = {f"hood.{k}": v for k, v in masks.items()}
    return masks


def _split_key(key: str) -> tuple[str, str] | None:
    if not isinstance(key, str) or "." not in key:
        return None
    attr, value = key.split(".", 1)
    if attr not in ENUMS or value not in ENUMS[attr]:
        return None
    return attr, value


SLIM_KEY = "slim"
# Reserved sub-key on a hair_style entry holding one grid set per hair length.
# ``{"lengths": {"long": {"L1": {...}}, ...}}``. See get_hair_mask.
LENGTHS_KEY = "lengths"


def resolve_model(masks: dict, model: str) -> dict:
    """Masks as one model should read them.

    An entry's ``"slim"`` sub-dict holds grids for the slim-only arm faces (3 px
    wide, not 4). For ``model == "slim"`` those grids replace the entry's
    classic ones; for classic the sub-dict is dropped. Per-length hair grids
    (``lengths``) are resolved the same way so slim hair keeps its shape.
    """
    if not masks:
        return masks
    out: dict = {}
    for name, entry in masks.items():
        if not isinstance(entry, dict) or SLIM_KEY not in entry:
            out[name] = entry
            continue
        resolved = {layer: dict(entry.get(layer) or {}) for layer in LAYERS}
        slim = entry.get(SLIM_KEY) or {}
        if model == "slim":
            for layer in LAYERS:
                for face, grid in (slim.get(layer) or {}).items():
                    resolved[layer][face] = grid
        if PAINT_KEY in entry:
            # Paint is model-independent artwork. This block used to be a stray copy
            # of validate_asset's check (referencing names that do not exist here),
            # so a slim entry with paint raised NameError and lost its drawing.
            resolved[PAINT_KEY] = entry[PAINT_KEY]
        if LENGTHS_KEY in entry:
            lengths: dict = {}
            for length, layers in hair_lengths(entry).items():
                base = {layer: dict((layers or {}).get(layer) or {}) for layer in LAYERS}
                if model == "slim":
                    slim_lengths = ((slim.get(LENGTHS_KEY) or {}).get(length) or {})
                    for layer in LAYERS:
                        for face, grid in (slim_lengths.get(layer) or {}).items():
                            base[layer][face] = grid
                lengths[length] = base
            resolved[LENGTHS_KEY] = lengths
        out[name] = resolved
    return out


# A full-colour artwork layer drawn in the pixel editor. It is NOT a classify
# attribute (it has no ENUM value and the VLM never predicts it), so it lives
# outside the `attr.value` namespace and is excluded from every mask lookup.
# Rendering applies it last: a hand-drawn pixel beats any mask-derived cell.
OVERLAY_KEY = "overlay"


def without_overlay(masks: dict | None) -> dict:
    """The masks minus the pixel editor's drawing (a shallow copy)."""
    return {k: v for k, v in (masks or {}).items() if k != OVERLAY_KEY}


def cleared_entry(entry):
    """The same entry with every grid all zero and no paint.

    An all-zero face clips the value everywhere, so a render with this entry shows
    what lies UNDER the value. The editor's 3D preview uses that render to show a
    mask erase at once, instead of waiting for the next server render.
    """
    if isinstance(entry, list):
        if entry and all(isinstance(row, list) for row in entry):
            return [[0] * len(row) for row in entry]
        return entry
    if not isinstance(entry, dict):
        return entry
    return {k: cleared_entry(v) for k, v in entry.items() if k != "paint"}


def validate_overlay(entry) -> list[str]:
    errors: list[str] = []
    if not isinstance(entry, dict):
        return ["overlay must be an object"]
    grid = entry.get("grid")
    if grid is not None:
        if not isinstance(grid, list) or len(grid) != TEXTURE_SIZE:
            errors.append(f"overlay.grid: must be {TEXTURE_SIZE} rows")
        else:
            for y, row in enumerate(grid):
                if not isinstance(row, list) or len(row) != TEXTURE_SIZE:
                    errors.append(f"overlay.grid[{y}]: must be {TEXTURE_SIZE} cells")
                    break
                for x, cell in enumerate(row):
                    if cell in (0, None):
                        continue
                    if (not isinstance(cell, list) or len(cell) != 4
                            or not all(isinstance(c, int) and 0 <= c <= 255 for c in cell)):
                        errors.append(f"overlay.grid[{y}][{x}]: expected null or [r,g,b,a]")
                        break
    return errors


def validate_asset(data: dict) -> list[str]:
    """Schema validation; the editor/approval script must reject on any error."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["asset must be an object"]
    masks = data.get("masks", data)
    if not isinstance(masks, dict):
        return ["masks must be an object"]
    # Copy before excluding: validate_asset must not mutate the caller's asset.
    overlay = masks[OVERLAY_KEY] if OVERLAY_KEY in masks else None
    if overlay is not None:
        errors.extend(validate_overlay(overlay))
        masks = {k: v for k, v in masks.items() if k != OVERLAY_KEY}

    def check_layers(prefix: str, layers: dict) -> None:
        for layer, face_map in layers.items():
            if layer not in LAYERS:
                errors.append(f"{prefix}: invalid layer {layer!r}")
                continue
            if not isinstance(face_map, dict):
                errors.append(f"{prefix}.{layer}: faces must be an object")
                continue
            for face, grid in face_map.items():
                if not isinstance(face, str) or "." not in face:
                    errors.append(f"{prefix}.{layer}: invalid face {face!r}")
                    continue
                if not isinstance(grid, list) or not grid:
                    errors.append(f"{prefix}.{layer}.{face}: grid must be a non-empty list")
                    continue
                for v, row in enumerate(grid):
                    if not isinstance(row, list) or not row:
                        errors.append(f"{prefix}.{layer}.{face}: row {v} must be a non-empty list")
                        continue
                    for u, bit in enumerate(row):
                        if bit not in (0, 1, True, False):
                            errors.append(f"{prefix}.{layer}.{face}[{v}][{u}]: expected 0/1")

    def check_paint(prefix: str, face_map: dict) -> None:
        for face, grid in face_map.items():
            if not isinstance(face, str) or "." not in face:
                errors.append(f"{prefix}: invalid face {face!r}")
                continue
            if not isinstance(grid, list) or not grid:
                errors.append(f"{prefix}.{face}: grid must be a non-empty list")
                continue
            for v, row in enumerate(grid):
                if not isinstance(row, list) or not row:
                    errors.append(f"{prefix}.{face}: row {v} must be a non-empty list")
                    continue
                for u, val in enumerate(row):
                    if isinstance(val, bool) or not isinstance(val, int):
                        errors.append(f"{prefix}.{face}[{v}][{u}]: expected an int brightness")
                    elif val and not (SHADE_MIN - 40 <= val <= SHADE_MAX + 140):
                        errors.append(f"{prefix}.{face}[{v}][{u}]: {val}% is out of range")

    for key, entry in masks.items():
        if _split_key(key) is None:
            errors.append(f"invalid key: {key!r}")
            continue
        if not isinstance(entry, dict):
            errors.append(f"{key}: layers must be an object")
            continue
        classic = {k: v for k, v in entry.items()
                   if k not in (SLIM_KEY, LENGTHS_KEY, PAINT_KEY)}
        check_layers(key, classic)
        if SLIM_KEY in entry:
            if not isinstance(entry[SLIM_KEY], dict):
                errors.append(f"{key}.slim: must be an object")
            else:
                check_layers(f"{key}.slim", entry[SLIM_KEY])
        if PAINT_KEY in entry:
            paint = entry[PAINT_KEY]
            if not isinstance(paint, dict):
                errors.append(f"{key}.paint: must be an object")
            elif _paint_is_layered(paint):
                for layer, face_map in paint.items():
                    if layer not in LAYERS:
                        errors.append(f"{key}.paint: invalid layer {layer!r}")
                    elif not isinstance(face_map, dict):
                        errors.append(f"{key}.paint.{layer}: faces must be an object")
                    else:
                        check_paint(f"{key}.paint.{layer}", face_map)
            else:
                check_paint(f"{key}.paint", paint)  # legacy flat form
        if LENGTHS_KEY in entry:
            if not key.startswith("hair_style."):
                errors.append(f"{key}.lengths: only hair_style entries may hold per-length grids")
            elif not isinstance(entry[LENGTHS_KEY], dict):
                errors.append(f"{key}.lengths: must be an object")
            else:
                allowed = ENUMS["hair_length"]
                for length, layers in entry[LENGTHS_KEY].items():
                    if length not in allowed:
                        errors.append(f"{key}.lengths: invalid length {length!r}")
                    elif not isinstance(layers, dict):
                        errors.append(f"{key}.lengths.{length}: layers must be an object")
                    else:
                        check_layers(f"{key}.lengths.{length}",
                                     {k: v for k, v in layers.items() if k != SLIM_KEY})
    return errors


def has_mask(masks: dict, key: str, value: str) -> bool:
    return f"{key}.{value}" in (masks or {})


def get_mask(masks: dict, key: str, value: str, layer: str, part: str, face: str):
    entry = (masks or {}).get(f"{key}.{value}") or {}
    return (entry.get(layer) or {}).get(f"{part}.{face}")


def _paint_is_layered(paint) -> bool:
    """True for the per-layer form ``{"L1": {face: grid}, "L2": {...}}``."""
    return isinstance(paint, dict) and bool(paint) and all(k in LAYERS for k in paint)


def paint_layers(entry) -> dict:
    """An entry's paint as ``{"L1": {face: grid}, "L2": {face: grid}}``.

    Paint used to be one grid per face shared by BOTH layers, so a shade drawn on
    L1 also showed (and rendered) on the L2 cell at the same spot, and vice versa
    (the cap's L2 brim picked up the L1 artwork). Each layer now owns its paint.

    The legacy flat form is migrated cell by cell to the layer whose mask is on
    there, preferring L1 when both are (painting switches the mask bit on in the
    layer that was painted, so that is the only evidence of where it was drawn).
    """
    if not isinstance(entry, dict):
        return {}
    paint = entry.get(PAINT_KEY)
    if not isinstance(paint, dict) or not paint:
        return {}
    if _paint_is_layered(paint):
        return {layer: dict(paint.get(layer) or {}) for layer in LAYERS if paint.get(layer)}

    def bit(layer: str, face: str, u: int, v: int) -> bool:
        grid = (entry.get(layer) or {}).get(face) or []
        return v < len(grid) and u < len(grid[v]) and bool(grid[v][u])

    out: dict = {}
    for face, grid in paint.items():
        if not isinstance(grid, list):
            continue
        split = {layer: [[0] * len(row) if isinstance(row, list) else [] for row in grid]
                 for layer in LAYERS}
        used = set()
        for v, row in enumerate(grid):
            if not isinstance(row, list):
                continue
            for u, val in enumerate(row):
                if not val:
                    continue
                layer = "L2" if (bit("L2", face, u, v) and not bit("L1", face, u, v)) else "L1"
                split[layer][v][u] = val
                used.add(layer)
        for layer in used:
            out.setdefault(layer, {})[face] = split[layer]
    return out


def get_paint(masks: dict, key: str, value: str, part: str, face: str, layer: str = "L1"):
    """Hand-painted brightness grid for one layer's face, or None.

    Values are brightness percentages (100 = the garment colour as-is); 0 is the
    "not painted" sentinel, because a fully black cell is indistinguishable from
    an empty one and the mask already owns "is this cell part of the garment".
    """
    entry = (masks or {}).get(f"{key}.{value}") or {}
    return paint_layers(entry).get(layer, {}).get(f"{part}.{face}")


def has_paint(masks: dict, key: str, value: str) -> bool:
    """True when the entry carries any painted cell on any layer."""
    entry = (masks or {}).get(f"{key}.{value}") or {}
    return any(val for faces in paint_layers(entry).values() for grid in faces.values()
               for row in grid for val in row)


def hair_lengths(entry) -> dict:
    """Per-length sub-grids of a ``hair_style.*`` entry, if it has any."""
    if not isinstance(entry, dict):
        return {}
    lengths = entry.get(LENGTHS_KEY)
    return lengths if isinstance(lengths, dict) else {}


def get_hair_mask(masks: dict, style: str, length: str, layer: str, part: str, face: str):
    """Hair grid for one style at one length.

    A style that owns per-length grids is the single source of truth: the hair
    model used to be ``AND(hair_style, hair_length)``, which made two keys fight
    over ``body.*`` and silently vetoed paint on either side. Lengths now live
    *inside* the style.

    Only faces that actually differ by length are stored under ``lengths``; the
    rest (the whole head silhouette) stays at the entry's top level. A per-length
    entry therefore overrides the top-level grid for that face, and a missing one
    falls back to it. Legacy assets without ``lengths`` still intersect with
    ``hair_length.*`` so an unmigrated file renders exactly as before.
    """
    entry = (masks or {}).get(f"hair_style.{style}")
    per_length = hair_lengths(entry).get(length)
    if isinstance(per_length, dict):
        grid = (per_length.get(layer) or {}).get(f"{part}.{face}")
        if grid is not None:
            return grid
        return (entry.get(layer) or {}).get(f"{part}.{face}")
    # Legacy path: AND the style grid with the separate length grid.
    style_grid = get_mask(masks, "hair_style", style, layer, part, face)
    length_grid = get_mask(masks, "hair_length", length, layer, part, face)
    return combine_grids(style_grid, length_grid)


def combine_grids(a, b):
    """Cell-wise AND that treats a missing side as "no constraint"."""
    if a is None:
        return b
    if b is None:
        return a
    h = min(len(a), len(b))
    w = min(len(a[0]), len(b[0]))
    return [[1 if a[v][u] and b[v][u] else 0 for u in range(w)] for v in range(h)]


def legacy_hood_masks(masks: dict) -> dict | None:
    """Adapt the general masks to the hood renderer's ``{up/down}`` shape."""
    out: dict = {}
    for kind in ("up", "down"):
        entry = (masks or {}).get(f"hood.{kind}")
        if entry:
            out[kind] = entry
    return out or None
