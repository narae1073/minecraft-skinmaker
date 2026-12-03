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
