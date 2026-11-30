"""The direct-pixel layer: brightness only, stored beside the 0/1 mask."""
import copy
from skinmaker import attribute_masks as AM

def test_paint_grid_validates():
    m = copy.deepcopy(AM.load_masks())
    m["headwear.beanie"]["paint"] = {"head.front": [[0]*8 for _ in range(4)] + [[100]*8, [70]*8]}
    assert AM.validate_asset({"masks": m}) == []

def test_paint_rejects_bad_values():
    m = copy.deepcopy(AM.load_masks())
    m["headwear.beanie"]["paint"] = {"head.front": [[True]*8, ["x"]*8]}
    errs = AM.validate_asset({"masks": m})
    assert errs, "boolean/non-int paint values must be rejected"

def test_paint_stays_out_of_the_mask_grid():
    m = copy.deepcopy(AM.load_masks())
    m["headwear.beanie"]["paint"] = {"L2": {"head.front": [[100]*8]}}
    # the 0/1 contract is untouched
    assert AM.validate_asset({"masks": m}) == []
    assert AM.get_paint(m, "headwear", "beanie", "head", "front", "L2") is not None
    assert AM.get_paint(m, "headwear", "beanie", "head", "front", "L1") is None
    assert AM.get_mask(m, "headwear", "beanie", "L1", "head", "front") is not None


def test_painted_brightness_survives_a_photo_colour_change():
    """The whole point: one drawing, any photo.

    A cell stores brightness only, so swapping the garment sample must change the
    hue while every cell keeps its relative shading.
    """
    import dataclasses

    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R

    masks = copy.deepcopy(AM.load_masks())
    # Draw on L2, which is where the owner's beanie lives now, so the test also
    # covers "paint applies to whichever layer the hat is drawn on".
    masks["headwear.beanie"]["L1"] = {}
    masks["headwear.beanie"]["L2"] = {"head.front": [[1] * 8 for _ in range(2)]}
    masks["headwear.beanie"]["paint"] = {"L2": {
        "head.front": [[130] * 8, [60] * 8] + [[0] * 8 for _ in range(6)],
    }}
    base = {"top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
            "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600]}
    attrs = A.validate(dict(base, headwear="beanie"))
    obs = Q._observed()

    def cells(o):
        c = R.render(o, attrs, (), mask_override=masks)
        # L2 is the layer the beanie is drawn on.
        return [c.get("head", "front", 1, 0, 1)[:3]]

    blue = cells(obs)
    red = cells(dataclasses.replace(
        obs, top=dataclasses.replace(obs.top, hex="#cc2222", rgb=(204, 34, 34))))
    assert blue != red, "the painted cell must follow the photo's garment colour"
    # Red-dominant after the swap: the hue moved, not just the brightness.
    assert red[0][0] > red[0][2], f"expected a warm hue, got {red[0]}"


def test_paint_survives_save_and_reload():
    """Saving the draft must not delete the drawing.

    `_normalize_key` rebuilds an entry from the 0/1 layers, so it silently dropped
    anything else - the drawing would have vanished on the first save.
    """
    from skinmaker.attribute_seeds import _normalize_key

    src = {
        "L1": {"head.front": [[1] * 8 for _ in range(8)]},
        "L2": {},
        "paint": {"head.front": [[100, 70] + [0] * 6 for _ in range(8)]},
    }
    out = _normalize_key(src)
    assert out.get(AM.PAINT_KEY) is not None, "the drawing was dropped on normalize"
    # Saved per layer: the legacy flat grid lands on L1, where the mask is.
    assert out[AM.PAINT_KEY]["L1"]["head.front"][0][:2] == [100, 70]
    assert "L2" not in out[AM.PAINT_KEY]
    # The mask contract is still pure 0/1.
    assert out["L1"]["head.front"][0][0] == 1


# --- per-layer paint (2026-12-01) ---------------------------------------------
# Paint used to be one grid per face shared by L1 and L2, so painting L1 painted
# the L2 cell at the same spot (the cap's L2 brim took the L1 artwork) and an L2
# edit showed up on L1.

def _cap_with_brim():
    return {
        "L1": {"head.front": [[1] * 8, [1] * 8] + [[0] * 8 for _ in range(6)]},
        "L2": {"head.front": [[0] * 8, [1] * 8] + [[0] * 8 for _ in range(6)]},
    }


def test_legacy_flat_paint_is_split_onto_the_layer_that_owns_the_cell():
    entry = _cap_with_brim()
    entry["L1"]["head.front"][1] = [0] * 4 + [1] * 4   # left half of row 1 is L2-only
    entry["paint"] = {"head.front": [[120] * 8, [80] * 8] + [[0] * 8 for _ in range(6)]}
    layers = AM.paint_layers(entry)
    assert layers["L1"]["head.front"][0] == [120] * 8
    # L1 wins where both layers hold the cell; L2 only where L1 is off.
    assert layers["L1"]["head.front"][1] == [0] * 4 + [80] * 4
    assert layers["L2"]["head.front"][1] == [80] * 4 + [0] * 4


def test_layered_paint_validates_and_rejects_an_unknown_layer():
    m = copy.deepcopy(AM.load_masks())
    m["headwear.cap"]["paint"] = {"L1": {"head.front": [[100] * 8]}, "L2": {"head.front": [[70] * 8]}}
    assert AM.validate_asset({"masks": m}) == []
    m["headwear.cap"]["paint"] = {"L1": {"head.front": [[100] * 8]}, "L3": {"head.front": [[1] * 8]}}
    assert AM.validate_asset({"masks": m}), "a mixed/unknown paint layer must be rejected"


def test_the_shipped_asset_stores_paint_per_layer():
    from conftest import use_real_attribute_masks
    use_real_attribute_masks()
    for name, entry in AM.load_masks().items():
        if isinstance(entry, dict) and AM.PAINT_KEY in entry:
            assert AM._paint_is_layered(entry[AM.PAINT_KEY]), name


def test_l1_paint_does_not_shade_the_l2_cell_at_the_same_spot():
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R

    masks = copy.deepcopy(AM.load_masks())
    entry = _cap_with_brim()
    entry["paint"] = {"L1": {"head.front": [[190] * 8, [190] * 8] + [[0] * 8 for _ in range(6)]}}
    masks["headwear.cap"] = entry
    attrs = A.validate(dict(Q._attrs("short", "short", "none").values, headwear="cap"))
    painted = R.render(Q._observed(), attrs, (), mask_override=masks)
    entry2 = copy.deepcopy(entry)
    del entry2["paint"]["L1"]
    entry2["paint"]["L1"] = {"head.front": [[45] * 8, [45] * 8] + [[0] * 8 for _ in range(6)]}
    masks["headwear.cap"] = entry2
    other = R.render(Q._observed(), attrs, (), mask_override=masks)
    # The L1 shade changed, the L2 brim did not: L2 has no paint of its own.
    assert painted.get("head", "front", 3, 1, 0) != other.get("head", "front", 3, 1, 0)
    assert painted.get("head", "front", 3, 1, 1) == other.get("head", "front", 3, 1, 1)


def test_slim_entry_with_paint_resolves_and_keeps_its_drawing():
    """resolve_model held a stray copy of the validator (NameError on slim + paint)."""
    masks = {"headwear.cap": {
        "L1": {"head.front": [[1] * 8]}, "L2": {},
        "slim": {"L1": {}, "L2": {}},
        "paint": {"L1": {"head.front": [[100] * 8]}},
    }}
    for model in ("classic", "slim"):
        out = AM.resolve_model(masks, model)
        assert out["headwear.cap"]["paint"] == masks["headwear.cap"]["paint"]
