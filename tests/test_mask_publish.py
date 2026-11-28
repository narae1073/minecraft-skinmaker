"""Selective promotion of editor draft masks into the production asset."""
from __future__ import annotations

import hashlib
import json

import pytest

from skinmaker import mask_publish as MP


def _entry(bit=1):
    return {"L1": {"head.front": [[bit]]}, "L2": {}}


def _write(path, masks):
    path.write_text(json.dumps({"version": 1, "masks": masks}, ensure_ascii=False), encoding="utf-8")


def _setup(tmp_path):
    draft = tmp_path / "draft.json"
    asset = tmp_path / "assets" / "attribute_masks.json"
    approval = tmp_path / "assets" / "attribute_masks_approval.json"
    asset.parent.mkdir(parents=True)
    _write(draft, {
        "hood.up": _entry(1),
        "hood.down": _entry(0),
        "headwear.cap": _entry(1),
    })
    _write(asset, {
        "hood.up": _entry(1),
        "hood.down": _entry(1),
        "top_garment.tee": _entry(0),
    })
    return draft, asset, approval


def test_diff_masks_splits_added_changed_same_and_production_only(tmp_path):
    draft, asset, _approval = _setup(tmp_path)
    diff = MP.diff_masks(MP.load_masks_file(draft), MP.load_masks_file(asset))
    assert diff["added"] == ["headwear.cap"]
    assert diff["changed"] == ["hood.down"]
    assert diff["same"] == ["hood.up"]
    assert diff["production_only"] == ["top_garment.tee"]


def test_merge_only_selected_keys_and_backups_previous_asset(tmp_path):
    draft, asset, approval = _setup(tmp_path)
    before = asset.read_bytes()
    summary = MP.merge_masks(asset, approval, draft, ["headwear.cap"], backup_dir=tmp_path / "backup")
    assert summary["added"] == ["headwear.cap"]
    assert summary["changed"] == []
    assert summary["previous_entries"] == 3
    assert summary["entries"] == 4
    assert summary["backup"]
    assert (tmp_path / "backup").joinpath(summary["backup"].split("/")[-1]).read_bytes() == before
    merged = MP.load_masks_file(asset)
    assert set(merged) == {"hood.up", "hood.down", "top_garment.tee", "headwear.cap"}
    # Selecting one key does not drag the rest of the draft in: the production
    # hood.down stays as it was, not the draft's changed value.
    assert merged["hood.down"] == _entry(1)
    assert merged["top_garment.tee"]["L1"]["head.front"] == [[0]]


def test_approval_sha_matches_the_written_asset(tmp_path):
    draft, asset, approval = _setup(tmp_path)
    summary = MP.merge_masks(asset, approval, draft, ["hood.down"], backup_dir=tmp_path / "backup")
    record = json.loads(approval.read_text(encoding="utf-8"))
    assert record["approved"] is True
    assert record["approved_by"] == "editor"
    assert record["sha256"] == hashlib.sha256(asset.read_bytes()).hexdigest()
    assert summary["sha256"] == record["sha256"]
    assert summary["changed"] == ["hood.down"]
    assert MP.load_masks_file(asset)["hood.down"] == _entry(0)


def test_selection_errors_do_not_touch_the_asset(tmp_path):
    draft, asset, approval = _setup(tmp_path)
    before = asset.read_bytes()
    with pytest.raises(ValueError):
        MP.merge_masks(asset, approval, draft, [], backup_dir=tmp_path / "backup")
    with pytest.raises(ValueError):
        MP.merge_masks(asset, approval, draft, ["not.a.key"], backup_dir=tmp_path / "backup")
    with pytest.raises(ValueError):
        MP.merge_masks(asset, approval, draft, ["hood.up", "hood.up"], backup_dir=tmp_path / "backup")
    assert asset.read_bytes() == before
    assert not approval.exists()


def test_merge_refuses_to_publish_an_empty_stub_over_a_real_mask(tmp_path):
    """An all-zero draft entry must not erase a populated production mask.

    The standalone editor seeds every maskable value, so its draft holds stub
    entries for keys it never touched (all 34 faces of zeros). Those stubs show
    up as "changed" against production and are checked by default in the publish
    dialog, which silently wiped the hood and headwear masks.
    """
    asset = tmp_path / "asset.json"
    approval = tmp_path / "approval.json"
    draft = tmp_path / "draft.json"
    real = {"L1": {"head.front": [[1] * 8 for _ in range(8)]}, "L2": {}}
    # What the standalone draft actually stores for an untouched key: zeros for
    # every face of the body, not just the faces production defines.
    blank = {"L1": {"head.front": [[0] * 8 for _ in range(8)],
                    "body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}
    asset.write_text(json.dumps({"version": 1, "masks": {"hood.up": real}}), encoding="utf-8")
    draft.write_text(json.dumps({"version": 1, "masks": {"hood.up": blank, "hair_style.bob": real}}), encoding="utf-8")

    with pytest.raises(ValueError, match="hood.up"):
        MP.merge_masks(asset, approval, draft, ["hood.up"], backup_dir=tmp_path / "bak")

    # Nothing was written: the real mask survives.
    assert MP.load_masks_file(asset)["hood.up"] == real


def test_is_all_zero_and_is_empty_stub_classify_the_three_cases():
    """Stub / deliberate clear / real mask must be distinguishable."""
    filled = {"L1": {"head.front": [[1] * 8 for _ in range(8)]}, "L2": {}}
    padded_stub = {"L1": {"head.front": [[0] * 8 for _ in range(8)],
                          "body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}
    deliberate_clear = {"L1": {"head.front": [[0] * 8 for _ in range(8)]}, "L2": {}}

    assert not MP.is_all_zero(filled)
    assert MP.is_all_zero(padded_stub)
    assert MP.is_all_zero(deliberate_clear)

    # A stub pads in faces the reference never had.
    assert MP.is_empty_stub(padded_stub, filled)
    # Clearing only the faces production defines is a real edit.
    assert not MP.is_empty_stub(deliberate_clear, filled)
    # Without a reference, "entirely empty" is the only signal.
    assert MP.is_empty_stub(deliberate_clear)
    assert not MP.is_empty_stub(filled)


def test_stub_keys_separates_placeholders_from_real_edits():
    real = {"L1": {"head.front": [[1] * 8 for _ in range(8)]}, "L2": {}}
    padded_stub = {"L1": {"head.front": [[0] * 8 for _ in range(8)],
                          "body.front": [[0] * 8 for _ in range(12)]}, "L2": {}}
    production = {"hood.up": real, "hair_style.bob": real}
    draft = {
        "hood.up": padded_stub,        # placeholder over a real mask
        "hair_style.bob": {"L1": {"head.front": [[1] * 8 for _ in range(7)] + [[1, 1, 1, 1, 1, 1, 0, 1]]},
                           "L2": {}},  # a genuine 1-cell edit
        "beard.full": padded_stub,     # placeholder, not in production at all
    }
    assert MP.stub_keys(draft, production) == ["beard.full", "hood.up"]
