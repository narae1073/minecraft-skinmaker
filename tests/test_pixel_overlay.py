"""The pixel editor's full-colour layer: stored as `overlay`, drawn last."""
from __future__ import annotations

import copy

import pytest

from skinmaker import attribute_masks as AM
from skinmaker import attributes as A
from skinmaker import production_qa as Q
from skinmaker import render as R
from skinmaker.format import TEXTURE_SIZE

BASE = {"top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
        "hair_style": "short", "hair_length": "short"}


def _grid(block=None):
    grid = [[None] * TEXTURE_SIZE for _ in range(TEXTURE_SIZE)]
    for (x, y) in (block or []):
        grid[y][x] = [255, 0, 0, 255]
    return grid


def test_overlay_is_validated_as_colour_cells():
    masks = dict(AM.load_masks())
    masks[AM.OVERLAY_KEY] = {"grid": _grid([(3, 3)])}
    assert AM.validate_asset({"masks": masks}) == []

    bad = dict(AM.load_masks())
    bad[AM.OVERLAY_KEY] = {"grid": [[[999, 0, 0, 255]]]}
    assert AM.validate_asset({"masks": bad}), "out-of-range channels must be rejected"


def test_overlay_beats_the_masks():
    """A hand-drawn pixel wins over anything a mask decided.

    That is the rule the editor advertises ("직접 픽셀은 마스크보다 우선"), and it is
    why the layer is stamped after every mask pass.
    """
    # The suite isolates the asset to head keys; this test needs the real one
    # (AGENTS.md: invariants that read the asset must ask for it).
    from conftest import use_real_attribute_masks
    use_real_attribute_masks()
    masks = copy.deepcopy(AM.load_masks())
    # A long hair drape paints body.front; draw the overlay exactly there.
    style = masks["hair_style.long_wavy"]["lengths"]["long"]["L1"]["body.front"]
    from skinmaker.format import get_layout
    f = get_layout("classic").face("body", "front", 0)
    grid = [[None] * TEXTURE_SIZE for _ in range(TEXTURE_SIZE)]
    wanted = [(f.x + u, f.y + v)
              for v in range(min(len(style), f.h))
              for u in range(min(len(style[v]), f.w)) if style[v][u]]
    assert wanted, "the fixture expects a hair drape on body.front"
    for (x, y) in wanted:
        grid[y][x] = [0, 255, 0, 255]
    masks[AM.OVERLAY_KEY] = {"grid": grid}

    attrs = A.validate(dict(BASE, hair_style="long_wavy", hair_length="long"))
    canvas = R.render(Q._observed(), attrs, (), "classic", mask_override=masks)
    won = sum(1 for (x, y) in wanted if canvas.image.getpixel((x, y)) == (0, 255, 0, 255))
    assert won == len(wanted), f"the drawing lost {len(wanted) - won} cells to the mask"


def test_overlay_leaves_untouched_cells_alone():
    masks = copy.deepcopy(AM.load_masks())
    base = R.render(Q._observed(), A.validate(BASE), (), "classic", mask_override=masks)
    masks[AM.OVERLAY_KEY] = {"grid": _grid([(20, 20)])}
    drawn = R.render(Q._observed(), A.validate(BASE), (), "classic", mask_override=masks)
    assert drawn.image.getpixel((20, 20)) == (255, 0, 0, 255)
    # Everything else is byte-identical.
    diff = [xy for xy in ((0, 0), (5, 5), (30, 40), (63, 63))
            if base.image.getpixel(xy) != drawn.image.getpixel(xy)]
    assert diff == [], f"unrelated cells changed: {diff}"
