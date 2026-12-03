"""Cropped fabric textures for complex patterns (2026-10-28).

Pure parametric drawing cannot reproduce floral/plaid detail at 64x64. This
module samples the real garment from the photo when the pattern is complex:

    mask (SCHP classes) -> best pattern patch -> 8x12 / 4x12 tiles
    -> <=12-colour quantisation

The renderer overlays structural primitives (zipper/collar/buttons) on top so
the result still reads as pixel art. Plain garments never use this path.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

COMPLEX_PATTERNS = frozenset({"plaid", "check", "graphic", "floral"})
TEXTURE_COLORS = 12
TEXTURE_COMPLEXITY_MIN = 10.0  # high-frequency fabric energy that counts as "patterned"
PATCH_FRACTION = 0.35
MIN_MASK_PIXELS = 200
BODY_SIZE = (8, 12)
SIDE_SIZE = (4, 12)


@dataclass(frozen=True)
class FabricTexture:
    """Quantised fabric tiles. body=8x12 (front/back), side/leg=4x12.

    ``palette`` (most frequent first) is the garment's own colours, set by
    ``top_fabric``; the renderer draws plaid/check from it instead of
    downsampling the photo. ``back`` is the all-over tile for the back and side
    faces (None: use ``body``).
    """

    body: Image.Image
    side: Image.Image
    leg: Image.Image
    complexity: float
    bbox: tuple[int, int, int, int]
    palette: tuple = ()
    back: Image.Image | None = None
    graphic: Image.Image | None = None
    flowers: Image.Image | None = None

    @property
    def usable(self) -> bool:
        return self.complexity >= TEXTURE_COMPLEXITY_MIN


def _quantise(patch: Image.Image, size: tuple[int, int], colors: int = TEXTURE_COLORS) -> Image.Image:
    tile = patch.resize(size, Image.BOX)
    tile = tile.quantize(colors=colors, method=Image.MEDIANCUT, dither=Image.Dither.NONE)
    return tile.convert("RGB")


def _complexity(patch: Image.Image) -> float:
    """High-frequency fabric energy (0-255). Plain shading is low-frequency;
    floral/plaid/check have strong local edges. A shaded white tee scores ~7,
    floral ~20+, jeans ~3.
    """
    gray = np.asarray(patch.convert("L").resize((32, 32), Image.BOX), dtype=np.float32)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    return round(float(np.abs(gray - blur).mean()), 2)


def _best_window(image: Image.Image, mask: np.ndarray, bbox: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Central fabric window of the garment bbox.

    A sliding max-variance window can land on a phone/hand and poison the tile;
    the garment centre is fabric by construction. 35% keeps one or two pattern
    repeats instead of averaging the whole garment.
    """
    x0, y0, x1, y1 = bbox
    width, height = x1 - x0, y1 - y0
    size = max(16, int(min(width, height) * PATCH_FRACTION))
    size = min(size, width, height)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    left = max(x0, min(cx - size // 2, x1 - size))
    top = max(y0, min(cy - size // 2, y1 - size))
    return (left, top, left + size, top + size)

def _masked_patch(image: Image.Image, mask: np.ndarray, window: tuple[int, int, int, int]) -> Image.Image:
    """Fabric-only patch: non-garment pixels filled with the median fabric colour."""
    x0, y0, x1, y1 = window
    patch = np.asarray(image.convert("RGB").crop(window), dtype=np.uint8).copy()
    m = mask[y0:y1, x0:x1]
    if m.any():
        fill = np.median(patch[m], axis=0).astype(np.uint8)
        patch[~m] = fill
    return Image.fromarray(patch)


def crop_fabric(image: Image.Image, seg: np.ndarray | None, classes: tuple[int, ...]) -> FabricTexture | None:
    """Garment mask -> quantised tiles. None when the mask has too little fabric."""
    if seg is None:
        return None
    mask = np.isin(np.asarray(seg), classes)
    if int(mask.sum()) < MIN_MASK_PIXELS:
        return None
    ys, xs = np.where(mask)
    bbox = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    window = _best_window(image, mask, bbox)
    crop = _masked_patch(image, mask, window)
    body = _quantise(crop, BODY_SIZE)
    side = _quantise(crop, SIDE_SIZE)
    leg = _quantise(crop, SIDE_SIZE)
    complexity = _complexity(crop)
    return FabricTexture(body=body, side=side, leg=leg, complexity=complexity, bbox=bbox)


# ---------------------------------------------------------------------------
# Top garment fabric, sampled the way a pixel artist would (2026-12-03).
#
# crop_fabric (above) BOX-averaged one central square into 8x12. On real photos
# that failed four ways: a plaid's lines averaged into pink/red smears (and the
# centre of an open shirt is the white tee under it), a sparse floral's centre
# square was plain black so the print was dropped, a graphic became a grey blob,
# and nothing kept the colours crisp. top_fabric instead
#   * samples the whole torso, aligned to the skin's 8x12 body front (centred
#     under the face, so a chest print lands mid-chest),
#   * reduces the garment to a small palette first and gives every cell ONE
#     palette colour by vote, boosting accent colours so small motifs survive,
#   * keeps the palette so plaid/check can be DRAWN from the garment's colours.
TOP_PALETTE_MAX = 8
PALETTE_KEEP = 6
PALETTE_MERGE_DIST = 38.0     # RGB distance under which two clusters are one colour
BLEND_DIST = 22.0             # a cluster this close to the line between two others is their blend
ACCENT_BOOST = 2.2            # a non-base colour wins a cell from ~31% coverage
GRAPHIC_BOOST = 4.0           # prints are thin (text, outlines): ~20% coverage wins
CHROMA_WEIGHT = 2.0           # Lab a*/b* scale for clustering: hue beats brightness
TORSO_FACE_WIDTHS = 2.6       # torso width in face widths (shoulder to shoulder)


def _palette(pixels: np.ndarray, k: int = TOP_PALETTE_MAX) -> tuple[np.ndarray, np.ndarray]:
    """K-means palette of garment pixels -> (colours uint8 [n,3], share [n]), most frequent first."""
    rng = np.random.default_rng(0)
    sample = pixels if len(pixels) <= 6000 else pixels[rng.choice(len(pixels), 6000, replace=False)]
    # Cluster in Lab with chroma weighted up: in RGB the clusters went to
    # brightness steps (white, grey, brown) and a plaid's red never got one.
    lab = cv2.cvtColor(sample.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    lab[:, 1:] = (lab[:, 1:] - 128.0) * CHROMA_WEIGHT
    k = max(1, min(k, len(np.unique(sample, axis=0))))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(0)
    _, labels, _ = cv2.kmeans(lab, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    labels = labels.ravel()
    # Colours are the members' mean RGB (exact, no Lab round trip).
    centers = np.array([sample[labels == i].mean(axis=0) if np.any(labels == i) else np.zeros(3)
                        for i in range(k)], dtype=np.float64)
    counts = np.bincount(labels, minlength=k).astype(np.float64)
    order = np.argsort(-counts)
    centers, counts = centers[order], counts[order]
    merged: list[list] = []
    for c, n in zip(centers, counts):
        for m in merged:
            if np.linalg.norm(m[0] - c) < PALETTE_MERGE_DIST:
                m[0] = (m[0] * m[1] + c * n) / (m[1] + n)
                m[1] += n
                break
        else:
            merged.append([c.copy(), n])
    merged.sort(key=lambda m: -m[1])
    # A blurry photo puts the edge between two fabric colours into its own
    # cluster (plaid red over white became a muddy pink). Drop a cluster that
    # sits on the line between two MORE frequent ones and give its weight to
    # the nearer end, so the palette holds the fabric's real colours.
    keep: list[list] = []
    for c, n in merged:
        blend_of = None
        for i in range(len(keep)):
            for j in range(i + 1, len(keep)):
                a, b = keep[i][0], keep[j][0]
                ab = b - a
                t = float(np.dot(c - a, ab) / max(np.dot(ab, ab), 1e-6))
                if 0.15 < t < 0.85 and np.linalg.norm(a + t * ab - c) < BLEND_DIST:
                    blend_of = i if t < 0.5 else j
                    break
            if blend_of is not None:
                break
        if blend_of is None:
            keep.append([c, n])
        else:
            keep[blend_of][1] += n
    keep = keep[:PALETTE_KEEP]
    cols = np.array([np.clip(np.round(m[0]), 0, 255) for m in keep], dtype=np.uint8)
    share = np.array([m[1] for m in keep], dtype=np.float64)
    return cols, share / share.sum()


def _labels(rgb: np.ndarray, palette: np.ndarray) -> np.ndarray:
    d = ((rgb[..., None, :].astype(np.int32) - palette[None, None, :, :].astype(np.int32)) ** 2).sum(-1)
    return d.argmin(-1)


def _torso_box(mask: np.ndarray, face) -> tuple[int, int, int, int]:
    """Torso window: under the face, TORSO_FACE_WIDTHS wide, from the garment top
    (or the chin) to the garment bottom. Without a face, the middle half of the
    garment bbox."""
    ys, xs = np.where(mask)
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    if face is not None:
        cx = face.x + face.w / 2
        half = face.w * TORSO_FACE_WIDTHS / 2
        tx0, tx1 = int(round(cx - half)), int(round(cx + half))
        ty0 = max(y0, int(face.y + face.h * 1.05))
    else:
        w = x1 - x0
        tx0, tx1, ty0 = x0 + w // 4, x1 - w // 4, y0
    tx0, tx1 = max(x0, tx0), min(x1, tx1)
    if tx1 - tx0 < 8 or y1 - ty0 < 12:
        return x0, y0, x1, y1
    return tx0, ty0, tx1, y1


def _vote_tile(labels: np.ndarray, mask: np.ndarray, palette: np.ndarray, size: tuple[int, int],
               base: int = 0, boost: float = ACCENT_BOOST) -> Image.Image:
    """Each output cell takes ONE palette colour: the most frequent in the cell,
    with non-base colours weighted ACCENT_BOOST so a motif covering a third of a
    cell still shows. Cells with no fabric take the base colour."""
    w, h = size
    H, W = labels.shape
    out = np.zeros((h, w, 3), np.uint8)
    n = len(palette)
    weight = np.full(n, boost)
    weight[base] = 1.0
    for v in range(h):
        ya, yb = int(v * H / h), max(int(v * H / h) + 1, int((v + 1) * H / h))
        for u in range(w):
            xa, xb = int(u * W / w), max(int(u * W / w) + 1, int((u + 1) * W / w))
            cell = labels[ya:yb, xa:xb][mask[ya:yb, xa:xb]]
            if cell.size == 0:
                out[v, u] = palette[base]
                continue
            counts = np.bincount(cell.ravel(), minlength=n) * weight
            out[v, u] = palette[int(counts.argmax())]
    return Image.fromarray(out)


GRAPHIC_INK_DIST = 45.0       # a torso pixel this far from the base fabric is print ink
GRAPHIC_CONTRAST = 1.45       # ink colours pushed this much further from the fabric


def _graphic_tile(rgb: np.ndarray, mask: np.ndarray, palette: np.ndarray) -> Image.Image:
    """A chest print in its own colours.

    The garment palette is dominated by the fabric, so a print's colours (brown
    dogs, blue lettering) have tiny shares and merge into greys. Build the ink
    palette from the pixels that differ from the base fabric, then vote with a
    lower threshold so thin lettering and outlines survive."""
    base = palette[0].astype(np.int32)
    dist = np.sqrt(((rgb.astype(np.int32) - base) ** 2).sum(-1))
    ink = mask & (dist > GRAPHIC_INK_DIST)
    if int(ink.sum()) >= 30:
        ink_pal, _ = _palette(rgb[ink], k=6)
        # Pixel art exaggerates contrast: a pale print on a pale shirt
        # (image101) read as a faint smudge at 8 px. Push the ink away from
        # the fabric colour.
        ink_pal = np.clip(base + (ink_pal[:4].astype(np.int32) - base) * GRAPHIC_CONTRAST, 0, 255).astype(np.uint8)
        pal = np.concatenate([palette[:1], ink_pal], axis=0)
    else:
        pal = palette
    return _vote_tile(_labels(rgb, pal), mask, pal, BODY_SIZE, boost=GRAPHIC_BOOST)


def top_fabric(image: Image.Image, seg: np.ndarray | None, classes: tuple[int, ...],
               face=None) -> FabricTexture | None:
    """Top garment -> palette-voted tiles aligned to the skin's torso."""
    if seg is None:
        return None
    mask = np.isin(np.asarray(seg), classes)
    if int(mask.sum()) < MIN_MASK_PIXELS:
        return None
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    palette, share = _palette(rgb[mask])
    tx0, ty0, tx1, ty1 = _torso_box(mask, face)
    t_rgb, t_mask = rgb[ty0:ty1, tx0:tx1], mask[ty0:ty1, tx0:tx1]
    if int(t_mask.sum()) < MIN_MASK_PIXELS:
        t_rgb, t_mask = rgb, mask
        tx0, ty0, tx1, ty1 = 0, 0, rgb.shape[1], rgb.shape[0]
    labels = _labels(t_rgb, palette)
    body = _vote_tile(labels, t_mask, palette, BODY_SIZE)
    graphic = _graphic_tile(t_rgb, t_mask, palette)
    # All-over tiles for the back, sides and sleeves: the middle half of the
    # torso, so a chest print does not repeat everywhere.
    mid = slice(t_rgb.shape[1] // 4, max(t_rgb.shape[1] // 4 + 1, 3 * t_rgb.shape[1] // 4))
    side = _vote_tile(labels[:, mid], t_mask[:, mid], palette, SIDE_SIZE)
    # Complexity of the fabric itself: the masked torso with background filled.
    crop = Image.fromarray(np.where(t_mask[..., None], t_rgb, palette[0]).astype(np.uint8))
    return FabricTexture(body=body, side=side, leg=side, complexity=_complexity(crop),
                         bbox=(tx0, ty0, tx1, ty1),
                         palette=tuple(tuple(int(c) for c in col) for col in palette),
                         back=body, graphic=graphic, flowers=flower_tile(body, palette))


def _contrast(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a, np.float64) - np.asarray(b, np.float64)))


def plaid_colors(palette) -> tuple[tuple, tuple, tuple | None]:
    """(base, band, line) for a drawn tartan: base = the most frequent colour,
    band = the strongest contrast to it among the rest, line = a third colour
    distinct from both (None when the garment has only two)."""
    cols = [tuple(int(x) for x in c) for c in palette]
    base = cols[0]
    rest = [c for c in cols[1:] if _contrast(c, base) > 40]
    if not rest:
        darker = tuple(int(x * 0.62) for x in base)
        return base, darker, None
    # The band is what the eye reads as "the plaid colour": saturated and
    # clearly apart from the base (the darkest colour gave a brown cage).
    band = max(rest, key=lambda c: (0.35 + _saturation(c)) * _contrast(c, base))
    others = [c for c in rest if c != band and _contrast(c, band) > 40]
    line = max(others, key=lambda c: (0.35 + _saturation(c)) * min(_contrast(c, base), _contrast(c, band))) if others else None
    return base, band, line


def _saturation(c) -> float:
    hi, lo = max(c), min(c)
    return 0.0 if hi == 0 else (hi - lo) / hi


PLAID_PERIOD = 4


def plaid_tile(palette, size: tuple[int, int], check: bool = False) -> Image.Image:
    """Pixel-art tartan (or a two-colour check) in the garment's colours.

    Downsampling a real plaid to 8 px aliases its lines into blotches, so it is
    drawn instead: a 1 px band every PLAID_PERIOD columns and rows, darker where
    two bands cross, and a thin line of the third colour between them."""
    base, band, line = plaid_colors(palette)
    cross = tuple(int(x * 0.72) for x in band)
    w, h = size
    out = Image.new("RGB", size)
    for v in range(h):
        for u in range(w):
            if check:
                c = band if ((u // 2) + (v // 2)) % 2 else base
            else:
                vb, hb = u % PLAID_PERIOD == 1, v % PLAID_PERIOD == 1
                if vb and hb:
                    c = cross
                elif vb or hb:
                    c = band
                elif line is not None and (u % PLAID_PERIOD == 3 or v % PLAID_PERIOD == 3):
                    c = line
                else:
                    c = base
            out.putpixel((u, v), c)
    return out


SPARSE_FLORAL_BASE = 0.55     # base colour covers at least this share of the tile


def flower_tile(tile: Image.Image, palette) -> Image.Image | None:
    """Sparse florals as pixel flowers.

    On a plain ground (image600: white flowers on black) every accent blob is a
    motif. A big blob keeps its voted shape (a 3x3 stamp shrank it into the
    "few tiny circles" users saw) and gets a contrasting centre; a 2-4 cell blob
    becomes the pixel-art flower, a plus of petals round a centre. Dense prints
    (image20) are left as voted: stamping them only adds noise. None when the
    tile is not sparse."""
    arr = np.asarray(tile.convert("RGB")).copy()
    h, w, _ = arr.shape
    base = np.asarray(palette[0], dtype=np.uint8)
    accent = np.any(arr != base, axis=-1)
    if accent.mean() > 1 - SPARSE_FLORAL_BASE or not accent.any():
        return None
    n, comp = cv2.connectedComponents(accent.astype(np.uint8), connectivity=8)
    out = np.broadcast_to(base, arr.shape).copy()
    dark_base = float(base.astype(np.int32).sum()) < 3 * 128
    for k in range(1, n):
        ys, xs = np.where(comp == k)
        cy, cx = int(round(ys.mean())), int(round(xs.mean()))
        colours, counts = np.unique(arr[ys, xs].reshape(-1, 3), axis=0, return_counts=True)
        petal = colours[counts.argmax()]
        # The centre contrasts with the petals: the base on a single-cell
        # blob would vanish, so darken (or lighten) the petal colour.
        centre = (petal * 0.45).astype(np.uint8) if not dark_base or petal.sum() > 3 * 128 else \
            np.minimum(255, petal.astype(np.int32) + 90).astype(np.uint8)
        if len(ys) == 1:
            out[cy, cx] = petal
            continue
        if len(ys) >= 5:
            out[ys, xs] = arr[ys, xs]
            # A centre already darker/lighter than the petals stays (image600's
            # flower has its own dark middle); otherwise draw one.
            if np.abs(arr[cy, cx].astype(np.int32) - petal.astype(np.int32)).sum() < 60:
                out[cy, cx] = centre
            continue
        for dy, dx in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            y, x = cy + dy, cx + dx
            if 0 <= y < h and 0 <= x < w:
                out[y, x] = centre if (dy, dx) == (0, 0) else petal
    return Image.fromarray(out)
