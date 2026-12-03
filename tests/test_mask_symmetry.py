"""Left/right grids must mirror, or every render of that value fails validation."""
from __future__ import annotations

import pytest

from skinmaker import mask_publish as MP


def test_symmetric_grids_pass():
    # canvas.put flips u for the left part, so the right grid is the mirror.
    entry = {"L2": {"l_arm.left": [[1, 0], [1, 1]], "r_arm.left": [[0, 1], [1, 1]]}}
    assert MP.asymmetric_faces(entry) == []


def test_one_sided_edit_is_reported():
    # The 2026-12-03 incident: 8 cells on l_arm.left and none on r_arm.left made
    # every sweater render fail `validate_image` with a mirror problem, so the
    # site answered 렌더 실패 for that photo.
    entry = {"L2": {"l_arm.left": [[0, 0, 0, 0]] * 7 + [[1, 1, 1, 1]] + [[0, 0, 0, 0]] * 4}}
    assert MP.asymmetric_faces(entry) == ["L2/r_arm.left"]


def test_a_non_mirrored_copy_is_still_reported():
    """Copying the grid instead of mirroring it is the other common mistake."""
    entry = {"L1": {"l_arm.front": [[1, 0, 0, 0]], "r_arm.front": [[1, 0, 0, 0]]}}
    assert MP.asymmetric_faces(entry) == ["L1/r_arm.front"]


def test_legs_are_checked_too():
    entry = {"L1": {"l_leg.top": [[1, 0, 0, 0]], "r_leg.top": [[1, 0, 0, 0]]}}
    assert MP.asymmetric_faces(entry) == ["L1/r_leg.top"]


def test_the_published_asset_has_no_asymmetric_faces():
    """Guards the production asset against a one-sided publish."""
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM

    use_real_attribute_masks()
    bad = {k: v for k, v in ((k, MP.asymmetric_faces(e)) for k, e in AM.load_masks().items()) if v}
    assert not bad, f"asymmetric mask faces in the asset: {bad}"


def test_a_one_sided_strand_at_one_hair_length_is_reported():
    """Per-length grids are checked too, merged over the shared ones.

    ponytail/medium had a strand on r_arm only, inside `lengths`; the top-level
    check missed it and every ponytail + medium photo answered 렌더 실패
    (2026-12-03, ex3.png)."""
    strand = [[0, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0]]
    empty = [[0] * 4 for _ in range(4)]
    entry = {"L1": {}, "L2": {}, "lengths": {
        "short": {"L1": {}, "L2": {}},
        "medium": {"L1": {"r_arm.top": strand, "l_arm.top": empty}, "L2": {}},
    }}
    assert MP.asymmetric_faces(entry) == ["medium:L1/r_arm.top"]
    entry["lengths"]["medium"]["L1"]["l_arm.top"] = [list(reversed(r)) for r in strand]
    assert MP.asymmetric_faces(entry) == []


def test_a_length_grid_is_compared_with_the_shared_twin():
    """A length that overrides one side only is lopsided against the shared other side."""
    strand = [[1, 0, 0, 0]]
    entry = {"L1": {"r_arm.top": strand, "l_arm.top": [[0, 0, 0, 1]]}, "L2": {},
             "lengths": {"long": {"L1": {"r_arm.top": [[0, 0, 0, 0]]}, "L2": {}}}}
    assert MP.asymmetric_faces(entry) == ["long:L1/r_arm.top"]


def test_missing_beside_all_zero_is_symmetric():
    """No grid and an all-zero grid both paint nothing on a limb."""
    zero = [[0] * 4 for _ in range(12)]
    assert MP.asymmetric_faces({"L2": {"l_arm.front": zero}}) == []
    assert MP.asymmetric_faces({"L2": {"l_arm.front": [[1, 0, 0, 0]] + zero[1:]}}) == ["L2/r_arm.front"]
