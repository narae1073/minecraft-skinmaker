"""General attribute-mask editor: paint shape stencils for attribute values.

Shape-only (no colour picker). Parts: head, body, both arms, both legs.
Each mask is ``{attribute.value: {L1/L2: {part.face: grid}}}``; the production
renderer reads the same asset; colours/patterns stay in the pipeline.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi import File, FastAPI, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from skinmaker import attribute_masks as AM  # noqa: E402
from skinmaker import attributes as A  # noqa: E402
from skinmaker import colors as C, parsing as P, quality as QU  # noqa: E402
from skinmaker import mask_publish as MP  # noqa: E402
from skinmaker import production_qa as Q, render as R  # noqa: E402
from skinmaker.canvas import SkinCanvas  # noqa: E402
from skinmaker.format import get_layout  # noqa: E402

# Same .env handling as the backend: the photo classification needs the VLM key.
from backend.app import load_env_file  # noqa: E402
load_env_file()

OUT = REPO / "out" / "mask_editor"
OUT.mkdir(parents=True, exist_ok=True)
# Publish targets are overridable for tests; production promotion is opt-in.
MASK_ASSET = Path(os.environ.get("SKINMAKER_MASKS_ASSET", str(AM.ASSET_PATH)))
MASK_APPROVAL = Path(os.environ.get("SKINMAKER_MASKS_APPROVAL", str(AM.APPROVAL_PATH)))
PUBLISH_ENV = "SKINMAKER_EDITOR_ALLOW_PUBLISH"


def publish_enabled() -> bool:
    return os.environ.get(PUBLISH_ENV) == "1"
from skinmaker import attribute_seeds as AS  # noqa: E402
from skinmaker.attribute_seeds import (  # noqa: E402,F401
    COMBO_ENUMS, COMBO_KEYS, DEFAULT_COMBO, DIMS, FACES, LAYERS, LAYOUT, LENGTH_STYLE, MASKABLE,
    PARTS, PART_FACES, SLIM_FACES, SLIM_LAYOUT, _blank, _normalize_key, _refill_top_body,
    _slim_rects, _zero_body_back_hair, _normalize_hair_style, SCHEMA, _COMBO_BASE)


def _photo_base() -> dict:
    """Base attribute values for seeds: the photo's classification when loaded, else the fixture."""
    attrs = _PHOTO["attrs"]
    if attrs is not None:
        return dict(attrs.values, hair_bbox=attrs.hair_bbox, hood="none")
    return AS.fixture_context().base


def _seed_base(hood: str = "none") -> dict:
    base = _photo_base()
    base["hood"] = hood
    return base


def _in_seed_context(fn, *args):
    with AS.using(AS.SeedContext(observed=_observed(), base=_photo_base())):
        return fn(*args)


def _seed_for(key: str, value: str) -> dict:
    return _in_seed_context(AS.seed_for, key, value)


def _seed_hair(key: str, value: str) -> dict:
    return _in_seed_context(AS.seed_hair, key, value)


def _seed_sleeve(key: str, value: str) -> dict:
    return _in_seed_context(AS._seed_sleeve, key, value)


def _seed_bottom(value: str) -> dict:
    return _in_seed_context(AS._seed_bottom, value)


def _seed_structure(key: str, value: str) -> dict:
    return _in_seed_context(AS._seed_structure, key, value)


def _seed_inner(value: str) -> dict:
    return _in_seed_context(AS._seed_inner, value)


def _seed_top(value: str) -> dict:
    return _in_seed_context(AS._seed_top, value)


def _seed_masks() -> dict:
    return _in_seed_context(AS.seed_masks)


def _finalize_seed(key: str, value: str, src: dict) -> dict:
    return AS.finalize_seed(key, value, src)


app = FastAPI(title="skinmaker attribute mask editor")

# One uploaded photo drives the seeds and the preview. Without one, the
# fixture observation is used. Single-user local tool: process-wide state.
_PHOTO: dict = {"observed": None, "name": None, "info": None, "attrs": None}
MAX_PHOTO_BYTES = 15 * 1024 * 1024


def _observed():
    return _PHOTO["observed"] or Q._observed()


def _classify_photo(photo):
    """Run the production VLM classification on the photo. Returns (result, transport name)."""
    import os
    from skinmaker.classify import classify
    from skinmaker.vlm import get_transport
    name = os.environ.get("SKINMAKER_TRANSPORT", "gemini")
    timeout = float(os.environ.get("SKINMAKER_VLM_TIMEOUT", "10"))
    transport = get_transport(name, model=os.environ.get("SKINMAKER_MODEL"), timeout=timeout)
    return classify(photo, transport), name


def _photo_info(name: str, observed) -> dict:
    return {"name": name, "skin": observed.skin.hex, "hair": observed.hair.hex,
            "top": observed.top.hex, "bottom": observed.bottom.hex,
            "hair_stencil": observed.hair_stencil is not None}


@app.get("/api/photo")
def photo_info():
    return JSONResponse(_PHOTO["info"], headers={"Cache-Control": "no-store"})


@app.delete("/api/photo")
def photo_clear():
    _PHOTO.update(observed=None, name=None, info=None, attrs=None)
    return JSONResponse({"ok": True})


@app.post("/api/photo")
def photo_upload(file: UploadFile = File(...)):
    """Observe a photo (colours, hair silhouette) for the editor's seeds and preview."""
    import io
    from PIL import Image
    raw = file.file.read(MAX_PHOTO_BYTES + 1)
    if not raw or len(raw) > MAX_PHOTO_BYTES:
        return JSONResponse({"error": "bad_size"}, status_code=413)
    try:
        fmt = Image.open(io.BytesIO(raw)).format
    except Exception:
        return JSONResponse({"error": "not_an_image"}, status_code=400)
    suffix = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(fmt)
    if suffix is None:
        return JSONResponse({"error": "unsupported_format"}, status_code=400)
    # The photo is only needed while it is observed: write it to a private temp
    # file, read it, delete it. Nothing under out/ (which /out serves) keeps the
    # original; only the derived colours and attributes are held in memory.
    import os
    import tempfile
    fd, tmp_name = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        photo = QU.inspect(tmp_name)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    if photo.face is None:
        return JSONResponse({"error": "no_face"}, status_code=422)
    try:
        result, transport_name = _classify_photo(photo)
    except Exception as exc:
        return JSONResponse({"error": "classify_failed", "detail": type(exc).__name__}, status_code=502)
    if not result.ok:
        status = 503 if result.error_kind == "transport" else 502
        return JSONResponse({"error": "classify_failed", "detail": result.error}, status_code=status)
    try:
        seg = P.bottom_mask(photo.image) if P.parsing_on() else None
    except Exception:
        # No parser model on this host: colours only, no hair silhouette from the photo.
        seg = None
    observed = C.extract(photo, hair_bbox=result.hair_bbox_px, seg=seg, hair_overlay=True)
    name = Path(file.filename or "photo").name
    info = dict(_photo_info(name, observed), attributes_source=transport_name,
                attributes={field: result.attributes.get(field) for field in A.FIELD_ORDER})
    _PHOTO.update(observed=observed, name=name, info=info, attrs=result.attributes)
    return JSONResponse(info, headers={"Cache-Control": "no-store"})


TOKEN_ENV = "SKINMAKER_EDITOR_TOKEN"
TOKEN_COOKIE = "editor_token"
GATED_PREFIXES = ("/api/", "/out/")


def _token_ok(request: Request, token: str) -> bool:
    import hmac
    sent = request.headers.get("x-editor-token") or request.cookies.get(TOKEN_COOKIE) or ""
    return hmac.compare_digest(sent.encode(), token.encode())


@app.middleware("http")
async def require_token(request: Request, call_next):
    """When SKINMAKER_EDITOR_TOKEN is set, the API and rendered output need it
    (header X-Editor-Token, or the cookie set by POST /api/auth)."""
    import os
    token = os.environ.get(TOKEN_ENV, "")
    path = request.url.path
    if token and path.startswith(GATED_PREFIXES) and path != "/api/auth" and not _token_ok(request, token):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return await call_next(request)


@app.post("/api/auth")
async def editor_auth(request: Request):
    import hmac
    import os
    token = os.environ.get(TOKEN_ENV, "")
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    given = str((body or {}).get("token", ""))
    if not token or not hmac.compare_digest(given.encode(), token.encode()):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    response = JSONResponse({"ok": True})
    response.set_cookie(TOKEN_COOKIE, token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return response


@app.middleware("http")
async def no_store_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.mount("/static", StaticFiles(directory=ROOT), name="static")
app.mount("/out", StaticFiles(directory=OUT), name="out")
app.mount("/fonts", StaticFiles(directory=REPO / "frontend" / "public" / "fonts"), name="fonts")


def _migrate_draft_if_legacy() -> None:
    """One-time: drafts before schema 3 carry rule-stencil hair masks that clip
    the side hair. Back the file up, re-seed the hair keys, and mark it v3."""
    import time
    path = OUT / "attribute_masks.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(doc, dict) or not isinstance(doc.get("masks"), dict):
        return
    try:
        schema = int(doc.get("schema", 1))
    except (TypeError, ValueError):
        schema = 1
    if schema >= SCHEMA:
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (OUT / f"attribute_masks.pre-v3-{stamp}.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    masks = dict(doc["masks"])
    # The hair model collapsed: hair_length.* is absorbed into each hair_style
    # entry as per-length grids. Any old hair_* entry is replaced by a reseed so
    # the draft matches the new shape (old drafts cannot be converted losslessly
    # once the AND was applied).
    for name in [n for n in masks if n.startswith(("hair_style.", "hair_length."))]:
        masks.pop(name, None)
    for name, grid in _seed_masks().items():
        if name.startswith("hair_style."):
            masks[name] = grid
    # Legacy top masks may hold a partial body; refill it once here, since the
    # v3 load path no longer does it.
    for name, grid in list(masks.items()):
        if name.startswith("top_garment.") and not name.endswith(".none") and isinstance(grid, dict):
            masks[name] = _normalize_key(_refill_top_body(grid))
    doc = {**doc, "schema": SCHEMA, "masks": masks}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


def _load_saved() -> tuple[dict, int]:
    """Return ``(masks, schema)`` for the saved draft; schema 1 when unmarked."""
    try:
        doc = json.loads((OUT / "attribute_masks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, SCHEMA
    if not isinstance(doc, dict):
        return {}, SCHEMA
    if "masks" not in doc:
        return doc, 1
    try:
        schema = int(doc.get("schema", 1))
    except (TypeError, ValueError):
        schema = 1
    masks = doc["masks"] if isinstance(doc["masks"], dict) else {}
    return masks, schema


def _defaults() -> dict:
    _migrate_draft_if_legacy()
    approved = AM.load_masks()
    saved, schema = _load_saved()
    masks = {}
    for key, values in MASKABLE.items():
        for value in values:
            name = f"{key}.{value}"
            from_draft = isinstance(saved.get(name), dict)
            # An all-zero draft entry is the editor's own untouched placeholder
            # ("시드 없음"), not an edit. Treating it as saved data hid the real
            # approved mask: hood.up came back as 36 faces of zeros, so the hood
            # rendered in Production but not in Draft. Only a real edit wins.
            if from_draft and MP.is_empty_stub(saved.get(name), approved.get(name)):
                from_draft = False
            src = (saved.get(name) if from_draft else None) or approved.get(name)
            # One-off body migrations only touch legacy drafts (schema < 2) and
            # approved assets; a current draft keeps the user's body edits.
            migrate = not from_draft or schema < SCHEMA
            if src is None:
                src = _seed_for(key, value)
            elif migrate and key == "hair_style" and isinstance(src, dict) and not AM.hair_lengths(src):
                # A pre-v4 draft stores the style's head grids only. Re-seed so
                # every length is present; hand-edited head faces would be lost
                # with the old AND model anyway, so a clean seed is safer.
                src = _seed_for(key, value)
            if migrate and key == "top_garment" and value != "none" and isinstance(src, dict):
                # A saved top mask can have a partial body (e.g. back=2 cells).
                # Refill body faces; keep the user's arm/leg edits.
                src = _refill_top_body(src)
            if key == "hair_style":
                if isinstance(src, dict) and not from_draft and not migrate:
                    # Procedural seeds only: the hood covers the body back, so a
                    # fresh seed does not paint there. A loaded draft or asset is
                    # user data -- stripping body.back from it silently discarded
                    # the owner's back-hair edit the next time the editor opened.
                    src = _zero_body_back_hair(src)
                # Missing faces stay missing: an omitted face means "no
                # constraint", an all-zero grid means "clip all".
                masks[name] = _normalize_hair_style(src)
                continue
            masks[name] = _normalize_key(src)
    # The pixel editor's artwork is a top-level key, not an `attr.value` mask, so
    # the MASKABLE loop above never sees it. Dropping it here lost the drawing the
    # next time the editor opened (the draft on disk still had it).
    for extra in (AM.OVERLAY_KEY,):
        if extra in saved:
            masks[extra] = saved[extra]
        elif extra in approved:
            masks[extra] = approved[extra]
    return masks


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/favicon-minecraft.svg")
def favicon():
    return FileResponse(REPO / "frontend" / "public" / "favicon-minecraft.svg", media_type="image/svg+xml")


def _atlas_rects() -> dict:
    """Face rects in the 64x64 classic atlas, per layer (L1 = base, L2 = overlay)."""
    rects = {}
    for layer, index in (("L1", 0), ("L2", 1)):
        rects[layer] = {}
        for face in FACES:
            part, short = face.split(".", 1)
            r = LAYOUT.face(part, short, index).rect
            rects[layer][face] = list(r)
    return rects


@app.get("/api/publish/diff")
def publish_diff():
    """Compare the editor draft with the production asset (selection UI)."""
    if not publish_enabled():
        return JSONResponse({"error": f"publishing is off (set {PUBLISH_ENV}=1)"}, status_code=403)
    draft = OUT / "attribute_masks.json"
    if not draft.is_file():
        return JSONResponse({"error": "저장된 draft가 없어요"}, status_code=404)
    try:
        draft_masks = MP.load_masks_file(draft)
        prod_masks = MP.load_masks_file(MASK_ASSET) if MASK_ASSET.is_file() else {}
    except (OSError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    diff = MP.diff_masks(draft_masks, prod_masks)
    # Placeholder entries (the editor seeds every maskable value, so untouched
    # keys are all-zero) must not be preselected: merging one over a real mask
    # erases it. Keep them listed so they can still be chosen deliberately.
    stubs = MP.stub_keys(draft_masks, prod_masks)
    stub_set = set(stubs)
    diff["changed"] = [k for k in diff["changed"] if k not in stub_set]
    # Per-length detail for hair styles: a whole-key merge replaces every length,
    # so the dialog must show (and be able to pick) the lengths that really moved.
    lengths = MP.hair_length_diff(draft_masks, prod_masks)
    lengths = {k: v for k, v in lengths.items() if k not in stub_set}
    return JSONResponse({
        "draft": str(draft), "asset": str(MASK_ASSET),
        "draft_keys": len(draft_masks), "prod_keys": len(prod_masks),
        "counts": {key: len(value) for key, value in diff.items()},
        "diff": diff, "stubs": stubs, "hair_lengths": lengths,
        # What each added key actually paints. A new key cannot show as "changed",
        # so without this an L2 edit on a never-shipped top looks like nothing.
        "shapes": {k: MP.entry_shape(draft_masks.get(k)) for k in diff["added"]},
        # A one-sided arm/leg edit makes every render of that value fail the
        # mirror invariant, and the site then answers 렌더 실패 (2026-12-03).
        "asymmetric": {k: faces for k, faces in
                       ((k, MP.asymmetric_faces(v)) for k, v in draft_masks.items()) if faces},
    }, headers={"Cache-Control": "no-store"})


@app.post("/api/publish")
async def publish_masks(request: Request):
    """Merge selected draft keys into the production asset (explicit opt-in)."""
    if not publish_enabled():
        return JSONResponse({"error": f"publishing is off (set {PUBLISH_ENV}=1)"}, status_code=403)
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    keys = body.get("keys") if isinstance(body, dict) else None
    if not isinstance(keys, list) or not keys:
        return JSONResponse({"error": "반영할 마스크 키를 선택해주세요"}, status_code=400)
    draft = OUT / "attribute_masks.json"
    if not draft.is_file():
        return JSONResponse({"error": "저장된 draft가 없어요"}, status_code=404)
    scopes = body.get("length_scopes") if isinstance(body, dict) else None
    if scopes is not None and not isinstance(scopes, dict):
        return JSONResponse({"error": "length_scopes 형식이 잘못됐어요"}, status_code=400)
    try:
        summary = MP.merge_masks(
            MASK_ASSET, MASK_APPROVAL, draft, keys,
            backup_dir=OUT / "backup", approved_by="editor",
            length_scopes={k: [str(x) for x in v] for k, v in (scopes or {}).items()},
        )
    except (OSError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    summary["ok"] = True
    summary["deploy_hint"] = "asset이 갱신됐어요. 테스트 후 커밋/PR/배포하면 프로덕션에 적용됩니다."
    return JSONResponse(summary)


def _photo_colors() -> dict:
    """The photo's representative colours, RGB lists, for colour-true previews."""
    try:
        colors = R.resolve_colors(_observed())
    except Exception:  # noqa: BLE001 - a preview aid must never break the editor
        return {}
    out = {}
    for name in ("top", "bottom", "hair", "skin"):
        c = colors.get(name)
        if c:
            out[name] = list(c[:3])
    return out


@app.get("/api/defaults")
def defaults():
    return JSONResponse(
        {"parts": PARTS, "part_faces": PART_FACES, "faces": FACES, "dims": DIMS,
         "layers": LAYERS, "enums": COMBO_ENUMS, "defaults": DEFAULT_COMBO,
         "models": ["classic", "slim"], "combo": DEFAULT_COMBO,
         # Photo estimate for the shared attributes panel's diff badges.
         "photo_combo": _photo_combo(),
         # The photo's garment colours: the direct-pixel preview can tint the
         # drawing with them, which is what the render does for real.
         "photo_colors": _photo_colors(),
         "atlas": {"size": 64, "rects": _atlas_rects()},
         "slim": {"sub_faces": sorted(SLIM_FACES), "dims": {f: list(d) for f, d in SLIM_FACES.items()},
                  "atlas": {"size": 64, "rects": _slim_rects()}},
         "maskable": MASKABLE, "masks": _defaults()},
        headers={"Cache-Control": "no-store"},
    )


def _photo_combo() -> dict:
    """The current seed base (uploaded photo classification, else the fixture)."""
    try:
        base = _seed_base()
        return {name: base.get(name) for name in COMBO_KEYS}
    except Exception:  # noqa: BLE001 - defaults must always answer
        return dict(DEFAULT_COMBO)


@app.get("/api/seed-all")
def seed_all():
    return JSONResponse({"masks": _seed_masks()}, headers={"Cache-Control": "no-store"})


@app.get("/api/seed")
def seed(key: str, value: str):
    if key not in MASKABLE or value not in MASKABLE[key]:
        return JSONResponse({"error": "bad key/value"}, status_code=400)
    return JSONResponse({"key": key, "value": value, "mask": _finalize_seed(key, value, _seed_for(key, value))},
                        headers={"Cache-Control": "no-store"})


# Saving overwrites the draft, so keep the draft as it was before each save.
# A test scribble saved by accident could not be undone (2026-12-03): the only
# copies were production backups from publishing. ~2 MB each; the oldest go.
DRAFT_BACKUP_DIR = "draft_backup"
DRAFT_BACKUP_KEEP = 30


def _backup_draft(new_text: str) -> str | None:
    """Copy the current draft aside before it is overwritten. Skipped when there is
    no draft yet or the save changes nothing. Returns the backup's path."""
    draft = OUT / "attribute_masks.json"
    if not draft.exists():
        return None
    old_text = draft.read_text(encoding="utf-8")
    if old_text == new_text:
        return None
    folder = OUT / DRAFT_BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = folder / f"attribute_masks.{stamp}.json"
    target.write_text(old_text, encoding="utf-8")
    for stale in sorted(folder.glob("attribute_masks.*.json"))[:-DRAFT_BACKUP_KEEP]:
        stale.unlink(missing_ok=True)
    return str(target)


@app.post("/api/save")
async def save(req: Request):
    body = await req.json()
    payload = {"version": 1, "schema": SCHEMA, "source": "mask_editor", "policy": AM.POLICY,
               "masks": body.get("masks", {})}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    backup = _backup_draft(text)
    (OUT / "attribute_masks.json").write_text(text, encoding="utf-8")
    return {"ok": True, "path": str(OUT / "attribute_masks.json"), "backup": backup}


def _combo_attrs(combo: dict) -> A.Attributes:
    raw = dict(DEFAULT_COMBO)
    raw.update({name: value for name, value in combo.items() if name in COMBO_KEYS})
    raw["hair_bbox"] = _COMBO_BASE.hair_bbox
    return A.validate(raw)


SHORT_STYLES = {"short", "pixie"}
LONG_STYLES = {"long_straight", "long_wavy", "ponytail", "bun"}
LONG_LENGTHS = {"long", "very_long"}


def _hair_pair_warning(style, length) -> str | None:
    """Advisory: contradictory hair pairs make the style and length masks cut each other."""
    if (style in SHORT_STYLES and length in LONG_LENGTHS) or (style in LONG_STYLES and length == "short"):
        return f"hair: {style} + {length} 은 서로 맞지 않아 머리가 잘릴 수 있음"
    return None


def _combo_warnings(requested: dict, attrs: A.Attributes) -> list[str]:
    out: list[str] = []
    pair = _hair_pair_warning(attrs.get("hair_style"), attrs.get("hair_length"))
    if pair:
        out.append(pair)
    for item in attrs.derived:
        out.append(f"cross: {item}")
    for name in attrs.coerced:
        out.append(f"invalid {name}: {requested.get(name)} -> {attrs.get(name)}")
    for name in attrs.missing:
        out.append(f"missing {name}: default {attrs.get(name)}")
    for name in COMBO_KEYS:
        if name in requested and requested[name] != attrs.get(name):
            msg = f"{name}: {requested[name]} -> {attrs.get(name)}"
            if msg not in out:
                out.append(msg)
    return out


def _attrs_for(key: str, value: str) -> A.Attributes:
    hood = "none" if key in ("hair_style", "hair_length", "beard", "sleeve_len", "bottom_garment",
                             "closure_type", "collar_type", "pocket_type", "neckwear", "eyewear", "inner_top",
                             "top_garment") else "up"
    if key == "hood":
        hood = value
    if key == "hair_length":
        base = dict(Q._attrs(value, LENGTH_STYLE.get(value, "long_straight"), hood).values)
    elif key == "hair_style":
        base = dict(Q._attrs("very_long", value, hood).values)
    else:
        base = dict(Q._attrs("long", "long_straight", hood).values)
    base.setdefault("headwear", "none")
    base.setdefault("hood_fit", "normal")
    if key == "neckwear":
        base["inner_top"] = "shirt"
    base[key] = value
    return A.validate(base)


@app.post("/api/variants")
async def variants(req: Request):
    """One render per value of a style category (3D viewer thumbnails).

    Same inputs as /api/preview's combo path; the category's value is swapped in
    per render. Nothing is written to disk.
    """
    from skinmaker import variants as V
    body = await req.json()
    key = body.get("key")
    if key not in V.VARIANT_KEYS:
        return JSONResponse({"error": "bad key"}, status_code=400)
    model = str(body.get("model", "classic"))
    if model not in ("classic", "slim"):
        return JSONResponse({"error": "bad model"}, status_code=400)
    source = str(body.get("source", "draft"))
    if source not in ("draft", "production"):
        return JSONResponse({"error": "bad source"}, status_code=400)
    combo = body.get("combo") or {}
    if not isinstance(combo, dict):
        return JSONResponse({"error": "bad combo"}, status_code=400)
    for name, val in combo.items():
        if name not in COMBO_ENUMS or val not in COMBO_ENUMS[name]:
            return JSONResponse({"error": f"bad combo {name}={val}"}, status_code=400)
    masks = None if source == "production" else body.get("masks", {})
    if masks:
        # Thumbnails show the style, not the pixel editor's drawing (see
        # backend/jobs.variant_images).
        masks = {k: v for k, v in masks.items() if k != AM.OVERLAY_KEY}
    observed = _observed()

    def one(value):
        attrs = _combo_attrs({**combo, key: value})
        obs = (dataclasses.replace(observed, lower_body_clothed=False, lower_body_bare=True)
               if V.bare_bottom(key, value) else observed)
        return R.render(obs, attrs, (), mask_override=masks, model=model).image

    items = V.render_variants(key, one, get_layout(model))
    return JSONResponse({"key": key, "values": [
        {"value": it["value"], "parts": it["parts"], "rows": it.get("rows"), "skin": V.png_data_url(it["image"])}
        for it in items]}, headers={"Cache-Control": "no-store"})


@app.post("/api/preview")
async def preview(req: Request):
    body = await req.json()
    key = str(body.get("key", "hood"))
    value = str(body.get("value", "up"))
    masks = body.get("masks", {})
    mode = body.get("mode", "final")
    if mode not in ("final", "mask"):
        mode = "final"
    model = str(body.get("model", "classic"))
    if model not in ("classic", "slim"):
        return JSONResponse({"error": "bad model"}, status_code=400)
    source = str(body.get("source", "draft"))
    if source not in ("draft", "production"):
        return JSONResponse({"error": "bad source"}, status_code=400)
    combo = body.get("combo")
    warnings: list[str] = []
    if combo is not None:
        if not isinstance(combo, dict):
            return JSONResponse({"error": "bad combo"}, status_code=400)
        for name, val in combo.items():
            if name not in COMBO_ENUMS or val not in COMBO_ENUMS[name]:
                return JSONResponse({"error": f"bad combo {name}={val}"}, status_code=400)
        attrs = _combo_attrs(combo)
        warnings = _combo_warnings(combo, attrs)
    else:
        # Back-compat for the single key/value preview used by older tests.
        if key not in MASKABLE or value not in MASKABLE[key]:
            return JSONResponse({"error": "bad key/value"}, status_code=400)
        attrs = _attrs_for(key, value)
    if mode == "mask" and (key not in MASKABLE or value not in MASKABLE[key]):
        return JSONResponse({"error": "bad key/value"}, status_code=400)
    observed = _observed()
    # The final render is always produced: it is the base skin under the atlas
    # and the 3D texture in Final view. Mask view adds a separate image.
    # production = the approved asset (what generation uses); draft = the editor masks.
    render_masks = None if source == "production" else masks
    extra = {}
    if body.get("split") and render_masks is not None:
        # The editor composes the 3D preview itself (see jobs.preview_layers):
        # the render without the drawing, and with the target mask cleared.
        base = R.render(observed, attrs, (), mask_override=AM.without_overlay(render_masks), model=model)
        base.image.save(OUT / "preview_base.png")
        extra["base"] = "/out/preview_base.png"
        final_image = base.image.copy()
        R.stamp_overlay(final_image, render_masks)
        final_image.save(OUT / "preview.png")
        target = body.get("target")
        if isinstance(target, str) and isinstance(render_masks.get(target), dict) and target != AM.OVERLAY_KEY:
            cleared = AM.without_overlay(render_masks)
            cleared[target] = AM.cleared_entry(render_masks[target])
            R.render(observed, attrs, (), mask_override=cleared, model=model).image.save(OUT / "preview_under.png")
            extra["under"] = "/out/preview_under.png"
    else:
        final = R.render(observed, attrs, (), mask_override=render_masks, model=model)
        final.image.save(OUT / "preview.png")
    mask_url = None
    if mode == "mask":
        canvas = R.render(observed, attrs, (), mask_override={}, model=model)
        shown = AM.resolve_model(masks, model)
        # A hair_style entry nests one grid set per length, so the flat lookup
        # returned None and Mask view drew nothing. Resolve the length the same
        # way the renderer does.
        hair_length = attrs.get("hair_length") or "short"
        for layer, layer_index in (("L1", 0), ("L2", 1)):
            for face in FACES:
                part, short = face.split(".", 1)
                if key == "hair_style":
                    grid = AM.get_hair_mask(shown, value, hair_length, layer, part, short)
                else:
                    grid = AM.get_mask(shown, key, value, layer, part, short)
                if not grid:
                    continue
                color = (0, 150, 190, 255) if layer == "L1" else (0, 220, 240, 255)
                for v, row in enumerate(grid[:DIMS[face][1]]):
                    for u, bit in enumerate(row[:DIMS[face][0]]):
                        if bit:
                            canvas.put(part, short, u, v, color, layer_index)
        canvas.image.save(OUT / "preview_mask.png")
        mask_url = "/out/preview_mask.png"
    return JSONResponse({"skin": "/out/preview.png", **extra, "mask": mask_url, "key": key, "value": value, "source": source,
                         "mode": mode, "model": model, "effective": attrs.values,
                         "warnings": warnings, "coerced": list(attrs.coerced),
                         "derived": list(attrs.derived)},
                        headers={"Cache-Control": "no-store"})
