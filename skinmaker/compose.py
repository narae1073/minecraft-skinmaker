"""Community outfits: stack pixel layers into one wearable skin, and draw thumbnails.

An outfit item is one 64x64 RGBA layer drawn anywhere on the atlas; its category
only decides where it sits in the stack and which default layer of the base
character it replaces.

A base character (``assets/bases/<id>/``, built by
``scripts/make_base_characters.py``) is a ``body`` layer plus one default layer
per category in ``DEFAULT_LAYERS``. ``dress`` drops the defaults the worn items
replace, converts every item to the base's arm width, and stacks the rest.

Every texel is either opaque or empty, so stacking is "an opaque texel
overwrites": there is no blending to round differently in Python and in the
browser. ``frontend/src/community/compose.js`` is the browser's copy of this
module; ``tests/fixtures/compose_parity.json`` keeps the two identical.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .format import TEXTURE_SIZE, get_layout

# Bottom of the stack first. A one-piece sits where the top does and replaces
# both the top and the bottom; hats and accessories replace nothing.
CATEGORIES = ("bottom", "shoes", "top", "onepiece", "hair", "hat", "accessory")
ORDER = {name: i for i, name in enumerate(CATEGORIES)}
REPLACES = {"onepiece": ("top", "bottom"), "hat": (), "accessory": ()}
MAX_ACCESSORIES = 3
MODELS = ("classic", "slim")
DEFAULT_LAYERS = ("hair", "top", "bottom", "shoes")
BASES_DIR = Path(__file__).resolve().parent.parent / "assets" / "bases"
ARM_PARTS = ("r_arm", "l_arm")

# A neutral grey body so a lone item reads as worn. Each part gets its own tone
# and the side faces are a step darker, so the silhouette stays legible.
_MANNEQUIN = {
    "head": (196, 196, 202),
    "body": (178, 178, 186),
    "r_arm": (188, 188, 195),
    "l_arm": (188, 188, 195),
    "r_leg": (160, 160, 170),
    "l_leg": (160, 160, 170),
}
_SIDE_SHADE = 0.86

THUMB_SCALE = 8
THUMB_GAP = 4


def replaced_by(category: str) -> tuple[str, ...]:
    """The base layers an item of this category takes the place of."""
    return REPLACES.get(category, (category,))


def mannequin(model: str = "classic") -> Image.Image:
    """An opaque grey L1 body with an empty L2."""
    layout = get_layout(model)
    image = Image.new("RGBA", (TEXTURE_SIZE, TEXTURE_SIZE), (0, 0, 0, 0))
    px = image.load()
    for (name, layer), part in layout.parts.items():
        if layer != 0:
            continue
        base = _MANNEQUIN[name]
        for face in part.faces.values():
            k = 1.0 if face.name in ("front", "back", "top") else _SIDE_SHADE
            colour = tuple(int(c * k) for c in base) + (255,)
            for v in range(face.h):
                for u in range(face.w):
                    px[face.x + u, face.y + v] = colour
    return image


_USED: dict[str, Image.Image] = {}


def used_mask(model: str = "classic") -> Image.Image:
    """An "L" image, 255 on every texel some face of this model reads."""
    if model not in _USED:
        mask = Image.new("L", (TEXTURE_SIZE, TEXTURE_SIZE), 0)
        for face in get_layout(model).all_face_rects():
            mask.paste(255, (face.x, face.y, face.x + face.w, face.y + face.h))
        _USED[model] = mask
    return _USED[model]


def clear_unused(image: Image.Image, model: str = "classic") -> Image.Image:
    """The image with every texel no face reads made transparent.

    Users draw freely on the atlas, so a stroke can cross the gaps between UV
    islands. The game ignores those texels but ``validate_image`` calls them
    bleed, and they would leak into another model's arm columns.
    """
    out = Image.new("RGBA", image.size, (0, 0, 0, 0))
    out.paste(image.convert("RGBA"), (0, 0), used_mask(model))
    return out


def _opaque(image: Image.Image) -> Image.Image:
    return image.getchannel("A").point(lambda a: 255 if a >= 128 else 0)


def stack(base: Image.Image, layers: list[tuple[str, Image.Image]]) -> Image.Image:
    """Paint the layers over ``base`` in category order (stable within a category).

    An opaque texel (alpha >= 128) replaces what is below; anything else leaves it.
    """
    out = base.convert("RGBA").copy()
    ranked = sorted(enumerate(layers), key=lambda il: (ORDER.get(il[1][0], len(ORDER)), il[0]))
    for _i, (_category, layer) in ranked:
        layer = layer.convert("RGBA")
        out.paste(layer, (0, 0), _opaque(layer))
    return out


# ---- classic <-> slim ----------------------------------------------------------

def arm_columns(part: str, src_w: int, dst_w: int) -> list[int]:
    """For each destination column of an arm face, the source column it takes.

    Narrowing keeps the first columns on the right arm and the last ones on the
    left (the pair is stored mirrored, so a symmetric drawing stays symmetric;
    the same rule as ``render.apply_limb_hair_masks``). Widening repeats the
    column that narrowing would have dropped next to.
    """
    if src_w == dst_w:
        return list(range(dst_w))
    if src_w > dst_w:
        return list(range(dst_w)) if part == "r_arm" else list(range(src_w - dst_w, src_w))
    extra = dst_w - src_w
    if part == "r_arm":
        return list(range(src_w)) + [src_w - 1] * extra
    return [0] * extra + list(range(src_w))


def convert(image: Image.Image, src: str, dst: str) -> Image.Image:
    """A layer drawn for one body model, moved onto the other model's arm faces."""
    image = image.convert("RGBA")
    if src == dst:
        return image.copy()
    s, d = get_layout(src), get_layout(dst)
    out = image.copy()
    clear = Image.new("RGBA", (TEXTURE_SIZE, TEXTURE_SIZE), (0, 0, 0, 0))
    for part in ARM_PARTS:
        for layer in (0, 1):
            region = s.part(part, layer).region
            out.paste(clear.crop((0, 0, region[2], region[3])), (region[0], region[1]))
    src_px, dst_px = image.load(), out.load()
    for part in ARM_PARTS:
        for layer in (0, 1):
            for name, fs in s.part(part, layer).faces.items():
                fd = d.face(part, name, layer)
                cols = arm_columns(part, fs.w, fd.w)
                for v in range(fd.h):
                    for u in range(fd.w):
                        dst_px[fd.x + u, fd.y + v] = src_px[fs.x + cols[u], fs.y + v]
    return clear_unused(out, dst)


# ---- base characters ------------------------------------------------------------

@dataclass(frozen=True)
class Base:
    id: str
    name: str
    model: str
    layers: dict  # name -> RGBA image ("body" + DEFAULT_LAYERS)


_BASES: dict[str, Base] = {}


def base_ids() -> list[str]:
    return [b["id"] for b in _manifest()["bases"]]


def _manifest() -> dict:
    return json.loads((BASES_DIR / "bases.json").read_text(encoding="utf-8"))


def load_base(base_id: str) -> Base:
    if base_id not in _BASES:
        entry = next((b for b in _manifest()["bases"] if b["id"] == base_id), None)
        if entry is None:
            raise KeyError(base_id)
        layers = {}
        for name in ("body",) + DEFAULT_LAYERS:
            with Image.open(BASES_DIR / base_id / f"{name}.png") as image:
                layers[name] = image.convert("RGBA")
        _BASES[base_id] = Base(entry["id"], entry["name"], entry["model"], layers)
    return _BASES[base_id]


def base_for_model(model: str) -> str:
    """The base a lone item is shown on: the first one with the item's arm width."""
    for base_id in base_ids():
        if load_base(base_id).model == model:
            return base_id
    return base_ids()[0]


def dress(base: Base, items: list[tuple[str, Image.Image, str]]) -> Image.Image:
    """The base wearing ``items`` ((category, layer, model) each): a complete skin."""
    replaced = {name for category, _img, _model in items for name in replaced_by(category)}
    layers = [(name, base.layers[name]) for name in DEFAULT_LAYERS if name not in replaced]
    layers += [(category, convert(img, model, base.model)) for category, img, model in items]
    return clear_unused(stack(base.layers["body"], layers), base.model)


def wear(layers: list[tuple[str, Image.Image]], model: str = "classic") -> Image.Image:
    """The layers on the grey mannequin (no default clothes): a complete skin."""
    return clear_unused(stack(mannequin(model), layers), model)


def _view_cells(layout, view: str) -> list[tuple[str, str, int, int]]:
    arm = layout.boxes["r_arm"][0]
    if view == "front":
        return [("head", "front", 4, 0), ("r_arm", "front", 4 - arm, 8), ("body", "front", 4, 8),
                ("l_arm", "front", 12, 8), ("r_leg", "front", 4, 20), ("l_leg", "front", 8, 20)]
    return [("head", "back", 4, 0), ("l_arm", "back", 4 - arm, 8), ("body", "back", 4, 8),
            ("r_arm", "back", 12, 8), ("l_leg", "back", 4, 20), ("r_leg", "back", 8, 20)]


def _view(skin: Image.Image, model: str, view: str) -> Image.Image:
    """Front or back of the character, the outer layer over the inner one."""
    layout = get_layout(model)
    out = Image.new("RGBA", (16, 32), (0, 0, 0, 0))
    for layer in (0, 1):
        sheet = Image.new("RGBA", (16, 32), (0, 0, 0, 0))
        for part, face_name, ox, oy in _view_cells(layout, view):
            f = layout.face(part, face_name, layer)
            sheet.paste(skin.crop((f.x, f.y, f.x + f.w, f.y + f.h)), (ox, oy))
        out.alpha_composite(sheet)
    return out


def thumbnail(skin: Image.Image, model: str = "classic") -> Image.Image:
    """Front and back side by side on a transparent background, scaled up."""
    skin = skin.convert("RGBA")
    front, back = _view(skin, model, "front"), _view(skin, model, "back")
    sheet = Image.new("RGBA", (front.width * 2 + THUMB_GAP, front.height), (0, 0, 0, 0))
    sheet.paste(front, (0, 0))
    sheet.paste(back, (front.width + THUMB_GAP, 0))
    return sheet.resize((sheet.width * THUMB_SCALE, sheet.height * THUMB_SCALE), Image.NEAREST)
