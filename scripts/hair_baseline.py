"""Baseline hashes for every hair style x length render (refactor safety net).

The hair mask model is being collapsed from ``AND(hair_style, hair_length)`` to
a single ``hair_style`` key holding per-length grids. This script records what
the renderer produces *before* the change so the refactor can be proven
byte-identical afterwards.

    .venv/bin/python scripts/hair_baseline.py --out out/hair_baseline.json
    .venv/bin/python scripts/hair_baseline.py --check out/hair_baseline.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from skinmaker import attribute_masks as AM
from skinmaker import attributes as A
from skinmaker import production_qa as Q
from skinmaker import render as R

STYLES = ("short", "pixie", "bob", "long_straight", "long_wavy", "curly", "ponytail", "bun")
LENGTHS = ("short", "medium", "long", "very_long")
BASE = {
    "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
    "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
}


def render_hash(observed, masks, style: str, length: str) -> str:
    attrs = A.validate(dict(BASE, hair_style=style, hair_length=length))
    canvas = R.render(observed, attrs, (), mask_override=masks)
    h = hashlib.sha256()
    for part in ("head", "body", "r_arm", "l_arm", "r_leg", "l_leg"):
        for face in canvas.layout.part(part, 0).faces:
            for layer in (0, 1):
                f = canvas.layout.face(part, face, layer)
                for v in range(f.h):
                    for u in range(f.w):
                        h.update(bytes(canvas.get(part, face, u, v, layer)))
    return h.hexdigest()


def build(observed, masks) -> dict:
    out: dict = {}
    for style in STYLES:
        out[style] = {}
        for length in LENGTHS:
            out[style][length] = render_hash(observed, masks, style, length)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "hair_baseline.json")
    ap.add_argument("--check", type=Path, default=None,
                    help="compare against a saved baseline and exit non-zero on any difference")
    args = ap.parse_args(argv)

    observed = Q._observed()
    masks = AM.load_masks()
    current = build(observed, masks)

    if args.check is not None:
        want = json.loads(Path(args.check).read_text(encoding="utf-8"))
        want = want.get("renders", want)
        bad = []
        for style in STYLES:
            for length in LENGTHS:
                a = (want.get(style) or {}).get(length)
                b = current[style][length]
                if a != b:
                    bad.append(f"{style}+{length}: {str(a)[:12]} != {str(b)[:12]}")
        if bad:
            print(f"MISMATCH ({len(bad)}/32):")
            for line in bad:
                print("  ", line)
            return 1
        print(f"OK: 32/32 renders byte-identical to {args.check}")
        return 0

    payload = {
        "note": "hair style x length render hashes; sha256 over every UV texel (both layers)",
        "styles": list(STYLES),
        "lengths": list(LENGTHS),
        "mask_keys": sorted(k for k in masks if k.startswith("hair_")),
        "renders": current,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(STYLES) * len(LENGTHS)} renders)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
