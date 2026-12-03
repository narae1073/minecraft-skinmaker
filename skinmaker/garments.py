"""Garment-specific styling for tops (2026-12-03).

Before this, every top was one flat block of the measured colour; only the
generic structure tags (one zipper, one button line, one collar, one pair of
pockets, always in the same place) told a tee from a blazer, and overalls,
vests and aprons were drawn as full shirts. This module gives each garment
the few pixels a pixel artist would use for it, and places the structure tags
where they belong on THAT garment (a shirt's pocket is on the chest, a
blazer's buttons sit below its lapels, overalls have no zipper).

Rules:
  * paint only inside the top's own mask (the owner's silhouette) and never
    over hair-drape cells;
  * details are shades of the pixel already there, so patterns survive;
  * left/right limb faces go through canvas.put, which mirrors them, so the
    skin stays symmetric;
  * the hoodie is the owner's hand-edited garment: it keeps the generic path
    exactly as it was.

Body front coordinates: u 0..7 from the viewer's left (the wearer's right),
v 0..11 from the shoulders down.
"""
from __future__ import annotations

from .attributes import Attributes
from .canvas import Color, SkinCanvas, rgba, shade
from . import attribute_masks as AM
from . import structure as ST

# Tops worn OVER another top that has no sleeves of its own: the sleeves (and
# what shows round the garment) belong to the inner top.
SLEEVELESS_OVER = ("vest", "overalls", "apron")
METAL = rgba("#c9ced6")
LIMB_FACES = ("front", "back", "left", "right")


def _luma(c: Color) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def accent(c: Color, k: float = 0.72) -> Color:
    """A detail line that reads on this colour: darker on mid/light fabric,
    lighter on very dark fabric (a darker line on navy is invisible)."""
    if _luma(c) < 55:
        t = (1.0 - k) * 0.55
        return (int(round(c[0] + (255 - c[0]) * t)), int(round(c[1] + (255 - c[1]) * t)),
                int(round(c[2] + (255 - c[2]) * t)), c[3])
    return shade(c, k)


def _button(top: Color) -> Color:
    return METAL if _luma(top) < 150 else shade(top, 0.45)


class _Ctx:
    def __init__(self, canvas: SkinCanvas, attrs: Attributes, colors: dict[str, Color],
                 masks: dict | None, skip, face_shade: dict[str, float], sleeve_end: int):
        self.canvas, self.attrs, self.colors = canvas, attrs, colors
        self.masks = masks or {}
        self.skip = skip or set()
        self.fs = face_shade
        self.top_value = attrs.get("top_garment")
        self.sleeve_end = sleeve_end
        self._grids: dict = {}

    # -- mask / pixel access ---------------------------------------------
    def on(self, part: str, face: str, u: int, v: int) -> bool:
        key = (part, face)
        if key not in self._grids:
            self._grids[key] = AM.get_mask(self.masks, "top_garment", self.top_value, "L1", part, face)
        g = self._grids[key]
        if g is None:
            return True
        return 0 <= v < len(g) and 0 <= u < len(g[v]) and bool(g[v][u])

    def _ok(self, part: str, face: str, u: int, v: int) -> bool:
        f = self.canvas.layout.face(part, face, 0)
        if not (0 <= u < f.w and 0 <= v < f.h):
            return False
        if part == "body" and (face, u, v) in self.skip:
            return False
        return self.on(part, face, u, v)

    def get(self, part: str, face: str, u: int, v: int) -> Color:
        return self.canvas.get(part, face, u, v, 0)

    def put(self, part: str, face: str, u: int, v: int, c: Color) -> None:
        if self._ok(part, face, u, v):
            self.canvas.put(part, face, u, v, c, 0)

    def dim(self, part: str, face: str, u: int, v: int, k: float) -> None:
        if self._ok(part, face, u, v):
            self.canvas.put(part, face, u, v, accent(self.get(part, face, u, v), k), 0)

    def fabric(self, face: str, c: Color | None = None) -> Color:
        return shade(c or self.colors["top"], self.fs.get(face, 1.0))

    def inner(self, face: str) -> Color:
        # Nothing underneath and bare arms: a vest/overalls/apron worn on skin.
        # (With sleeves but no inner tag, the VLM missed the shirt: keep it.)
        if self.attrs.get("inner_top") == "none" and self.attrs.get("sleeve_len") == "none":
            return self.skin(face)
        return shade(self.colors.get("inner") or self.colors["top"], self.fs.get(face, 1.0))

    def skin(self, face: str) -> Color:
        return shade(self.colors["skin"], self.fs.get(face, 1.0))

    def neck_fill(self) -> Color:
        """What shows in a neck opening: the inner top if there is one, else skin."""
        if self.attrs.get("inner_top") != "none":
            return self.inner("front")
        return shade(self.colors["skin"], 0.86)

    # -- shared details ----------------------------------------------------
    def body_rows(self, v: int, k: float, faces=("front", "back", "left", "right")) -> None:
        for face in faces:
            f = self.canvas.layout.face("body", face, 0)
            for u in range(f.w):
                self.dim("body", face, u, v, k)

    def rib(self, v: int, faces=("front", "back", "left", "right"), dark=0.78, light=0.9) -> None:
        for face in faces:
            f = self.canvas.layout.face("body", face, 0)
            for u in range(f.w):
                self.dim("body", face, u, v, dark if u % 2 == 0 else light)

    def cuff(self, rows: int = 1, k: float = 0.8, ribbed: bool = False) -> None:
        """Darken the last sleeve rows (long and 3/4 sleeves only)."""
        if self.attrs.get("sleeve_len") not in ("long", "three_quarter"):
            return
        end = self.sleeve_end
        if self.attrs.get("inner_top") in ("shirt", "knit"):
            end -= 1          # the inner shirt's cuff shows on the last row
        for part in ("r_arm", "l_arm"):
            for face in LIMB_FACES:
                f = self.canvas.layout.face(part, face, 0)
                for v in range(max(0, end - rows + 1), end + 1):
                    for u in range(f.w):
                        kk = (k if u % 2 == 0 else min(0.95, k + 0.1)) if ribbed else k
                        self.dim(part, face, u, v, kk)

    def crew_neck(self, k: float = 0.78) -> None:
        fill = self.neck_fill()
        for u in (3, 4):
            self.put("body", "front", u, 0, fill)
            # The body renderer leaves a 2x2 skin square at the neck; the rib
            # under the opening is fabric, taken from the neighbouring column.
            side = 2 if u == 3 else 5
            self.put("body", "front", u, 1, accent(self.get("body", "front", side, 1), k))
        for u in (2, 5):
            self.dim("body", "front", u, 0, k)
        for u in range(2, 6):
            self.dim("body", "back", u, 0, min(0.95, k + 0.1))

    def v_neck(self, k: float = 0.78) -> None:
        fill = self.neck_fill()
        for u in (3, 4):
            for v in (0, 1):
                self.put("body", "front", u, v, fill)
            self.dim("body", "front", u, 2, k)
        for u in (2, 5):
            self.dim("body", "front", u, 0, k)
            self.dim("body", "front", u, 1, k)
        for u in range(2, 6):
            self.dim("body", "back", u, 0, min(0.95, k + 0.1))

    def neckline(self, k: float = 0.78) -> None:
        kind = self.attrs.get("collar_type")
        if kind == "v_neck":
            self.v_neck(k)
        elif kind in ("crew", "none", "hood"):
            self.crew_neck(k)

    def shirt_collar(self, light: bool = True) -> None:
        """Pointed shirt collar: two tips either side of a 2px opening."""
        top = self.get("body", "front", 2, 3)
        tip = shade(top, 1.18) if light and _luma(top) < 200 else accent(top, 0.8)
        fill = self.neck_fill()
        for u in (3, 4):
            self.put("body", "front", u, 0, fill)
        for u in (2, 5):
            self.put("body", "front", u, 0, tip)
            self.put("body", "front", u, 1, accent(tip, 0.85))
        for u in range(1, 7):
            self.put("body", "back", u, 0, accent(self.get("body", "back", u, 1), 0.85))

    def chest_pocket(self) -> None:
        """One patch pocket on the wearer's left chest (viewer's right)."""
        for u in (5, 6):
            self.dim("body", "front", u, 3, 0.68)
            self.dim("body", "front", u, 4, 0.86)

    def flap_pockets(self, v: int = 8) -> None:
        for u in (0, 1, 6, 7):
            self.dim("body", "front", u, v, 0.66)
            self.dim("body", "front", u, v + 1, 0.86)

    def placket(self, top_v: int = 1, buttons=(3, 6, 9)) -> None:
        for v in range(top_v, 12):
            self.dim("body", "front", 4, v, 0.86)
        btn = _button(self.colors["top"])
        for v in buttons:
            self.put("body", "front", 4, v, btn)

    def inner_area(self, cells) -> None:
        """Repaint garment cells with the inner top (where it shows round a vest,
        overalls or apron)."""
        for face, u, v in cells:
            self.put("body", face, u, v, self.inner(face))

    def tie_and_shirt(self, rows=(0, 1, 2)) -> None:
        """Shirt in a V opening, with the tie on u4 when one was seen."""
        # The renderer sets the tie colour to the shirt's when no tie was
        # measured (approval rule): then this is plain shirt. The shirt collar
        # shows on the first row and the tie starts below it (2026-10-21 look).
        tie = self.colors.get("tie")
        has_tie = (self.attrs.get("neckwear") == "tie" and tie is not None
                   and tie[:3] != (self.colors.get("inner") or tie)[:3])
        for v in rows:
            self.put("body", "front", 3, v, self.inner("front"))
            self.put("body", "front", 4, v, tie if has_tie and v > rows[0] else self.inner("front"))


# ---------------------------------------------------------------------------
# One recipe per garment. Each also places the structure tags itself.


def _tee(c: _Ctx) -> None:
    c.neckline(0.8)
    c.body_rows(11, 0.88)
    if c.attrs.get("pocket_type") == "patch":
        c.chest_pocket()
    _closure(c)


def _sweater(c: _Ctx) -> None:
    c.neckline(0.74)
    c.rib(10)
    c.rib(11, dark=0.72, light=0.84)
    c.cuff(rows=2, k=0.78, ribbed=True)
    _closure(c)


def _shirt(c: _Ctx) -> None:
    closure = c.attrs.get("closure_type")
    collar = c.attrs.get("collar_type")

    def neck():
        # A collarless blouse (crew / V tagged) gets a neckline, not points.
        if collar in ("crew", "v_neck"):
            c.neckline(0.8)
        else:
            c.shirt_collar()
    if closure == "open":
        ST.draw_open_front(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "open"))
        neck()
    else:
        neck()
        if closure == "zipper":
            ST.draw_zipper(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "zipper"))
        else:
            c.placket(top_v=1, buttons=(3, 6, 9))
    for u in range(8):
        c.dim("body", "back", u, 2, 0.9)          # yoke seam
    c.body_rows(11, 0.9)
    c.cuff(rows=1, k=0.82)
    if c.attrs.get("pocket_type") == "patch":
        c.chest_pocket()


def _jacket(c: _Ctx) -> None:
    closure = c.attrs.get("closure_type")
    if closure == "open":
        ST.draw_open_front(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "open"))
        # Lapels: the open front folds back at the neck.
        for v in (0, 1, 2):
            for u in (2, 5):
                c.dim("body", "front", u, v, 0.7 if v < 2 else 0.8)
        if c.attrs.get("inner_top") == "none":
            for v in range(12):
                for u in (3, 4):
                    c.put("body", "front", u, v, c.neck_fill() if v < 2 else shade(c.colors["skin"], 0.9))
    elif closure != "zipper" and (c.attrs.get("inner_top") in ("shirt", "knit")
                                  or c.attrs.get("neckwear") == "tie"):
        # A jacket over a shirt (and tie) is a suit jacket: lapels round a V
        # that shows the shirt and tie, then the closure below it.
        for v in (0, 1, 2):
            for u in (2, 5):
                c.dim("body", "front", u, v, 0.74)
        for u in (3, 4):
            c.dim("body", "front", u, 3, 0.74)
        c.tie_and_shirt(rows=(0, 1, 2))
        for u in range(1, 7):
            c.dim("body", "back", u, 0, 0.8)
        btn = _button(c.colors["top"])
        for v in range(4, 12):
            c.dim("body", "front", 4, v, 0.74)
        for v in (6, 8) if closure != "none" else (6,):
            c.put("body", "front", 3, v, btn)
    else:
        # Stand collar and a closed front edge.
        for u in range(2, 6):
            c.dim("body", "front", u, 0, 0.72)
        for u in range(1, 7):
            c.dim("body", "back", u, 0, 0.78)
        if closure == "zipper":
            ST.draw_zipper(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "zipper"))
        elif closure == "buttons":
            c.placket(top_v=1, buttons=(2, 5, 8))
        else:
            for v in range(1, 12):
                c.dim("body", "front", 4, v, 0.78)
    c.rib(11, dark=0.7, light=0.8)
    c.cuff(rows=1, k=0.74)
    if c.attrs.get("pocket_type") == "patch":
        c.flap_pockets(8)


def _vest(c: _Ctx) -> None:
    inner = [("front", u, 0) for u in (0, 2, 3, 4, 5, 7)] + \
            [("front", u, v) for u in (3, 4) for v in (1, 2, 3)] + \
            [("front", 3, 11), ("front", 4, 11), ("back", 0, 0), ("back", 7, 0)] + \
            [(side, u, v) for side in ("left", "right") for u in range(4) for v in (0, 1)]
    c.inner_area(inner)
    if c.attrs.get("neckwear") == "tie":
        c.tie_and_shirt(rows=(0, 1, 2, 3))
    for v in (1, 2, 3):
        for u in (2, 5):
            c.dim("body", "front", u, v, 0.78)   # V edge
    closure = c.attrs.get("closure_type")
    if closure == "zipper":
        for v in range(4, 11):
            c.put("body", "front", 4, v, ST._zipper_color(c.colors["top"]))
    else:
        btn = _button(c.colors["top"])
        for v in range(4, 11):
            c.dim("body", "front", 4, v, 0.8)
        for v in (5, 7, 9):
            c.put("body", "front", 3, v, btn)
    for u in range(2, 6):
        c.dim("body", "back", u, 8, 0.7)          # back strap
    c.body_rows(11, 0.86, faces=("front", "back", "left", "right"))
    if c.attrs.get("pocket_type") == "patch":
        for u in (1, 6):
            c.dim("body", "front", u, 8, 0.66)


def _uniform(c: _Ctx) -> None:
    lapel = 0.74
    for v in (0, 1, 2):
        for u in (2, 5):
            c.dim("body", "front", u, v, lapel)
    for u in (3, 4):
        c.dim("body", "front", u, 3, lapel)
    c.tie_and_shirt(rows=(0, 1, 2))
    for v in range(4, 12):
        c.dim("body", "front", 4, v, 0.72)        # front overlap
    btn = _button(c.colors["top"])
    for v in (6, 8):
        c.put("body", "front", 3, v, btn)
    c.flap_pockets(8)
    for u in (5, 6):
        c.dim("body", "front", u, 4, 0.7)          # chest welt
    for u in range(1, 7):
        c.dim("body", "back", u, 0, 0.8)           # collar band
    for v in (9, 10, 11):
        c.dim("body", "back", 3, v, 0.72)          # centre vent
    c.body_rows(11, 0.86)
    c.cuff(rows=1, k=0.78)


def _overalls(c: _Ctx) -> None:
    bib = {(u, v) for u in range(1, 7) for v in range(4, 12)} | {(u, v) for u in range(8) for v in (9, 10, 11)}
    straps_f = {(1, v) for v in range(4)} | {(6, v) for v in range(4)}
    front = [("front", u, v) for u in range(8) for v in range(12) if (u, v) not in bib | straps_f]
    straps_b = {(1, 0), (6, 0), (2, 1), (5, 1), (3, 2), (4, 2), (3, 3), (4, 3), (2, 4), (5, 4),
                (1, 5), (6, 5), (1, 6), (6, 6), (1, 7), (6, 7), (1, 8), (6, 8)}
    back = [("back", u, v) for u in range(8) for v in range(9) if (u, v) not in straps_b]
    sides = [(s, u, v) for s in ("left", "right") for u in range(4) for v in range(9)]
    c.inner_area(front + back + sides)
    top = c.canvas.layout.face("body", "top", 0)
    for u in range(top.w):
        for v in range(top.h):
            if u not in (1, 6):
                c.put("body", "top", u, v, c.inner("top"))
    for u in range(1, 7):
        c.dim("body", "front", u, 4, 0.84)         # bib top hem
    for u in (1, 6):
        c.put("body", "front", u, 3, METAL)         # buckles
    for u in (3, 4):
        c.dim("body", "front", u, 6, 0.7)           # bib pocket
        c.dim("body", "front", u, 7, 0.86)
    for u in (3, 4):
        c.dim("body", "back", u, 3, 0.85)           # crossing patch
    # Inner top neckline (a tee under the bib).
    c.put("body", "front", 3, 0, shade(c.colors["skin"], 0.86))
    c.put("body", "front", 4, 0, shade(c.colors["skin"], 0.86))
    for u in (2, 5):
        c.put("body", "front", u, 0, accent(c.inner("front"), 0.82))


def _dress(c: _Ctx) -> None:
    c.neckline(0.78)
    c.body_rows(7, 0.8)                             # waist seam
    _closure(c)


def _dress_legs(c: _Ctx) -> None:
    """Skirt hem: the last leg row the dress covers."""
    for part in ("r_leg", "l_leg"):
        for face in LIMB_FACES:
            g = AM.get_mask(c.masks, "top_garment", "dress", "L1", part, face)
            if not g:
                continue
            f = c.canvas.layout.face(part, face, 0)
            for v in range(min(9, len(g))):
                last = any(g[v]) and (v + 1 >= len(g) or not any(g[v + 1]))
                if last:
                    for u in range(f.w):
                        if u < len(g[v]) and g[v][u]:
                            c.canvas.put(part, face, u, v, accent(c.canvas.get(part, face, u, v, 0), 0.8), 0)


def _apron(c: _Ctx) -> None:
    panel = {(u, v) for u in range(1, 7) for v in range(2, 12)} | {(2, 0), (5, 0), (2, 1), (5, 1)}
    front = [("front", u, v) for u in range(8) for v in range(12) if (u, v) not in panel]
    tie_back = {(u, 6) for u in range(8)} | {(2, 5), (5, 5), (2, 7), (5, 7), (3, 0), (4, 0)}
    back = [("back", u, v) for u in range(8) for v in range(12) if (u, v) not in tie_back]
    sides = [(s, u, v) for s in ("left", "right") for u in range(4) for v in range(12) if v != 6]
    c.inner_area(front + back + sides)
    top = c.canvas.layout.face("body", "top", 0)
    for u in range(top.w):
        for v in range(top.h):
            c.put("body", "top", u, v, c.inner("top"))
    for u in range(8):
        c.dim("body", "back", u, 6, 0.74)           # waist tie
    for u in (3, 4):
        c.dim("body", "back", u, 6, 0.6)            # knot
    for s in ("left", "right"):
        for u in range(4):
            c.dim("body", s, u, 6, 0.74)
    for u in range(2, 6):
        c.dim("body", "front", u, 8, 0.72)          # front pocket
        c.dim("body", "front", u, 9, 0.88)
    c.body_rows(11, 0.86, faces=("front",))
    c.put("body", "front", 3, 0, shade(c.colors["skin"], 0.86))
    c.put("body", "front", 4, 0, shade(c.colors["skin"], 0.86))


def _apron_legs(c: _Ctx) -> None:
    """The apron runs down the front of the thighs."""
    apron = c.colors["top"]
    for part in ("r_leg", "l_leg"):
        f = c.canvas.layout.face(part, "front", 0)
        for v in range(6):
            for u in range(f.w):
                col = shade(apron, c.fs.get("front", 1.0))
                c.canvas.put(part, "front", u, v, accent(col, 0.82) if v == 5 else col, 0)


def _mask(c: _Ctx, key: str, value: str):
    return AM.get_mask(c.masks, key, value, "L1", "body", "front")


def _closure(c: _Ctx) -> None:
    """Generic closures for tees, sweaters and dresses (rare, but tagged)."""
    closure = c.attrs.get("closure_type")
    if closure == "zipper":
        ST.draw_zipper(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "zipper"))
    elif closure == "buttons":
        c.placket(top_v=2, buttons=(3, 6))
    elif closure == "open":
        ST.draw_open_front(c.canvas, c.attrs, c.colors, mask=_mask(c, "closure_type", "open"))


RECIPES = {
    "tee": _tee, "sweater": _sweater, "shirt": _shirt, "jacket": _jacket, "vest": _vest,
    "uniform": _uniform, "overalls": _overalls, "dress": _dress, "apron": _apron,
}


LEG_RECIPES = {"dress": _dress_legs, "apron": _apron_legs}


def dress_top_legs(canvas: SkinCanvas, attrs: Attributes, colors: dict[str, Color], masks: dict | None,
                   *, face_shade: dict[str, float]) -> None:
    """Leg details of a top (apron panel, dress hem). Runs after the legs."""
    recipe = LEG_RECIPES.get(attrs.get("top_garment"))
    if recipe is not None:
        recipe(_Ctx(canvas, attrs, colors, masks, frozenset(), face_shade, 0))


def dress_top(canvas: SkinCanvas, attrs: Attributes, colors: dict[str, Color], masks: dict | None,
              *, skip=frozenset(), face_shade: dict[str, float], sleeve_end: int) -> None:
    """Style the top garment. The hoodie (owner-edited) and unknown tops keep
    the generic structure tags exactly as before."""
    top = attrs.get("top_garment")
    if top == "none":
        return
    recipe = RECIPES.get(top)
    if recipe is None:
        ST.apply_structure(canvas, attrs, colors, masks=masks)
        return
    recipe(_Ctx(canvas, attrs, colors, masks, skip, face_shade, sleeve_end))
