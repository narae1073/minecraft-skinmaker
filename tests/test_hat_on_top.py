"""A per-skin cap must sit on top of the hair; production renders stay unchanged."""
from __future__ import annotations

import json
from pathlib import Path

from skinmaker import attribute_masks as AM
from skinmaker import attributes as A
from skinmaker import production_qa as Q
from skinmaker import render as R
from skinmaker.canvas import rgba
from skinmaker.format import get_layout
from skinmaker.render import FACE_SHADE, shade

ROOT = Path(__file__).resolve().parent.parent
DRAFT = json.loads((ROOT / "assets" / "headwear_cap.draft.json").read_text(encoding="utf-8"))["masks"]["headwear.cap"]


def _cap_texels(image, grid_by_face):
    lay = get_layout("classic")
    cap = rgba("#e9eef3")
    total = kept = 0
    for name, grid in grid_by_face.items():
        face = name.split(".", 1)[1]
        f = lay.face("head", face, 0)
        target = tuple(shade(cap, FACE_SHADE.get(face, 1.0)))[:3]
        for v, row in enumerate(grid):
            for u, bit in enumerate(row):
                if bit:
                    total += 1
                    kept += image.getpixel((f.x + u, f.y + v))[:3] == target
    return total, kept


def test_hat_on_top_keeps_the_whole_draft_cap_visible():
    masks = dict(AM.load_masks())
    masks["headwear.cap"] = DRAFT
    attrs = A.validate(dict(Q._attrs("short", "short", "none").values, headwear="cap"))
    plain = R.render(Q._observed(), attrs, (), mask_override=masks, model="classic").image.convert("RGBA")
    top = R.render(Q._observed(), attrs, (), mask_override=masks, model="classic",
                   hat_on_top=True).image.convert("RGBA")
    total, kept_plain = _cap_texels(plain, DRAFT["L1"])
    total2, kept_top = _cap_texels(top, DRAFT["L1"])
    assert total == total2 == 152
    # A hat that has a mask is painted either way now: the mask is the
    # instruction, so `hat_on_top` is no longer required to keep it visible.
    assert kept_top == total
    assert kept_plain == total


def test_production_render_is_unchanged_without_the_flag():
    attrs = A.validate(dict(Q._attrs("short", "short", "none").values, headwear="cap"))
    a = R.render(Q._observed(), attrs, (), mask_override=AM.load_masks(), model="classic")
    b = R.render(Q._observed(), attrs, (), mask_override=AM.load_masks(), model="classic", hat_on_top=False)
    assert a.image.tobytes() == b.image.tobytes()


# --- no hair L2 above a hat's / hood's L1 (2026-12-01) ------------------------

FACES = ("top", "bottom", "right", "front", "left", "back")


def _l2_over_l1(canvas, masks, key, value):
    hits = []
    for face in FACES:
        l1 = AM.get_mask(masks, key, value, "L1", "head", face) or []
        l2 = AM.get_mask(masks, key, value, "L2", "head", face) or []
        for v, row in enumerate(l1):
            for u, bit in enumerate(row):
                own = v < len(l2) and u < len(l2[v]) and l2[v][u]
                if bit and not own and canvas.get("head", face, u, v, 1)[3]:
                    hits.append((face, u, v))
    return hits


def test_no_hair_l2_floats_over_the_hat_or_hood_l1():
    from conftest import use_real_attribute_masks
    use_real_attribute_masks()
    masks = AM.load_masks()
    for hood, headwear, key in (("none", "cap", ("headwear", "cap")),
                                ("none", "beanie", ("headwear", "beanie")),
                                ("up", "none", ("hood", "up")),
                                ("up", "cap", ("hood", "up"))):
        for style in ("long_straight", "bob", "curly", "short_straight"):
            for length in ("short", "long"):
                attrs = A.validate(dict(Q._attrs(length, style, "none").values,
                                        headwear=headwear, hood=hood))
                canvas = R.render(Q._observed(), attrs, (), mask_override=masks)
                assert _l2_over_l1(canvas, masks, *key) == [], (hood, headwear, style, length)


def test_hair_l2_outside_the_cap_is_kept():
    masks = dict(AM.load_masks())
    # A cap that only covers the crown: the side hair shell must survive.
    masks["headwear.cap"] = {"L1": {"head.top": [[1] * 8 for _ in range(8)]}, "L2": {}}
    base = Q._attrs("long", "long_straight", "none").values
    plain = R.render(Q._observed(), A.validate(dict(base, headwear="none")), (), mask_override=masks)
    cap = R.render(Q._observed(), A.validate(dict(base, headwear="cap")), (), mask_override=masks)
    for face in ("right", "left", "back", "front"):
        for u in range(8):
            for v in range(8):
                assert cap.get("head", face, u, v, 1) == plain.get("head", face, u, v, 1), (face, u, v)
    assert not any(cap.get("head", "top", u, v, 1)[3] for u in range(8) for v in range(8))
