"""The 3D viewer's face names must agree with skinmaker/format.py.

A 3D pick returns (face name, u, v) relative to the rect it hit, and the editor
writes that into format.py's rect of the same name. If the viewer calls a rect
by the other side's name, a click paints the opposite side: head/body use
_cuboid_faces ("right" at x) while limbs use _limb_faces ("right" at x+d+w),
and one shared name table swapped head.left/right (2026-12-03).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from skinmaker.format import Layout

VIEWER = Path(__file__).resolve().parent.parent / "tools" / "mask_editor" / "viewer.js"
SRC = VIEWER.read_text(encoding="utf-8")


def _rect_table(name: str) -> dict[str, tuple[int, int]]:
    m = re.search(r"const " + name + r" = \{([^}]*)\};", SRC)
    assert m, name
    return {k: (int(x), int(y)) for k, x, y in re.findall(r"(\w+): \[(-?\d+), (-?\d+),", m.group(1))}


def _name_table(name: str) -> dict[str, str]:
    m = re.search(r"const " + name + r" = \{([^}]*)\};", SRC)
    assert m, name
    table = {}
    spread = re.search(r"\.\.\.(\w+)", m.group(1))
    if spread:
        table.update(_name_table(spread.group(1)))
    table.update(dict(re.findall(r"(\w+): '(\w+)'", m.group(1))))
    return table


def _part_tables(const: str) -> dict[str, str]:
    m = re.search(r"export const " + const + r" = \{([^}]*)\};", SRC)
    assert m, const
    return dict(re.findall(r"(\w+): (\w+)", m.group(1)))


@pytest.mark.parametrize("model,uv_const", [("classic", "PART_UV"), ("slim", "PART_UV_SLIM")])
def test_every_3d_face_names_the_format_rect_it_shows(model, uv_const):
    layout = Layout(model)
    parts = _part_tables(uv_const)
    names = _part_tables("PART_FACE_NAME")
    assert set(parts) == set(names) == {"head", "body", "r_arm", "l_arm", "r_leg", "l_leg"}
    for part, rect_const in parts.items():
        rects = _rect_table(rect_const)
        face_names = _name_table(names[part])
        assert set(rects) == set(face_names) == {"px", "nx", "py", "ny", "pz", "nz"}
        for key, (x, y) in rects.items():
            face = layout.face(part, face_names[key], 0)
            assert (face.x, face.y) == (x, y), (model, part, key, face_names[key])
