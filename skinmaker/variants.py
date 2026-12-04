"""Style-switch thumbnails: which value renders show, and which body parts.

The editor's 3D viewer lists every value of a category (hair, hat, hood, top,
bottom, neckwear, eyewear) as a small 3D preview of *this* skin with that value applied. The server
renders the skins; this module decides what each thumbnail shows:

* hair / hat / hood /
  eyewear           -> the whole head (the client frames the L2 shell, so hair
                       sticking out of the head is never cropped),
* top / bottom /
  neckwear          -> ONLY THE GARMENT'S OWN PIXELS. Showing the torso box made
                       the thumbnail look like a cut-off body (and the hands had
                       to be cropped). Instead every value is compared with the
                       same skin rendered with ``none``: pixels that are equal
                       (skin, hands, shoes, hair) become transparent, so a tee is
                       a floating tee, a dress brings its legs, and sleeves stay.

``parts`` lists the body groups (head, body, arms, legs) that keep at least one
pixel, so the client frames only what is visible.
"""
from __future__ import annotations

from .attributes import ENUMS

VARIANT_KEYS = ("hair_style", "headwear", "hood", "top_garment", "bottom_garment", "neckwear", "eyewear")
HEAD_KEYS = ("hair_style", "headwear", "hood", "eyewear")
# Garment categories are shown as "this value minus the same skin without it".
# The scarf too: it spans the chin, the neck loop and a tail down the chest, so a
# head-only frame would cut it (2026-12-04).
GARMENT_KEYS = ("top_garment", "bottom_garment", "neckwear")
# Values the editor does not offer (tools/mask_editor/panel.js ATTR_HIDDEN_VALUES):
# no thumbnail is rendered for them.
HIDDEN_VALUES = {"neckwear": ("tie",)}
NONE_VALUE = "none"
PART_GROUPS = {
    "head": ("head",),
    "body": ("body",),
    "arms": ("r_arm", "l_arm"),
    "legs": ("r_leg", "l_leg"),
}


def values_for(key: str) -> tuple[str, ...]:
    if key not in VARIANT_KEYS:
        raise ValueError(key)
    hidden = HIDDEN_VALUES.get(key, ())
    return tuple(v for v in ENUMS[key] if v not in hidden)


# Faces that close the box: the shoulders (body/arm `top`) and the waist/hem
# (`bottom`). They read as a SOLID FILLED body in the 3D thumbnail - the garment
# looked like it was wrapped around a block - so they are cleared for the
# thumbnail only. Mirrored per part because each limb has its own cap.
CAP_FACES = ("top", "bottom")


def clear_caps(image, layout, groups) -> None:
    """Erase the top/bottom caps of the given body groups, in place.

    Args:
        image: RGBA PIL image to modify.
        layout: the UV layout of the model the image was rendered with.
        groups: body group names ("body", "arms", "legs").
    """
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    for group in groups:
        for part in PART_GROUPS.get(group, ()):
            for layer in (0, 1):
                for face in CAP_FACES:
                    if face not in layout.part(part, layer).faces:
                        continue
                    f = layout.face(part, face, layer)
                    draw.rectangle((f.x, f.y, f.x + f.w - 1, f.y + f.h - 1), fill=(0, 0, 0, 0))


def garment_only(image, bare, layout=None, groups=None):
    """``image`` with every pixel equal to ``bare`` (same skin, no garment) cleared.

    With ``layout`` and ``groups`` the box caps are cleared as well, so the
    thumbnail shows an open garment instead of a filled torso.
    """
    from PIL import ImageChops

    a = image.convert("RGBA")
    b = bare.convert("RGBA")
    diff = ImageChops.difference(a, b).convert("L").point(lambda x: 255 if x else 0)
    out = a.copy()
    alpha = ImageChops.multiply(a.getchannel("A"), diff)
    out.putalpha(alpha)
    if layout is not None and groups:
        clear_caps(out, layout, groups)
    return out


def visible_parts(image, layout) -> list[str]:
    """Body groups that keep at least one opaque pixel (L1 or L2)."""
    alpha = image.convert("RGBA").getchannel("A")
    out = []
    for group, parts in PART_GROUPS.items():
        for part in parts:
            if any(alpha.crop(_rect(layout, part, face, layer)).getbbox()
                   for layer in (0, 1) for face in layout.part(part, layer).faces):
                out.append(group)
                break
    return out


SIDE_FACES = ("front", "back", "right", "left")


def visible_rows(image, layout) -> dict[str, list[int]]:
    """Per body group, the first and last texture row (0 = top of the part) that
    keeps a pixel on a side face. The client frames the thumbnail to these rows,
    so a pair of shorts is not drawn in the top half of an empty leg box."""
    alpha = image.convert("RGBA").getchannel("A")
    out: dict[str, list[int]] = {}
    for group, parts in PART_GROUPS.items():
        lo, hi = None, None
        for part in parts:
            for layer in (0, 1):
                for face in SIDE_FACES:
                    box = alpha.crop(_rect(layout, part, face, layer)).getbbox()
                    if box:
                        lo = box[1] if lo is None else min(lo, box[1])
                        hi = box[3] - 1 if hi is None else max(hi, box[3] - 1)
        if lo is not None:
            out[group] = [lo, hi]
    return out


def _rect(layout, part, face, layer):
    f = layout.face(part, face, layer)
    return (f.x, f.y, f.x + f.w, f.y + f.h)


def bare_bottom(key: str, value: str) -> bool:
    """True for the render that stands for "no bottom garment" in a 하의
    thumbnail. The renderer draws bottom_garment=none as pants/jeans whenever the
    photo showed clothed legs (resolve_bottom_ex's fallback), so the bare
    reference wore pants: the shorts thumbnail kept only the skin below the
    shorts and the jeans/pants thumbnails came out empty (2026-12-04). That one
    render must be told the legs are bare."""
    return key == "bottom_garment" and value == NONE_VALUE


def render_variants(key: str, render_one, layout) -> list[dict]:
    """``render_one(value) -> PIL image`` for every value of ``key``.

    Returns ``[{value, image, parts}]``. Head categories return the full render
    with ``parts == ["head"]``; garment categories return the garment-only image
    (see the module doc), and ``none`` comes back empty with no parts.
    """
    values = values_for(key)
    images = {v: render_one(v) for v in values}
    if key in HEAD_KEYS:
        return [{"value": v, "image": images[v], "parts": ["head"]} for v in values]
    bare = images.get(NONE_VALUE) or render_one(NONE_VALUE)
    out = []
    for v in values:
        # The caps are cleared before measuring, so `parts`/`rows` describe what
        # the thumbnail actually draws.
        only = garment_only(images[v], bare, layout, ("body", "arms", "legs"))
        out.append({"value": v, "image": only, "parts": visible_parts(only, layout),
                    "rows": visible_rows(only, layout)})
    return out


def png_data_url(image) -> str:
    import base64
    import io
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
