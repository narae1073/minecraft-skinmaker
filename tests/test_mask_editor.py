"""General mask-editor API: defaults, final/mask preview, save."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("mask_editor_app", ROOT / "tools" / "mask_editor" / "app.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


import pytest


@pytest.fixture(autouse=True)
def _isolated_out(tmp_path, monkeypatch):
    # Never read or write the user's real draft (out/mask_editor) from tests.
    monkeypatch.setattr(mod, "OUT", tmp_path)
    # Each test starts without an uploaded photo.
    monkeypatch.setitem(mod._PHOTO, "observed", None)
    monkeypatch.setitem(mod._PHOTO, "name", None)
    monkeypatch.setitem(mod._PHOTO, "info", None)
    monkeypatch.setitem(mod._PHOTO, "attrs", None)
    # No network in tests: the photo classification returns the fixture attributes.
    from skinmaker import production_qa as Q
    fixture = _fake_classification(Q._attrs("long", "long_straight", "none").values)
    monkeypatch.setattr(mod, "_classify_photo", lambda photo: (fixture, "test"))


def test_defaults_expose_key_value_tree_and_general_masks():
    c = TestClient(mod.app)
    r = c.get("/api/defaults")
    assert r.status_code == 200
    j = r.json()
    assert set(j["maskable"]) == {"hood", "headwear", "hood_fit", "hair_style", "beard", "sleeve_len", "bottom_garment", "closure_type", "collar_type", "pocket_type", "neckwear", "eyewear", "inner_top", "top_garment"}
    assert "hood.up" in j["masks"] and "headwear.cap" in j["masks"]
    hair_cells = sum(sum(row) for grid in j["masks"]["hair_style.bob"]["L1"].values() for row in grid)
    assert hair_cells > 0
    head_hair_l2 = sum(sum(row) for face, grid in j["masks"]["hair_style.long_wavy"]["L2"].items()
                       if face.startswith("head.") for row in grid)
    assert head_hair_l2 > 0
    # One key owns the hair now: each style nests a grid set per length, so the
    # drape grows with the declared length inside the same entry.
    lw = j["masks"]["hair_style.long_wavy"]
    assert sorted(lw["lengths"]) == ["long", "medium", "short", "very_long"]

    def body_l1(style, length):
        layers = (lw["lengths"].get(length) or {})
        return sum(sum(row) for face, grid in (layers.get("L1") or {}).items()
                   if face.startswith("body.") for row in grid)

    assert body_l1("long_wavy", "short") == 0
    assert body_l1("long_wavy", "medium") > 0
    assert body_l1("long_wavy", "long") > 0
    assert body_l1("long_wavy", "very_long") > 0
    assert sum(sum(row) for grid in j["masks"]["beard.full"]["L1"].values() for row in grid) == 0
    inner_cells = sum(sum(row) for grid in j["masks"]["inner_top.shirt"]["L1"].values() for row in grid)
    assert inner_cells > 0
    top_cells = sum(sum(row) for grid in j["masks"]["top_garment.tee"]["L1"].values() for row in grid)
    assert top_cells > 0


def test_preview_final_and_mask_modes():
    c = TestClient(mod.app)
    masks = c.get("/api/defaults").json()["masks"]
    for mode in ("final", "mask"):
        r = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": mode})
        assert r.status_code == 200, r.text
        assert r.json()["skin"].startswith("/out/")


def test_one_style_entry_covers_every_length():
    # The hair model is a single key: a style nests one grid set per length, so
    # the editor shows one tab per style and a length picker inside it.
    seed = mod._seed_hair("hair_style", "long_straight")
    assert sorted(seed["lengths"]) == ["long", "medium", "short", "very_long"]

    def count(length, prefix):
        layers = seed["lengths"][length]
        return sum(sum(row) for face, grid in (layers.get("L1") or {}).items()
                   if face.startswith(prefix) for row in grid)

    assert count("short", "body.") == 0
    assert count("very_long", "body.") > 0
    assert count("very_long", "body.") >= count("long", "body.") >= count("medium", "body.")
    # The head silhouette is shared (stored once at the entry's top level), so it
    # is absent from the per-length sets and cannot drift between lengths.
    assert not [f for f in (seed.get("L1") or {}) if f.startswith("body.")]
    assert [f for f in (seed.get("L1") or {}) if f.startswith("head.")]


def test_seed_endpoint_returns_current_seed():
    c = TestClient(mod.app)
    r = c.get("/api/seed", params={"key": "hair_style", "value": "long_wavy"})
    assert r.status_code == 200, r.text
    grid = r.json()["mask"]["L1"]
    head = sum(sum(row) for face, g in grid.items() if face.startswith("head.") for row in g)
    body = sum(sum(row) for face, g in grid.items() if face.startswith("body.") for row in g)
    # A style seed owns the head; the body drape is the length mask's job.
    assert head > 0 and body == 0


def test_hair_style_preview_uses_very_long_base_for_full_style():
    assert mod._attrs_for("hair_style", "long_wavy").get("hair_length") == "very_long"
    assert mod._attrs_for("hair_length", "short").get("hair_style") == "short"


def test_defaults_exposes_17_key_combo_schema():
    # 17 = eyewear added 2026-12-04.
    c = TestClient(mod.app)
    j = c.get("/api/defaults").json()
    assert len(j["enums"]) == 17
    assert "pattern" in j["enums"] and "symmetry" in j["enums"] and "eyewear" in j["enums"]
    assert len(j["defaults"]) == 17
    assert j["models"] == ["classic", "slim"]
    assert set(j["combo"]) == set(j["enums"])
    assert "pattern" not in j["maskable"] and "symmetry" not in j["maskable"]


def test_preview_full_16_key_combo_and_slim():
    c = TestClient(mod.app)
    j = c.get("/api/defaults").json()
    combo = dict(j["combo"])
    combo.update({"top_garment": "shirt", "bottom_garment": "shorts", "pattern": "vertical_stripe",
                  "sleeve_len": "long", "hair_style": "long_wavy", "hair_length": "long",
                  "hood": "down", "closure_type": "buttons", "collar_type": "shirt"})
    r = c.post("/api/preview", json={"combo": combo, "model": "slim", "masks": j["masks"],
                                     "mode": "final", "key": "hair_style", "value": "long_wavy"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model"] == "slim"
    assert body["skin"].startswith("/out/")
    assert body["effective"]["hair_style"] == "long_wavy"
    assert body["effective"]["pattern"] == "vertical_stripe"


def test_preview_combo_cross_rule_is_reported():
    c = TestClient(mod.app)
    j = c.get("/api/defaults").json()
    combo = dict(j["combo"])
    combo.update({"top_garment": "none", "sleeve_len": "long", "pattern": "floral"})
    r = c.post("/api/preview", json={"combo": combo, "masks": j["masks"], "mode": "final",
                                     "key": "hood", "value": "up"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["effective"]["top_garment"] == "none"
    assert body["effective"]["sleeve_len"] == "none"
    assert body["effective"]["pattern"] == "plain"
    assert any("sleeve_len" in w for w in body["warnings"])


def test_preview_rejects_bad_combo_and_model():
    c = TestClient(mod.app)
    j = c.get("/api/defaults").json()
    combo = dict(j["combo"])
    combo["top_garment"] = "bogus"
    r = c.post("/api/preview", json={"combo": combo, "masks": j["masks"], "mode": "final"})
    assert r.status_code == 400
    r = c.post("/api/preview", json={"combo": j["combo"], "model": "bogus", "masks": j["masks"]})
    assert r.status_code == 400


def test_defaults_migrates_top_body_and_keeps_hair_back_as_data():
    c = TestClient(mod.app)
    j = c.get("/api/defaults").json()
    hoodie = j["masks"]["top_garment.hoodie"]["L1"]
    assert sum(sum(row) for face, grid in hoodie.items() if face == "body.back" for row in grid) == 96
    assert sum(sum(row) for face, grid in hoodie.items() if face.startswith("body.") for row in grid) >= 352
    # body.back is no longer stripped from loaded data: the hood policy is applied
    # at render time, and the owner paints the back hair deliberately. Only the
    # procedurally seeded values matter here (a top owns the whole body).
    assert sum(sum(row) for face, grid in j["masks"]["top_garment.hoodie"]["L1"].items()
               if face == "body.back" for row in grid) == 96


def _saved_doc(tmp_path, monkeypatch, doc):
    monkeypatch.setattr(mod, "OUT", tmp_path)
    (tmp_path / "attribute_masks.json").write_text(__import__("json").dumps(doc), encoding="utf-8")


def _cells(grid_by_face, prefix):
    return sum(sum(row) for face, grid in grid_by_face.items() if face.startswith(prefix) for row in grid)


def test_saved_draft_user_body_edits_survive_reload(tmp_path, monkeypatch):
    # Regression: a saved, schema-2 draft with the user's cleared top body.back
    # must not be refilled on every /api/defaults read.
    hoodie = mod._seed_top("hoodie")
    layers = {layer: dict(hoodie.get(layer, {})) for layer in ("L1", "L2")}
    layers["L1"]["body.back"] = [[0] * 8 for _ in range(12)]
    saved = {"version": 1, "schema": mod.SCHEMA, "masks": {"top_garment.hoodie": mod._normalize_key(layers)}}
    _saved_doc(tmp_path, monkeypatch, saved)
    j = mod._defaults()["top_garment.hoodie"]["L1"]
    assert _cells(j, "body.back") == 0


def test_saved_hair_body_edits_survive_reload(tmp_path, monkeypatch):
    seed = mod._seed_hair("hair_style", "long_straight")
    layers = {layer: dict(seed.get(layer, {})) for layer in ("L1", "L2")}
    layers["lengths"] = {k: dict(v) for k, v in seed["lengths"].items()}
    long_set = dict(layers["lengths"]["long"])
    long_set["L1"] = dict(long_set.get("L1") or {})
    long_set["L1"]["body.front"] = [[0] * 8 for _ in range(12)]
    layers["lengths"] = {**layers["lengths"], "long": long_set}
    saved = {"version": 1, "schema": mod.SCHEMA,
             "masks": {"hair_style.long_straight": mod._normalize_hair_style(layers)}}
    _saved_doc(tmp_path, monkeypatch, saved)
    j = mod._defaults()["hair_style.long_straight"]["lengths"]["long"]["L1"]
    assert _cells(j, "body.front") == 0


def test_legacy_draft_without_schema_is_still_migrated(tmp_path, monkeypatch):
    # Drafts written before the schema marker still get the one-off refill.
    hoodie = mod._seed_top("hoodie")
    layers = {layer: dict(hoodie.get(layer, {})) for layer in ("L1", "L2")}
    layers["L1"]["body.back"] = [[0] * 8 for _ in range(12)]
    _saved_doc(tmp_path, monkeypatch, {"version": 1, "masks": {"top_garment.hoodie": mod._normalize_key(layers)}})
    j = mod._defaults()["top_garment.hoodie"]["L1"]
    assert _cells(j, "body.back") == 96


def test_saved_draft_keeps_its_body_back_hair(tmp_path, monkeypatch):
    """A saved draft's body.back is user data and must survive a reload.

    The hood policy (no hair on the body back while a hood is on) is enforced at
    *render* time: `render()` skips that face when `hood` is up/down and the
    length is long enough. The editor used to enforce it by deleting the face
    from loaded data, which silently discarded an owner's back-hair edit on the
    next reload — and pressing save then erased it for good.

    Seeds still start bare (`_seed_hair` writes no body.back), so a fresh mask is
    unchanged; only user edits are preserved.
    """
    seed = mod._seed_hair("hair_style", "long_wavy")
    layers = {layer: dict(seed.get(layer, {})) for layer in ("L1", "L2")}
    per = {k: dict(v) for k, v in (seed.get("lengths") or {}).items()}
    per.setdefault("very_long", {}).setdefault("L1", {})
    per["very_long"]["L1"]["body.back"] = [[1] * 8 for _ in range(12)]
    layers["lengths"] = per
    saved = {"version": 1, "schema": mod.SCHEMA,
             "masks": {"hair_style.long_wavy": mod._normalize_hair_style(layers)}}
    _saved_doc(tmp_path, monkeypatch, saved)
    j = mod._defaults()["hair_style.long_wavy"]
    back = ((j.get("lengths") or {}).get("very_long") or {}).get("L1", {}).get("body.back")
    assert back is not None and _cells({"x": back}, ""), "body.back was stripped on load"


def test_save_writes_schema_marker(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(mod, "OUT", tmp_path)
    c = TestClient(mod.app)
    r = c.post("/api/save", json={"masks": {}})
    assert r.status_code == 200, r.text
    assert json.loads((tmp_path / "attribute_masks.json").read_text(encoding="utf-8"))["schema"] == mod.SCHEMA


def test_viewer_moves_l2_arms_with_l1_for_slim():
    # Regression: setModel moved the L1 arms for slim but left the L2 arm
    # overlays at the classic x, so they were not concentric.
    src = (ROOT / "tools" / "mask_editor" / "viewer.js").read_text(encoding="utf-8")
    body = src[src.index("function setModel("):src.index("function pick(")]
    assert "meshes.arm2.position.x" in body
    assert "meshes.larm2.position.x" in body


def test_defaults_publish_atlas_rects_for_both_layers():
    # The 2D editor draws boxes from these rects: one per face per layer, all
    # inside the 64x64 atlas, and L1/L2 must not overlap each other.
    j = TestClient(mod.app).get("/api/defaults").json()
    atlas = j["atlas"]
    assert atlas["size"] == 64
    for layer in ("L1", "L2"):
        assert set(atlas["rects"][layer]) == set(j["faces"])
        for face, (x, y, w, h) in atlas["rects"][layer].items():
            assert 0 <= x and 0 <= y and x + w <= 64 and y + h <= 64, (layer, face)
            assert [w, h] == j["dims"][face], (layer, face)
    taken = {}
    for layer in ("L1", "L2"):
        for face, (x, y, w, h) in atlas["rects"][layer].items():
            for py in range(y, y + h):
                for px in range(x, x + w):
                    assert (px, py) not in taken, f"{layer}.{face} overlaps {taken.get((px, py))}"
                    taken[(px, py)] = f"{layer}.{face}"


def test_seed_all_returns_procedural_seed_for_every_value():
    # Reset target: every maskable value, from the algorithm only (no draft,
    # no approved asset). Hood policy still hides body-back hair.
    c = TestClient(mod.app)
    r = c.get("/api/seed-all")
    assert r.status_code == 200, r.text
    masks = r.json()["masks"]
    assert set(masks) == {f"{k}.{v}" for k, vs in mod.MASKABLE.items() for v in vs}
    assert sum(sum(row) for grid in masks["hair_style.bob"]["L1"].values() for row in grid) > 0
    for layer in ("L1", "L2"):
        assert sum(sum(row) for face, grid in masks["hair_style.long_wavy"][layer].items()
                   if face.startswith("body.back") for row in grid) == 0


def test_preview_returns_final_base_always_and_mask_only_in_mask_mode():
    c = TestClient(mod.app)
    masks = c.get("/api/defaults").json()["masks"]
    final = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "final"}).json()
    assert final["skin"].startswith("/out/") and final.get("mask") is None
    mask = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "mask"}).json()
    assert mask["mask"].startswith("/out/") and mask["mask"] != mask["skin"]
    assert mask["skin"].startswith("/out/")


def _head_l1(masks, combo):
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    attrs = mod._combo_attrs(dict(mod.DEFAULT_COMBO, **combo))
    canvas = R.render(Q._observed(), attrs, (), mask_override=masks, model="classic")
    out = {}
    for face in ("front", "back", "right", "left", "top"):
        f = mod.LAYOUT.face("head", face, 0)
        out[face] = [tuple(canvas.image.getpixel((x, y)))
                     for y in range(f.y, f.y + f.h) for x in range(f.x, f.x + f.w)]
    return out


def test_seeded_head_hair_matches_procedural_render():
    # Regression (2026-11-04): hair masks were seeded from the rule stencil
    # while the renderer uses the reference silhouette, so intersecting the
    # style and length seeds cut the side hair. A seeded render must match the
    # procedural one on the head.
    seed = mod._seed_masks()
    for combo in ({"hair_style": "short", "hair_length": "short", "hood": "none"},
                  {"hair_style": "bob", "hair_length": "medium", "hood": "none"},
                  {"hair_style": "long_straight", "hair_length": "long", "hood": "none"}):
        proc = _head_l1({}, combo)
        seeded = _head_l1(seed, combo)
        diff = sum(1 for face in proc for a, b in zip(proc[face], seeded[face]) if a != b)
        assert diff == 0, (combo, diff)


def test_reset_and_per_value_seed_keep_top_body_clothed():
    # Regression (2026-11-04): /api/seed-all and /api/seed skipped the top-body
    # refill that the saved-draft defaults apply, so the back of the torso
    # rendered as bare skin after Reset.
    c = TestClient(mod.app)
    for masks in (c.get("/api/seed-all").json()["masks"],
                  {"top_garment.hoodie": c.get("/api/seed", params={"key": "top_garment", "value": "hoodie"}).json()["mask"]}):
        grid = masks["top_garment.hoodie"]
        for layer in ("L1",):
            back = grid[layer]["body.back"]
            assert all(all(row) for row in back), "body.back must be fully clothed"


def test_combo_warns_on_contradictory_hair_style_and_length():
    # Advisory only (editor): contradictory hair pairs cut the hair masks.
    bad = mod._combo_attrs(dict(mod.DEFAULT_COMBO, hair_style="short", hair_length="long"))
    assert any("hair" in w for w in mod._combo_warnings({"hair_style": "short", "hair_length": "long"}, bad))
    bad2 = mod._combo_attrs(dict(mod.DEFAULT_COMBO, hair_style="long_wavy", hair_length="short"))
    assert any("hair" in w for w in mod._combo_warnings({"hair_style": "long_wavy", "hair_length": "short"}, bad2))
    ok = mod._combo_attrs(dict(mod.DEFAULT_COMBO, hair_style="short", hair_length="short"))
    assert not any("hair" in w for w in mod._combo_warnings({"hair_style": "short", "hair_length": "short"}, ok))


def test_viewer_exposes_dispose_that_releases_listeners_and_loop():
    # Regression: the viewer added window/ResizeObserver listeners and an rAF
    # loop that were never removed, so re-created viewers piled up.
    src = (ROOT / "tools" / "mask_editor" / "viewer.js").read_text(encoding="utf-8")
    assert "function dispose()" in src
    body = src[src.index("function dispose()"):src.index("return {", src.index("function dispose()"))]
    assert "cancelAnimationFrame" in body
    assert "removeEventListener('resize'" in body
    assert "disconnect()" in body
    assert "renderer.dispose()" in body
    assert "dispose, " in src or "dispose }" in src or "dispose," in src


def test_preview_production_source_uses_approved_asset_not_draft():
    # source=production renders with the approved asset (what generation uses),
    # ignoring the draft masks in the request.
    c = TestClient(mod.app)
    masks = c.get("/api/seed-all").json()["masks"]
    draft = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "final",
                                         "source": "draft"}).json()
    draft_bytes = (mod.OUT / "preview.png").read_bytes()
    prod = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "final",
                                        "source": "production"}).json()
    prod_bytes = (mod.OUT / "preview.png").read_bytes()
    assert draft["source"] == "draft" and prod["source"] == "production"
    # Seed-all carries hair/top masks the approved asset does not have.
    assert draft_bytes != prod_bytes
    bad = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "source": "x"})
    assert bad.status_code == 400


def test_legacy_draft_hair_is_migrated_once_with_backup(tmp_path, monkeypatch):
    # The pre-fix draft (schema < 3) carries rule-stencil hair masks. The first
    # load re-seeds the hair keys once, keeps a backup, and marks the draft v3.
    import json
    monkeypatch.setattr(mod, "OUT", tmp_path)
    narrow = mod._normalize_key({"L1": {"head.right": [[1, 0, 0, 0, 0, 0, 0, 0]] * 8}, "L2": {}})
    other = mod._seed_for("hood", "up")
    doc = {"version": 1, "schema": 2, "masks": {"hair_style.short": narrow,
                                                "hood.up": mod._normalize_key(other)}}
    path = tmp_path / "attribute_masks.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    masks = mod._defaults()
    backups = list(tmp_path.glob("attribute_masks.pre-v3-*.json"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text(encoding="utf-8"))["schema"] == 2
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["schema"] == mod.SCHEMA
    assert saved["masks"]["hair_style.short"] == mod._seed_masks()["hair_style.short"]
    assert not [k for k in saved["masks"] if k.startswith("hair_length.")], (
        "the legacy hair_length key must be absorbed, not carried forward"
    )
    assert saved["masks"]["hood.up"] == doc["masks"]["hood.up"]
    # Second load: already v3, no new backup, no rewrite.
    before = path.read_text(encoding="utf-8")
    mod._defaults()
    assert path.read_text(encoding="utf-8") == before
    assert len(list(tmp_path.glob("attribute_masks.pre-v3-*.json"))) == 1
    assert sorted(masks["hair_style.short"]["lengths"]) == ["long", "medium", "short", "very_long"]


def test_slim_override_applies_only_to_slim_renders():
    # Slim arm faces are narrower (front/back/top/bottom are 3 px, not 4). An
    # entry may carry a "slim" sub-dict with grids for those faces. Only slim
    # renders use them; classic renders and existing assets are unchanged.
    from skinmaker import attribute_masks as AM
    grid3 = [[1, 1, 1] for _ in range(12)]
    masks = {"sleeve_len.long": {"L1": {}, "L2": {}, "slim": {"L1": {"r_arm.front": grid3}, "L2": {}}}}
    slim = AM.resolve_model(masks, "slim")
    classic = AM.resolve_model(masks, "classic")
    assert slim["sleeve_len.long"]["L1"]["r_arm.front"] == grid3
    assert "r_arm.front" not in classic["sleeve_len.long"]["L1"]
    assert "slim" not in classic["sleeve_len.long"]
    assert AM.resolve_model({"x.y": {"L1": {}, "L2": {}}}, "slim") == {"x.y": {"L1": {}, "L2": {}}}


def test_slim_override_changes_slim_render_not_classic():
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    obs = Q._observed()
    attrs = mod._combo_attrs(dict(mod.DEFAULT_COMBO, sleeve_len="long", top_garment="tee", hood="none"))
    cleared = {"sleeve_len.long": {"L1": {}, "L2": {}, "slim": {"L1": {
        "r_arm.front": [[0, 0, 0] for _ in range(12)],
        "l_arm.front": [[0, 0, 0] for _ in range(12)]}, "L2": {}}}}
    none = {}
    slim_a = R.render(obs, attrs, (), mask_override=cleared, model="slim")
    slim_b = R.render(obs, attrs, (), mask_override=none, model="slim")
    assert slim_a.image.tobytes() != slim_b.image.tobytes()
    cls_a = R.render(obs, attrs, (), mask_override=cleared, model="classic")
    cls_b = R.render(obs, attrs, (), mask_override=none, model="classic")
    assert cls_a.image.tobytes() == cls_b.image.tobytes()


def test_defaults_publish_slim_atlas_and_sub_faces():
    j = TestClient(mod.app).get("/api/defaults").json()
    assert set(j["slim"]["sub_faces"]) == {f"{p}.{f}" for p in ("r_arm", "l_arm") for f in ("front", "back", "top", "bottom")}
    rects = j["slim"]["atlas"]["rects"]
    assert rects["L1"]["r_arm.front"][2] == 3 and rects["L1"]["r_arm.right"][2] == 4
    assert j["atlas"]["rects"]["L1"]["r_arm.front"][2] == 4


def test_slim_override_survives_normalize_and_save_load(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "OUT", tmp_path)
    grid3 = [[1, 0, 1] for _ in range(12)]
    key = mod._normalize_key({"L1": {}, "L2": {}, "slim": {"L1": {"r_arm.front": grid3}}})
    assert key["slim"]["L1"]["r_arm.front"] == grid3
    assert "slim" not in mod._normalize_key({"L1": {}, "L2": {}})


PHOTO_PATH = ROOT / "tests" / "fixtures" / "messi5.jpg"


def test_photo_upload_drives_observed_and_can_be_cleared():
    c = TestClient(mod.app)
    fixture = mod._observed().skin.hex
    with open(PHOTO_PATH, "rb") as fh:
        r = c.post("/api/photo", files={"file": ("messi5.jpg", fh.read(), "image/jpeg")})
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["name"] == "messi5.jpg" and info["skin"].startswith("#")
    assert c.get("/api/photo").json()["name"] == "messi5.jpg"
    assert mod._observed().skin.hex == info["skin"] != fixture
    assert c.delete("/api/photo").status_code == 200
    assert c.get("/api/photo").json() is None
    assert mod._observed().skin.hex == fixture


def test_photo_changes_the_seed_for_hair(monkeypatch):
    # The photo's observed hair silhouette drives the hair seed. CI has no SCHP
    # model, so inject a deterministic stencil instead of relying on it.
    import dataclasses
    from skinmaker import hairstencil as HS

    real_extract = mod.C.extract
    base = HS.rule_stencil("very_long")
    # Centre bangs evidence (rows 3-4, u2-5) changes the short-style fringe
    # profile; a different length alone does not (rule stencils share a front).
    front = tuple(
        tuple(True if (3 <= v <= 4 and 2 <= u <= 5) else base.front[v][u] for u in range(8))
        for v in range(8)
    )
    stencil = dataclasses.replace(base, front=front)

    def extract_with_stencil(*args, **kwargs):
        observed = real_extract(*args, **kwargs)
        return dataclasses.replace(observed, hair_stencil=stencil)

    monkeypatch.setattr(mod.C, "extract", extract_with_stencil)
    c = TestClient(mod.app)
    before = c.get("/api/seed", params={"key": "hair_style", "value": "short"}).json()["mask"]
    with open(PHOTO_PATH, "rb") as fh:
        assert c.post("/api/photo", files={"file": ("messi5.jpg", fh.read(), "image/jpeg")}).status_code == 200
    after = c.get("/api/seed", params={"key": "hair_style", "value": "short"}).json()["mask"]
    c.delete("/api/photo")
    assert before != after


def test_photo_without_a_face_is_rejected():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (128, 128, 128)).save(buf, format="PNG")
    r = TestClient(mod.app).post("/api/photo", files={"file": ("blank.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422, r.text


def _fake_classification(attrs_values, ok=True, error_kind=None, error=None):
    from types import SimpleNamespace
    from skinmaker import attributes as A
    attrs = A.validate(dict(attrs_values, hair_bbox=[200, 50, 800, 600]))
    return SimpleNamespace(ok=ok, attributes=attrs, error=error, error_kind=error_kind,
                           hair_bbox_px=None, uncertain=())


def test_photo_classification_drives_the_seed_base(monkeypatch):
    # Garment and hair attributes for the seeds come from the photo's VLM
    # classification, not from the fixed fixture.
    from skinmaker import production_qa as Q
    jacket = dict(Q._attrs("short", "short", "none").values, top_garment="jacket", bottom_garment="shorts")
    monkeypatch.setattr(mod, "_classify_photo", lambda photo: (_fake_classification(jacket), "fake"))
    c = TestClient(mod.app)
    with open(PHOTO_PATH, "rb") as fh:
        r = c.post("/api/photo", files={"file": ("messi5.jpg", fh.read(), "image/jpeg")})
    assert r.status_code == 200, r.text
    assert r.json()["attributes_source"] == "fake"
    assert r.json()["attributes"]["top_garment"] == "jacket"
    base = mod._seed_base()
    assert base["top_garment"] == "jacket" and base["bottom_garment"] == "shorts"
    assert base["hood"] == "none"
    assert base["hair_length"] == "short"
    assert tuple(base["hair_bbox"]) == (200, 50, 800, 600)
    assert c.delete("/api/photo").status_code == 200
    assert mod._seed_base()["top_garment"] == "hoodie"  # fixture again


def test_failed_photo_classification_is_reported_and_not_stored(monkeypatch):
    from skinmaker import production_qa as Q
    monkeypatch.setattr(mod, "_classify_photo",
                        lambda photo: (_fake_classification(Q._attrs("long", "long_straight", "none").values,
                                                            ok=False, error_kind="transport",
                                                            error="no key"), "gemini"))
    c = TestClient(mod.app)
    with open(PHOTO_PATH, "rb") as fh:
        r = c.post("/api/photo", files={"file": ("messi5.jpg", fh.read(), "image/jpeg")})
    assert r.status_code == 503, r.text
    assert c.get("/api/photo").json() is None


def test_photo_is_not_persisted_under_the_served_out_directory(tmp_path, monkeypatch):
    # /out is a static mount: an uploaded photo kept there would be downloadable
    # by anyone who can reach the editor. Only derived data may remain.
    with open(PHOTO_PATH, "rb") as fh:
        r = TestClient(mod.app).post("/api/photo", files={"file": ("messi5.jpg", fh.read(), "image/jpeg")})
    assert r.status_code == 200, r.text
    assert not [p for p in tmp_path.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]


def test_editor_token_gates_api_and_rendered_output_when_configured(monkeypatch):
    # The shared editor is reachable from the whole tailnet. With a token
    # configured, the API and the rendered /out files need it; the page and
    # static assets stay open (they hold no data).
    monkeypatch.setenv("SKINMAKER_EDITOR_TOKEN", "s3cret-token")
    c = TestClient(mod.app)
    assert c.get("/").status_code == 200
    assert c.get("/api/defaults").status_code == 401
    assert c.get("/api/photo").status_code == 401
    assert c.get("/out/preview.png").status_code in (401,)
    assert c.post("/api/auth", json={"token": "wrong"}).status_code == 401
    ok = c.post("/api/auth", json={"token": "s3cret-token"})
    assert ok.status_code == 200
    assert "editor_token" in ok.headers.get("set-cookie", "")
    assert c.get("/api/defaults").status_code == 200  # cookie kept by TestClient
    fresh = TestClient(mod.app)
    assert fresh.get("/api/defaults", headers={"X-Editor-Token": "s3cret-token"}).status_code == 200
    assert fresh.get("/api/defaults", headers={"X-Editor-Token": "nope"}).status_code == 401


def test_no_token_configured_means_no_gate(monkeypatch):
    monkeypatch.delenv("SKINMAKER_EDITOR_TOKEN", raising=False)
    assert TestClient(mod.app).get("/api/defaults").status_code == 200


def _mask_entry(bit=1):
    return {"L1": {"head.front": [[bit]]}, "L2": {}}


def test_publish_is_opt_in_diffs_and_merges_selected_keys(tmp_path, monkeypatch):
    import json
    asset = tmp_path / "asset.json"
    approval = tmp_path / "approval.json"
    asset.write_text(json.dumps({"version": 1, "masks": {"hood.up": _mask_entry(1)}}), encoding="utf-8")
    draft = tmp_path / "attribute_masks.json"
    draft.write_text(json.dumps({"version": 1, "masks": {
        "hood.up": _mask_entry(1),
        "headwear.cap": _mask_entry(1),
    }}), encoding="utf-8")
    monkeypatch.setattr(mod, "MASK_ASSET", asset)
    monkeypatch.setattr(mod, "MASK_APPROVAL", approval)
    c = TestClient(mod.app)

    monkeypatch.delenv(mod.PUBLISH_ENV, raising=False)
    assert c.get("/api/publish/diff").status_code == 403
    assert c.post("/api/publish", json={"keys": ["headwear.cap"]}).status_code == 403

    monkeypatch.setenv(mod.PUBLISH_ENV, "1")
    diff = c.get("/api/publish/diff")
    assert diff.status_code == 200, diff.text
    payload = diff.json()
    assert payload["diff"]["added"] == ["headwear.cap"]
    assert payload["diff"]["same"] == ["hood.up"]
    assert payload["draft_keys"] == 2 and payload["prod_keys"] == 1

    r = c.post("/api/publish", json={"keys": ["headwear.cap"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["added"] == ["headwear.cap"] and body["entries"] == 2
    merged = json.loads(asset.read_text(encoding="utf-8"))["masks"]
    assert set(merged) == {"hood.up", "headwear.cap"}
    record = json.loads(approval.read_text(encoding="utf-8"))
    assert record["sha256"] == body["sha256"]
    assert Path(body["backup"]).is_file()
    assert c.post("/api/publish", json={"keys": ["nope.x"]}).status_code == 400


def test_publish_diff_hides_stub_keys_from_the_preselection(tmp_path, monkeypatch):
    """An untouched (all-zero) draft key must not be preselected for publishing.

    The standalone editor seeds every maskable value, so hood.* / headwear.* sit
    in the draft as all-zero placeholders. They compare as "changed" against the
    real production masks and were checked by default, which wiped the hood.
    """
    import json
    asset = tmp_path / "asset.json"
    approval = tmp_path / "approval.json"
    real = {"L1": {"head.front": [[1] * 8 for _ in range(8)]}, "L2": {}}
    stub = {"L1": {"head.front": [[0] * 8 for _ in range(8)],
                   "body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}
    edited = {"L1": {"head.front": [[1] * 8 for _ in range(7)] + [[1, 1, 1, 1, 1, 1, 0, 1]]},
              "L2": {}}
    asset.write_text(json.dumps({"version": 1, "masks": {"hood.up": real, "hair_style.bob": real}}),
                     encoding="utf-8")
    draft = tmp_path / "attribute_masks.json"
    draft.write_text(json.dumps({"version": 1, "masks": {
        "hood.up": stub, "hair_style.bob": edited, "beard.full": stub,
    }}), encoding="utf-8")
    monkeypatch.setattr(mod, "MASK_ASSET", asset)
    monkeypatch.setattr(mod, "MASK_APPROVAL", approval)
    monkeypatch.setenv(mod.PUBLISH_ENV, "1")
    c = TestClient(mod.app)

    payload = c.get("/api/publish/diff").json()
    # The real edit stays preselectable; the placeholders are pulled out.
    assert payload["diff"]["changed"] == ["hair_style.bob"]
    assert payload["stubs"] == ["beard.full", "hood.up"]
    # They are still offered, so a deliberate clear remains possible.
    assert "beard.full" in payload["diff"]["added"]

    # And the merge guard still refuses one if it is chosen anyway.
    r = c.post("/api/publish", json={"keys": ["hood.up"]})
    assert r.status_code == 400
    assert "empty stub" in r.json()["error"]


def test_nape_hint_lives_in_the_always_visible_viewer_pane():
    """The nape warning must not sit below the fold.

    It shipped inside the right-hand sidebar, below every control: measured at
    top=1457px in a 900px viewport, so nobody ever saw it — exactly the bug it
    existed to prevent. Keep it inside the viewer section (the middle pane) and
    positioned as an overlay.
    """
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")
    # The viewer div is no longer empty: it contains the L1/L2 button overlay.
    viewer_at = html.index('<div id="viewer">')
    hint_at = html.index('id="napeHint"')
    # The controls sidebar starts after the viewer section.
    sidebar_at = html.index('<aside class="panel controls">')
    assert viewer_at < hint_at < sidebar_at, (
        "napeHint must live in the viewer section, not the controls sidebar"
    )
    # And it must be an overlay, not a block that pushes layout down.
    style = html[html.index(".napeHint {"):html.index(".napeHint {") + 400]
    assert "position: absolute" in style


def _combo_for(length):
    return dict(mod.DEFAULT_COMBO, hair_style="long_straight", hair_length=length)


def test_preview_mask_shows_the_per_length_grids():
    """Mask view must draw the nested per-length grids, not nothing.

    Mask view used the flat ``AM.get_mask`` lookup, which cannot see a
    ``hair_style`` entry's ``lengths`` sub-dict, so it painted no mask cells at
    all while Final view looked correct — the reported "only the diagonal
    atlas layout changes" symptom.
    """
    from PIL import Image

    c = TestClient(mod.app)
    masks = mod._defaults()

    def teal_texels(length):
        r = c.post("/api/preview", json={
            "combo": _combo_for(length), "model": "classic", "key": "hair_style",
            "value": "long_straight", "masks": masks, "mode": "mask", "source": "draft",
        })
        assert r.status_code == 200, r.text
        assert r.json()["mask"], "mask mode must return a mask image"
        img = Image.open(mod.OUT / "preview_mask.png").convert("RGBA")
        return sum(1 for p in img.get_flattened_data()
                   if p[3] > 0 and p[:3] in ((0, 150, 190), (0, 220, 240)))

    counts = {length: teal_texels(length) for length in ("short", "medium", "long", "very_long")}
    assert all(n > 0 for n in counts.values()), f"mask view painted nothing: {counts}"
    # The drape grows with the length, so the mask overlay must too. A sorted()
    # check alone passes on a constant sequence, which is exactly the bug: the
    # flat lookup painted the shared head grid for every length.
    ordered = [counts[l] for l in ("short", "medium", "long", "very_long")]
    assert len(set(ordered)) > 1, (
        f"mask overlay is identical at every length - the per-length grids are "
        f"not being read: {counts}"
    )
    assert ordered == sorted(ordered), f"mask overlay does not grow with length: {counts}"


def test_preview_skin_changes_with_hair_length():
    """Final view must re-render when the length changes.

    The length buttons only set ``state.hairLength``, which the renderer never
    read: it builds attributes from the combo, so the base skin and the 3D view
    kept drawing the previous length (the reported symptom).
    """
    import hashlib

    c = TestClient(mod.app)
    masks = mod._defaults()

    def skin_hash(length):
        r = c.post("/api/preview", json={
            "combo": _combo_for(length), "model": "classic", "key": "hair_style",
            "value": "long_straight", "masks": masks, "mode": "final", "source": "draft",
        })
        assert r.status_code == 200, r.text
        return hashlib.sha256((mod.OUT / "preview.png").read_bytes()).hexdigest()

    hashes = {length: skin_hash(length) for length in ("short", "very_long")}
    assert hashes["short"] != hashes["very_long"], (
        "the rendered skin did not change with hair_length: "
        f"{hashes['short'][:12]} == {hashes['very_long'][:12]}"
    )


def test_head_silhouette_is_read_and_written_where_the_renderer_expects():
    """The editor must resolve hair faces exactly like the renderer.

    The head silhouette (``head.top/front/left/right/back``) lives at the entry's
    shared level while the nape and drape live under ``lengths``. The editor read
    only ``lengths``, so the atlas showed no hair there; the first click then
    created an empty per-length grid and the hair vanished ("bald").
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM

    # conftest hides non-head keys by default; without this the asset reads as an
    # empty dict and the assertions below would pass vacuously.
    use_real_attribute_masks()
    asset = AM.load_masks()
    assert any(k.startswith("hair_style.") for k in asset), "hair masks missing"
    for style in ("short", "bob", "long_straight", "curly"):
        entry = asset[f"hair_style.{style}"]
        lengths = AM.hair_lengths(entry)
        for length in lengths:
            for face in ("head.top", "head.front", "head.left", "head.right", "head.back"):
                part, short = face.split(".", 1)
                # Renderer resolution (per-length, else shared).
                expected = AM.get_hair_mask(asset, style, length, "L1", part, short)
                assert expected is not None, f"{style}/{length}/{face} resolved to nothing"
                # The shared level must actually hold it, since no length overrides it.
                per = (lengths.get(length) or {}).get("L1") or {}
                assert face not in per, (
                    f"{style}/{length}: {face} was copied into the per-length set; "
                    "the shared silhouette must stay shared"
                )
                assert (entry.get("L1") or {}).get(face) == expected


def test_loading_a_draft_keeps_body_back_hair():
    """The editor must not strip body.back from user data.

    `_zero_body_back_hair` implements the hood policy for *procedural seeds*: a
    fresh seed leaves the body back bare. It was also applied to loaded drafts
    and the approved asset, so an owner's back-hair edit vanished the next time
    the editor opened — and pressing save then erased it from the draft too.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM

    use_real_attribute_masks()
    asset = AM.load_masks()
    style = "hair_style.long_wavy"
    if style not in asset:
        import pytest
        pytest.skip("asset has no long_wavy entry")

    # Give the approved asset a body.back at one length, then load the editor.
    import copy
    import sys

    stored = copy.deepcopy(asset)
    per = stored[style]["lengths"].setdefault("very_long", {}).setdefault("L1", {})
    per["body.back"] = [[1] * 8 for _ in range(12)]
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "tools" / "mask_editor"))
    import app as mod

    loaded = mod._normalize_hair_style(stored[style])
    back = (loaded.get("lengths") or {}).get("very_long", {}).get("L1", {}).get("body.back")
    assert back is not None and any(any(r) for r in back), (
        "body.back was stripped from user data on load"
    )


def test_stub_draft_entry_falls_back_to_the_approved_asset(tmp_path, monkeypatch):
    """An untouched all-zero draft entry must not hide the approved mask.

    The editor seeds every maskable value, so the draft holds all-zero
    placeholders for keys the user never edited (the "시드 없음" keys). `_defaults`
    treated such an entry as saved data and returned it instead of the approved
    asset, so `hood.up` came back as 36 faces of zeros: the hood rendered in
    Production but not in Draft, in both the atlas and the 3D view.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM
    from skinmaker import mask_publish as MP

    use_real_attribute_masks()
    approved = AM.load_masks()
    if "hood.up" not in approved:
        import pytest
        pytest.skip("asset has no hood.up entry")
    real = sum(sum(1 for row in g for bit in row if bit)
               for g in (approved["hood.up"].get("L1") or {}).values())
    if real == 0:
        import pytest
        pytest.skip("approved hood.up is empty")

    # The editor's placeholder pads *every* face with zeros (that is what makes
    # it recognisable as a stub versus a deliberate clear).
    from skinmaker import attribute_seeds as AS
    zero_hood = {
        layer: {face: [[0] * AS.DIMS[face][0] for _ in range(AS.DIMS[face][1])]
                for face in AS.FACES}
        for layer in ("L1", "L2")
    }
    assert MP.is_empty_stub(zero_hood, approved.get("hood.up"))
    saved = {"version": 1, "schema": mod.SCHEMA,
             "masks": {"hood.up": zero_hood}}
    _saved_doc(tmp_path, monkeypatch, saved)
    got = mod._defaults()["hood.up"]
    cells = sum(sum(1 for bit in row if bit)
                for g in (got.get("L1") or {}).values() for row in g)
    assert cells == real, f"stub draft shadowed the approved hood ({cells} != {real})"


def test_variants_render_every_value_of_a_category_with_its_parts():
    """3D style-switch thumbnails: one render per value, parts per category."""
    import base64
    import io
    from PIL import Image

    c = TestClient(mod.app)
    d = c.get("/api/defaults").json()

    from skinmaker import variants as V

    def get(key):
        r = c.post("/api/variants", json={"key": key, "combo": d["combo"], "masks": d["masks"]})
        assert r.status_code == 200, r.text
        values = r.json()["values"]
        assert [v["value"] for v in values] == list(V.values_for(key))
        assert set(V.values_for(key)) <= set(d["enums"][key])
        return {v["value"]: v for v in values}

    def image(v):
        return Image.open(io.BytesIO(base64.b64decode(v["skin"].split(",", 1)[1]))).convert("RGBA")

    # Hair, hats, the hood and sunglasses show the head only.
    for key in ("hair_style", "headwear", "hood", "eyewear"):
        assert all(v["parts"] == ["head"] for v in get(key).values()), key
    # Garments are shown as their own pixels only: "none" is empty, a tee keeps
    # no head pixel and no skin, a dress brings its legs, shorts are legs only.
    tops = get("top_garment")
    assert tops["none"]["parts"] == [] and image(tops["none"]).getbbox() is None
    assert tops["tee"]["parts"] == ["body", "arms"]
    assert "legs" in tops["dress"]["parts"]
    from skinmaker.format import get_layout
    lay = get_layout("classic")
    head = lay.face("head", "front", 0)
    tee = image(tops["tee"])
    assert tee.crop((head.x, head.y, head.x + head.w, head.y + head.h)).getbbox() is None
    bottoms = get("bottom_garment")
    assert bottoms["none"]["parts"] == [] and bottoms["shorts"]["parts"] == ["legs"]
    # Shorts cover only the top rows of the legs: the frame follows those rows.
    lo, hi = bottoms["shorts"]["rows"]["legs"]
    assert lo == 0 and hi < 11
    # 넥웨어 (2026-12-04): none and the scarf, no tie; the scarf alone, from the
    # chin down the chest.
    neck = get("neckwear")
    assert list(neck) == ["none", "scarf"]
    assert neck["none"]["parts"] == [] and image(neck["none"]).getbbox() is None
    assert neck["scarf"]["parts"] == ["head", "body"]
    chin = lay.face("head", "bottom", 1)
    assert image(neck["scarf"]).crop((chin.x, chin.y, chin.x + chin.w, chin.y + chin.h)).getbbox()
    assert c.post("/api/variants", json={"key": "beard"}).status_code == 400


def test_garment_thumbnails_clear_the_box_caps():
    """The 3D thumbnail must not look like a garment wrapped around a block.

    The top/bottom caps of the body are the shoulders and the waist; keeping them
    filled made the torso read as solid ("속이 찬") from the 45-degree camera. They
    are cleared for the thumbnail only - the real render keeps them.
    """
    import base64
    import io

    from PIL import Image

    from skinmaker.format import get_layout

    c = TestClient(mod.app)
    d = c.get("/api/defaults").json()
    r = c.post("/api/variants", json={"key": "top_garment", "combo": d["combo"], "masks": d["masks"]})
    assert r.status_code == 200, r.text
    values = {v["value"]: v for v in r.json()["values"]}
    lay = get_layout("classic")

    def image(v):
        return Image.open(io.BytesIO(base64.b64decode(v["skin"].split(",", 1)[1]))).convert("RGBA")

    def opaque(im, part, face, layer=0):
        f = lay.face(part, face, layer)
        return sum(1 for y in range(f.h) for x in range(f.w) if im.getpixel((f.x + x, f.y + y))[3] > 0)

    tee = image(values["tee"])
    # The shoulders and the waist are open, so the shirt reads as a shell.
    assert opaque(tee, "body", "top") == 0, "the shoulder cap must be clear"
    assert opaque(tee, "body", "bottom") == 0, "the waist cap must be clear"
    # ...while the garment itself is still there.
    assert opaque(tee, "body", "front") > 0
    assert opaque(tee, "r_arm", "front") > 0


def test_editor_fetches_always_send_the_auth_cookie():
    """A 401 must not happen just because a request forgot the cookie.

    The editor authenticates with a cookie, so every XHR must opt into
    same-origin credentials. Two places used to rely on the fetch default
    (which happens to be same-origin) and the three.js TextureLoader used
    withCredentials = false, so the 3D skin 401'd even after a successful
    login - the authorisation succeeded and the view stayed empty.
    """
    from pathlib import Path

    app_js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    # Both fetch helpers name it explicitly rather than inheriting the default.
    assert app_js.count("credentials: 'same-origin'") >= 2

    viewer_js = Path("tools/mask_editor/viewer.js").read_text(encoding="utf-8")
    assert "setWithCredentials" in viewer_js, (
        "the 3D texture loader must send the auth cookie"
    )


def test_editor_scripts_have_no_parenthesised_for_of_lists():
    """`for (const x of ('#a', '#b'))` is the comma operator, not an array.

    It yields only '#b', and for...of then walks that STRING character by
    character, so `$('#')` throws a SyntaxError. That exception aborted boot()
    inside bindButtons(), leaving the atlas and the 3D view permanently blank -
    the "skin never loads" report (2026-12-03). Every list in a for...of must be
    a real array literal.
    """
    import re
    from pathlib import Path

    # A quoted string literal at the start of the parenthesised list is what makes
    # it a comma expression; `(state.models || [])` is a harmless array expression.
    pat = re.compile(r"for\s*\(\s*(?:const|let|var)\s+\w+\s+of\s*\(\s*['\"]")
    for path in sorted(Path("tools/mask_editor").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        hits = [m.group(0) for m in pat.finditer(text)]
        assert not hits, f"{path.name}: parenthesised for...of list: {hits}"


def test_app_imports_every_selection_helper_it_uses():
    """A helper used but not imported throws ReferenceError at the call site.

    The pixel editor's helpers (OVERLAY_SIZE, strokeAllowed, emptyOverlayGrid,
    hexToRgb, rgbToHex, overlayCellFor, sameOverlayCell) once fell out of app.js's
    import list. The mask editor kept working, so the page looked healthy, but
    every pixel-mode stroke threw and the brush appeared dead.
    """
    import re
    from pathlib import Path

    app_js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    sel_js = Path("tools/mask_editor/selection.js").read_text(encoding="utf-8")

    exported = set(re.findall(r"export\s+(?:const|function|class)\s+([A-Za-z0-9_]+)", sel_js))
    m = re.search(r"import\s*\{([^}]+)\}\s*from\s*'\./selection\.js'", app_js)
    assert m, "app.js must import from selection.js"
    # Strip line comments before splitting so prose inside the braces is ignored.
    body = re.sub(r"//[^\n]*", "", m.group(1))
    imported = {n.split(" as ")[0].strip() for n in body.split(",") if n.strip()}

    missing = imported - exported
    assert not missing, f"app.js imports names selection.js does not export: {sorted(missing)}"

    # And the reverse: every selection export the code calls must be imported.
    code = re.sub(r"^import[^;]*;", "", app_js, flags=re.S | re.M)
    called = set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", code))
    used_but_not_imported = (called & exported) - imported
    assert not used_but_not_imported, (
        f"app.js calls selection helpers it never imported: {sorted(used_but_not_imported)}"
    )


def test_viewer_overlays_are_arranged_as_asked():
    """One L1/L2 button, its target band beside it, undo/redo top-right.

    The viewer used to carry a second L1/L2 chip at the top right and repeat the
    layer there, and undo/redo sat in the 기록 tool group away from the canvas.
    """
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")

    def rule(sel: str) -> str:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        return m.group(1) if m else ""

    # The edit-target band is anchored to the LEFT, next to the layer button.
    target = rule(".viewerTarget")
    # Right of the layer button. The button reads "레이어 1/2" (was "L1/L2" at
    # 64px), so the band must start past its ~90px width.
    left = re.search(r"left:\s*(\d+)px", target)
    assert left and int(left.group(1)) >= 100, "the target band must sit right of the layer button"
    assert "right: auto" in target, "it must not be pinned to the right edge"

    # Only one layer control exists: the button, not also a chip in the band.
    target_js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    block = target_js[target_js.index("function renderViewerTarget"):]
    block = block[: block.index("\n}\n")]
    # Ignore comments: the doc comment still explains what was removed.
    code = "\n".join(line.split("//")[0] for line in block.splitlines())
    assert "createElement('b')" not in code, "no second layer chip in the band"
    assert "state.layer3d" not in code, "the layer is shown by the button alone"

    # Undo/redo live over the viewer, top right (the bar now carries the corner).
    bar = rule(".viewerBar")
    assert "right: 10px" in bar and "top: 10px" in bar
    assert 'id="undoBtn"' in html and 'id="redoBtn"' in html
    viewer_start = html.index('<div id="viewer">')
    viewer_end = html.index("</section>", viewer_start)
    assert 'id="undoBtn"' in html[viewer_start:viewer_end], "undo must be inside the viewer"
    # ...and no longer in the 기록 tool group.
    tools_start = html.index('<aside class="panel controls">')
    assert 'id="undoBtn"' not in html[tools_start:]


def test_both_l2_buttons_use_the_atlas_label_orange():
    """L2 means the same orange everywhere; it used to be a darker red-brown."""
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")
    atlas = Path("tools/mask_editor/atlas.js").read_text(encoding="utf-8")
    label = re.search(r"L2:.*?label: '(#[0-9a-f]{6})'", atlas, re.S).group(1)

    m = re.search(r'\.maskTargetBar \.mtLayer\[data-layer="L2"\]\s*\{([^}]*)\}', html)
    assert label in m.group(1), f"atlas L2 button must use {label}"
    m = re.search(r'\.layer3dBtn\[data-layer="L2"\]\s*\{([^}]*)\}', html)
    assert label in m.group(1), f"3D L2 button must use {label}"


def test_editor_button_labels_are_readable():
    """Light-filled buttons must not inherit the dark drop shadow, and must pass AA.

    The global `button` rule sets `text-shadow: 2px 2px 0 rgba(0,0,0,.75)`. On the
    three mode/layer buttons (light yellow, purple, orange) that shadow lands on
    the glyphs and the labels became hard to read (2026-12-03).
    """
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")

    def rule(sel: str) -> str:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        return m.group(1) if m else ""

    for sel in ("#maskModeBtn2", "#pixelModeBtn", ".layer3dBtn"):
        body = rule(sel)
        assert body, f"{sel} rule missing"
        assert "text-shadow: none" in body, f"{sel} still inherits the dark drop shadow"

    def lum(hex_colour: str) -> float:
        h = hex_colour.lstrip("#")
        parts = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def ratio(a: str, b: str) -> float:
        la, lb = lum(a), lum(b)
        hi, lo = max(la, lb), min(la, lb)
        return (hi + 0.05) / (lo + 0.05)

    def colours(sel: str) -> tuple[str, str]:
        body = rule(sel)
        # Anchor on the property name so `border-color` is not mistaken for `color`.
        bg = re.search(r"(?:^|;|\s)background:\s*(#[0-9a-fA-F]{6})", body)
        fg = re.search(r"(?:^|;|\s)color:\s*(#[0-9a-fA-F]{6})", body)
        assert bg and fg, f"{sel} needs explicit background and color"
        return bg.group(1), fg.group(1)

    # WCAG AA for normal text.
    for sel in ("#maskModeBtn2", "#pixelModeBtn"):
        bg, fg = colours(sel)
        assert ratio(bg, fg) >= 4.5, f"{sel}: {ratio(bg, fg):.2f}:1 is below AA"

    # The 3D layer button's two states both need to be readable. Its L1 fill is an
    # rgba() over the dark viewer, so the effective colour is checked directly.
    l1 = rule(".layer3dBtn")
    l1_fg = re.search(r"(?:^|;|\s)color:\s*(#[0-9a-fA-F]{6})", l1).group(1)
    assert ratio("1d2a44", l1_fg) >= 4.5, f"L1 button: {ratio('1d2a44', l1_fg):.2f}:1"
    l2 = rule('.layer3dBtn[data-layer="L2"]')
    l2_bg = re.search(r"(?:^|;|\s)background:\s*(#[0-9a-fA-F]{6})", l2).group(1)
    l2_fg = re.search(r"(?:^|;|\s)color:\s*(#[0-9a-fA-F]{6})", l2).group(1)
    assert ratio(l2_bg, l2_fg) >= 4.5, f"L2 button: {ratio(l2_bg, l2_fg):.2f}:1"


def test_pixel_tools_live_over_the_viewer():
    """The pixel-direct tools sit under undo/redo; the attribute panel has none.

    The round swatch and its quick-colour ring were in the right-hand attribute
    panel, and the tool group was in the left toolbar - far from the canvas being
    painted. They are now an icon toolbar over the viewer: pencil, eraser, 1/2/3px,
    a square colour picker and an eyedropper.
    """
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")

    def rule(sel: str) -> str:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        return " ".join(m.group(1).split()) if m else ""

    # Inside the viewer element.
    start = html.index('<div id="viewer">')
    end = html.index("</section>", start)
    viewer = html[start:end]
    assert 'id="pixelTools"' in viewer, "the tool group must live inside #viewer"
    assert 'id="pixelPaintBtn"' in viewer and 'id="pixelEraseBtn"' in viewer
    assert 'id="pixelColor"' in viewer and 'id="eyedropperBtn"' in viewer
    for size in ("1px", "2px", "3px"):
        assert size in viewer, f"brush size {size} must be a text button"

    # Same row as undo/redo: a horizontal bar, not a second column below it.
    bar = rule(".viewerBar")
    assert "top: 10px" in bar and "right: 10px" in bar
    tools = rule(".viewerTools")
    assert "display: flex" in tools
    assert "position: absolute" not in tools, "the bar positions it, not the tools"
    # The tool buttons stack downward; the brush sizes stay a row.
    assert "flex-direction: column" in tools, "tools are a vertical column"
    # ...and the whole cluster sits UNDER undo/redo, not beside it. Use the LAST
    # declaration: a later `flex-direction` wins in the browser.
    bar_dir = re.findall(r"flex-direction:\s*(\w+)", rule(".viewerBar"))
    assert bar_dir and bar_dir[-1] == "column", f"viewer bar stacks vertically: {bar_dir}"
    # No framing box around the tools: they sit straight on the viewer.
    # `box-sizing: border-box` contains the word too, so match the property.
    assert not re.search(r"(^|;)\s*border\s*:", tools), f"no frame on the tool box: {tools}"
    assert not re.search(r"(^|;)\s*background\s*:", tools), "no panel fill either"

    # The removed side-panel controls are gone from the markup...
    for dead in ("pixelSwatch", "pixelRing", "pixelColorHidden", "eyedropperSide",
                 "pixelClearSide", "pixelSide"):
        assert dead not in html, f"{dead} should no longer exist"
    # ...and the pixel tool group is not in the left toolbar any more.
    tools_panel = html.index('<aside class="panel controls">')
    assert 'id="pixelTools"' not in html[tools_panel:]


def test_pixel_mode_button_is_named_for_what_it_does():
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")
    assert "픽셀 직접 수정" in html
    assert ">직접 에디터<" not in html


def test_pixel_tool_icons_are_svg_on_white_rounded_chips():
    """Tool buttons are white rounded squares carrying inline SVG icons.

    The glyphs (✏ / ⌫ / 💧) rendered differently per font, and the dark bevel
    buttons were hard to read over the viewer.
    """
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")
    start = html.index('<div class="viewerTools"')
    # the block ends at the colour input, which is its last child
    block = html[start: html.index("/>", html.index('class="pixColor"', start))]

    # Inline SVG, not a font glyph.
    # hand (2026-12-03) / paint / erase / eyedropper
    assert block.count("<svg viewBox") == 4, "hand/paint/erase/eyedropper need SVG icons"
    for glyph in ("✏", "⌫", "💧"):
        assert glyph not in block, f"{glyph} is a font glyph, not an icon"

    def rule(sel: str) -> str:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        return " ".join(m.group(1).split()) if m else ""

    # Match the rule that DEFINES the chip, not the layout override.
    import re as _re
    m = _re.search(r"(?m)^\.pixTool\s*\{([^}]*)\}", html)
    tool = " ".join(m.group(1).split()) if m else ""
    assert "background: #ffffff" in tool, "tool chips are white"
    assert "border-radius: 7px" in tool, "rounded square, not a hard corner"
    assert "text-shadow: none" in tool
    # The icon must inherit the chip's dark ink rather than a fixed colour.
    assert "stroke=\"currentColor\"" in block

    # The colour input must beat the generic `input[type=color]` rule (44x30, dark).
    color = rule('#pixelTools input[type="color"].pixColor')
    assert "background: #ffffff" in color
    # Square, the same footprint as a tool chip, so the column lines up.
    assert "width: 34px" in color and "height: 34px" in color


def test_pixel_tools_share_the_redo_row_and_are_exclusive():
    """One horizontal bar: undo/redo then the tools; one tool active at a time."""
    import re
    from pathlib import Path

    html = Path("tools/mask_editor/index.html").read_text(encoding="utf-8")
    js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")

    bar = html[html.index('<div class="viewerBar"'): html.index('<div class="styleCats"')]
    assert 'id="undoBtn"' in bar and 'id="pixelTools"' in bar, "both on one row"
    assert bar.count('id="pixelPaintBtn"') == 1, "exactly one paint button"
    assert bar.count('id="eyedropperBtn"') == 1

    def rule(sel: str) -> str:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        return " ".join(m.group(1).split()) if m else ""

    assert "flex-direction: row" in rule(".viewerBar") or "display: flex" in rule(".viewerBar")
    # The history cluster must no longer pin itself to the corner: the bar owns it.
    hist = rule(".viewerHistory")
    assert "position: absolute" not in hist

    # One exclusive tool: a single setter drives all three buttons.
    assert "function setPixelTool(" in js
    assert "state.eyedropper = tool === 'eyedropper'" in js
    # The old independent toggle must be gone.
    assert "state.eyedropper = !state.eyedropper" not in js


def test_eyedropper_samples_the_skin_not_only_the_drawing():
    """Sampling must fall back to the rendered skin under the drawing."""
    from pathlib import Path

    js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    block = js[js.index("function sampleColor"):]
    block = block[: block.index("\n}\n")]
    assert "overlayAt(x, y)" in block, "a painted cell wins"
    assert "baseImageData()" in block, "the rendered skin must be sampled too"
    assert "baseTone(" in block, "a render texel snaps to the face's main tone"
    assert "sampleColor(" in js[js.index("function pickOverlayColor"):][:200]


def test_3d_eyedropper_falls_through_transparent_l2():
    """On bare skin the L2 shell is transparent; the pick must reach L1.

    It used to read only the layer the 3D button paints (L2 by default), so after
    a reload only hand-drawn pixels could be picked (2026-12-03)."""
    from pathlib import Path

    js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    block = js[js.index("function eyedrop3d"):]
    block = block[: block.index("\n}\n")]
    assert "['L2', 'L1']" in block
    assert "pickOverlayColor(" in block


def test_undo_restores_pixel_editor_cells():
    """Pixel strokes are recorded as overlay entries; undo/redo must replay them.

    applyCommand had no overlay branch, so undo in the pixel editor did nothing
    to the model and wrote a junk `undefined` mask key that then failed the save
    (2026-12-03)."""
    from pathlib import Path

    js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    record = js[js.index("function paintOverlay"):]
    record = record[: record.index("\n}\n")]
    assert "overlay: true" in record, "paintOverlay records overlay entries"
    apply = js[js.index("function applyCommand"):]
    apply = apply[: apply.index("\n}\n")]
    assert "if (c.overlay)" in apply
    assert "overlayGrid()[c.y][c.x]" in apply
    # The overlay branch must come before the mask fallthrough.
    assert apply.index("if (c.overlay)") < apply.index("ensureGrid(")


def test_save_backs_up_the_previous_draft(tmp_path):
    """Saving overwrites the draft; the draft before each save is kept aside.

    An accidental save of a test scribble could not be undone (2026-12-03)."""
    import json
    c = TestClient(mod.app)
    draft = tmp_path / "attribute_masks.json"
    backups = tmp_path / mod.DRAFT_BACKUP_DIR

    # First save: no draft yet, nothing to back up.
    assert c.post("/api/save", json={"masks": {}}).json()["backup"] is None
    first = draft.read_text(encoding="utf-8")

    # A save that changes the draft keeps the old one, byte for byte.
    scribble = {"overlay": {"grid": [[None] * 64 for _ in range(64)]}}
    scribble["overlay"]["grid"][0][0] = [0, 255, 0, 255]
    r = c.post("/api/save", json={"masks": scribble}).json()
    assert r["backup"] and Path(r["backup"]).read_text(encoding="utf-8") == first
    assert json.loads(draft.read_text(encoding="utf-8"))["masks"] == scribble

    # Saving the same thing again adds no backup.
    assert c.post("/api/save", json={"masks": scribble}).json()["backup"] is None
    assert len(list(backups.glob("attribute_masks.*.json"))) == 1


def test_draft_backups_keep_only_the_newest(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "DRAFT_BACKUP_KEEP", 3)
    c = TestClient(mod.app)
    for i in range(6):
        c.post("/api/save", json={"masks": {"overlay": {"grid": None, "n": i}}})
    kept = sorted((tmp_path / mod.DRAFT_BACKUP_DIR).glob("attribute_masks.*.json"))
    assert len(kept) == 3
    # The newest backup is the draft before the last save (n = 4).
    import json
    assert json.loads(kept[-1].read_text(encoding="utf-8"))["masks"]["overlay"]["n"] == 4


def test_dev_style_thumbnails_ignore_the_pixel_editor_drawing():
    """Same rule as the job editor: thumbnails show the style, not the drawing."""
    c = TestClient(mod.app)
    masks = c.get("/api/defaults").json()["masks"]
    grid = [[None] * 64 for _ in range(64)]
    grid[12][10] = [0, 255, 0, 255]
    drawn = dict(masks, overlay={"grid": grid})
    a = c.post("/api/variants", json={"key": "hair_style", "masks": masks}).json()
    b = c.post("/api/variants", json={"key": "hair_style", "masks": drawn}).json()
    assert [v["skin"] for v in a["values"]] == [v["skin"] for v in b["values"]]


def test_english_locale_copies_match_and_the_job_route_serves_them():
    """The engine and the server-message dictionary are used verbatim by the web
    page and the editors (separate builds); the job route serves an allowlist,
    and a module missing from it leaves /edit/{id} blank."""
    from pathlib import Path
    import backend.app as A
    root = Path(__file__).resolve().parent.parent
    pairs = [("tools/mask_editor/i18n.js", "frontend/src/i18n/engine.js"),
             ("tools/mask_editor/i18n_server_en.js", "frontend/src/i18n/server_en.js")]
    for a, b in pairs:
        assert (root / a).read_text(encoding="utf-8") == (root / b).read_text(encoding="utf-8"), (a, b)
    for name in ("i18n.js", "i18n_en.js", "i18n_server_en.js"):
        assert name in A.EDITOR_LIB_FILES, name
    js = (root / "tools/mask_editor/app.js").read_text(encoding="utf-8")
    for name in ("./i18n.js", "./i18n_en.js", "./i18n_server_en.js"):
        assert f"from '{name}'" in js, name


def test_split_preview_serves_base_and_under_layers():
    c = TestClient(mod.app)
    masks = c.get("/api/defaults").json()["masks"]
    r = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "final",
                                     "split": True, "target": "hood.up"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["base"].startswith("/out/") and j["under"].startswith("/out/")
    r = c.post("/api/preview", json={"key": "hood", "value": "up", "masks": masks, "mode": "final", "split": True})
    assert "base" in r.json() and "under" not in r.json()


def test_mask_target_comes_back_after_the_pixel_editor():
    # Entering the pixel editor drops the selected mask (it would only mislead);
    # coming back to the mask editor re-selects it (owner request 2026-12-04).
    app_js = Path("tools/mask_editor/app.js").read_text(encoding="utf-8")
    body = app_js.split("function setEditorMode(mode) {", 1)[1].split("\nfunction ", 1)[0]
    assert "state.lastMaskTarget = { key: state.key, value: state.value };" in body
    assert body.index("state.lastMaskTarget = {") < body.index("clearMaskTarget();")
    assert "setMaskTarget(key, value);" in body
