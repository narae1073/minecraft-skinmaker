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


def test_hair_length_diff_reports_per_length_changes():
    """A whole-key merge replaces every length, so the diff must be per length."""
    from skinmaker import mask_publish as MP

    def entry(grids):
        return {"L1": {"head.left": [[1]]}, "lengths": grids}

    draft = {
        "hair_style.bob": entry({"short": {"L1": {"body.front": [[1]]}},
                                 "medium": {"L1": {"body.front": [[0]]}},
                                 "long": {"L1": {"body.front": [[1]]}}}),
    }
    prod = {
        "hair_style.bob": entry({"short": {"L1": {"body.front": [[0]]}},
                                 "medium": {"L1": {"body.front": [[0]]}},
                                 "long": {"L1": {"body.front": [[1]]}}}),
    }
    d = MP.hair_length_diff(draft, prod)
    assert d["hair_style.bob"]["changed"] == ["short"]
    assert d["hair_style.bob"]["same"] == ["medium", "long"]
    assert d["hair_style.bob"]["added"] == []


def test_merge_with_length_scope_leaves_the_other_lengths_alone(tmp_path):
    """Publishing `medium` must not republish the style's short/long/very_long.

    Editing one length used to replace the whole key, silently overwriting the
    siblings with whatever the draft happened to hold (including drift the user
    never touched).
    """
    import json

    from skinmaker import attribute_masks as AM
    from skinmaker import mask_publish as MP

    def entry(grids):
        return {"L1": {"head.left": [[1]]}, "lengths": grids}

    # Distinct 0/1 grids: the asset validator only accepts real mask values.
    prod = {"hair_style.bob": entry({
        "short": {"L1": {"body.front": [[1], [0]]}},
        "medium": {"L1": {"body.front": [[0], [0]]}},
        "long": {"L1": {"body.front": [[0], [1]]}},
    })}
    draft = {"hair_style.bob": entry({
        "short": {"L1": {"body.front": [[0], [1]]}},   # drift, must NOT publish
        "medium": {"L1": {"body.front": [[1], [1]]}},  # the edit, must publish
        "long": {"L1": {"body.front": [[1], [0]]}},    # drift, must NOT publish
    })}
    asset = tmp_path / "asset.json"
    approval = tmp_path / "approval.json"
    asset.write_text(json.dumps({"version": 1, "masks": prod}), encoding="utf-8")
    draft_path = tmp_path / "draft.json"
    draft_path.write_text(json.dumps({"version": 1, "masks": draft}), encoding="utf-8")

    MP.merge_masks(asset, approval, draft_path, ["hair_style.bob"],
                   backup_dir=tmp_path / "bk", length_scopes={"hair_style.bob": ["medium"]})
    after = MP.load_masks_file(asset)["hair_style.bob"]["lengths"]
    assert after["medium"] == draft["hair_style.bob"]["lengths"]["medium"]
    assert after["short"] == prod["hair_style.bob"]["lengths"]["short"]
    assert after["long"] == prod["hair_style.bob"]["lengths"]["long"]
    assert after["short"] != draft["hair_style.bob"]["lengths"]["short"]
    assert AM.validate_asset({"masks": MP.load_masks_file(asset)}) == []


def test_hair_length_diff_reports_shared_level_changes():
    """An entry's shared faces are edits too, and must not be silently dropped.

    A hair_style has per-length grids *and* a shared level (the head silhouette,
    plus anything painted without "이 길이만"). Reporting only `lengths` made such
    an edit appear as "changed" with no detail in the publish dialog — which is
    how `short`'s body.front edit looked unreported.
    """
    from skinmaker import mask_publish as MP

    base = {"L1": {"head.left": [[1]]},
            "lengths": {"short": {"L1": {}}, "long": {"L1": {}}}}
    edited = {"L1": {"head.left": [[1]], "body.front": [[1]]},
              "lengths": {"short": {"L1": {}}, "long": {"L1": {}}}}

    d = MP.hair_length_diff({"hair_style.bob": edited}, {"hair_style.bob": base})
    assert d["hair_style.bob"]["shared"] == ["L1/body.front"]
    assert d["hair_style.bob"]["changed"] == []

    # No shared change -> no entry, so the dialog does not show a spurious note.
    assert MP.hair_length_diff({"hair_style.bob": base}, {"hair_style.bob": base}) == {}


def test_hair_length_diff_covers_every_style_and_length():
    """Every style x length must be reported when that one length changes."""
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM
    from skinmaker import mask_publish as MP

    # conftest hides non-head keys by default; without this the asset reads as an
    # empty dict and the loop would pass vacuously.
    use_real_attribute_masks()
    prod = AM.load_masks()
    styles = [k.split(".", 1)[1] for k in prod if k.startswith("hair_style.")]
    assert styles, "hair styles missing from the asset"
    missing = []
    for style in styles:
        for length in AM.ENUMS["hair_length"]:
            import copy
            draft = copy.deepcopy(prod)
            per = draft[f"hair_style.{style}"]["lengths"][length]
            per.setdefault("L1", {})["body.front"] = [[1] * 8 for _ in range(12)]
            got = (MP.hair_length_diff(draft, prod).get(f"hair_style.{style}") or {})
            if length not in (got.get("changed") or []):
                missing.append(f"{style}.{length}")
    assert not missing, f"per-length edits not reported: {missing}"


def test_hair_length_diff_reports_multiple_lengths_at_once():
    """Editing several lengths must report all of them, not just the first."""
    import copy

    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM
    from skinmaker import mask_publish as MP

    use_real_attribute_masks()
    prod = AM.load_masks()
    assert "hair_style.short" in prod, "hair masks missing from the asset"
    draft = copy.deepcopy(prod)
    entry = draft["hair_style.short"]
    for length in ("long", "very_long"):
        entry["lengths"][length].setdefault("L1", {})["body.front"] = [[1] * 8 for _ in range(12)]
    got = MP.hair_length_diff(draft, prod)["hair_style.short"]["changed"]
    assert set(got) == {"long", "very_long"}, got


def test_padding_only_entry_is_a_stub_even_when_it_has_painted_cells():
    """Production's picture plus zero-filled padding is not an edit.

    The editor writes all 36 faces for every key it seeds. A key seeded *from*
    production (hood, cap) therefore carries production's painted cells AND 30-odd
    faces of zeros. `is_empty_stub` used to require "all zero", so those keys were
    reported as changed and preselected — the report where editing a tee's L2
    listed hood.up/headwear.cap and friends as modified.
    """
    from skinmaker import mask_publish as MP

    painted = [[1, 1], [0, 0]]
    prod = {"L1": {"head.front": painted}, "L2": {}}
    # Same painted face, padded with zero faces the user never touched.
    padded = {"L1": {"head.front": painted,
                     "body.front": [[0] * 8 for _ in range(12)],
                     "r_arm.top": [[0] * 4 for _ in range(4)]},
              "L2": {"head.top": [[0] * 8 for _ in range(8)]}}
    assert not MP.is_all_zero(padded)
    assert MP.is_empty_stub(padded, prod)


def test_a_real_edit_is_never_a_stub():
    """Changing a painted cell, or clearing a face, is an edit."""
    from skinmaker import mask_publish as MP

    painted = [[1, 1], [0, 0]]
    prod = {"L1": {"head.front": painted}, "L2": {}}

    edited = {"L1": {"head.front": [[1, 0], [1, 0]]}, "L2": {}}
    assert not MP.is_empty_stub(edited, prod)

    # Clearing a face production defines is deliberate, not padding.
    cleared = {"L1": {"head.front": [[0, 0], [0, 0]]}, "L2": {}}
    assert not MP.is_empty_stub(cleared, prod)

    # Dropping a painted face is an edit too.
    dropped = {"L1": {}, "L2": {}}
    assert not MP.is_empty_stub(dropped, prod)


def test_entry_shape_reports_painted_cells_per_layer():
    """A new key has no "before", so the dialog needs to say what it paints.

    top_garment.* has never shipped, so editing a tee's L2 cannot show as a
    "change" — the whole key is new. Without a per-layer summary that edit is
    invisible in the publish list.
    """
    from skinmaker import mask_publish as MP

    entry = {"L1": {"body.front": [[1, 1], [0, 0]]},
             "L2": {"body.top": [[1, 1], [1, 0]]},
             "lengths": {}}
    shape = MP.entry_shape(entry)
    assert shape["L1"] == {"faces": 1, "cells": 2}
    assert shape["L2"] == {"faces": 1, "cells": 3}

    # An L2-only edit is visibly non-zero even though L1 is untouched.
    assert MP.entry_shape({"L1": {"head.top": [[0]]}, "L2": {"head.top": [[1]]}})["L2"]["cells"] == 1
    assert MP.entry_shape({}) == {}
    assert MP.entry_shape(None) == {}
