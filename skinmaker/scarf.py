"""The scarf (neckwear=scarf, 목도리), owner request 2026-12-04.

A knitted scarf on the OUTER layer (L2), drawn after hair, hats and hood, so
it sits above the hair (a long-haired skin's strands over the shoulders go
under it). Only the pixel editor's free drawing goes on top of it.

Shape, in stored atlas columns (head and body are not mirror-checked):
  * head L2, bottom row of the four sides: wrapped up to the chin, a muffler;
  * head L2 bottom (the chin, seen from below): the whole face, closing the
    muffler ring under the head (2026-12-04; it used to stay skin/hair);
  * body L2, rows 0-1 of the four sides: the loop round the neck/shoulders;
  * body L2 front: a tail hanging from the wearer's left (viewer's right),
    knit rows, with a lighter fringe at the end.

`neckwear.scarf` is maskable: a published mask replaces this default shape
(the mask owns the silhouette, like every other key).
"""
from __future__ import annotations

from . import attribute_masks as AM
from .canvas import Color, SkinCanvas, rgba, shade

SCARF_DEFAULT = "#9c2f3a"     # wine red when no scarf/tie colour was measured
SIDES = ("front", "back", "left", "right")
# Every face the renderer reads from a mask: a mask edit on the chin (head.bottom)
# or the shoulders (body.top) used to be dropped because only SIDES were drawn.
FACES = SIDES + ("top", "bottom")
TAIL_COLS = (5, 6)
TAIL_ROWS = range(2, 8)
FRINGE_ROW = 8


def default_grids() -> dict:
    """{layer: {"part.face": grid}} of the default scarf."""
    head = {f"head.{side}": [[1 if v == 7 else 0 for _ in range(8)] for v in range(8)] for side in SIDES}
    # The chin. head.bottom is stored in texture rows (render.bottom_row: row 7
    # touches the front), so a full face needs no flip.
    head["head.bottom"] = [[1] * 8 for _ in range(8)]
    body = {}
    for side in SIDES:
        w = 8 if side in ("front", "back") else 4
        grid = [[1 if v < 2 else 0 for _ in range(w)] for v in range(12)]
        if side == "front":
            for v in list(TAIL_ROWS) + [FRINGE_ROW]:
                for u in TAIL_COLS:
                    grid[v][u] = 1
        body[f"body.{side}"] = grid
    return {"L1": {}, "L2": {**head, **body}}


def scarf_color(colors: dict[str, Color], tie_measured: bool) -> Color:
    if tie_measured and colors.get("tie"):
        return colors["tie"]
    return rgba(SCARF_DEFAULT)


def _cell_color(base: Color, part: str, face: str, v: int, face_shade: dict[str, float]) -> Color:
    k = face_shade.get(face, 1.0)
    if part == "head":
        return shade(base, 0.9 * k)                       # the muffler edge, a touch darker
    if face == "front" and v == FRINGE_ROW:
        return shade(base, 1.18 * k)                      # fringe
    # Knit: alternate rows a shade apart.
    return shade(base, (1.0 if v % 2 == 0 else 0.86) * k)


def draw_scarf(canvas: SkinCanvas, attrs, colors: dict[str, Color], masks: dict | None,
               face_shade: dict[str, float], tie_measured: bool = False) -> None:
    if attrs.get("neckwear") != "scarf":
        return
    base = scarf_color(colors, tie_measured)
    default = default_grids()["L2"]
    for part in ("head", "body"):
        for side in FACES:
            name = f"{part}.{side}"
            grid = AM.get_mask(masks or {}, "neckwear", "scarf", "L2", part, side)
            if grid is None:
                grid = default.get(name)
            if not grid:
                continue
            f = canvas.layout.face(part, side, 1)
            for v in range(min(len(grid), f.h)):
                for u in range(min(len(grid[v]), f.w)):
                    if grid[v][u]:
                        canvas.put(part, side, u, v, _cell_color(base, part, side, v, face_shade), 1)
