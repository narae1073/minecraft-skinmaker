"""Stacking community item layers into a wearable skin, and the gallery thumbnail."""
from __future__ import annotations

import pytest
from PIL import Image

from skinmaker import compose as CO
from skinmaker.format import get_layout
from skinmaker.validate import validate_image


def layer(cells) -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for (x, y), colour in cells.items():
        image.putpixel((x, y), colour)
    return image


@pytest.mark.parametrize("model", CO.MODELS)
def test_the_mannequin_is_a_valid_skin_with_an_empty_outer_layer(model):
    body = CO.mannequin(model)
    assert validate_image(body, model) == []
    layout = get_layout(model)
    for (name, layer_index), part in layout.parts.items():
        for face in part.faces.values():
            alphas = {body.getpixel((face.x + u, face.y + v))[3] for v in range(face.h) for u in range(face.w)}
            assert alphas == ({255} if layer_index == 0 else {0}), (name, layer_index, face.name)


def test_layers_stack_in_category_order_whatever_order_they_come_in():
    hair = layer({(40, 8): (10, 10, 10, 255), (41, 8): (10, 10, 10, 255)})
    hat = layer({(40, 8): (250, 0, 0, 255)})
    for layers in ([("hat", hat), ("hair", hair)], [("hair", hair), ("hat", hat)]):
        skin = CO.wear(layers)
        assert skin.getpixel((40, 8)) == (250, 0, 0, 255)
        assert skin.getpixel((41, 8)) == (10, 10, 10, 255)


def test_a_transparent_cell_shows_what_is_below():
    top = layer({(20, 20): (0, 0, 200, 255)})
    skin = CO.wear([("top", top)])
    assert skin.getpixel((20, 20)) == (0, 0, 200, 255)
    assert skin.getpixel((21, 20)) == CO.mannequin().getpixel((21, 20))


@pytest.mark.parametrize("model, slim", [("classic", False), ("slim", True)])
def test_a_worn_item_is_a_valid_skin(model, slim):
    top = layer({(x, y): (30, 90, 160, 255) for x in range(16, 40) for y in range(16, 32)})
    assert validate_image(CO.wear([("top", top)], model), model) == []


def test_what_each_category_replaces():
    assert CO.replaced_by("hair") == ("hair",)
    assert CO.replaced_by("onepiece") == ("top", "bottom")
    assert CO.replaced_by("hat") == () and CO.replaced_by("accessory") == ()
    assert set(CO.CATEGORIES) == {"hair", "hat", "top", "bottom", "onepiece", "shoes", "accessory"}


@pytest.mark.parametrize("model", CO.MODELS)
def test_the_thumbnail_shows_front_and_back_with_the_outer_layer_on_top(model):
    hat = layer({(40, 8): (250, 0, 0, 255)})         # head L2 front, top-left cell
    thumb = CO.thumbnail(CO.wear([("hat", hat)], model), model)
    s = CO.THUMB_SCALE
    assert thumb.size == ((16 * 2 + CO.THUMB_GAP) * s, 32 * s)
    assert thumb.getpixel((4 * s, 0)) == (250, 0, 0, 255)
    assert thumb.getpixel((0, 0))[3] == 0                 # background stays transparent
    back_head = thumb.getpixel(((16 + CO.THUMB_GAP + 4) * s, 0))
    assert back_head[3] == 255 and back_head != (250, 0, 0, 255)


@pytest.mark.parametrize("model", CO.MODELS)
def test_clear_unused_keeps_every_face_and_drops_the_gaps(model):
    full = Image.new("RGBA", (64, 64), (9, 9, 9, 255))
    cleared = CO.clear_unused(full, model)
    assert cleared.getpixel((0, 0))[3] == 0                     # head UV corner: no face
    assert cleared.getpixel((8, 0)) == (9, 9, 9, 255)            # head top
    # slim arms leave columns 54-55 of the right-arm front row unused
    assert (cleared.getpixel((54, 20))[3] == 0) is (model == "slim")
    assert validate_image(CO.stack(CO.mannequin(model), [("top", cleared)]), model) == []
