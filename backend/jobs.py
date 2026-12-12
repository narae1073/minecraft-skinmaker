"""Generated-skin jobs: what is needed to re-render a skin with per-skin mask edits.

A job is stored under backend/private/ (never mounted): the observed colours and
hair stencil, each candidate's attributes and noise seed, and the owner's cookie
hash. Edits are a per-job mask overlay applied on top of the production masks, so
they never touch the shared assets. The owner is identified by a per-browser
secret sent as an HttpOnly cookie; the job keeps only its SHA-256.
"""
from __future__ import annotations

import copy
import dataclasses
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from pathlib import Path

from skinmaker import attribute_masks as AM
from skinmaker import attribute_seeds as AS
from skinmaker import attributes as A
from skinmaker import colors as C
from skinmaker import job_codec as JC
from skinmaker import render as R

ROOT = Path(__file__).resolve().parent
PRIVATE_DIR = ROOT / "private"
JOBS_DIR = PRIVATE_DIR / "jobs"
OWNER_COOKIE = "skinmaker_owner"
# Per-skin headwear choices. The hat shapes are drafts (not in the production asset).
HEADWEAR_CHOICES = ("none", "cap", "beanie")
# Clothing a user may change in the per-skin editor without re-running the VLM.
# Only values whose render path is attribute-driven (no per-photo masks) belong
# here; hair styles need their seeded stencils and stay out of v1.
ATTRIBUTE_CHOICES = {
    "top_garment": A.ENUMS["top_garment"],
    "bottom_garment": A.ENUMS["bottom_garment"],
    "sleeve_len": A.ENUMS["sleeve_len"],
    "hair_style": A.ENUMS["hair_style"],
    "hair_length": A.ENUMS["hair_length"],
    "inner_top": A.ENUMS["inner_top"],
    "closure_type": A.ENUMS["closure_type"],
    "collar_type": A.ENUMS["collar_type"],
    "pocket_type": A.ENUMS["pocket_type"],
    "neckwear": A.ENUMS["neckwear"],
    "eyewear": A.ENUMS["eyewear"],
    "beard": A.ENUMS["beard"],
    "hood": A.ENUMS["hood"],
    "hood_fit": A.ENUMS["hood_fit"],
}
MAX_ATTRIBUTE_CHANGES = len(ATTRIBUTE_CHOICES) + 1  # every editable field + headwear
# Per-candidate mask saves kept for the editor's revision menu. Each entry is a
# diff against the baseline, so ten snapshots stay small.
OVERLAY_HISTORY_MAX = 10
OVERLAY_HISTORY_MAX_BYTES = 2 * 1024 * 1024
HAT_DRAFT_PATHS = {
    "cap": ROOT.parent / "assets" / "headwear_cap.draft.json",
    "beanie": ROOT.parent / "assets" / "headwear_beanie.draft.json",
}
HAT_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
OVERLAY_MAX_BYTES = 512 * 1024   # stored overlay (only differing entries)
EDITOR_BODY_MAX_BYTES = 4 * 1024 * 1024  # a full effective-mask payload from the editor
TOKEN_RE = re.compile(r"^[0-9a-f]{12}$")


def new_owner_secret() -> str:
    return secrets.token_urlsafe(24)


def owner_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def owner_secret_from_request(request) -> str | None:
    value = request.cookies.get(OWNER_COOKIE)
    return value or None


def is_owner(record: dict, request) -> bool:
    secret = owner_secret_from_request(request)
    if not secret or not record.get("owner_hash"):
        return False
    return hmac.compare_digest(owner_hash(secret), record["owner_hash"])


def valid_token(token: str) -> bool:
    return bool(TOKEN_RE.match(token or ""))


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def save_record(record: dict) -> None:
    _atomic_write_json(JOBS_DIR / f"{record['id']}.json", record)


def load_record(token: str) -> dict | None:
    if not valid_token(token):
        return None
    try:
        return json.loads((JOBS_DIR / f"{token}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def create_record(token: str, owner: str, observed: C.ObservedColors, candidates, *,
                  model: str, noise_level: float, degrade: tuple[str, ...]) -> dict:
    """Snapshot everything a candidate render needs. ``candidates`` are the
    skinmaker.candidates.Candidate objects from the generation run."""
    record = {
        "id": token,
        "owner_hash": owner,
        "model": model,
        "noise_level": noise_level,
        "degrade": list(degrade),
        "observed": JC.dump_dataclass(observed),
        "candidates": [
            {"index": c.index, "varied": c.varied, "seed": c.noise_seed,
             "attributes": JC.dump_dataclass(c.attributes)}
            for c in candidates
        ],
        "overlay": {},
        "revision": 0,
    }
    save_record(record)
    return record


def validate_overlay(masks) -> list[str]:
    return validate_masks(masks, OVERLAY_MAX_BYTES)


def validate_masks(masks, limit: int) -> list[str]:
    """Mask entries must be known mask keys with well-formed 0/1 grids."""
    if not isinstance(masks, dict):
        return ["masks must be an object"]
    if len(json.dumps(masks)) > limit:
        return ["masks too large"]
    errors = AM.validate_asset({"masks": masks})
    for key in masks:
        # The pixel editor's drawing layer is not a kind.value key; validate_asset
        # checks it. Rejecting it here made every drawn pixel fail the save and
        # the preview with "unknown mask key: 'overlay'" (2026-12-03).
        if key == AM.OVERLAY_KEY:
            continue
        if AM._split_key(key) is None:
            errors.append(f"unknown mask key: {key!r}")
    return errors


def candidate(record: dict, index: int) -> dict | None:
    for c in record["candidates"]:
        if c["index"] == index:
            return c
    return None


def candidate_attributes(record: dict, index: int) -> A.Attributes:
    """The candidate's attributes with this skin's own choices applied (e.g. headwear)."""
    cand = candidate(record, index)
    if cand is None:
        raise KeyError(index)
    attrs = JC.load_dataclass(cand["attributes"], A.Attributes)
    overrides = record.get("attr_overrides") or {}
    if not overrides:
        return attrs
    values = dict(attrs.values)
    values.update(overrides)
    return dataclasses.replace(attrs, values=values)


def photo_attributes(record: dict, index: int) -> A.Attributes:
    """The candidate's photo-derived attributes, ignoring this skin's overrides."""
    cand = candidate(record, index)
    if cand is None:
        raise KeyError(index)
    return JC.load_dataclass(cand["attributes"], A.Attributes)


def hat_draft_entry(value: str) -> dict:
    """A hat draft as a mask entry (L1 head faces)."""
    key = f"headwear.{value}"
    return json.loads(HAT_DRAFT_PATHS[value].read_text(encoding="utf-8"))["masks"][key]


def _paints_any(entry) -> bool:
    if not isinstance(entry, dict):
        return False
    return any(bit for layer in AM.LAYERS for grid in (entry.get(layer) or {}).values()
               for row in grid or () for bit in row)


def hat_entry(value: str) -> dict:
    """The hat a skin starts from: the PUBLISHED mask, falling back to the draft.

    The user editor used to copy ``assets/headwear_*.draft.json`` into the overlay,
    so a hat the owner redrew and published in the developer editor (cap on L1,
    beanie on L2, with paint) never reached a user who picked that hat.
    """
    production = AM.load_masks().get(f"headwear.{value}")
    if _paints_any(production):
        return production
    return hat_draft_entry(value)


def _upgrade_untouched_hat_drafts(overlay: dict) -> dict:
    """Swap an overlay hat that is still the untouched legacy draft for the published hat.

    Records made before ``hat_entry`` carry the draft verbatim. A user edit makes
    the entry differ from the draft, so only never-edited hats are replaced.
    """
    out = overlay
    for value in HAT_DRAFT_PATHS:
        name = f"headwear.{value}"
        entry = overlay.get(name)
        if entry is None:
            continue
        try:
            untouched = _normalized(entry) == _normalized(hat_draft_entry(value))
        except (OSError, KeyError, ValueError):
            continue
        if untouched:
            if out is overlay:
                out = dict(overlay)
            out[name] = _normalized(hat_entry(value))
    return out


def set_headwear(record: dict, value: str, color: str | None = None) -> dict:
    """Change this skin's headwear and, for a hat, its colour. Choosing a hat puts its
    draft into this skin's overlay (unless the user already has a mask for it)."""
    return set_attributes(record, {"headwear": value}, hat_color=color)


def set_attributes(record: dict, changes: dict, hat_color: str | None = None) -> dict:
    """Merge clothing/headwear choices into this skin's overrides.

    Only ``ATTRIBUTE_CHOICES`` and ``headwear`` are accepted, so a client cannot
    inject arbitrary renderer fields. Other overrides are kept (changing the top
    must not reset a chosen hat). Raising ``ValueError`` carries the bad key.
    """
    if not isinstance(changes, dict):
        raise ValueError("attributes")
    if len(changes) > MAX_ATTRIBUTE_CHANGES:
        raise ValueError("too many attributes")
    for name, value in changes.items():
        if name == "headwear":
            if value not in HEADWEAR_CHOICES:
                raise ValueError(name)
            continue
        choices = ATTRIBUTE_CHOICES.get(name)
        if choices is None or value not in choices:
            raise ValueError(name)
    if hat_color is not None and not HAT_COLOR_RE.match(hat_color):
        raise ValueError("hat_color")

    overrides = dict(record.get("attr_overrides") or {})
    overrides.update(changes)
    record["attr_overrides"] = {k: v for k, v in overrides.items() if v is not None}
    if hat_color is not None:
        record["hat_color"] = hat_color.lower()
    headwear = overrides.get("headwear")
    if headwear in HAT_DRAFT_PATHS:
        overlay = _upgrade_untouched_hat_drafts(dict(record.get("overlay", {})))
        overlay.setdefault(f"headwear.{headwear}", _normalized(hat_entry(headwear)))
        record["overlay"] = overlay
    return record


def reset_attributes(record: dict, keys: list[str] | None = None) -> dict:
    """Drop per-skin attribute choices (headwear draft masks stay editable).

    ``keys`` resets only those attributes; without it, every choice is cleared.
    Resetting headwear also drops the per-skin hat colour."""
    if keys is None:
        record.pop("attr_overrides", None)
        record.pop("hat_color", None)
        return record
    overrides = dict(record.get("attr_overrides") or {})
    for key in keys:
        if key != "headwear" and key not in ATTRIBUTE_CHOICES:
            raise ValueError(key)
        overrides.pop(key, None)
    if "headwear" in keys:
        record.pop("hat_color", None)
    record["attr_overrides"] = {k: v for k, v in overrides.items() if v is not None}
    return record


def render_candidate(record: dict, index: int, overlay: dict | None = None, *,
                     include_flat: bool = True, model: str | None = None):
    """Render one candidate with the job's overlay on top of the production masks.

    ``model`` overrides the job's body type (classic / slim) for this render only.
    The editor offers the switch so a user can see the same skin on either body;
    the stored record stays authoritative for everything else.

    Returns (image, flat_image, problems)."""
    cand = candidate(record, index)
    if cand is None:
        raise KeyError(index)
    observed = JC.load_dataclass(record["observed"], C.ObservedColors)
    attrs = candidate_attributes(record, index)
    masks = dict(AM.load_masks())
    masks.update(effective_overlay(record, index) if overlay is None else overlay)
    degrade = tuple(record.get("degrade") or ())
    # A skin whose headwear was chosen by the user draws the hat over the hair.
    # Clothing overrides must not change that ordering.
    headwear = (record.get("attr_overrides") or {}).get("headwear")
    hat_on_top = headwear in HAT_DRAFT_PATHS
    common = dict(noise_seed=cand["seed"], noise_level=record["noise_level"], mask_override=masks,
                  hat_on_top=hat_on_top, hat_color=record.get("hat_color"))
    body = model or record["model"]
    canvas = R.render(observed, attrs, degrade, body, **common)
    from skinmaker.validate import validate_image
    # A user's mask edit is authoritative, including a deliberately asymmetric
    # one (one arm painted, the other not). Mirroring is no longer forced, so the
    # user-edited render must not be rejected for it; the game-safe invariants
    # (size, alpha, bleed) still apply.
    if not include_flat:
        problems = [str(p) for p in validate_image(canvas.image, body, require_mirror=False)]
        return canvas.image, None, problems
    flat = R.render(observed, attrs, degrade, body, shoe_two_tone=False, **common)
    problems = [str(p) for img in (canvas.image, flat.image)
                for p in validate_image(img, body, require_mirror=False)]
    return canvas.image, flat.image, problems


# ---- per-skin editor -----------------------------------------------------------

# Body types the editor can switch between. Mirrors backend.app.SKIN_MODELS;
# defined here because app imports jobs, not the other way round.
SKIN_MODELS = ("classic", "slim")

_BASELINE_CACHE: dict[tuple[str, int], dict] = {}
_BASELINE_CACHE_MAX = 64


def seed_context(record: dict, index: int) -> AS.SeedContext:
    """Seeds for this job and candidate: the job's own observed colours and photo attributes."""
    cand = candidate(record, index)
    if cand is None:
        raise KeyError(index)
    observed = JC.load_dataclass(record["observed"], C.ObservedColors)
    attrs = photo_attributes(record, index)
    base = dict(attrs.values, hair_bbox=attrs.hair_bbox, hood="none")
    return AS.SeedContext(observed=observed, base=base)


def _normalized(entry: dict) -> dict:
    """Canonicalise a mask entry without inventing faces.

    A missing face means "no constraint", while an all-zero grid means "clip
    all" — padding with zeros would make every hair entry look edited. Hair
    styles carry per-length grids, so they need the nesting-aware normaliser;
    using the flat one dropped ``lengths`` and reported all eight styles as
    changed on every request.
    """
    if isinstance(entry, dict) and AM.LENGTHS_KEY in entry:
        return AS._normalize_hair_style(entry)
    return AS._normalize_key(entry, fill_missing=False)


def baseline_masks(record: dict, index: int) -> dict:
    """What the editor starts from for this job: production entries where they exist,
    else the job's procedural seed. Cached per (job, candidate)."""
    key = (record["id"], index)
    if key in _BASELINE_CACHE:
        return _BASELINE_CACHE[key]
    with AS.using(seed_context(record, index)):
        seeds = AS.seed_masks()
    production = AM.load_masks()
    merged = {}
    for name, seeded in seeds.items():
        merged[name] = _normalized(production[name]) if name in production else seeded
    if len(_BASELINE_CACHE) >= _BASELINE_CACHE_MAX:
        _BASELINE_CACHE.clear()
    _BASELINE_CACHE[key] = merged
    return merged


def candidate_indices(record: dict) -> list[int]:
    return [c["index"] for c in record.get("candidates") or []]


def effective_overlay(record: dict, index: int) -> dict:
    """Shared overlay (hat drafts, legacy edits) plus this candidate's own edits."""
    shared = _upgrade_untouched_hat_drafts(record.get("overlay") or {})
    own = (record.get("overlays") or {}).get(str(index)) or {}
    if not shared:
        return dict(own)
    out = dict(shared)
    out.update(own)
    return out


def effective_masks(record: dict, index: int) -> dict:
    """Baseline with this job's overlay on top: what the editor shows and renders."""
    base = baseline_masks(record, index)
    out = dict(base)
    for name, entry in effective_overlay(record, index).items():
        # The drawing layer is not a mask entry; normalising it erased it.
        out[name] = entry if name == AM.OVERLAY_KEY else _normalized(entry)
    return out


def overlay_history(record: dict, index: int) -> list[dict]:
    """Saved revisions for one candidate, newest first (metadata only)."""
    entries = (record.get("overlay_history") or {}).get(str(index)) or []
    return [{"revision": e["revision"], "saved_at": e.get("saved_at", ""),
             "changed": len(e.get("overlay") or {})}
            for e in reversed(entries)]


def save_candidate_overlay(record: dict, index: int, overlay: dict) -> int:
    """Store one candidate's overlay, bump the revision and keep a history entry."""
    overlays = dict(record.get("overlays") or {})
    overlays[str(index)] = overlay
    record["overlays"] = overlays
    revision = int(record.get("revision", 0)) + 1
    record["revision"] = revision
    history = dict(record.get("overlay_history") or {})
    entries = list(history.get(str(index)) or [])
    entries.append({
        "revision": revision,
        "overlay": overlay,
        "saved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    })
    del entries[:-OVERLAY_HISTORY_MAX]
    while len(entries) > 1 and len(json.dumps(entries)) > OVERLAY_HISTORY_MAX_BYTES:
        entries.pop(0)
    history[str(index)] = entries
    record["overlay_history"] = history
    return revision


def restore_candidate_overlay(record: dict, index: int, revision: int) -> int:
    """Restore a saved candidate overlay as a new revision (keeps the old history)."""
    entries = (record.get("overlay_history") or {}).get(str(index)) or []
    for entry in entries:
        if int(entry.get("revision", -1)) == int(revision):
            return save_candidate_overlay(record, index, dict(entry.get("overlay") or {}))
    raise KeyError(revision)


def override_names(record: dict, index: int) -> list[str]:
    """Masks in this candidate that differ from its baseline (shared or own)."""
    overlay = effective_overlay(record, index)
    if not overlay:
        return []
    base = baseline_masks(record, index)
    return sorted(name for name, entry in overlay.items()
                  if name not in base or _normalized(entry) != base[name])


def diff_against_baseline(masks: dict, record: dict, index: int) -> dict:
    """Store only the entries the user changed; unchanged entries stay procedural."""
    base = baseline_masks(record, index)
    changed = {}
    for name, entry in masks.items():
        if name == AM.OVERLAY_KEY:
            # The pixel editor's drawing: a 64x64 RGBA grid, not a mask entry.
            # The mask normaliser would turn it into an empty {L1, L2}. Keep it
            # only when something is drawn.
            grid = entry.get("grid") if isinstance(entry, dict) else None
            if isinstance(grid, list) and any(c for row in grid if isinstance(row, list) for c in row):
                changed[name] = {"grid": grid}
            continue
        norm = _normalized(entry)
        if name not in base or norm != base[name]:
            changed[name] = norm
    return changed


def _photo_colors(record: dict) -> dict:
    """top/bottom/hair/skin RGB lists as the renderer resolves them."""
    try:
        observed = JC.load_dataclass(record["observed"], C.ObservedColors)
        colors = R.resolve_colors(observed)
    except Exception:  # noqa: BLE001 - a preview aid must never break the editor
        return {}
    return {name: list(colors[name][:3]) for name in ("top", "bottom", "hair", "skin") if colors.get(name)}


def editor_payload(record: dict, index: int) -> dict:
    cand = candidate(record, index)
    attrs = candidate_attributes(record, index)
    from skinmaker.format import get_layout
    layout = get_layout("classic")
    return {
        "parts": list(AS.PARTS), "part_faces": {p: list(f) for p, f in AS.PART_FACES.items()},
        "faces": AS.FACES, "dims": {k: list(v) for k, v in AS.DIMS.items()}, "layers": AS.LAYERS,
        "enums": {name: list(A.ENUMS[name]) for name in A.FIELD_ORDER},
        "defaults": dict(attrs.values), "combo": {name: attrs.get(name) for name in A.FIELD_ORDER},
        "photo_combo": {name: photo_attributes(record, index).get(name) for name in A.FIELD_ORDER},
        "attribute_overrides": dict(record.get("attr_overrides") or {}),
        # Every body type the editor can switch to, plus the one this skin was
        # generated with. `models` used to be [record["model"]] alone, so the
        # classic/slim switch had nothing to offer.
        "models": list(SKIN_MODELS),
        "model": record["model"],
        "atlas": {"size": 64, "rects": _rects(layout)},
        "slim": {"sub_faces": sorted(AS.SLIM_FACES),
                 "dims": {f: list(d) for f, d in AS.SLIM_FACES.items()},
                 "atlas": {"size": 64, "rects": AS._slim_rects()}},
        "maskable": AS.MASKABLE,
        "masks": effective_masks(record, index),
        "candidate": {"index": index, "varied": cand["varied"]},
        "candidates": candidate_indices(record),
        "index": index,
        "override_names": override_names(record, index),
        "history": overlay_history(record, index),
        # The garment colours the render uses, for the shading's 실제 색 미리보기
        # (it stayed greyscale in the job editor: only the dev editor sent them).
        "photo_colors": _photo_colors(record),
        "hat_color": record.get("hat_color"),
        "revision": record["revision"],
    }


def _rects(layout) -> dict:
    rects = {}
    for layer, idx in (("L1", 0), ("L2", 1)):
        rects[layer] = {}
        for face in AS.FACES:
            part, short = face.split(".", 1)
            rects[layer][face] = list(layout.face(part, short, idx).rect)
    return rects


def variant_images(record: dict, index: int, key: str, masks: dict | None = None,
                   model: str | None = None, patch: dict | None = None) -> list[dict]:
    """Render this candidate once per value of ``key``, nothing saved.

    Feeds the 3D viewer's style-switch thumbnails. Each value goes through
    ``set_attributes`` on a COPY of the record, so a hat brings its mask exactly
    as choosing it would. ``masks`` (the editor's unsaved state) is applied the
    same way ``preview_png`` applies it. Returns ``[{value, image, parts}]``.
    """
    from skinmaker import variants as V
    from skinmaker.format import get_layout

    # No editor state: start from the saved overlay, so the drawing can be
    # removed from it as well (None made render_candidate use it whole).
    base_overlay = (dict(effective_overlay(record, index)) if masks is None
                    else diff_against_baseline(masks, record, index))
    if masks is None and patch:
        # Only the entries edited since the last save (a few KB instead of the
        # ~560 KB full state on every thumbnail request), applied over the saved
        # overlay exactly as a save would store them.
        base = baseline_masks(record, index)
        for name, entry in patch.items():
            if name == AM.OVERLAY_KEY:
                continue
            norm = _normalized(entry)
            if name in base and norm == base[name]:
                base_overlay.pop(name, None)
            else:
                base_overlay[name] = norm
    # Style thumbnails show the STYLE, so the pixel editor's drawing is left out
    # (owner request, 2026-12-04): stamped last, it sat on every hair/hat
    # thumbnail and punched holes in the garment-only ones (they are diffed
    # against a bare render that carries the same pixels). Mask edits stay.
    base_overlay.pop(AM.OVERLAY_KEY, None)

    def one(value):
        rec = copy.deepcopy(record)
        set_attributes(rec, {key: value})
        if V.bare_bottom(key, value):
            rec["observed"] = dict(rec["observed"], lower_body_clothed=False, lower_body_bare=True)
        overlay = dict(base_overlay)
        hat = f"headwear.{value}" if key == "headwear" else None
        if hat and hat not in overlay:
            entry = effective_overlay(rec, index).get(hat)
            if entry is not None:
                overlay[hat] = entry
        image, _flat, _problems = render_candidate(rec, index, overlay, include_flat=False, model=model)
        return image

    return V.render_variants(key, one, get_layout(model or record["model"]))


def preview_layers(record: dict, index: int, masks: dict, model: str | None = None,
                   target: str | None = None) -> tuple[dict[str, bytes], list[str]]:
    """The editor preview, split so the 3D view can show an erase at once.

    * ``skin``: the render Save + render would produce (what ``preview_png`` gives);
    * ``base``: the same render WITHOUT the pixel editor's drawing, which the
      editor stamps itself (erasing a drawn pixel then shows what is under it);
    * ``under`` (only with ``target``, a ``key.value`` mask name): the render with
      that mask cleared, so erasing one of its cells can show what is under it.

    The drawing goes on last in the renderer too, so ``skin`` is ``base`` with the
    drawing stamped on: one render, not two.
    """
    import io
    overlay = diff_against_baseline(masks, record, index)
    image, _flat, _ = render_candidate(record, index, AM.without_overlay(overlay),
                                       include_flat=False, model=model)
    final = image.copy()
    R.stamp_overlay(final, overlay)
    from skinmaker.validate import validate_image
    problems = [str(p) for p in validate_image(final, model or record["model"], require_mirror=False)]
    images = {"skin": final, "base": image}
    entry = masks.get(target) if target and target != AM.OVERLAY_KEY else None
    if isinstance(entry, dict):
        cleared = AM.without_overlay(overlay)
        cleared[target] = AM.cleared_entry(_normalized(entry))
        images["under"], _f, _p = render_candidate(record, index, cleared, include_flat=False, model=model)
    out = {}
    for name, img in images.items():
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        out[name] = buf.getvalue()
    return out, problems


def preview_png(record: dict, index: int, masks: dict | None = None,
                model: str | None = None) -> tuple[bytes, list[str]]:
    """Preview = the render that Save + render would produce: the editor's full masks
    are converted to the overlay they differ by, then rendered the same way. When
    ``masks`` is omitted, uses the candidate's saved overlay directly. PNG bytes,
    nothing written."""
    import io
    overlay = None if masks is None else diff_against_baseline(masks, record, index)
    image, _flat, problems = render_candidate(record, index, overlay, include_flat=False,
                                             model=model)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue(), problems


# ---- the site's skin editor (/edit/{id}, 2026-12-12) -----------------------------
# The outfit editor edits photo skins too: the skin rendered WITHOUT the drawing
# is its background, and the drawing is the job's `overlay` grid (the same layer
# the old pixel editor wrote, stamped last by the renderer). Mask entries are
# left alone; the old editor still reads and writes them at ?legacy=1.

STYLE_KEYS = ("hair_style", "hair_length", "headwear", "hood", "top_garment",
              "bottom_garment", "neckwear", "eyewear")


def candidate_model(record: dict, index: int) -> str:
    """The body type this candidate's drawing is laid out for."""
    chosen = (record.get("candidate_models") or {}).get(str(index))
    return chosen if chosen in SKIN_MODELS else record["model"]


def drawing_grid(record: dict, index: int) -> list | None:
    entry = effective_overlay(record, index).get(AM.OVERLAY_KEY)
    grid = entry.get("grid") if isinstance(entry, dict) else None
    if isinstance(grid, list) and any(c for row in grid if isinstance(row, list) for c in row):
        return grid
    return None


def drawing_payload(record: dict, index: int, model: str | None = None) -> dict:
    """What the skin editor needs: the render without the drawing, the drawing,
    and the attributes its style cards switch between."""
    import base64
    import io
    from skinmaker import variants as V
    body = model if model in SKIN_MODELS else candidate_model(record, index)
    image, _flat, problems = render_candidate(
        record, index, AM.without_overlay(effective_overlay(record, index)),
        include_flat=False, model=body)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    attrs = candidate_attributes(record, index)
    photo = photo_attributes(record, index)
    enums = {key: list(V.values_for(key)) if key in V.VARIANT_KEYS else list(A.ENUMS[key])
             for key in STYLE_KEYS}
    return {
        "index": index,
        "candidates": candidate_indices(record),
        "model": body,
        "saved_model": candidate_model(record, index),
        "base": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
        "grid": drawing_grid(record, index),
        "attributes": {key: attrs.get(key) for key in STYLE_KEYS},
        "photo": {key: photo.get(key) for key in STYLE_KEYS},
        "enums": enums,
        "overrides": dict(record.get("attr_overrides") or {}),
        "hat_color": record.get("hat_color"),
        "revision": int(record.get("revision", 0)),
        "problems": problems,
    }


def save_drawing(record: dict, index: int, grid: list | None, model: str | None = None) -> int:
    """Store the editor's drawing in this candidate's own overlay (mask entries
    are kept) and the body type it is laid out for. Returns the new revision."""
    own = dict((record.get("overlays") or {}).get(str(index)) or {})
    drawn = isinstance(grid, list) and any(c for row in grid if isinstance(row, list) for c in row)
    if drawn:
        own[AM.OVERLAY_KEY] = {"grid": grid}
    elif AM.OVERLAY_KEY in (record.get("overlay") or {}):
        # A legacy drawing in the shared overlay would show through: blank it.
        own[AM.OVERLAY_KEY] = {"grid": []}
    else:
        own.pop(AM.OVERLAY_KEY, None)
    if model in SKIN_MODELS:
        models = dict(record.get("candidate_models") or {})
        models[str(index)] = model
        record["candidate_models"] = models
    return save_candidate_overlay(record, index, own)
