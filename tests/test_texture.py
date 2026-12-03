"""Cropped fabric textures: mask-constrained patch -> quantised tiles."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skinmaker import texture as T


def _scene(pattern: bool):
    img = Image.new("RGB", (80, 80), (245, 245, 245))
    arr = np.asarray(img).copy()
    if pattern:
        for y in range(20, 70):
            for x in range(20, 70):
                arr[y, x] = (200, 30, 60) if (x // 4 + y // 4) % 2 else (240, 200, 40)
    else:
        for y in range(20, 70):
            for x in range(20, 70):
                arr[y, x] = (40, 80, 160)
    img = Image.fromarray(arr)
    seg = np.zeros((80, 80), np.uint8)
    seg[20:70, 20:70] = 4
    return img, seg


def test_complex_pattern_yields_quantised_tiles():
    img, seg = _scene(True)
    tex = T.crop_fabric(img, seg, (4,))
    assert tex is not None
    assert tex.body.size == (8, 12) and tex.side.size == (4, 12) and tex.leg.size == (4, 12)
    assert tex.usable and tex.complexity >= T.TEXTURE_COMPLEXITY_MIN, tex.complexity
    assert len(tex.body.getcolors(256) or []) <= T.TEXTURE_COLORS


def test_plain_fabric_is_not_usable():
    img, seg = _scene(False)
    tex = T.crop_fabric(img, seg, (4,))
    assert tex is not None and not tex.usable


def test_too_few_mask_pixels_returns_none():
    img, seg = _scene(True)
    tiny = np.zeros_like(seg)
    tiny[30:33, 30:33] = 4
    assert T.crop_fabric(img, tiny, (4,)) is None
    assert T.crop_fabric(img, None, (4,)) is None


def test_crop_is_deterministic():
    img, seg = _scene(True)
    a = T.crop_fabric(img, seg, (4,))
    b = T.crop_fabric(img, seg, (4,))
    assert a.body.tobytes() == b.body.tobytes() and a.bbox == b.bbox


# --- top_fabric: torso-aligned, palette-voted tiles (2026-12-03) -------------

class _Face:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h


def _shirt(draw):
    """A 120x200 photo: face at the top, a garment (class 4) below it."""
    img = np.full((200, 120, 3), 235, np.uint8)
    seg = np.zeros((200, 120), np.uint8)
    seg[50:190, 10:110] = 4
    draw(img)
    return Image.fromarray(img), seg, _Face(45, 5, 30, 40)


def test_plaid_palette_keeps_the_red_band_and_draws_crisp_lines():
    """A blurred red/white plaid must give a RED band, not a muddy blend, and the
    drawn tile holds only the tartan's own colours (no averaged pinks)."""
    import cv2

    def draw(img):
        img[50:190, 10:110] = (238, 238, 238)
        # Bands cover about a third of the shirt: white stays the base.
        for k in range(10, 110, 16):
            img[50:190, k:k + 4] = (190, 40, 35)
        for k in range(50, 190, 16):
            img[k:k + 4, 10:110] = (190, 40, 35)
        # JPEG-like softness: the edges blend, the bands keep a solid core.
        img[:] = cv2.GaussianBlur(img, (3, 3), 0)
    img, seg, face = _shirt(draw)
    tex = T.top_fabric(img, seg, (4,), face=face)
    base, band, _line = T.plaid_colors(tex.palette)
    assert base[0] > 200 and base[1] > 200, base
    assert band[0] > band[1] + 60, f"band should be red, got {band}"
    tile = T.plaid_tile(tex.palette, (8, 12))
    cross = tuple(int(x * 0.72) for x in band)
    allowed = {base, band, cross} | ({_line} if _line else set())
    assert {tile.getpixel((u, v)) for u in range(8) for v in range(12)} <= allowed


def test_a_chest_print_lands_mid_chest_in_crisp_palette_colours():
    """Graphic sampling follows the torso: a print in the middle of the chest
    shows in the middle columns, and every cell is a palette colour (no blur)."""
    def draw(img):
        img[50:190, 10:110] = (200, 215, 245)
        img[90:120, 50:70] = (90, 60, 40)          # the print, centred under the face
    img, seg, face = _shirt(draw)
    tex = T.top_fabric(img, seg, (4,), face=face)
    g = tex.graphic
    dark = {(u, v) for u in range(8) for v in range(12) if sum(g.getpixel((u, v))) < 400}
    assert dark and all(2 <= u <= 5 for u, _ in dark), dark
    assert {g.getpixel((0, 0)), g.getpixel((7, 11))} == {g.getpixel((0, 0))}


def test_sparse_floral_keeps_a_big_flower_and_gives_it_a_centre():
    """One big white flower on black (image600) must stay big, with a centre that
    contrasts with the petals - not shrink to a 3x3 stamp."""
    def draw(img):
        img[50:190, 10:110] = (25, 22, 32)
        yy, xx = np.mgrid[0:200, 0:120]
        img[(yy - 120) ** 2 + (xx - 60) ** 2 < 22 ** 2] = (235, 235, 235)
    img, seg, face = _shirt(draw)
    tex = T.top_fabric(img, seg, (4,), face=face)
    assert tex.flowers is not None
    arr = np.asarray(tex.flowers)
    light = arr.sum(-1) > 500
    assert light.sum() >= 5, light.sum()
    ys, xs = np.where(arr.sum(-1) > 150)
    cy, cx = int(round(ys.mean())), int(round(xs.mean()))
    assert abs(int(arr[cy, cx].sum()) - 705) > 60, "the flower needs a contrasting centre"


def test_dense_print_is_not_restamped():
    def draw(img):
        rng = np.random.default_rng(1)
        cols = np.array([(40, 50, 80), (220, 60, 80), (150, 200, 230), (210, 175, 160)], np.uint8)
        blocks = rng.integers(0, 4, (14, 10))
        for by in range(14):
            for bx in range(10):
                img[50 + by * 10:60 + by * 10, 10 + bx * 10:20 + bx * 10] = cols[blocks[by, bx]]
    img, seg, face = _shirt(draw)
    assert T.top_fabric(img, seg, (4,), face=face).flowers is None
