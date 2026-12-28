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


# ---- base characters -------------------------------------------------------------

def opaque_cells(image) -> set:
    a = image.getchannel("A")
    return {(x, y) for y in range(64) for x in range(64) if a.getpixel((x, y))}


@pytest.mark.parametrize("base_id", ["a", "b"])
def test_each_base_is_a_valid_skin_with_and_without_its_clothes(base_id):
    base = CO.load_base(base_id)
    assert set(base.layers) == {"body", *CO.DEFAULT_LAYERS}
    layout = get_layout(base.model)
    for name, image in base.layers.items():
        assert image.size == (64, 64)
        assert set(image.getchannel("A").tobytes()) <= {0, 255}, name
        if name != "body":
            assert opaque_cells(image), f"{base_id}/{name} is empty"
    body = base.layers["body"]
    for part in layout.parts.values():
        if part.layer == 0:
            for f in part.faces.values():
                assert all(body.getpixel((f.x + u, f.y + v))[3] == 255
                           for v in range(f.h) for u in range(f.w)), (part.name, f.name)
    assert validate_image(body, base.model) == []
    assert validate_image(CO.dress(base, []), base.model) == []


def test_the_bases_are_a_classic_and_a_slim_character():
    assert [(b, CO.load_base(b).model) for b in CO.base_ids()] == [("a", "classic"), ("b", "slim")]
    assert CO.base_for_model("classic") == "a" and CO.base_for_model("slim") == "b"


def test_a_worn_item_replaces_its_categorys_default_layer():
    base = CO.load_base("b")
    hair_cells = opaque_cells(base.layers["hair"])
    tiny_hair = layer({(8, 0): (255, 0, 0, 255)})          # one texel on the head top
    skin = CO.dress(base, [("hair", tiny_hair, "slim")])
    assert skin.getpixel((8, 0)) == (255, 0, 0, 255)
    # every other default-hair texel now shows what was under the hair (the
    # body, or the default top where a long drape lay over the shirt)
    under = CO.stack(base.layers["body"], [(n, base.layers[n]) for n in CO.DEFAULT_LAYERS if n != "hair"])
    for x, y in hair_cells - {(8, 0)}:
        assert skin.getpixel((x, y)) == under.getpixel((x, y)), (x, y)
    # a hat replaces nothing: the default hair stays
    hat = CO.dress(base, [("hat", tiny_hair, "slim")])
    assert all(hat.getpixel(c) == base.layers["hair"].getpixel(c) for c in hair_cells - {(8, 0)})


def test_a_onepiece_replaces_both_the_top_and_the_bottom():
    base = CO.load_base("a")
    dress = layer({(20, 20): (200, 0, 200, 255)})
    skin = CO.dress(base, [("onepiece", dress, "classic")])
    under = CO.stack(base.layers["body"], [(n, base.layers[n]) for n in ("hair", "shoes")])
    for name in ("top", "bottom"):
        for c in opaque_cells(base.layers[name]) - {(20, 20)}:
            assert skin.getpixel(c) == under.getpixel(c), (name, c)
    for c in opaque_cells(base.layers["hair"]):
        assert skin.getpixel(c) == base.layers["hair"].getpixel(c)


@pytest.mark.parametrize("part, src, dst, cols", [
    ("r_arm", 4, 3, [0, 1, 2]), ("l_arm", 4, 3, [1, 2, 3]),
    ("r_arm", 3, 4, [0, 1, 2, 2]), ("l_arm", 3, 4, [0, 0, 1, 2]), ("r_arm", 4, 4, [0, 1, 2, 3]),
])
def test_arm_columns(part, src, dst, cols):
    assert CO.arm_columns(part, src, dst) == cols


def _striped_arms(model: str) -> Image.Image:
    """Every arm face filled with a per-column colour, mirrored between the arms."""
    layout = get_layout(model)
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for layer_index in (0, 1):
        for name, f in layout.part("r_arm", layer_index).faces.items():
            g = layout.face("l_arm", name, layer_index)
            for v in range(f.h):
                for u in range(f.w):
                    c = (40 + 50 * u, 30 * layer_index, 9 * v, 255)
                    image.putpixel((f.x + u, f.y + v), c)
                    image.putpixel((g.x + g.w - 1 - u, g.y + v), c)
    return image


@pytest.mark.parametrize("src, dst", [("classic", "slim"), ("slim", "classic")])
def test_converting_arm_width_keeps_a_mirrored_drawing_mirrored(src, dst):
    converted = CO.convert(_striped_arms(src), src, dst)
    base = CO.load_base(CO.base_for_model(dst))
    skin = CO.stack(base.layers["body"], [("top", converted)])
    assert validate_image(skin, dst) == []          # includes the mirror check
    layout = get_layout(dst)
    for name, f in layout.part("r_arm", 0).faces.items():
        assert all(converted.getpixel((f.x + u, f.y + v))[3] == 255 for v in range(f.h) for u in range(f.w)), name


def test_converting_to_the_same_model_changes_nothing_and_a_round_trip_restores_classic():
    art = _striped_arms("classic")
    assert CO.convert(art, "classic", "classic").tobytes() == art.tobytes()
    back = CO.convert(CO.convert(art, "classic", "slim"), "slim", "classic")
    layout = get_layout("classic")
    f = layout.face("r_arm", "front")
    kept = [back.getpixel((f.x + u, f.y)) for u in range(3)]
    assert kept == [art.getpixel((f.x + u, f.y)) for u in range(3)]


def test_a_classic_item_on_the_slim_base_is_a_valid_skin():
    sleeve = layer({(x, y): (10, 120, 60, 255) for x in range(40, 56) for y in range(16, 32)}
                   | {(x, y): (10, 120, 60, 255) for x in range(32, 48) for y in range(48, 64)})
    skin = CO.dress(CO.load_base("b"), [("top", sleeve, "classic")])
    assert validate_image(skin, "slim") == []


def test_the_browser_parity_fixture_still_matches_this_module():
    """frontend/src/community/compose.test.js checks compose.js against this file;
    here the file is checked against compose.py, so the two can never drift."""
    import importlib.util
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("make_compose_fixture", root / "scripts" / "make_compose_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    committed = json.loads((root / "tests" / "fixtures" / "compose_parity.json").read_text(encoding="utf-8"))
    assert module.build() == committed, "run scripts/make_compose_fixture.py and commit the fixture"


@pytest.mark.parametrize("base_id", ["a", "b"])
def test_the_base_body_keeps_no_hair_on_its_head(base_id):
    """A hair texel under each ear was taken for an eyebrow and stayed on the body, so
    it showed as a dark dot under any hair that leaves the ears free (2026-12-28)."""
    base = CO.load_base(base_id)
    layout = get_layout(base.model)
    body = base.layers["body"]
    for name in ("right", "left", "back", "top"):
        f = layout.face("head", name, 0)
        lums = [sum(body.getpixel((f.x + u, f.y + v))[:3]) / 3 for v in range(f.h) for u in range(f.w)]
        assert min(lums) > 0.85 * max(lums), (base_id, name, min(lums), max(lums))
