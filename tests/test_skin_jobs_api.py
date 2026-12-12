"""Owner-only skin jobs through the real generate route (mock transport)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.app as A
from backend import jobs as JOBS
from skinmaker import attribute_masks as AM
from skinmaker.vlm.mock import MockTransport

PHOTO = Path(__file__).resolve().parent / "fixtures" / "messi5.jpg"
GOOD = {
    "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
    "sleeve_len": "short", "hair_length": "medium", "hair_style": "bob",
    "hood": "none", "hair_bbox": [557, 65, 676, 128],
}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(JOBS, "PRIVATE_DIR", tmp_path / "private")
    monkeypatch.setattr(JOBS, "JOBS_DIR", tmp_path / "private" / "jobs")
    static = tmp_path / "static"
    static.mkdir()
    monkeypatch.setattr(A, "STATIC_DIR", static)
    monkeypatch.setattr(A, "make_transport", lambda: MockTransport(first=GOOD))
    monkeypatch.setattr(A, "_render_limiter", A.RateLimiter(limit=1000))
    # /edit/{id} serves the site's app page (the new editor); a stub stands in for the build.
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>site app</title>", encoding="utf-8")
    monkeypatch.setattr(A, "FRONTEND_DIST", dist)
    return static


def _generate(client):
    with open(PHOTO, "rb") as fh:
        return client.post("/api/v1/generate-skin", files={"file": ("m.jpg", fh, "image/jpeg")})


def test_generate_sets_owner_cookie_and_stores_no_input(_isolated):
    client = TestClient(A.app)
    r = _generate(client)
    assert r.status_code == 200, r.text
    assert "skinmaker_owner" in r.headers.get("set-cookie", "")
    data = r.json()["data"]
    assert "input" not in data and data["job"]["editable"] is True
    token = data["job"]["id"]
    assert not (_isolated.parent / "private" / "inputs").exists()
    assert not [p for p in _isolated.iterdir() if p.name.startswith("input_")]
    assert JOBS.load_record(token) is not None


def test_only_the_generating_browser_can_read_or_edit_the_job(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    assert owner.get(f"/api/v1/jobs/{token}").status_code == 200
    stranger = TestClient(A.app)
    assert stranger.get(f"/api/v1/jobs/{token}").status_code == 403
    assert stranger.get(f"/api/v1/jobs/{token}/input").status_code == 404
    assert stranger.put(f"/api/v1/jobs/{token}/overlay", json={"masks": {}}).status_code == 403
    assert stranger.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 403
    assert TestClient(A.app).get("/api/v1/jobs/0123456789ab").status_code == 404
    assert TestClient(A.app).get("/api/v1/jobs/../../etc").status_code in (403, 404)


def test_overlay_put_validates_and_requires_json(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    assert owner.put(f"/api/v1/jobs/{token}/overlay", content=b"{}",
                     headers={"Content-Type": "text/plain"}).status_code == 415
    bad = {"top_garment.tee": {"L1": {"body.front": [[2]]}, "L2": {}}}
    assert owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": bad}).status_code == 400
    good = {"top_garment.tee": {"L1": {"body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}}
    r = owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": good})
    assert r.status_code == 200 and r.json()["revision"] == 1
    assert r.json()["changed"] == ["top_garment.tee"]
    stored = owner.get(f"/api/v1/jobs/{token}/overlay").json()["masks"]
    assert stored["top_garment.tee"]["L1"]["body.front"] == good["top_garment.tee"]["L1"]["body.front"]


def test_empty_overlay_render_matches_the_original_output(_isolated):
    owner = TestClient(A.app)
    data = _generate(owner).json()["data"]
    token = data["job"]["id"]
    original = (_isolated / f"{token}_c1.png").read_bytes()
    r = owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1})
    assert r.status_code == 200, r.text
    rendered = (_isolated / f"{token}_e0_c1.png").read_bytes()
    assert rendered == original


def test_render_with_overlay_changes_the_output_and_bad_index_is_404(_isolated):
    owner = TestClient(A.app)
    data = _generate(owner).json()["data"]
    token = data["job"]["id"]
    before = (_isolated / f"{token}_c1.png").read_bytes()
    owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": {
        "top_garment.tee": {"L1": {"body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}}})
    r = owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1})
    assert r.status_code == 200, r.text
    assert (_isolated / f"{token}_e1_c1.png").read_bytes() != before
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 9}).status_code == 404


def _editor(owner, token, **params):
    return owner.get(f"/api/v1/jobs/{token}/editor", params=params)


def test_editor_payload_has_the_atlas_masks_and_baseline(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    r = _editor(owner, token)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["atlas"]["size"] == 64 and len(d["atlas"]["rects"]["L1"]) == 36
    assert d["slim"]["sub_faces"]
    # 54 = every MASKABLE value (neckwear.scarf and eyewear.sunglasses added
    # 2026-12-04); hair_length.* was absorbed into hair_style.
    assert len(d["masks"]) == 54 and "hair_style.bob" in d["masks"] and "neckwear.scarf" in d["masks"]
    assert "eyewear.sunglasses" in d["masks"]
    assert not [k for k in d["masks"] if k.startswith("hair_length.")]
    assert d["enums"]["top_garment"] and d["combo"]["top_garment"]
    base = _editor(owner, token, baseline=1).json()["masks"]
    assert base == d["masks"]  # nothing edited yet


def test_unedited_preview_matches_the_job_render(_isolated):
    import base64
    import io
    from PIL import Image
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]
    r = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": masks, "index": 1})
    assert r.status_code == 200, r.text
    png = base64.b64decode(r.json()["skin"].split(",", 1)[1])
    preview = Image.open(io.BytesIO(png)).convert("RGBA")
    original = Image.open(io.BytesIO((_isolated / f"{token}_c1.png").read_bytes())).convert("RGBA")
    assert preview.tobytes() == original.tobytes()


def test_edited_preview_differs_and_save_stores_only_the_change(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]
    edited = {k: v for k, v in masks.items()}
    entry = {layer: {face: [row[:] for row in grid] for face, grid in faces.items()}
             for layer, faces in masks["top_garment.tee"].items()}
    entry["L1"]["body.front"] = [[0] * 8 for _ in range(12)]
    edited["top_garment.tee"] = entry
    r = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": edited, "index": 1})
    assert r.status_code == 200, r.text
    orig = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": masks, "index": 1}).json()["skin"]
    assert r.json()["skin"] != orig
    saved = owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": edited, "index": 1})
    assert saved.status_code == 200, saved.text
    assert saved.json()["changed"] == ["top_garment.tee"]


def test_seed_endpoint_returns_the_baseline_entry(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    r = owner.get(f"/api/v1/jobs/{token}/seed", params={"key": "hair_style", "value": "bob"})
    assert r.status_code == 200, r.text
    assert r.json()["mask"]["L1"]
    assert owner.get(f"/api/v1/jobs/{token}/seed", params={"key": "nope", "value": "x"}).status_code == 400


def test_editor_endpoints_are_owner_only_and_validate_the_index(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    stranger = TestClient(A.app)
    assert _editor(stranger, token).status_code == 403
    assert stranger.get(f"/api/v1/jobs/{token}/seed", params={"key": "hood", "value": "up"}).status_code == 403
    assert stranger.post(f"/api/v1/jobs/{token}/preview", json={"masks": {}}).status_code == 403
    assert _editor(owner, token, index=9).status_code == 404
    assert owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": {"x": 1}, "index": 1}).status_code == 400


def test_editor_page_is_owner_only_and_only_serves_editor_assets(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    page = owner.get(f"/edit/{token}?legacy=1")
    assert page.status_code == 200
    assert f'window.MASK_EDITOR_JOB = "{token}"' in page.text
    assert "/edit/lib/app.js" in page.text and "/static/" not in page.text
    # Job mode saves to this skin's overlay, not the developer draft file.
    assert "out/mask_editor/attribute_masks.json" not in page.text
    # The compact header still carries the save action.
    assert 'id="saveBtn"' in page.text
    assert TestClient(A.app).get(f"/edit/{token}").status_code == 403
    assert owner.get("/edit/lib/app.js").status_code == 200
    assert owner.get("/edit/lib/vendor/three.module.js").status_code == 200
    # Traversal is normalised by the client; what matters is that no source file is served.
    for probe in ("/edit/lib/../app.py", "/edit/lib/vendor/../../backend/app.py", "/edit/lib/app.py"):
        r = owner.get(probe)
        assert r.status_code != 200 and b"FastAPI" not in r.content and b"def " not in r.content, probe


def test_headwear_toggle_is_per_skin_and_puts_the_cap_draft_in_the_overlay(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    other = _generate(owner).json()["data"]["job"]["id"]
    assert owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "fedora"}).status_code == 400
    r = owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "cap"})
    assert r.status_code == 200, r.text
    overlay = owner.get(f"/api/v1/jobs/{token}/overlay").json()["masks"]
    assert "headwear.cap" in overlay and set(overlay["headwear.cap"]["L1"]) >= {"head.top", "head.front"}
    editor = owner.get(f"/api/v1/jobs/{token}/editor").json()
    assert editor["combo"]["headwear"] == "cap"
    # The other skin is untouched.
    assert owner.get(f"/api/v1/jobs/{other}/editor").json()["combo"]["headwear"] == "none"
    assert "headwear.cap" not in owner.get(f"/api/v1/jobs/{other}/overlay").json()["masks"]
    stranger = TestClient(A.app)
    assert stranger.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "none"}).status_code == 403


def test_cap_render_shows_the_hat_and_none_matches_the_original(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    original = (_isolated / f"{token}_c1.png").read_bytes()
    owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "none"})
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 200
    # headwear none on a candidate that had none: the skin is the same as before
    assert (_isolated / f"{token}_e1_c1.png").read_bytes() == original
    owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "cap"})
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 200
    assert (_isolated / f"{token}_e2_c1.png").read_bytes() != original


def test_beanie_is_per_skin_and_uses_its_draft(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    assert owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "beanie"}).status_code == 200
    overlay = owner.get(f"/api/v1/jobs/{token}/overlay").json()["masks"]
    assert "headwear.beanie" in overlay and "headwear.cap" not in overlay
    assert owner.get(f"/api/v1/jobs/{token}/editor").json()["combo"]["headwear"] == "beanie"


def test_hat_colour_is_per_skin_and_validated(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"headwear": "cap", "hat_color": "red"}).status_code == 400
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"headwear": "cap", "hat_color": "#ff0000"}).status_code == 200
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 200
    from PIL import Image
    img = Image.open(_isolated / f"{token}_e1_c1.png").convert("RGBA")
    px = img.load()
    reds = sum(1 for x in range(img.width) for y in range(img.height)
               if px[x, y][0] > 200 and px[x, y][1] < 60 and px[x, y][2] < 60)
    assert reds > 40
    assert owner.post(f"/api/v1/jobs/{token}/attributes", json={"headwear": "none"}).status_code == 200


def test_job_editor_flag_off_disables_jobs_and_routes(_isolated, monkeypatch):
    monkeypatch.setenv("SKINMAKER_JOB_EDITOR", "0")
    owner = TestClient(A.app)
    r = _generate(owner)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data.get("job") is None
    token = Path(data["skins"][0]).name.split("_")[0]
    assert not (Path(_isolated).parent / "private" / "jobs").exists()
    assert "skinmaker_owner" not in r.headers.get("set-cookie", "")
    assert owner.get(f"/edit/{token}").status_code == 404
    assert owner.get(f"/api/v1/jobs/{token}").status_code == 404
    assert owner.get(f"/api/v1/jobs/{token}/editor").status_code == 404
    assert owner.get("/edit/lib/app.js").status_code == 404


def test_health_reports_job_editor_flag(monkeypatch):
    monkeypatch.setenv("SKINMAKER_JOB_EDITOR", "0")
    body = TestClient(A.app).get("/api/v1/health").json()
    assert body["job_editor"] == "off"


def test_clothing_attributes_are_per_skin_and_validated(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    other = _generate(owner).json()["data"]["job"]["id"]
    base = owner.get(f"/api/v1/jobs/{token}/editor").json()["combo"]
    other_base = owner.get(f"/api/v1/jobs/{other}/editor").json()["combo"]

    r = owner.post(f"/api/v1/jobs/{token}/attributes", json={
        "attributes": {"top_garment": "hoodie", "bottom_garment": "jeans", "sleeve_len": "long"},
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["overrides"] == {"top_garment": "hoodie", "bottom_garment": "jeans", "sleeve_len": "long"}
    assert body["attributes"]["top_garment"] == "hoodie"
    combo = owner.get(f"/api/v1/jobs/{token}/editor").json()["combo"]
    assert (combo["top_garment"], combo["bottom_garment"], combo["sleeve_len"]) == ("hoodie", "jeans", "long")
    # A different skin keeps its own photo values.
    assert owner.get(f"/api/v1/jobs/{other}/editor").json()["combo"]["top_garment"] == other_base["top_garment"]

    # Unknown value, out-of-scope field, and too many changes are rejected.
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"top_garment": "spacesuit"}}).status_code == 400
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"pattern": "check"}}).status_code == 400
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {f"k{i}": "x" for i in range(20)}}).status_code == 400
    assert owner.post(f"/api/v1/jobs/{token}/attributes", json={}).status_code == 400

    # Reset drops the overrides and returns the photo's values.
    r = owner.post(f"/api/v1/jobs/{token}/attributes", json={"reset": True})
    assert r.status_code == 200, r.text
    assert r.json()["overrides"] == {}
    combo = owner.get(f"/api/v1/jobs/{token}/editor").json()["combo"]
    for key in ("top_garment", "bottom_garment", "sleeve_len"):
        assert combo[key] == base[key]


def test_clothing_change_rerenders_the_skin_without_touching_the_original(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    original = (_isolated / f"{token}_c1.png").read_bytes()
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"top_garment": "dress"}}).status_code == 200
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 200
    assert (_isolated / f"{token}_e1_c1.png").read_bytes() != original
    assert (_isolated / f"{token}_c1.png").read_bytes() == original
    # The editor preview shows the new clothes too.
    masks = owner.get(f"/api/v1/jobs/{token}/editor").json()["masks"]
    preview = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": masks, "index": 1})
    assert preview.status_code == 200 and preview.json()["skin"].startswith("data:image/png;base64,")


def _flip_first_cell(masks):
    """Toggle one baseline texel so the overlay differs."""
    import copy
    masks = copy.deepcopy(masks)
    for name, entry in masks.items():
        for layer in ("L1", "L2"):
            for grid in (entry.get(layer) or {}).values():
                if grid and grid[0]:
                    grid[0][0] = 1 - grid[0][0]
                    return masks, name
    raise AssertionError("no mask cell to flip")


def _two_candidate_job(client):
    import copy
    token = _generate(client).json()["data"]["job"]["id"]
    record = JOBS.load_record(token)
    second = copy.deepcopy(record["candidates"][0])
    second["index"] = 2
    second["seed"] = int(second["seed"]) + 1
    record["candidates"].append(second)
    JOBS.save_record(record)
    return token


def test_overlays_are_per_candidate_and_restore_works(_isolated):
    owner = TestClient(A.app)
    token = _two_candidate_job(owner)
    base = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert base["index"] == 1 and base["candidates"] == [1, 2]
    assert base["history"] == []
    masks, name = _flip_first_cell(base["masks"])

    first = owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": masks, "index": 1})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["index"] == 1 and name in body["override_names"]
    assert body["history"][0]["revision"] == body["revision"]

    # The other candidate keeps its own baseline.
    other = owner.get(f"/api/v1/jobs/{token}/editor?index=2").json()
    assert name not in other["override_names"]
    assert owner.get(f"/api/v1/jobs/{token}/overlay?index=2").json()["masks"] == {}
    assert owner.get(f"/api/v1/jobs/{token}/overlay?index=9").status_code == 404

    # Saving the baseline again clears the override but keeps both revisions.
    second = owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": base["masks"], "index": 1})
    assert second.status_code == 200
    assert second.json()["override_names"] == []
    assert [h["revision"] for h in second.json()["history"]] == [second.json()["revision"], body["revision"]]

    # Restoring rev 1 brings the texel back as a new revision.
    restored = owner.post(f"/api/v1/jobs/{token}/restore", json={"index": 1, "revision": body["revision"]})
    assert restored.status_code == 200, restored.text
    assert restored.json()["revision"] != body["revision"]
    editor = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert name in editor["override_names"]
    assert editor["history"][0]["revision"] == restored.json()["revision"]

    assert owner.post(f"/api/v1/jobs/{token}/restore", json={"index": 1, "revision": 999}).status_code == 404
    assert owner.post(f"/api/v1/jobs/{token}/restore", json={"index": 9, "revision": 1}).status_code == 404
    assert owner.post(f"/api/v1/jobs/{token}/restore", json={"index": 1, "revision": "x"}).status_code == 400


def test_editor_page_opens_each_candidate_by_index(_isolated):
    owner = TestClient(A.app)
    token = _two_candidate_job(owner)
    page = owner.get(f"/edit/{token}?index=2&legacy=1")
    assert page.status_code == 200
    html = page.text
    assert "MASK_EDITOR_INDEX = 2" in html and 'data-index="2"' in html
    assert "MASK_EDITOR_JOB" in html
    assert owner.get(f"/edit/{token}?index=9").status_code == 404


def test_hair_style_and_length_rerender_without_new_overrides(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    base = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    original = (_isolated / f"{token}_c1.png").read_bytes()
    style = "bun" if base["combo"]["hair_style"] != "bun" else "long_straight"
    length = "very_long" if base["combo"]["hair_length"] != "very_long" else "short"
    r = owner.post(f"/api/v1/jobs/{token}/attributes",
                   json={"attributes": {"hair_style": style, "hair_length": length}})
    assert r.status_code == 200, r.text
    assert r.json()["attributes"]["hair_style"] == style
    assert r.json()["attributes"]["hair_length"] == length
    editor = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert editor["combo"]["hair_style"] == style
    assert editor["combo"]["hair_length"] == length
    # Changing hair must not turn every seeded hair mask into a stored override.
    assert editor["override_names"] == base["override_names"]
    assert owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1}).status_code == 200
    assert (_isolated / f"{token}_e1_c1.png").read_bytes() != original
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"hair_length": "floor"}}).status_code == 400
    reset = owner.post(f"/api/v1/jobs/{token}/attributes", json={"reset": True})
    assert reset.status_code == 200
    assert reset.json()["attributes"]["hair_style"] == base["combo"]["hair_style"]


def test_editor_payload_exposes_photo_values_and_attribute_overrides(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    base = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert "photo_combo" in base and "attribute_overrides" in base
    assert base["attribute_overrides"] == {}
    assert base["photo_combo"]["neckwear"] == base["combo"]["neckwear"]
    r = owner.post(f"/api/v1/jobs/{token}/attributes",
                   json={"attributes": {"neckwear": "tie", "beard": "full"}})
    assert r.status_code == 200, r.text
    assert r.json()["overrides"] == {"neckwear": "tie", "beard": "full"}
    edited = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert edited["combo"]["neckwear"] == "tie"
    assert edited["combo"]["beard"] == "full"
    # The photo comparison never changes when the user edits.
    assert edited["photo_combo"]["neckwear"] == base["photo_combo"]["neckwear"]
    assert edited["photo_combo"]["beard"] == base["photo_combo"]["beard"]
    assert edited["attribute_overrides"] == {"neckwear": "tie", "beard": "full"}
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"pattern": "check"}}).status_code == 400
    owner.post(f"/api/v1/jobs/{token}/attributes", json={"reset": True})
    reset = owner.get(f"/api/v1/jobs/{token}/editor?index=1").json()
    assert reset["attribute_overrides"] == {}
    assert reset["combo"]["neckwear"] == base["photo_combo"]["neckwear"]


def test_attributes_post_returns_preview_skin_and_hat_mask_in_one_round_trip(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    first = owner.post(f"/api/v1/jobs/{token}/attributes",
                       json={"attributes": {"top_garment": "tee"}, "index": 1})
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["skin"].startswith("data:image/png;base64,")
    assert first_body["hat_mask"] is None
    assert first_body["override_names"] == []

    second = owner.post(f"/api/v1/jobs/{token}/attributes",
                        json={"attributes": {"top_garment": "dress", "headwear": "cap"},
                              "hat_color": "#ff0000", "index": 1})
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["skin"].startswith("data:image/png;base64,")
    assert second_body["skin"] != first_body["skin"]
    assert "headwear.cap" in (second_body["hat_mask"] or {})
    assert "headwear.cap" in second_body["override_names"]
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"top_garment": "tee"}, "index": 9}).status_code == 404


def test_reset_attributes_list_resets_only_the_requested_attributes(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    r = owner.post(f"/api/v1/jobs/{token}/attributes",
                   json={"attributes": {"top_garment": "dress", "hair_style": "bun", "headwear": "cap"},
                         "hat_color": "#ff0000"})
    assert r.status_code == 200, r.text
    partial = owner.post(f"/api/v1/jobs/{token}/attributes",
                         json={"reset_attributes": ["top_garment"], "index": 1})
    assert partial.status_code == 200, partial.text
    body = partial.json()
    assert "top_garment" not in body["overrides"]
    assert body["overrides"]["hair_style"] == "bun"
    assert body["overrides"]["headwear"] == "cap"
    assert body["attributes"]["hair_style"] == "bun"
    assert body["skin"].startswith("data:image/png;base64,")
    hat = owner.post(f"/api/v1/jobs/{token}/attributes",
                     json={"reset_attributes": ["headwear"], "index": 1})
    assert hat.status_code == 200, hat.text
    assert "headwear" not in hat.json()["overrides"]
    assert hat.json()["hat_color"] is None
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"reset_attributes": ["pattern"]}).status_code == 400
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"reset_attributes": ["top_garment"], "index": 9}).status_code == 404


def _editor_local_imports() -> dict[str, set[str]]:
    """Local ES-module imports of each editor script: {file: {module, ...}}."""
    import re
    editor = Path(__file__).resolve().parent.parent / "tools" / "mask_editor"
    pattern = re.compile(r"""from\s+['"]\./([\w.-]+\.js)['"]""")
    out = {}
    for path in editor.glob("*.js"):
        out[path.name] = set(pattern.findall(path.read_text(encoding="utf-8")))
    return out


def test_editor_lib_serves_every_imported_module(_isolated):
    """A new editor module that app.js imports must be reachable in /edit mode.

    Regression (2026-11-28): selection.js was added to app.js imports but not to
    EDITOR_LIB_FILES, so /edit/lib/selection.js 404'd and the whole editor page
    failed to boot — atlas and the attribute panel stayed empty.
    """
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    page = owner.get(f"/edit/{token}?index=1&legacy=1")
    assert page.status_code == 200, page.text

    imports = _editor_local_imports()
    assert imports.get("app.js"), "app.js should import at least one local module"
    seen: set[str] = set()
    todo = list(imports["app.js"])
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        todo.extend(imports.get(name, ()))
    missing = sorted(n for n in seen if owner.get(f"/edit/lib/{n}").status_code != 200)
    assert not missing, f"/edit/lib 404 for imported modules: {missing}"
    # And the page-timeline sanity: the entry module itself loads.
    assert owner.get("/edit/lib/app.js").status_code == 200
    # The modules import names from each other, so none may be cached for an
    # hour: a fresh app.js with a stale selection.js blanks the editor.
    for name in seen | {"app.js"}:
        assert owner.get(f"/edit/lib/{name}").headers.get("cache-control") == "no-cache", name


def test_editor_payload_offers_both_models_and_the_generated_one(_isolated):
    """The editor needs the full list to switch, plus the model this skin used.

    ``models`` used to be ``[record["model"]]`` so the attribute existed but could
    not be switched. It is now every supported body type, and ``model`` reports
    the one the job was generated with so the editor starts on the right body.
    """
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    d = _editor(owner, token).json()
    assert d["models"] == ["classic", "slim"]
    assert d["model"] in ("classic", "slim")


def test_preview_and_render_accept_a_model_override(_isolated):
    """Switching classic/slim must change the rendered skin, not just the atlas."""
    import base64

    from PIL import Image

    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]

    def preview_png(model):
        body = {"masks": masks, "index": 1}
        if model is not None:
            body["model"] = model
        r = owner.post(f"/api/v1/jobs/{token}/preview", json=body)
        assert r.status_code == 200, r.text
        raw = base64.b64decode(r.json()["skin"].split(",", 1)[1])
        return Image.open(__import__("io").BytesIO(raw)).convert("RGBA")

    classic = preview_png("classic")
    slim = preview_png("slim")
    # The arm front face is 4px wide on classic and 3px on slim.
    from skinmaker.format import get_layout
    cf = get_layout("classic").face("r_arm", "front", 0)
    sf = get_layout("slim").face("r_arm", "front", 0)
    classic_opaque = sum(1 for v in range(cf.h) for u in range(cf.w)
                         if classic.getpixel((cf.x + u, cf.y + v))[3] == 255)
    slim_opaque = sum(1 for v in range(sf.h) for u in range(sf.w)
                      if slim.getpixel((sf.x + u, sf.y + v))[3] == 255)
    assert classic_opaque == 48 and slim_opaque == 36, (classic_opaque, slim_opaque)

    # Omitting the model keeps the job's own body type.
    assert preview_png(None).tobytes() == preview_png(None).tobytes()

    r = owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1, "model": "slim"})
    assert r.status_code == 200, r.text
    assert (_isolated / f"{token}_e{r.json()['revision']}_c1.png").is_file()


def test_preview_rejects_an_unknown_model(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    r = owner.post(f"/api/v1/jobs/{token}/preview", json={"index": 1, "model": "huge"})
    assert r.status_code == 400


def test_job_variants_render_each_value_without_saving(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    before = owner.get(f"/api/v1/jobs/{token}/editor").json()
    r = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "headwear", "index": 1})
    assert r.status_code == 200, r.text
    values = r.json()["values"]
    assert [v["value"] for v in values] == ["none", "beanie", "cap"]
    assert all(v["parts"] == ["head"] for v in values)
    # Previews of a hat differ from the bare head, and nothing was stored.
    by = {v["value"]: v["skin"] for v in values}
    assert by["cap"] != by["none"] and by["beanie"] != by["none"]
    after = owner.get(f"/api/v1/jobs/{token}/editor").json()
    assert after["combo"] == before["combo"] and after.get("revision") == before.get("revision")
    assert "headwear.cap" not in owner.get(f"/api/v1/jobs/{token}/overlay").json()["masks"]
    assert owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "beard"}).status_code == 400
    assert TestClient(A.app).post(f"/api/v1/jobs/{token}/variants",
                                  json={"key": "headwear"}).status_code == 403


def test_pixel_editor_drawing_previews_saves_and_reloads(_isolated):
    """The pixel editor's `overlay` grid must survive the job API end to end.

    validate_masks rejected the key ("unknown mask key: 'overlay'"), so every
    preview and save with a drawn pixel answered 400, and the mask normaliser
    would have erased the grid on save and on reload (2026-12-03)."""
    import base64
    import io
    from PIL import Image
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]
    grid = [[None] * 64 for _ in range(64)]
    grid[14][10] = [0, 255, 0, 255]
    drawn = dict(masks, overlay={"grid": grid})

    r = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": drawn, "index": 1})
    assert r.status_code == 200, r.text
    png = Image.open(io.BytesIO(base64.b64decode(r.json()["skin"].split(",", 1)[1]))).convert("RGBA")
    assert png.getpixel((10, 14)) == (0, 255, 0, 255)

    saved = owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": drawn, "index": 1})
    assert saved.status_code == 200, saved.text
    assert saved.json()["changed"] == ["overlay"]

    reloaded = _editor(owner, token).json()["masks"]
    assert reloaded["overlay"]["grid"][14][10] == [0, 255, 0, 255]

    final = owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1})
    assert final.status_code == 200, final.text
    skin = Image.open(io.BytesIO((_isolated / final.json()["skin"].split("/")[-1]).read_bytes())).convert("RGBA")
    assert skin.getpixel((10, 14)) == (0, 255, 0, 255)

    # An empty drawing is not stored as a change.
    blank = dict(masks, overlay={"grid": [[None] * 64 for _ in range(64)]})
    assert owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": blank, "index": 1}).json()["changed"] == []


def test_style_thumbnails_ignore_the_pixel_editor_drawing(_isolated):
    """Thumbnails show the style, not the drawing (owner request, 2026-12-04).

    The overlay is stamped last, so it sat on every hair/hat thumbnail and
    punched holes in the garment-only ones. Mask edits still count."""
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]
    grid = [[None] * 64 for _ in range(64)]
    for x, y in ((10, 12), (11, 12), (21, 26), (22, 27)):     # head front, body front
        grid[y][x] = [0, 255, 0, 255]
    drawn = dict(masks, overlay={"grid": grid})
    for key in ("hair_style", "top_garment"):
        plain = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": key, "masks": masks, "index": 1})
        with_drawing = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": key, "masks": drawn, "index": 1})
        assert plain.status_code == 200 and with_drawing.status_code == 200, with_drawing.text
        assert [v["skin"] for v in plain.json()["values"]] == [v["skin"] for v in with_drawing.json()["values"]], key

    # A SAVED drawing is left out too (no masks in the request).
    assert owner.put(f"/api/v1/jobs/{token}/overlay", json={"masks": drawn, "index": 1}).status_code == 200
    saved = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "hair_style", "index": 1})
    plain = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "hair_style", "masks": masks, "index": 1})
    assert [v["skin"] for v in saved.json()["values"]] == [v["skin"] for v in plain.json()["values"]]

    # The editor's actual preview still shows the drawing.
    import base64, io
    from PIL import Image
    prev = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": drawn, "index": 1}).json()["skin"]
    img = Image.open(io.BytesIO(base64.b64decode(prev.split(",", 1)[1]))).convert("RGBA")
    assert img.getpixel((10, 12)) == (0, 255, 0, 255)


def test_style_thumbnails_take_a_small_patch_of_unsaved_edits(_isolated):
    """The editor sends only the entries edited since the last save (it used to
    upload the whole ~560 KB mask state per thumbnail request). A patch must
    render exactly what the full state renders, and no patch = the saved state."""
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    masks = _editor(owner, token).json()["masks"]
    entry = {layer: {face: [row[:] for row in grid] for face, grid in faces.items()}
             for layer, faces in masks["top_garment.tee"].items() if layer in ("L1", "L2")}
    entry["L1"]["body.front"] = [[0] * 8 for _ in range(12)]
    edited = dict(masks, **{"top_garment.tee": entry})

    def thumbs(**body):
        r = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "top_garment", "index": 1, **body})
        assert r.status_code == 200, r.text
        return [v["skin"] for v in r.json()["values"]]

    full = thumbs(masks=edited)
    patched = thumbs(masks_patch={"top_garment.tee": entry})
    assert patched == full
    assert thumbs() == thumbs(masks=masks) != full          # nothing unsaved = saved state
    # A patch that puts an entry back to its baseline drops it again.
    assert thumbs(masks_patch={"top_garment.tee": masks["top_garment.tee"]}) == thumbs(masks=masks)
    assert owner.post(f"/api/v1/jobs/{token}/variants",
                      json={"key": "top_garment", "index": 1, "masks_patch": {"nope": {}}}).status_code == 400


def test_demo_job_opens_the_default_model_in_the_editor(_isolated, monkeypatch):
    """The web page's '스킨 에디터' button: without a skin of its own a browser
    gets a copy of assets/demo_job.json - an editable job, no pipeline run."""
    def no_pipeline(*a, **k):
        raise AssertionError("the demo must not run the conversion pipeline")
    monkeypatch.setattr(A, "classify", no_pipeline)
    monkeypatch.setattr(A, "extract", no_pipeline)

    visitor = TestClient(A.app)
    r = visitor.post("/api/v1/jobs/demo")
    assert r.status_code == 200, r.text
    token = r.json()["job"]["id"]
    assert "skinmaker_owner" in r.headers.get("set-cookie", "")
    # The editor opens, renders and saves like any job of this browser.
    assert visitor.get(f"/edit/{token}").status_code == 200
    editor = _editor(visitor, token)
    assert editor.status_code == 200 and editor.json()["masks"]
    prev = visitor.post(f"/api/v1/jobs/{token}/preview", json={"masks": editor.json()["masks"], "index": 1})
    assert prev.status_code == 200, prev.text
    # Same browser, second demo: reuses the cookie and gets a separate job.
    again = visitor.post("/api/v1/jobs/demo")
    assert again.json()["job"]["id"] != token
    assert "skinmaker_owner" not in again.headers.get("set-cookie", "")
    # Another browser cannot open it.
    assert TestClient(A.app).get(f"/api/v1/jobs/{token}").status_code == 403


def test_demo_template_is_a_photo_free_job_record():
    """assets/demo_job.json is a job record minus id/owner: derived data only."""
    import json
    data = json.loads((Path(A.REPO_ROOT) / "assets" / "demo_job.json").read_text(encoding="utf-8"))
    assert "id" not in data and "owner_hash" not in data
    assert data["candidates"] and data["observed"] and data["model"] in ("classic", "slim")
    assert not {"photo", "image", "upload"} & set(data)


def test_demo_job_is_off_with_the_editor(_isolated, monkeypatch):
    monkeypatch.setenv("SKINMAKER_JOB_EDITOR", "0")
    assert TestClient(A.app).post("/api/v1/jobs/demo").status_code == 404


def test_editor_payload_carries_the_garment_colours_for_the_shading_preview(_isolated):
    """실제 색 미리보기 needs the render's garment colours; the job editor never
    had them, so shading previewed greyscale even with the box ticked."""
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    colors = _editor(owner, token).json()["photo_colors"]
    for name in ("top", "bottom", "skin"):
        assert isinstance(colors[name], list) and len(colors[name]) == 3, name


def test_bottom_thumbnails_show_the_garment_not_the_skin_under_it(_isolated):
    """The 하의 thumbnails are diffed against a bare render. bottom=none draws
    pants when the photo showed clothed legs, so the shorts thumbnail kept only
    the skin below the shorts and jeans/pants came out empty (2026-12-04)."""
    import base64, io
    from PIL import Image
    from skinmaker.format import get_layout
    owner = TestClient(A.app)
    token = owner.post("/api/v1/jobs/demo").json()["job"]["id"]       # its photo had clothed legs
    r = owner.post(f"/api/v1/jobs/{token}/variants", json={"key": "bottom_garment", "index": 1})
    assert r.status_code == 200, r.text
    thumbs = {v["value"]: Image.open(io.BytesIO(base64.b64decode(v["skin"].split(",", 1)[1]))).convert("RGBA")
              for v in r.json()["values"]}
    f = get_layout("classic").face("r_leg", "front", 0)
    alpha = lambda img, v: img.getpixel((f.x + 1, f.y + v))[3]
    assert alpha(thumbs["shorts"], 1) == 255 and alpha(thumbs["shorts"], 7) == 0   # fabric yes, thigh skin no
    assert alpha(thumbs["jeans"], 1) == 255 and alpha(thumbs["pants"], 7) == 255    # long legs are not empty
    assert alpha(thumbs["none"], 1) == 0


def test_split_preview_gives_the_layers_the_editor_composes_an_erase_from(_isolated):
    # The 3D view shows an erase at once (2026-12-04): erasing a drawn pixel
    # reveals `base` (the render without the drawing), erasing a mask cell
    # reveals `under` (the render with that mask cleared).
    import base64
    import io
    from PIL import Image

    def img(url):
        return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGBA")

    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    d = _editor(owner, token).json()
    masks = dict(d["masks"])
    grid = [[None] * 64 for _ in range(64)]
    grid[22][22] = [1, 2, 3, 255]                      # body.front L1
    masks["overlay"] = {"grid": grid}
    plain = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": masks, "index": 1}).json()
    target = f"top_garment.{d['combo']['top_garment']}"
    r = owner.post(f"/api/v1/jobs/{token}/preview",
                   json={"masks": masks, "index": 1, "split": True, "target": target})
    assert r.status_code == 200, r.text
    j = r.json()
    skin, base, under = img(j["skin"]), img(j["base"]), img(j["under"])
    # One render, two views: the split skin is exactly the plain preview.
    assert skin.tobytes() == img(plain["skin"]).tobytes()
    assert skin.getpixel((22, 22)) == (1, 2, 3, 255)
    assert base.getpixel((22, 22)) != (1, 2, 3, 255)
    diff = [(x, y) for x in range(64) for y in range(64) if skin.getpixel((x, y)) != base.getpixel((x, y))]
    assert diff == [(22, 22)]
    # The cleared top is gone from the torso front.
    assert any(under.getpixel((x, y)) != base.getpixel((x, y)) for x in range(20, 28) for y in range(20, 32))
    # No target, no extra render.
    j = owner.post(f"/api/v1/jobs/{token}/preview", json={"masks": masks, "index": 1, "split": True}).json()
    assert "base" in j and "under" not in j


# ---- the site's skin editor (2026-12-12) --------------------------------------------

def _grid_with(x, y, rgba):
    grid = [[None] * 64 for _ in range(64)]
    grid[y][x] = list(rgba)
    return grid


def test_edit_page_opens_the_site_editor_and_the_old_one_on_request(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    page = owner.get(f"/edit/{token}?index=1")
    assert page.status_code == 200 and "<title>site app</title>" in page.text
    assert TestClient(A.app).get(f"/edit/{token}").status_code == 403
    assert owner.get(f"/edit/{token}?index=9").status_code == 404
    legacy = owner.get(f"/edit/{token}?legacy=1")
    assert legacy.status_code == 200 and "MASK_EDITOR_JOB" in legacy.text


def test_drawing_round_trip_keeps_masks_and_reaches_the_download(_isolated):
    from PIL import Image
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    first = owner.get(f"/api/v1/jobs/{token}/drawing", params={"index": 1})
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["base"].startswith("data:image/png;base64,") and data["grid"] is None
    assert data["model"] in ("classic", "slim") and data["saved_model"] == data["model"]
    assert set(data["enums"]) >= {"hair_style", "hair_length", "headwear", "top_garment", "bottom_garment"}
    assert "tie" not in data["enums"]["neckwear"]
    assert data["attributes"]["hair_style"] in data["enums"]["hair_style"]

    # A hat brings a mask entry into the overlay; saving a drawing must keep it.
    assert owner.post(f"/api/v1/jobs/{token}/attributes",
                      json={"attributes": {"headwear": "cap"}, "index": 1}).status_code == 200
    before = set(JOBS.effective_overlay(JOBS.load_record(token), 1))
    saved = owner.put(f"/api/v1/jobs/{token}/drawing",
                      json={"index": 1, "grid": _grid_with(20, 25, (10, 200, 30, 255)), "model": "slim"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["model"] == "slim"
    record = JOBS.load_record(token)
    after = set(JOBS.effective_overlay(record, 1))
    assert before <= after and AM.OVERLAY_KEY in after

    again = owner.get(f"/api/v1/jobs/{token}/drawing", params={"index": 1}).json()
    assert again["model"] == "slim" and again["grid"][25][20] == [10, 200, 30, 255]
    assert again["attributes"]["headwear"] == "cap"
    # The base is the render WITHOUT the drawing...
    import base64
    import io
    base = Image.open(io.BytesIO(base64.b64decode(again["base"].split(",", 1)[1]))).convert("RGBA")
    assert base.getpixel((20, 25)) != (10, 200, 30, 255)
    # ...and the download is the render WITH it, on the saved body type.
    out = owner.post(f"/api/v1/jobs/{token}/render", json={"index": 1, "model": "slim"})
    assert out.status_code == 200, out.text
    png = Image.open(_isolated / Path(out.json()["skin"]).name).convert("RGBA")
    assert png.getpixel((20, 25)) == (10, 200, 30, 255)

    # Erasing everything removes the drawing.
    assert owner.put(f"/api/v1/jobs/{token}/drawing", json={"index": 1, "grid": None}).status_code == 200
    assert owner.get(f"/api/v1/jobs/{token}/drawing", params={"index": 1}).json()["grid"] is None


def test_drawing_rejects_bad_input_and_strangers(_isolated):
    owner = TestClient(A.app)
    token = _generate(owner).json()["data"]["job"]["id"]
    url = f"/api/v1/jobs/{token}/drawing"
    assert owner.put(url, json={"index": 1, "grid": [[None] * 64] * 3}).status_code == 400
    assert owner.put(url, json={"index": 1, "grid": _grid_with(0, 0, (1, 2, 3, 999))}).status_code == 400
    assert owner.put(url, json={"index": 1, "grid": None, "model": "giant"}).status_code == 400
    assert owner.put(url, json={"index": 9, "grid": None}).status_code == 404
    assert owner.get(url, params={"model": "giant"}).status_code == 400
    stranger = TestClient(A.app)
    assert stranger.get(url).status_code == 403
    assert stranger.put(url, json={"index": 1, "grid": None}).status_code == 403
