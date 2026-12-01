"""Style-switch thumbnails: which value renders show, and which body parts.

The editor's 3D viewer lists every value of a category (hair, hat, hood, top,
bottom) as a small 3D preview of *this* skin with that value applied. The server
renders the skins; this module decides what each thumbnail shows:

* hair / hat  -> the head only (the client frames the L2 shell, so hair sticking
                 out of the head is never cropped),
* hood        -> head and body,
* top         -> body and arms (the client cuts the hands off), plus the legs
                 when the garment also covers them (dress, overalls ...),
* bottom      -> legs only.

"Covers the legs" is measured, not listed: a top whose render changes the leg
pixels compared with a tee is a full-body garment.
"""
from __future__ import annotations

from .attributes import ENUMS

VARIANT_KEYS = ("hair_style", "headwear", "hood", "top_garment", "bottom_garment")
BASE_PARTS = {
    "hair_style": ["head"],
    "headwear": ["head"],
    "hood": ["head", "body"],
    "top_garment": ["body", "arms"],
    "bottom_garment": ["legs"],
}
# The top every other top is compared against to see whether it reaches the legs.
LEG_REFERENCE_TOP = "tee"
LEG_PARTS = ("r_leg", "l_leg")


def values_for(key: str) -> tuple[str, ...]:
    if key not in VARIANT_KEYS:
        raise ValueError(key)
    return tuple(ENUMS[key])


def _leg_pixels(image, layout) -> list:
    out = []
    for part in LEG_PARTS:
        for layer in (0, 1):
            for face in layout.part(part, layer).faces:
                f = layout.face(part, face, layer)
                out.append(image.crop((f.x, f.y, f.x + f.w, f.y + f.h)).tobytes())
    return out


def parts_for(key: str, image, layout, reference=None) -> list[str]:
    """Body parts the thumbnail for this render should show."""
    parts = list(BASE_PARTS[key])
    if (key == "top_garment" and reference is not None
            and _leg_pixels(image, layout) != _leg_pixels(reference, layout)):
        parts.append("legs")
    return parts


def render_variants(key: str, render_one, layout) -> list[dict]:
    """``render_one(value) -> PIL image`` for every value of ``key``.

    Returns ``[{value, image, parts}]``. The tee reference for the leg test is
    reused when it is one of the values (it always is for tops).
    """
    values = values_for(key)
    images = {v: render_one(v) for v in values}
    reference = None
    if key == "top_garment":
        reference = images.get(LEG_REFERENCE_TOP) or render_one(LEG_REFERENCE_TOP)
    return [{"value": v, "image": images[v], "parts": parts_for(key, images[v], layout, reference)}
            for v in values]


def png_data_url(image) -> str:
    import base64
    import io
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
