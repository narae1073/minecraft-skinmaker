"""Sunglasses (eyewear=sunglasses, 선글라스), owner request 2026-12-04.

Drawn entirely on the OUTER layer (L2): the eyes on L1 are left as they are, so
taking the sunglasses off restores the face exactly. (Clear glasses were tried
first: a rim round a 2x2 eye fills the lower half of an 8x8 face. Dark lenses
read at this size; the owner chose them.)

Default shape (head L2, stored atlas columns; symmetric):
  * front: dark lenses over the eye cells (rows 5-6, columns 1-2 and 5-6), and
    row 5 joined into one bar - outer frame columns 0 and 7, bridge 3-4. Row 6
    between the lenses stays the nose;
  * sides: a temple on row 5 running back from the front edge (head.right
    columns 4-7 meet the front's column 0; head.left columns 0-3 meet column 7);
  * a lighter glint on the upper-left cell of each lens, only where the mask
    still has a cell there.

Drawn after the hair, hats and hood, before the scarf. `eyewear.sunglasses` is
maskable: a published mask replaces this shape, on either layer.
"""
from __future__ import annotations

from . import attribute_masks as AM
from .canvas import SkinCanvas, rgba, shade

LENS_COLOR = "#1b1b20"
GLINT_COLOR = "#5b6070"
EYE_COLS = (1, 5)             # left column of each 2x2 eye on head.front
LENS_ROWS = (5, 6)
BAR_ROW = 5                   # frame + bridge + temples
GLINTS = {("front", 1, 5), ("front", 5, 5)}
FACES = ("front", "right", "left", "back", "top", "bottom")


def default_grids() -> dict:
    """{layer: {"head.face": grid}} of the default sunglasses (L2 only)."""
    front = [[0] * 8 for _ in range(8)]
    front[BAR_ROW] = [1] * 8
    for u0 in EYE_COLS:
        for v in LENS_ROWS:
            front[v][u0] = front[v][u0 + 1] = 1
    right = [[1 if (v == BAR_ROW and u >= 4) else 0 for u in range(8)] for v in range(8)]
    left = [[1 if (v == BAR_ROW and u <= 3) else 0 for u in range(8)] for v in range(8)]
    return {"L1": {}, "L2": {"head.front": front, "head.right": right, "head.left": left}}


def draw_sunglasses(canvas: SkinCanvas, attrs, masks: dict | None,
                    face_shade: dict[str, float]) -> None:
    if attrs.get("eyewear") != "sunglasses":
        return
    lens, glint = rgba(LENS_COLOR), rgba(GLINT_COLOR)
    default = default_grids()
    for layer_name, layer in (("L1", 0), ("L2", 1)):
        for face in FACES:
            # Same rule as the scarf: a stored face (even all-zero) wins, a face
            # the mask does not have keeps the default shape.
            grid = AM.get_mask(masks or {}, "eyewear", "sunglasses", layer_name, "head", face)
            if grid is None:
                grid = default[layer_name].get(f"head.{face}")
            if not grid:
                continue
            f = canvas.layout.face("head", face, layer)
            k = face_shade.get(face, 1.0)
            for v in range(min(len(grid), f.h)):
                for u in range(min(len(grid[v]), f.w)):
                    if grid[v][u]:
                        base = glint if (face, u, v) in GLINTS else lens
                        canvas.put("head", face, u, v, shade(base, k), layer)
