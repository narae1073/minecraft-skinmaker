#!/usr/bin/env python
"""Build the community base characters (assets/bases/) from our own renderer.

Each base is a set of 64x64 layers: ``body`` (skin, face, plain innerwear) and
one default layer per category (``hair``, ``top``, ``bottom``, ``shoes``). An
item the user wears replaces the default layer of its category
(``skinmaker.compose``), so a new hair item starts from the default hair instead
of a bald head, and a new bottom from the default trousers.

Layers are separated by rendering the same character twice and keeping the
pixels that changed:

- top / bottom: with the garment vs without it (short hair, so no drape hides
  part of the top);
- hair: the renderer's own L1 head-hair cells, plus whatever changes when only
  the hair colour changes (L2 strands, a drape); eyebrows stay on the body;
- shoes: whatever changes when only the shoe colour changes.

Deterministic (fixed noise seed). Run it again after changing SPECS, then check
the sheet it writes to out/bases_sheet.png.

    .venv/bin/python scripts/make_base_characters.py
"""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from skinmaker import attribute_masks as AM  # noqa: E402
from skinmaker import attributes as A  # noqa: E402
from skinmaker import colors as C  # noqa: E402
from skinmaker import compose as CO  # noqa: E402
from skinmaker import job_codec as JC  # noqa: E402
from skinmaker import render as R  # noqa: E402
from skinmaker.canvas import rgba, shade  # noqa: E402
from skinmaker.format import get_layout  # noqa: E402

OUT = ROOT / "assets" / "bases"
DEMO = ROOT / "assets" / "demo_job.json"
NOISE_SEED = 20261211
NOISE_LEVEL = 0.5
SENTINELS = ("#ff00ff", "#00ffff")

NEUTRAL = {
    "pattern": "plain", "hood": "none", "headwear": "none", "hood_fit": "normal", "beard": "none",
    "inner_top": "none", "neckwear": "none", "eyewear": "none", "closure_type": "none",
    "collar_type": "none", "pocket_type": "none", "symmetry": "symmetric",
}

SPECS = {
    "a": {
        "name": "기본 A", "model": "classic",
        "colors": {"skin": "#d8a07e", "hair": "#33261d", "top": "#ebe6da", "bottom": "#3b5a86",
                   "shoe": "#2b2b2b"},
        "innerwear": {"top": "#d9d6cf", "bottom": "#4a4c55"},
        "values": {"top_garment": "tee", "sleeve_len": "short", "collar_type": "crew",
                   "bottom_garment": "jeans", "hair_style": "short", "hair_length": "short"},
    },
    "b": {
        "name": "기본 B", "model": "slim",
        "colors": {"skin": "#e6b897", "hair": "#5b3a26", "top": "#f2eee5", "bottom": "#39425f",
                   "shoe": "#6e4430"},
        "innerwear": {"top": "#ddd7cf", "bottom": "#4f4a55"},
        "values": {"top_garment": "shirt", "sleeve_len": "short", "collar_type": "shirt",
                   "closure_type": "buttons", "bottom_garment": "skirt",
                   "hair_style": "long_straight", "hair_length": "long"},
        # A knee-length skirt; without a measured hem the renderer draws a 2-row band.
        "observed": {"skirt_hem_rows": 6},
    },
}

LAYERS = ("body", "hair", "top", "bottom", "shoes")


def sample(hex_colour: str) -> C.ColorSample:
    rgb = tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return C.ColorSample(hex_colour, 1.0, True, rgb, 1000)


def observed_for(colors: dict, bare_legs: bool = False, extra: dict | None = None) -> C.ObservedColors:
    """The demo job's measurements with every photo-specific input removed."""
    record = json.loads(DEMO.read_text(encoding="utf-8"))
    obs = JC.load_dataclass(record["observed"], C.ObservedColors)
    fields = dict(
        skin=sample(colors["skin"]), hair=sample(colors["hair"]), top=sample(colors["top"]),
        bottom=sample(colors["bottom"]), shoe=sample(colors["shoe"]),
        top_alt=C.MISSING, outer=C.MISSING, inner=C.MISSING, tie=C.MISSING,
        skirt_sample=C.MISSING, dress_sample=C.MISSING, stripe="plain", cover=None,
        hair_stencil=None, top_texture=None, bottom_texture=None, skirt_hem_rows=None,
        # Without these the renderer reads "no bottom" as "trousers it could not
        # classify" and draws measured pants anyway.
        bottom_plausible=not bare_legs, lower_body_seen=True, lower_body_clothed=not bare_legs,
        lower_body_bare=bare_legs,
        fullbody=True, hair_overlay=True,
    )
    fields.update(extra or {})
    return dataclasses.replace(obs, **fields)


def attributes_for(values: dict) -> A.Attributes:
    record = json.loads(DEMO.read_text(encoding="utf-8"))
    attrs = JC.load_dataclass(record["candidates"][0]["attributes"], A.Attributes)
    return dataclasses.replace(attrs, values={**attrs.values, **NEUTRAL, **values}, hair_bbox=None)


class Renderer:
    def __init__(self, spec: dict):
        self.spec = spec
        self.masks = AM.load_masks()

    def render(self, values: dict, colors: dict | None = None, hair_cells: set | None = None) -> Image.Image:
        cols = {**self.spec["colors"], **(colors or {})}
        bare_legs = values.get("bottom_garment") == "none"
        extra = self.spec.get("observed") if not bare_legs else None
        canvas = R.render(observed_for(cols, bare_legs, extra), attributes_for(values), (), self.spec["model"],
                          noise_seed=NOISE_SEED, noise_level=NOISE_LEVEL, mask_override=self.masks,
                          head_hair_out=hair_cells)
        return canvas.image.convert("RGBA")


def changed(a: Image.Image, b: Image.Image) -> Image.Image:
    """An "L" mask, 255 where the two renders differ."""
    return ImageChops.difference(a, b).convert("L").point(lambda x: 255 if x else 0)


def cut(image: Image.Image, mask: Image.Image) -> Image.Image:
    out = Image.new("RGBA", image.size, (0, 0, 0, 0))
    out.paste(image, (0, 0), mask)
    return out


def head_cells_mask(cells: set, model: str) -> Image.Image:
    layout = get_layout(model)
    mask = Image.new("L", (64, 64), 0)
    for face, u, v in cells:
        f = layout.face("head", face, 0)
        mask.putpixel((f.x + u, f.y + v), 255)
    return mask


def skin_fill(body: Image.Image, mask: Image.Image, model: str, colour: str) -> None:
    """Paint L1 texels under ``mask`` with the face-shaded skin colour, clear L2 ones."""
    layout = get_layout(model)
    base = rgba(colour)
    m = mask.load()
    px = body.load()
    for (part, layer), p in layout.parts.items():
        for face in p.faces.values():
            c = shade(base, R.FACE_SHADE[face.name])
            for v in range(face.h):
                for u in range(face.w):
                    x, y = face.x + u, face.y + v
                    if m[x, y]:
                        px[x, y] = c if layer == 0 else (0, 0, 0, 0)


def paint_innerwear(body: Image.Image, model: str, colours: dict) -> None:
    """A plain vest on the torso and shorts on the hips, so no layer ever leaves the body bare."""
    layout = get_layout(model)
    px = body.load()
    top, bottom = rgba(colours["top"]), rgba(colours["bottom"])
    for face in layout.part("body", 0).faces.values():
        c = shade(top, R.FACE_SHADE[face.name])
        for v in range(face.h):
            for u in range(face.w):
                # The vest leaves the shoulders: the outer columns of the top row stay skin.
                if face.name == "front" or face.name == "back":
                    if v == 0 and (u < 2 or u >= face.w - 2):
                        continue
                px[face.x + u, face.y + v] = c
    for part in ("r_leg", "l_leg"):
        for face in layout.part(part, 0).faces.values():
            c = shade(bottom, R.FACE_SHADE[face.name])
            rows = face.h if face.name == "top" else 4 if face.name != "bottom" else 0
            for v in range(rows):
                for u in range(face.w):
                    px[face.x + u, face.y + v] = c


def build(base_id: str, spec: dict) -> dict[str, Image.Image]:
    r = Renderer(spec)
    model = spec["model"]
    v = spec["values"]
    bare = {**v, "top_garment": "none", "sleeve_len": "none", "bottom_garment": "none",
            "collar_type": "none", "closure_type": "none", "hair_style": "short", "hair_length": "short"}
    bare_render = r.render(bare)

    with_top = {**bare, "top_garment": v["top_garment"], "sleeve_len": v["sleeve_len"],
                "collar_type": v.get("collar_type", "none"), "closure_type": v.get("closure_type", "none")}
    top_img = r.render(with_top)
    top = cut(top_img, changed(top_img, bare_render))

    with_bottom = {**bare, "bottom_garment": v["bottom_garment"]}
    bottom_img = r.render(with_bottom)
    bottom = cut(bottom_img, changed(bottom_img, bare_render))

    shoe_mask = changed(r.render(bare, {"shoe": SENTINELS[0]}), r.render(bare, {"shoe": SENTINELS[1]}))
    shoes = cut(bare_render, shoe_mask)

    # Hair. On the head's inner layer the eyebrows also take the hair colour, and
    # they belong to the face: they are the hair-coloured FRONT cells of the
    # short-haired bare render that are not hair. Front only: the hair masks also
    # add cells the renderer does not report as hair, and one under each ear was
    # taken for an eyebrow and stayed on the body as a dark dot (2026-12-28).
    face = get_layout(model).face("head", "front", 0)
    front_l1 = Image.new("L", (64, 64), 0)
    front_l1.paste(255, (face.x, face.y, face.x + face.w, face.y + face.h))

    def hair_mask_for(values: dict) -> tuple[Image.Image, Image.Image]:
        cells: set = set()
        image = r.render(values, hair_cells=cells)
        colour = changed(r.render(values, {"hair": SENTINELS[0]}), r.render(values, {"hair": SENTINELS[1]}))
        return image, colour, head_cells_mask(cells, model)

    _short_img, short_colour, short_cells = hair_mask_for(bare)
    eyebrows = ImageChops.subtract(ImageChops.multiply(short_colour, front_l1), short_cells)
    short_mask = ImageChops.subtract(ImageChops.lighter(short_colour, short_cells), eyebrows)

    with_hair = {**bare, "hair_style": v["hair_style"], "hair_length": v["hair_length"]}
    hair_img, hair_colour, hair_cells = hair_mask_for(with_hair)
    hair_mask = ImageChops.subtract(ImageChops.lighter(hair_colour, hair_cells), eyebrows)
    hair = cut(hair_img, hair_mask)

    # The body is the short-haired bare render with its hair taken off: the face
    # of a long style is partly drawn around the strands, so it is not used.
    body = bare_render.copy()
    skin_fill(body, ImageChops.lighter(short_mask, shoe_mask), model, spec["colors"]["skin"])
    paint_innerwear(body, model, spec["innerwear"])
    layers = {"body": body, "hair": hair, "top": top, "bottom": bottom, "shoes": shoes}
    return {name: CO.clear_unused(img, model) for name, img in layers.items()}


def sheet(bases: dict) -> Image.Image:
    rows = []
    for base_id, layers in bases.items():
        model = SPECS[base_id]["model"]
        tiles = [CO.thumbnail(CO.stack(layers["body"], [(n, layers[n]) for n in ("bottom", "shoes", "top", "hair")]), model)]
        tiles += [CO.thumbnail(layers[name], model) for name in LAYERS]
        w = sum(t.width for t in tiles) + 16 * (len(tiles) - 1)
        row = Image.new("RGBA", (w, tiles[0].height), (236, 236, 240, 255))
        x = 0
        for t in tiles:
            row.alpha_composite(t, (x, 0))
            x += t.width + 16
        rows.append(row)
    out = Image.new("RGBA", (max(r.width for r in rows), sum(r.height for r in rows) + 24), (236, 236, 240, 255))
    y = 0
    for row in rows:
        out.alpha_composite(row, (0, y))
        y += row.height + 24
    return out


def main() -> None:
    bases = {base_id: build(base_id, spec) for base_id, spec in SPECS.items()}
    manifest = {"bases": []}
    for base_id, layers in bases.items():
        folder = OUT / base_id
        folder.mkdir(parents=True, exist_ok=True)
        for name, image in layers.items():
            image.save(folder / f"{name}.png", optimize=True)
        manifest["bases"].append({"id": base_id, "name": SPECS[base_id]["name"],
                                  "model": SPECS[base_id]["model"], "layers": list(LAYERS)})
    (OUT / "bases.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sheet_path = ROOT / "out" / "bases_sheet.png"
    sheet_path.parent.mkdir(exist_ok=True)
    sheet(bases).save(sheet_path)
    print(f"wrote {OUT} and {sheet_path}")


if __name__ == "__main__":
    main()
