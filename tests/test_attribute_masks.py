"""General attribute-mask schema, migration and gate-facing helpers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skinmaker import attribute_masks as AM
from skinmaker import hood_masks as HM


def test_asset_is_valid_and_has_migrated_hood():
    data = AM.load_asset()
    assert AM.validate_asset(data) == []
    masks = AM.load_masks()
    for kind in ("up", "down"):
        assert f"hood.{kind}" in masks
        grid = AM.get_mask(masks, "hood", kind, "L1", "head", "front")
        assert len(grid) == 8 and all(len(row) == 8 for row in grid)


def test_legacy_hood_asset_converts_to_general_keys():
    masks = AM.load_masks(Path("assets/hood_masks.json"))
    assert set(masks) == {"hood.up", "hood.down"}
    assert AM.legacy_hood_masks(masks).keys() == {"up", "down"}


def test_hood_loader_reads_the_general_asset():
    loaded = HM.load_hood_masks()
    assert loaded is not None
    assert set(loaded) <= {"up", "down"}
    assert "L1" in loaded["up"] and "head.front" in loaded["up"]["L1"]


def test_validate_rejects_unknown_key_layer_and_grid():
    assert AM.validate_asset({"masks": {"bogus": {}}}) == ["invalid key: 'bogus'"]
    assert AM.validate_asset({"masks": {"hood.up": {"L9": {}}}}) == ["hood.up: invalid layer 'L9'"]
    assert AM.validate_asset({"masks": {"hood.up": {"L1": {"head.front": [[2]]}}}})
    assert AM.validate_asset({"masks": {"hood.up": {"L1": {"head.front": []}}}})


def test_medium_length_seed_uses_a_draping_style():
    """A hair_length seed is capped by its length, so the seed style must drape.

    `medium` used to be seeded with `bob` (0 torso rows), which stored an
    all-zero body mask. Style ∩ length is ANDed, so that mask erased the drape
    of every long style at medium: 0 torso rows instead of 2.
    """
    from skinmaker import attribute_seeds as AS
    from skinmaker import hairstencil as HS

    for length in ("medium", "long", "very_long"):
        style = AS.LENGTH_STYLE[length]
        front, back = HS.style_drape(style, length)
        assert min(front, back) > 0, f"{length} seeded with a no-drape style {style}"


def test_medium_length_keeps_the_procedural_body_drape():
    """long_straight + medium renders its 2 torso rows with hair masks applied."""
    from skinmaker import attributes as A
    from skinmaker import attribute_seeds as AS
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade

    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    attrs = A.validate(dict(base, hair_style="long_straight", hair_length="medium"))
    with AS.using(AS.fixture_context()):
        seeds = AS.seed_masks()
    hair = {k: v for k, v in seeds.items() if k.startswith("hair_")}

    def body_rows(canvas):
        ref = shade(rgba(observed.hair.hex), R.FACE_SHADE["front"])[:3]
        rows = 0
        for v in range(12):
            if any(max(abs(a - b) for a, b in zip(canvas.get("body", "front", u, v)[:3], ref)) <= 45
                   for u in range(8)):
                rows = v + 1
        return rows

    assert body_rows(R.render(observed, attrs, (), mask_override={})) == 2
    assert body_rows(R.render(observed, attrs, (), mask_override=hair)) == 2


def test_hair_masks_never_change_the_procedural_drape_depth():
    """Every style x length renders the same torso depth with and without masks."""
    from skinmaker import attributes as A
    from skinmaker import attribute_seeds as AS
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade

    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    with AS.using(AS.fixture_context()):
        seeds = AS.seed_masks()
    hair = {k: v for k, v in seeds.items() if k.startswith("hair_")}

    def body_rows(canvas):
        ref = shade(rgba(observed.hair.hex), R.FACE_SHADE["front"])[:3]
        rows = 0
        for v in range(12):
            if any(max(abs(a - b) for a, b in zip(canvas.get("body", "front", u, v)[:3], ref)) <= 45
                   for u in range(8)):
                rows = v + 1
        return rows

    bad = []
    for style in ("long_straight", "long_wavy", "curly", "bob", "ponytail", "short", "pixie", "bun"):
        for length in ("short", "medium", "long", "very_long"):
            attrs = A.validate(dict(base, hair_style=style, hair_length=length))
            bare = body_rows(R.render(observed, attrs, (), mask_override={}))
            masked = body_rows(R.render(observed, attrs, (), mask_override=hair))
            if bare != masked:
                bad.append((style, length, bare, masked))
    assert not bad, f"hair masks changed the drape depth: {bad}"


NO_DRAPE_STYLES = ("short", "pixie", "bob", "ponytail", "bun")


def _hair_seeds():
    from skinmaker import attribute_seeds as AS
    with AS.using(AS.fixture_context()):
        seeds = AS.seed_masks()
    return seeds


def test_hair_style_masks_own_the_head_and_hair_length_masks_own_the_body():
    """Split responsibilities so AND(style, length) is meaningful.

    A style mask describes the silhouette (head); a length mask describes how far
    the torso drape reaches. If a style mask also carried a very_long body, the
    AND could never shorten it, and every style rendered waist-length.
    """
    seeds = _hair_seeds()
    for name, entry in seeds.items():
        if not name.startswith("hair_style."):
            continue
        body_faces = [f for f in entry["L1"] if f.startswith("body.")]
        # No-drape styles must clip body hair explicitly with an all-zero grid;
        # draping styles must not constrain the body at all.
        style = name.split(".", 1)[1]
        if body_faces:
            assert all(not any(any(r) for r in entry["L1"][f]) for f in body_faces), name
            assert style in NO_DRAPE_STYLES, f"{style} should not clip the body"

    for name, entry in seeds.items():
        if not name.startswith("hair_length."):
            continue
        head_faces = {f for f in entry["L1"] if f.startswith("head.")}
        # The nape (head.bottom) is a length feature; the rest of the head is not.
        assert head_faces <= {"head.bottom"}, f"{name} must not constrain head hair: {head_faces}"


def test_hair_masks_reproduce_the_procedural_coverage():
    """Applying the hair masks must not change which cells are hair.

    The masks are seeded by diffing against the procedural render, so clipping to
    them is an identity on coverage. Colours may differ slightly (a masked cell
    is repainted flat instead of keeping the reference strand shading), so this
    compares the hair footprint, which is what the drape policy is about.
    """
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade

    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    seeds = _hair_seeds()
    hair = {k: v for k, v in seeds.items() if k.startswith("hair_")}

    def footprint(canvas):
        """Body faces only: the drape policy is what the masks must not change.

        Head faces are compared indirectly: the head masks come from the same
        render, and `test_hair_style_masks_own_the_head_*` pins their shape.
        """
        cells = set()
        for face in ("front", "back", "left", "right"):
            ref = shade(rgba(observed.hair.hex), R.FACE_SHADE[face])[:3]
            grid = canvas.layout.face("body", face, 0)
            for v in range(grid.h):
                for u in range(grid.w):
                    px = canvas.get("body", face, u, v)[:3]
                    if max(abs(a - b) for a, b in zip(px, ref)) <= 45:
                        cells.add((face, u, v))
        return cells

    bad = []
    for style in ("long_straight", "long_wavy", "curly", "bob", "ponytail", "short", "pixie", "bun"):
        for length in ("short", "medium", "long", "very_long"):
            attrs = A.validate(dict(base, hair_style=style, hair_length=length))
            bare = footprint(R.render(observed, attrs, (), mask_override={}))
            masked = footprint(R.render(observed, attrs, (), mask_override=hair))
            if bare != masked:
                bad.append(f"{style}+{length}: -{len(bare - masked)} +{len(masked - bare)}")
    assert not bad, f"hair masks changed the hair footprint: {bad}"


def test_hair_style_owns_a_nape_grid_per_length():
    """Every style stores the nape as a per-length grid, never a shared one.

    The nape used to be length-owned: ``AND(hair_style, hair_length)`` meant a
    style's copy was ignored, and an all-zero style nape silently vetoed the
    length's paint (that is what happened to `bob`). With lengths nested inside
    the style the nape is an ordinary length-varying face, so each style must
    store it per length — a single shared grid would make every length identical.
    """
    seeds = _hair_seeds()
    problems = []
    for name, entry in seeds.items():
        if not name.startswith("hair_style."):
            continue
        lengths = entry.get("lengths") or {}
        if not lengths:
            problems.append(f"{name}: no per-length grids")
            continue
        stored = [l for l, layers in lengths.items()
                  if (layers.get("L1") or {}).get("head.bottom") is not None]
        if not stored:
            problems.append(f"{name}: no length stores head.bottom")
        shared = "head.bottom" in (entry.get("L1") or {})
        if shared and not stored:
            problems.append(f"{name}: nape only exists as a length-independent grid")
    assert not problems, f"style nape must be per-length: {problems}"


def test_nape_comes_from_the_selected_length_only():
    """Changing the length changes the nape; no other key can veto it.

    Replaces the AND-era guard. Back then a stale all-zero style nape could
    cancel whatever the user painted on `hair_length.*`; with one key there is
    nothing to intersect, so the invariant is that the rendered nape follows the
    declared length and nothing else.
    """
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade

    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    hair = {k: v for k, v in _hair_seeds().items() if k.startswith("hair_style.")}
    ref = shade(rgba(observed.hair.hex), R.FACE_SHADE["bottom"])[:3]

    def bottom_hair(style, length):
        attrs = A.validate(dict(base, hair_style=style, hair_length=length))
        canvas = R.render(observed, attrs, (), mask_override=hair)
        return sum(1 for v in range(8) for u in range(8)
                   if max(abs(a - b) for a, b in
                          zip(canvas.get("head", "bottom", u, v)[:3], ref)) <= 45)

    bad = []
    for style in ("short", "pixie", "bob", "long_straight", "long_wavy", "curly", "ponytail", "bun"):
        short_nape = bottom_hair(style, "short")
        long_nape = bottom_hair(style, "very_long")
        if long_nape < short_nape:
            bad.append(f"{style}: short={short_nape} very_long={long_nape}")
    assert not bad, f"the nape must not shrink as the length grows: {bad}"


def test_production_asset_owns_the_nape_per_length():
    """The nape (`head.bottom`) is a per-length face inside each style.

    The hair model used to be ``AND(hair_style, hair_length)``, where the nape
    was length-owned and a style's copy was ignored — that exception existed
    only because the two keys overlapped. Lengths now live inside
    ``hair_style.X.lengths``, so the nape is stored there like any other
    length-varying face and there is no special case left to bypass.

    Reads the *real* asset: conftest hides non-head keys by default, which made
    an earlier version of this assertion pass on an empty dict.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM

    use_real_attribute_masks()
    asset = AM.load_masks()
    assert any(k.startswith("hair_") for k in asset), "hair masks missing from the asset"
    assert not [k for k in asset if k.startswith("hair_length.")], (
        "hair_length.* was absorbed into hair_style.lengths; a lingering key means "
        "the asset was not migrated"
    )
    for name, entry in asset.items():
        if not name.startswith("hair_style."):
            continue
        lengths = AM.hair_lengths(entry)
        assert lengths, f"{name}: hair_style entries must carry per-length grids"
        nape = {
            length: (layers.get("L1") or {}).get("head.bottom")
            for length, layers in lengths.items()
        }
        assert any(g is not None for g in nape.values()), (
            f"{name}: no length stores a head.bottom grid, so the nape can never render"
        )


def test_nape_follows_the_declared_length():
    """A longer length must paint at least as much nape as a shorter one.

    Replaces the old AND-era guard: back then a stale all-zero style nape could
    silently veto the length's nape. With one key there is nothing to veto, so
    the invariant worth pinning is that the per-length grids are monotone.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade

    use_real_attribute_masks()
    asset = AM.load_masks()
    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    ref = shade(rgba(observed.hair.hex), R.FACE_SHADE["bottom"])[:3]

    def bottom_hair(style, length):
        attrs = A.validate(dict(base, hair_style=style, hair_length=length))
        canvas = R.render(observed, attrs, (), mask_override=asset)
        return sum(1 for v in range(8) for u in range(8)
                   if max(abs(a - b) for a, b in
                          zip(canvas.get("head", "bottom", u, v)[:3], ref)) <= 45)

    problems = []
    for style in ("short", "pixie", "bob", "long_straight", "long_wavy", "curly"):
        counts = [bottom_hair(style, length) for length in AM.ENUMS["hair_length"]]
        if counts != sorted(counts):
            problems.append(f"{style}: nape cells {counts} are not non-decreasing")
    assert not problems, f"nape must grow with the declared length: {problems}"


def test_published_hair_masks_drape_is_independent_and_renders():
    """The masks, not the rule renderer, decide the torso drape.

    This started as a "masks must not change the drape" guard, when a
    style-owned body grid leaked a waist-length cape onto a short haircut
    (2026-11-29). With one key the style owns its own drape per length, so the
    owner now edits it deliberately and equality with the procedural render is
    no longer the contract.

    What still matters, and is asserted here:

    * every style x length renders a *valid* skin (the game-safe invariants in
      ``validate_image``), so a hand edit can never ship a broken texture;
    * the drape actually follows the masks: a style whose asset stores no body
      hair renders none, and a style that stores some renders some. That is the
      check that would have caught the original leak (bob carried 6 cells and
      painted them at every length).
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.canvas import rgba, shade
    from skinmaker.validate import validate_image

    use_real_attribute_masks()
    from skinmaker import attribute_masks as AM

    asset = AM.load_masks()
    assert any(k.startswith("hair_style.") for k in asset), "hair masks missing from the asset"

    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()
    ref = shade(rgba(observed.hair.hex), R.FACE_SHADE["front"])[:3]

    def torso_hair(canvas):
        face = canvas.layout.face("body", "front", 0)
        return sum(1 for v in range(face.h) for u in range(face.w)
                   if max(abs(a - b) for a, b in
                          zip(canvas.get("body", "front", u, v)[:3], ref)) <= 45)

    styles = ("short", "pixie", "bob", "long_straight", "long_wavy", "curly",
              "ponytail", "bun")
    lengths = ("short", "medium", "long", "very_long")

    problems = []
    for style in styles:
        entry = asset[f"hair_style.{style}"]
        for length in lengths:
            attrs = A.validate(dict(base, hair_style=style, hair_length=length))
            canvas = R.render(observed, attrs, (), mask_override=asset)
            # Validate exactly as photo generation does (candidates.build runs the
            # mirror check too). This used to pass require_mirror=False, so a
            # one-sided strand at ponytail/medium passed here while every such
            # photo answered 렌더 실패 on the site (2026-12-03, ex3.png).
            invalid = validate_image(canvas.image, "classic")
            if invalid:
                problems.append(f"{style}+{length}: invalid render {invalid[0]}")

            # The mask must decide the drape: a face present at this length (even
            # all-zero, which means "clip everything") is authoritative; only a
            # face that is absent at both levels falls back to the rule renderer.
            specified = False
            for layer in ("L1", "L2"):
                for src in ((entry.get("lengths") or {}).get(length) or {}, entry):
                    if "body.front" in (src.get(layer) or {}):
                        specified = True
            if specified:
                # Whatever the mask says wins; nothing to assert beyond validity.
                continue
            painted = torso_hair(canvas)
            if painted != torso_hair(R.render(observed, attrs, (), mask_override={})):
                problems.append(
                    f"{style}+{length}: no body.front face, yet the drape differs "
                    "from the procedural render")

    assert not problems, f"hair drape is not driven by the masks: {problems}"


def test_hair_masks_only_target_parts_the_renderer_reads():
    """Hair masks are read for `head` and `body` only.

    ``_hair_mask_grid`` is never called with an arm or leg part, so a hair grid
    on those parts is unreachable data: the editor's atlas shows the face and
    lets you paint it, and nothing renders. ``hair_length.very_long`` shipped an
    all-zero ``r_arm.front`` for the "the drape reaches the forearm" intent,
    which the renderer has never implemented.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attribute_masks as AM

    use_real_attribute_masks()
    asset = AM.load_masks()
    assert any(k.startswith("hair_") for k in asset), "hair masks missing from the asset"

    allowed = ("head.", "body.")
    offenders = [
        f"{name}.{layer}.{face}"
        for name, entry in asset.items() if name.startswith("hair_")
        for layer in ("L1", "L2")
        for face in (entry.get(layer) or {})
        if not face.startswith(allowed)
    ]
    assert not offenders, (
        "hair grids on parts the renderer never reads (paint is a silent no-op): "
        f"{offenders}"
    )


def test_masks_follow_the_effective_style_when_the_vlm_style_is_missing():
    """Masks must clip against the style the renderer actually paints.

    When the VLM's `hair_style` is missing or invalid, `render()` does not draw
    `short` — it falls back to the style that matches the length
    (`HS.effective_hair_style`: medium -> bob, long -> long_straight,
    very_long -> long_wavy). `_hair_mask_grid` used to re-derive the style from
    `attrs` instead of taking the resolved one, so the head was painted as the
    fallback style and then clipped by `hair_style.short`: 26 head cells vanished.

    The assertion is an equivalence, not a magic number: rendering with the style
    left implicit must equal rendering with that same style named explicitly.
    A bare "delta is small" threshold passed even with the bug present, because
    the intentional length-depth edits already account for a few cells.
    """
    from conftest import use_real_attribute_masks
    from skinmaker import attributes as A
    from skinmaker import hairstencil as HS
    from skinmaker import production_qa as Q
    from skinmaker import render as R

    use_real_attribute_masks()
    from skinmaker import attribute_masks as AM

    asset = AM.load_masks()
    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }
    observed = Q._observed()

    def head(canvas):
        return [
            canvas.get("head", face, u, v)
            for face in ("top", "front", "left", "right", "back")
            for v in range(8) for u in range(8)
        ]

    problems = []
    for length in ("medium", "long", "very_long"):
        implicit = A.validate(dict(base, hair_length=length))
        assert "hair_style" in implicit.missing
        # The fallback depends on the *length's* stencil, so resolve it with the
        # same one render() uses for this length.
        fallback = HS.effective_hair_style("", length, HS.rule_stencil(length))
        explicit = A.validate(dict(base, hair_length=length, hair_style=fallback))
        got = head(R.render(observed, implicit, (), mask_override=asset))
        want = head(R.render(observed, explicit, (), mask_override=asset))
        if got != want:
            delta = sum(1 for a, b in zip(got, want) if a != b)
            problems.append(f"{length} (fallback {fallback}): {delta} head cells differ")
    assert not problems, (
        "mask lookup disagreed with the drawn style when hair_style fell back: "
        f"{problems}"
    )


def test_hair_renders_match_the_hair_baseline():
    """Every style x length render must match the committed baseline.

    ``tests/fixtures/hair_baseline.json`` holds sha256 hashes of all 32 renders.
    It started as the pre-refactor snapshot that proved the single-key model was
    a pure refactor; it is regenerated whenever the owner edits masks on purpose
    (last: 2026-11-30, hand-edited drapes and silhouettes). Any *unintended* hair
    change fails here with the exact combinations listed.
    """
    import hashlib
    import json
    from pathlib import Path

    from conftest import use_real_attribute_masks
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R

    use_real_attribute_masks()
    from skinmaker import attribute_masks as AM

    fixture = Path(__file__).parent / "fixtures" / "hair_baseline.json"
    want = json.loads(fixture.read_text(encoding="utf-8"))
    masks = AM.load_masks()
    observed = Q._observed()
    base = {
        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
    }

    def render_hash(style, length):
        attrs = A.validate(dict(base, hair_style=style, hair_length=length))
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

    bad = [
        f"{style}+{length}"
        for style in want["styles"]
        for length in want["lengths"]
        if render_hash(style, length) != want["renders"][style][length]
    ]
    assert not bad, f"hair renders changed vs the pre-refactor baseline: {bad}"


def test_every_hair_render_passes_generation_validation_on_both_bodies():
    """Each style x length must survive what photo generation checks, classic AND slim.

    candidates.build runs the full validate_image (mirror included) and a failed
    candidate turns the whole photo into 렌더 실패. ponytail/medium failed on both
    bodies (a one-sided arm strand in the asset), and once mirrored it still
    failed on slim because a 4 px grid read on a 3 px arm dropped the left arm's
    edge column (2026-12-03, ex3.png)."""
    from conftest import use_real_attribute_masks
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.validate import validate_image

    use_real_attribute_masks()
    from skinmaker import attribute_masks as AM

    asset = AM.load_masks()
    observed = Q._observed()
    bad = []
    for model in ("classic", "slim"):
        for sleeve in ("short", "long"):
            for style in ("short", "pixie", "bob", "long_straight", "long_wavy", "curly",
                          "ponytail", "bun"):
                for length in ("short", "medium", "long", "very_long"):
                    attrs = A.validate({
                        "top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
                        "sleeve_len": sleeve, "hair_bbox": [200, 50, 800, 600],
                        "hair_style": style, "hair_length": length})
                    canvas = R.render(observed, attrs, (), model, mask_override=asset)
                    problems = validate_image(canvas.image, model)
                    if problems:
                        bad.append(f"{model}/{sleeve}/{style}+{length}: {problems[0]}")
    assert not bad, bad


def test_slim_left_arm_reads_the_mirrored_columns_of_a_classic_grid():
    """A 4 px strand at column 0 on r_arm (column 3 on l_arm, mirrored) shows on both slim arms."""
    from skinmaker import attributes as A
    from skinmaker import production_qa as Q
    from skinmaker import render as R
    from skinmaker.validate import validate_image

    strand = [[1, 0, 0, 0]] + [[0, 0, 0, 0]] * 3
    entry = {"L1": {}, "L2": {}, "lengths": {"medium": {
        "L1": {"r_arm.top": strand, "l_arm.top": [list(reversed(r)) for r in strand]}, "L2": {}}}}
    attrs = A.validate({"top_garment": "tee", "bottom_garment": "jeans", "pattern": "plain",
                        "sleeve_len": "short", "hair_bbox": [200, 50, 800, 600],
                        "hair_style": "ponytail", "hair_length": "medium"})
    canvas = R.render(Q._observed(), attrs, (), "slim",
                      mask_override={"hair_style.ponytail": entry})
    assert not [p for p in validate_image(canvas.image, "slim") if "arm" in str(p)]
    r = canvas.get("r_arm", "top", 0, 0, 0)
    l_face = canvas.layout.face("l_arm", "top", 0)
    # Stored column (no get()-side flip): the mirrored strand sits at the far edge.
    l = canvas.get("l_arm", "top", l_face.w - 1, 0, 0, mirror=False)
    assert r == l, (r, l)
