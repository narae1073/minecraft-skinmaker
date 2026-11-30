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
    m["headwear.beanie"]["paint"] = {"head.front": [[100]*8]}
    # the 0/1 contract is untouched
    assert AM.validate_asset({"masks": m}) == []
    assert AM.get_paint(m, "headwear", "beanie", "head", "front") is not None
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
    masks["headwear.beanie"]["paint"] = {
        "head.front": [[130] * 8, [60] * 8] + [[0] * 8 for _ in range(6)],
    }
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
    assert out[AM.PAINT_KEY]["head.front"][0][:2] == [100, 70]
    # The mask contract is still pure 0/1.
    assert out["L1"]["head.front"][0][0] == 1
