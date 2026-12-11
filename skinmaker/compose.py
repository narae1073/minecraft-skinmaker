"""Community outfits: stack pixel layers into one wearable skin, and draw thumbnails.

An outfit item is one 64x64 RGBA layer drawn anywhere on the atlas; its category
only decides where it sits in the stack and which default layer of the base
character it replaces. Stage 1 wears items on a plain mannequin (`mannequin`);
the base characters with their own default hair/top/bottom/shoes come later.
"""
from __future__ import annotations

from PIL import Image

from .format import TEXTURE_SIZE, get_layout

# Bottom of the stack first. A one-piece sits where the top does and replaces
# both the top and the bottom; hats and accessories replace nothing.
CATEGORIES = ("bottom", "shoes", "top", "onepiece", "hair", "hat", "accessory")
ORDER = {name: i for i, name in enumerate(CATEGORIES)}
REPLACES = {"onepiece": ("top", "bottom"), "hat": (), "accessory": ()}
MAX_ACCESSORIES = 3
MODELS = ("classic", "slim")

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


def stack(base: Image.Image, layers: list[tuple[str, Image.Image]]) -> Image.Image:
    """Paint the layers over ``base`` in category order (stable within a category)."""
    out = base.convert("RGBA").copy()
    ranked = sorted(enumerate(layers), key=lambda il: (ORDER.get(il[1][0], len(ORDER)), il[0]))
    for _i, (_category, layer) in ranked:
        out.alpha_composite(layer.convert("RGBA"))
    return out


def wear(layers: list[tuple[str, Image.Image]], model: str = "classic") -> Image.Image:
    """The layers worn on the mannequin: a complete skin, trimmed to this model's faces."""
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
