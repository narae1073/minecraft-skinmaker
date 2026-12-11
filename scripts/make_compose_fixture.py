#!/usr/bin/env python
"""Write tests/fixtures/compose_parity.json: inputs and Python's answers for compose.

frontend/src/community/compose.test.js runs the same cases through compose.js
and must get the same bytes; tests/test_compose.py checks that this file still
matches the Python module. Regenerate after an intended change to either:

    .venv/bin/python scripts/make_compose_fixture.py
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from skinmaker import compose as CO  # noqa: E402
from skinmaker.format import get_layout  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "compose_parity.json"


def sparse(seed: int, count: int, *, dense: bool = False) -> list:
    """Deterministic test pixels: [x, y, r, g, b, a]. Alphas straddle the 128 cut."""
    rng = random.Random(seed)
    cells = [(x, y) for y in range(64) for x in range(64)]
    if not dense:
        cells = rng.sample(cells, count)
    out = []
    for x, y in cells:
        a = 255 if dense else rng.choice((0, 64, 127, 128, 200, 255))
        out.append([x, y, rng.randrange(256), rng.randrange(256), rng.randrange(256), a])
    return out


def image(pixels: list) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for x, y, r, g, b, a in pixels:
        img.putpixel((x, y), (r, g, b, a))
    return img


def digest(img: Image.Image) -> str:
    return hashlib.sha256(img.convert("RGBA").tobytes()).hexdigest()


def faces(model: str) -> dict:
    layout = get_layout(model)
    return {f"{name}/{layer}/{face}": [f.x, f.y, f.w, f.h]
            for (name, layer), part in layout.parts.items() for face, f in part.faces.items()}


def build() -> dict:
    images = {"body": sparse(1, 1500)}
    for i, name in enumerate(("hair", "top", "bottom", "shoes", "item1", "item2", "item3", "item4")):
        images[name] = sparse(10 + i, 400)
    img = {k: image(v) for k, v in images.items()}
    bases = {model: CO.Base(model, model, model, {"body": img["body"], "hair": img["hair"], "top": img["top"],
                                                  "bottom": img["bottom"], "shoes": img["shoes"]})
             for model in CO.MODELS}
    case_specs = [
        ("nothing worn", "classic", []),
        ("hat and top", "classic", [("hat", "item1", "classic"), ("top", "item2", "classic")]),
        ("classic items on slim", "slim", [("top", "item1", "classic"), ("hair", "item2", "classic")]),
        ("slim items on classic", "classic", [("bottom", "item3", "slim"), ("shoes", "item4", "slim")]),
        ("onepiece and accessories", "slim", [("accessory", "item1", "slim"), ("onepiece", "item2", "slim"),
                                              ("accessory", "item3", "classic")]),
    ]
    cases = []
    for name, model, items in case_specs:
        skin = CO.dress(bases[model], [(c, img[k], m) for c, k, m in items])
        cases.append({"name": name, "model": model,
                      "items": [{"category": c, "image": k, "model": m} for c, k, m in items],
                      "sha256": digest(skin)})
    converts = [{"image": k, "src": s, "dst": d, "sha256": digest(CO.convert(img[k], s, d))}
                for k in ("item1", "body") for s, d in (("classic", "slim"), ("slim", "classic"))]
    unused = {m: digest(CO.clear_unused(img["item1"], m)) for m in CO.MODELS}
    return {"faces": {m: faces(m) for m in CO.MODELS}, "images": images, "cases": cases,
            "converts": converts, "clear_unused": unused}


def main() -> None:
    OUT.write_text(json.dumps(build(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
