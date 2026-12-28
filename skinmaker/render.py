"""S3 파라메트릭 렌더: 관측(S1) + 분류(S2) → 64×64 픽셀. AI 없음.

규칙:
- HEAD(layer=0)에 얼굴 + 기본 머리카락만. HEAD ACC.(layer=1)는 기본 투명,
  모자/헬멧/안경/3D 오버레이 전용이라 v1에서는 비워둔다.
- 뒤 75%(미관측 10면)는 앞 관측에서 결정적으로 파생한다. LLM이 뒤 픽셀을
  직접 그리지 않는다. graphic 앞면 → 뒷면은 plain이 안전하다.
- 품질 저하(degrade)나 불확실하면 같은 그림을 더 보수적으로 그린다
  (무늬 → plain 강제). 거부하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import replace

from PIL import Image

from .attributes import Attributes
from .canvas import Color, SkinCanvas, rgba, shade
from .colors import MISSING, ObservedColors
from . import texture as TX
from .texture import COMPLEX_PATTERNS, FabricTexture
from . import hairstencil as HS
from . import reference_pack as RP
from . import attribute_masks as AM
from .hood_masks import apply_hood_masks, load_hood_masks
from .structure import apply_structure
from . import garments as GS
from . import scarf as SC
from . import eyewear as EW
from .format import HEAD_ACCESSORY_LAYER, TEXTURE_SIZE  # noqa: F401  (규칙 문서화용: ACC.는 손대지 않는다)

FACE_SHADE = {
    "top": 1.12,
    "front": 1.0,
    "back": 0.90,
    "left": 0.84,
    "right": 0.84,
    "bottom": 0.72,
}

DEFAULT_SKIN = "#e0ac69"
DEFAULT_HAIR = "#3a2a1c"
DEFAULT_IRIS = "#3b2a1a"
DEFAULT_INNER = "#e9eef3"  # 안쪽 옷 측정 실패 시 밝은 셔츠 (사용자 결정 2026-10-21)
DEFAULT_TIE = "#3a3f4a"
JACKET_LIKE = ("jacket", "uniform", "overalls", "apron")
DEFAULT_TOP = "#5a5a5a"
DEFAULT_BOTTOM = "#3c4450"
DEFAULT_JEANS = "#3b5a86"  # 하체 미관측 jeans 기본 — 클래식 데님 청색 (사용자 결정)
SHOE = "#2b2b2b"

# 소매 길이 → 셔츠가 덮는 행(0-based, 끝 포함). 나머지는 피부+손.
# long도 손 2행은 남긴다(손목까지 소매 + 손).
SLEEVE_ROWS = {
    "none": -1,
    "short": 3,
    "three_quarter": 7,
    "long": 9,
}

# 하의 → 다리 구성 (바지 끝행, 신발 시작행). 신발은 항상 SHOE 단색.
BOTTOM_ROWS = {
    "jeans": (11, 9),
    "pants": (11, 9),
    "shorts": (5, 9),
    "skirt": (1, 9),
    "dress": (11, 9),
    "none": (-1, 9),
}

# 치마 밑단 측정(parsing.skirt_hem_rows)이 없을 때의 기본 행 수 (0-8 중).
# 예전 고정 1행(매우 짧은 치마)은 사진과 무관해 2026-10-28 중간값으로 교체.
DEFAULT_SKIRT_ROWS = 3

CONSERVATIVE_DEGRADE = ("blur", "dark", "bright", "small", "flat")


def _hex_or(hex_value: str, fallback: str) -> Color:
    try:
        return rgba(hex_value)
    except ValueError:
        return rgba(fallback)


def bottom_usable(sample, plausible: bool) -> bool:
    """하의 측정을 렌더에 쓸지. 폴백 정책:

    - 결측이면 기본값 (쓸 것이 없다).
    - 확신이 있으면 측정값 (기존 규칙).
    - 확신이 없어도 그럴듯하면(피부·배경이 아니면) 측정값을 쓴다.
      기본값 #3c4450 은 청색 계열 고정값이라 측정이 없을 때 편향이 크다.
      측정이 피부·배경이 아니면 그 측정이 기본값보다 나을 가능성이 높다.
    - 확신도 없고 그럴듯하지도 않으면 (피부·배경을 잰 것이면) 기본값.
    """
    if sample.missing:
        return False
    return sample.confident or plausible


def _pick_color_sample(samples, plausible: bool):
    """마스크 전용 색(치마/드레스) 우선, 없으면 하의 측정색. 사용 불가면 None."""
    for sample in samples:
        if sample is None or sample.missing:
            continue
        if sample.confident or plausible:
            return sample
    return None


def resolve_colors(observed: ObservedColors) -> dict[str, Color]:
    # 점유율 낮으면(점유율 미달) 측정값이 아니라 기본값으로. 2%짜리 배경색을
    # 머리카락으로 칠하는 일을 막는다. 같은 그림을 보수적으로 그리는 원칙.
    def pick(sample, fallback: str) -> Color:
        if sample.missing or not sample.confident:
            return rgba(fallback)
        return _hex_or(sample.hex, fallback)

    top = pick(observed.top, DEFAULT_TOP)

    def hair_color(sample):
        if sample.missing:
            return rgba(DEFAULT_HAIR)
        if sample.confident:
            return _hex_or(sample.hex, DEFAULT_HAIR)
        # A non-confident light sample (gold/blond hair, small face or hat) is
        # still closer than the dark default; dark low-confidence samples stay
        # on the default (they are usually shadow/hat pixels).
        c = _hex_or(sample.hex, DEFAULT_HAIR)
        lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        return c if lum > 90 else rgba(DEFAULT_HAIR)

    return {
        "skin": pick(observed.skin, DEFAULT_SKIN),
        "hair": hair_color(observed.hair),
        "iris": pick(observed.iris, DEFAULT_IRIS),
        "inner": pick(observed.inner, DEFAULT_INNER),
        "tie": pick(observed.tie, DEFAULT_TIE),
        "shoe": pick(observed.shoe, SHOE),
        "top": top,
        "top_alt": _hex_or(observed.top_alt.hex, DEFAULT_TOP) if not observed.top_alt.missing else shade(top, 0.72),
        "bottom": _hex_or(observed.bottom.hex, DEFAULT_BOTTOM) if bottom_usable(observed.bottom, observed.bottom_plausible) else rgba(DEFAULT_BOTTOM),
    }


def denim_like(rgb: tuple[int, int, int]) -> bool:
    """데님 판정. 소재 속성(파랑)이라 색 절대값을 쓴다. stakes 낮음(렌더 동일)."""
    total = rgb[0] + rgb[1] + rgb[2]
    if total <= 0:
        return False
    r, g, b = (c / total for c in rgb)
    return b - r > 0.06 and b - g > 0.02


def resolve_sleeve(attrs: Attributes, observed: ObservedColors) -> str:
    """VLM 확신값 > S1 측정 > 기본값."""
    if "sleeve_len" not in attrs.coerced and "sleeve_len" not in attrs.missing:
        return attrs.get("sleeve_len")
    cover = observed.cover
    if cover is not None and cover.sleeve_len is not None:
        return cover.sleeve_len
    return attrs.get("sleeve_len")


def resolve_bottom_ex(attrs: Attributes, observed: ObservedColors) -> tuple[str, bool]:
    """VLM 확신값 > S1 증거 > 기본값 (2026-10-28 개정).

    반환: (bottom_garment, 기본값_발동여부). "dress"/"skirt" 는 다리 렌더가
    각각 전체 덮음/측정 밑단으로 처리한다. jeans 기본은 2번째 값이 True.
    """
    def _fallback() -> tuple[str, bool]:
        """쓸 만한 VLM 하의가 없을 때 마스크 증거로 결정한다."""
        if observed.lower_body_clothed:
            # 파서가 바지/치마/드레스를 봤다 → 맨다리로 그리지 않는다.
            if observed.bottom_plausible and not observed.bottom.missing:
                return "pants", False
            return "jeans", True
        if observed.lower_body_bare:
            return "none", False  # 진짜 맨다리 (설계 D3)
        if observed.fullbody:
            return "none", False  # 전신인데 증거 없음 — 보수적으로 피부 유지
        return "jeans", True      # 상반신/판단 불가 — 기본 청바지

    if attrs.get("top_garment") == "dress":
        return "dress", False

    if "bottom_garment" in attrs.coerced or "bottom_garment" in attrs.missing:
        cover = observed.cover
        if cover is not None and cover.bottom_len == "long":
            return "jeans" if denim_like(observed.bottom.rgb) else "pants", False
        if cover is not None and cover.bottom_len == "short":
            return "shorts", False
        return _fallback()

    value = attrs.get("bottom_garment")
    if value == "none":
        return _fallback()
    if value == "skirt":
        return "skirt", False
    return value, False


def resolve_bottom(attrs: Attributes, observed: ObservedColors) -> str:
    return resolve_bottom_ex(attrs, observed)[0]


def effective_pattern(pattern: str, observed: ObservedColors, attrs: Attributes, degrade: tuple[str, ...]) -> str:
    """보수화: 확신 없거나 화질 저하이면 무늬를 plain으로 접는다.

    우선순위: VLM 확신값 > S1 측정 줄무늬 > plain. VLM이 답을 안 했고
    측정 줄무늬가 있으면 그걸 쓴다 (VLM 미연결 시 resemblance 직결).
    측정은 degrade를 안 본다: 방향 테스트·점유율이 자체 신뢰도라서
    얼굴이 작아도 몸통 픽셀이 충분하면(메시 7056px) 통과한다.

    VLM 확신 plain 은 측정 줄무늬를 끈다. 측정은 "두 색+방향"만 보므로
    겹쳐 입은 두 벌(자켓+원피스)을 줄무늬로 착각한다. 크롭 전체를 본
    VLM 의 plain 확신이 있으면 그쪽이 맞다.
    """
    vlm_says_plain = (
        pattern == "plain"
        and "pattern" not in attrs.coerced
        and "pattern" not in attrs.missing
        and observed.top_confident
        and not any(d in degrade for d in CONSERVATIVE_DEGRADE)
    )
    if vlm_says_plain:
        return "plain"
    vlm_confident = (
        pattern != "plain"
        and "pattern" not in attrs.coerced
        and "pattern" not in attrs.missing
        and observed.top_confident
        and not any(d in degrade for d in CONSERVATIVE_DEGRADE)
    )
    if vlm_confident:
        return pattern
    # A busy print spreads over many colours, so no single colour is
    # "confident" (image20's floral: the top colour covered 6.7%). That gate
    # dropped exactly the patterns that most need drawing. A usable sample of
    # the fabric is the evidence instead.
    texture = observed.top_texture
    if (pattern in COMPLEX_PATTERNS
            and "pattern" not in attrs.coerced and "pattern" not in attrs.missing
            and texture is not None and texture.usable
            and not any(d in degrade for d in CONSERVATIVE_DEGRADE)):
        return pattern
    measured = (
        observed.stripe != "plain"
        and not observed.top_alt.missing
        and observed.top_confident
    )
    if measured:
        return observed.stripe
    return "plain"


def _mix(a: Color, b: Color, t: float) -> Color:
    """두 색을 t:(1-t)로 섞는다 (수염 stubble — 머리색과 피부의 중간)."""
    return (
        int(round(a[0] * t + b[0] * (1 - t))),
        int(round(a[1] * t + b[1] * (1 - t))),
        int(round(a[2] * t + b[2] * (1 - t))),
        a[3],
    )


def _shaded_face(canvas: SkinCanvas, part: str, face_name: str, base: Color, layer: int = 0) -> None:
    canvas.fill_face(part, face_name, shade(base, FACE_SHADE[face_name]), layer)


# Reference L1 hair shading spread (side/back luma p10-p90), 2026-11-01.
L1_TONE_SPAN_DARK, L1_TONE_SPAN_LIGHT = 14.0, 28.0
L1_TONE_PACK_SPAN = 17.0


def bottom_row(v: int) -> int:
    """Physical bottom row (v0 = chin/front, v7 = back) <-> texture row.

    Minecraft maps the bottom face with v reversed vs the top: texture row 7
    touches the front. All 456 reference skins paint bottom row 7 like front
    row 7 (chin skin) and row 0 like the back (hair). Self-inverse.
    """
    return 7 - v


# The darkest strand keeps this share of its face's brightness. The tone deltas are
# absolute, so on dark hair the lower rows fell to near black: a hard dark band
# across the sides and back (2026-12-28).
HAIR_TONE_FLOOR = 0.5


def _luma(c: Color) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _at_luma(c: Color, target: float) -> Color:
    """``c`` at another brightness with its hue and saturation kept."""
    target = max(0.0, min(255.0, target))
    luma = _luma(c)
    if luma < 1.0:
        g = int(round(target))
        return (g, g, g, c[3])
    k = target / luma
    top = max(c[:3])
    if top * k <= 255.0:
        return tuple(int(round(ch * k)) for ch in c[:3]) + (c[3],)
    # Light hair: as bright as the hue goes, the rest towards white.
    full = tuple(ch * 255.0 / top for ch in c[:3])
    left = _luma(full + (255,))
    t = min(1.0, (target - left) / (255.0 - left)) if left < 255.0 else 0.0
    return tuple(int(round(ch + (255.0 - ch) * t)) for ch in full) + (c[3],)


# How much a lit hair cell may gain, as a multiple of the factor's own lift. Mixing
# in white nearly doubled the brightness of dark hair; with the hue kept, that
# much light turns brown hair orange.
HAIR_LIFT_GAIN = 1.8


def hair_shade(c: Color, factor: float) -> Color:
    """``shade`` for hair: a lit cell keeps its hue, and dark hair stays dark.

    ``shade`` lightens by mixing in white. On dark hair that is grey, not light:
    the crown (1.12) looked dusty and the bun (1.32) was a grey block
    (owner report 2026-12-28)."""
    out = shade(c, factor)
    if factor <= 1.0:
        return out
    return _at_luma(c, min(_luma(out), _luma(c) * (1.0 + (factor - 1.0) * HAIR_LIFT_GAIN)))


def _hair_tone(hair_c: Color, face_name: str, u: int, v: int, tones: dict | None) -> Color:
    """Hair colour for one head cell: face shade + reference L1 luma delta.

    Deltas are absolute: reference side/back p10-p90 luma span is ~14 for
    near-black hair rising to ~28 for light hair (relative contrast would
    vanish on dark hair). The pack's count-weighted effective span is ~17
    (L1_TONE_PACK_SPAN, measured on the rendered sides/back), so deltas
    scale by target(luma) / 17.
    No tone map -> the flat face shade.
    """
    c = hair_shade(hair_c, FACE_SHADE[face_name])
    t = (tones or {}).get("faces", {}).get(face_name)
    if not t or v >= len(t) or u >= len(t[v]) or not t[v][u]:
        return c
    luma = _luma(c)
    target = L1_TONE_SPAN_DARK + (L1_TONE_SPAN_LIGHT - L1_TONE_SPAN_DARK) * min(1.0, luma / 160.0)
    d = t[v][u] * target / L1_TONE_PACK_SPAN
    return _at_luma(c, max(luma * HAIR_TONE_FLOOR, luma + d))


def render_head(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, stencil=None,
                style: str = "short", pack: dict | None = None, seed: str = "",
                masks: dict | None = None, return_cells: bool = False) -> set:
    """L1 head. Returns the (face, u, v) hair cells when reference L1 tones were
    applied (they are exempt from the block-noise pass), else an empty set."""
    skin_c, hair_c = colors["skin"], colors["hair"]
    if stencil is None:
        from .hairstencil import rule_stencil

        stencil = rule_stencil(attrs.get("hair_length"))  # 오늘의 길이 규칙 (골든 해시와 픽셀 동일)

    # 베이스는 피부로 전부 채운 뒤 머리카락을 덮는다 (HEAD layer=0만).
    for face_name in canvas.layout.part("head", 0).faces:
        _shaded_face(canvas, "head", face_name, skin_c, 0)

    # 정수리: rule은 항상 머리(가마), mask 스텐신은 대머리에서 피부.
    # Reference L1 shading (2026-11-01): sheen band + strand columns, not flat.
    tones = RP.select_l1_tones(pack, seed) if pack else None
    hair_cells: set = set()

    def hair_put(face_name: str, u: int, v: int, c: Color) -> None:
        canvas.put("head", face_name, u, v, c, 0)
        hair_cells.add((face_name, u, v))
    if stencil.top_hair:
        for v in range(8):
            for u in range(8):
                hair_put("top", u, v, _hair_tone(hair_c, "top", u, v, tones))

    front = canvas.layout.face("head", "front", 0)
    for v, row in enumerate(stencil.front):
        for u, is_hair in enumerate(row):
            if is_hair:
                hair_put("front", u, v, _hair_tone(hair_c, "front", u, v, tones))

    # 옆/뒤 커버리지: rule은 길이 표, mask는 앞 실루엣 추론 (긴 머리는 뒤까지).
    for face_name in ("right", "left", "back"):
        profile = stencil.side_profiles.get(face_name, ())
        f = canvas.layout.face("head", face_name, 0)
        for u, rows in enumerate(profile[:f.w]):
            for v in range(min(rows, f.h)):
                hair_put(face_name, u, v, _hair_tone(hair_c, face_name, u, v, tones))

    # 머리 아래(bottom): 뒤통수/옆머리 footprint. stencil v0=앞(턱) is physical;
    # the texture row is flipped (Minecraft: bottom texture row 7 = chin).
    rear = HS.bottom_rear_rows(attrs.get("hair_length"), stencil)
    for v in range(HEAD_GRID := 8):
        if v < HEAD_GRID - rear:
            continue
        for u in range(HEAD_GRID):
            if stencil.bottom[v][u]:
                hair_put("bottom", u, bottom_row(v), shade(hair_c, FACE_SHADE["bottom"]))

    # 스타일 앞머리: loose 스타일은 눈썹 행(4)까지 덮는 5행 fringe.
    # ponytail/bun(2행)은 이마를 드러내고, short/pixie(3행)는 부분 앞머리.
    profile = HS.style_bang_profile(style, stencil)
    for u, depth in enumerate(profile):
        for v in range(min(depth, 5)):
            hair_put("front", u, v, _hair_tone(hair_c, "front", u, v, tones))

    # 얼굴 특징 (사용자 결정 2026-10-20): 눈 4-5행, 입 없음, 수염은 턱 6-7행.
    # 홍채색은 사진 측정값 (없으면 템플릿 갈색).
    sclera = rgba("#f2f2f2")
    iris_c = colors["iris"]
    eye_pattern = RP.select_eyes(pack, seed, hooded=attrs.get("hood") in ("up", "down")) if pack else None
    eye_cells_painted: set = set()
    if eye_pattern:
        for v, sv in enumerate((5, 6)):
            for u in range(8):
                if eye_pattern["sclera"][v][u]:
                    canvas.put("head", "front", u, sv, sclera, 0)
                    eye_cells_painted.add(("front", u, sv))
                elif eye_pattern["iris"][v][u]:
                    canvas.put("head", "front", u, sv, iris_c, 0)
                    eye_cells_painted.add(("front", u, sv))
    else:
        for base_u in (1, 5):
            for du, dv, col in ((0, 0, sclera), (1, 0, iris_c), (0, 1, iris_c), (1, 1, iris_c)):
                canvas.put("head", "front", base_u + du, 5 + dv, col, 0)
                eye_cells_painted.add(("front", base_u + du, 5 + dv))
    # Eyes overwrite hair cells (eye-fringe styles), so drop exactly the cells the
    # eye pass painted. Dropping all of rows 5-6 also removed the 1x2 side locks
    # that some styles keep beside the eyes: those cells ended up with no mask
    # entry, so the editor could neither show nor erase them (untouchable hair).
    hair_cells -= eye_cells_painted
    # Headwear under the hood (notes 2026-11-02: white cap / black beanie).
    # No colour sample exists, so use a conservative light/dark heuristic.
    headwear = attrs.get("headwear")
    if headwear in ("cap", "beanie"):
        # No drawing yet: keep the long-standing look (light cap, dark beanie).
        # With a drawing, the hat takes the photo's garment colour so it reads as
        # this person's clothing, and the drawing supplies the shading.
        default_hat = rgba("#e9eef3") if headwear == "cap" else rgba("#1f1f1f")
        hw_grid = AM.get_mask(masks or {}, "headwear", headwear, "L1", "head", "front")
        hw_paint = AM.get_paint(masks or {}, "headwear", headwear, "head", "front")
        hat_base = (colors.get("top") or default_hat) if hw_paint else default_hat
        hat = shade(hat_base, FACE_SHADE["front"])
        if hw_grid:
            for v, row in enumerate(hw_grid):
                for u, bit in enumerate(row):
                    if not bit:
                        continue
                    cell = hat
                    # Brightness only: the hue stays the photo's, so one drawing
                    # works for every photo (the owner's requirement).
                    if hw_paint is not None and v < len(hw_paint) and u < len(hw_paint[v]):
                        bright = hw_paint[v][u]
                        if bright:
                            cell = shade(hat_base, (bright / 100.0) * FACE_SHADE["front"])
                    canvas.put("head", "front", u, v, cell, 0)
        if not hw_grid:
            for u in range(1, 7):
                canvas.put("head", "front", u, 1, hat, 0)
            if headwear == "cap":
                for u in (0, 7):
                    canvas.put("head", "front", u, 2, hat, 0)
    # HEAD ACC.(layer=1)는 손대지 않는다. 기본 투명 유지.
    return hair_cells if (tones or return_cells) else set()


def _pattern_color(base: Color, alt: Color | None, u: int, v: int, w: int, h: int, pattern: str, face_name: str,
                   thickness: int = 1) -> Color:
    """패턴 픽셀. thickness 는 줄/격자 두께(px) — 기본 1px, 측정값 1-3 (2026-10-28).

    graphic 은 세부 정보가 없으므로 여기서 아무것도 그리지 않는다. 실제 무늬는
    크롭 텍스처(Phase 3)가 공급하고, 없으면 측정 상의색 단색으로 접힌다.
    """
    shaded = shade(base, FACE_SHADE[face_name])
    if pattern == "plain":
        return shaded
    t = max(1, int(thickness))
    secondary = shade(alt, FACE_SHADE[face_name]) if alt is not None else shade(base, 0.72)
    if pattern == "vertical_stripe":
        return secondary if (u // t) % 2 == 1 else shaded
    if pattern == "horizontal_stripe":
        return secondary if (v // t) % 2 == 1 else shaded
    if pattern == "check":
        return secondary if ((u // t) + (v // t)) % 2 == 1 else shaded
    if pattern == "plaid":
        if ((u // t) + (v // t)) % 2 == 1:
            return secondary
        return shade(base, 1.08) if u % (2 * t) == 0 else shaded
    if pattern == "graphic":
        return shaded
    return shaded


def fabric_tile(texture: FabricTexture | None, pattern: str, size: tuple[int, int],
                face_name: str, part: str = "body") -> Image.Image | None:
    """The fabric tile for one face, or None for the flat/parametric path.

    plaid/check are DRAWN in the garment's palette (a downsampled plaid aliases
    into blotches); floral takes the palette-voted torso tile on the body front
    and an all-over tile elsewhere; graphic exists on the body front only."""
    if texture is None or pattern not in COMPLEX_PATTERNS:
        return None
    if pattern in ("plaid", "check") and texture.palette:
        return TX.plaid_tile(texture.palette, size, check=pattern == "check")
    if pattern == "graphic":
        if part != "body" or face_name != "front":
            return None
        return (texture.graphic or texture.body).resize(size, Image.NEAREST)
    if part == "body" and face_name == "front":
        src = texture.flowers or texture.body
    elif part == "body" and face_name == "back" and texture.back is not None:
        src = texture.flowers or texture.back
    else:
        src = texture.side
    return src.resize(size, Image.NEAREST)


def _drape_column_visible(face_name: str, u: int, width: int, hide_back: bool) -> bool:
    """Hood-up policy: the hood covers the back of the head and upper back.

    Hide the whole back face and the back-facing edge column of the side
    faces. Author order matches the head (see hairstencil.side_profiles_from_front):
    right u0 = back, left u0 = front, so the chest-facing edge survives.
    """
    if not hide_back:
        return True
    if face_name == "back":
        return False
    if face_name == "right":
        return u == width - 1
    if face_name == "left":
        return u == 0
    return True


def render_body(
    canvas: SkinCanvas,
    colors: dict[str, Color],
    attrs: Attributes,
    pattern: str,
    alt: Color | None = None,
    hair_stencil=None,
    thickness: int = 1,
    texture: FabricTexture | None = None,
    *,
    drape: dict | None = None,
    drape_tones: dict | None = None,
    hide_back_drape: bool = False,
    hide_body_back_hair: bool = False,
    masks: dict | None = None,
) -> set:
    """L1 body. Returns reference-drape hair cells (face, u, v); empty otherwise."""
    top_garment = attrs.get("top_garment")
    base = colors["skin"] if top_garment == "none" else colors["top"]
    # 상의 크롭은 VLM pattern 이 복잡할 때만 — 흰 셔츠 주름(HF 10.2)이
    # plain 인데도 크롭되던 오탐을 막는다. 하의는 pattern 필드가 없어 HF 게이트.
    use_texture = texture is not None and pattern in COMPLEX_PATTERNS
    # dress는 상의색 그대로. overalls/uniform/apron도 v1은 단색 베이스.
    top_value = attrs.get("top_garment")
    for face_name in canvas.layout.part("body", 0).faces:
        f = canvas.layout.face("body", face_name, 0)
        # 75% 규칙: graphic은 앞면만, 뒷면·측면은 plain.
        front_only = pattern == "graphic" and face_name != "front"
        p = pattern if not front_only else "plain"
        top_mask = AM.get_mask(masks or {}, "top_garment", top_value, "L1", "body", face_name) if top_value != "none" else None
        tile = fabric_tile(texture, pattern, (f.w, f.h), face_name) if use_texture and not front_only else None
        for v in range(f.h):
            for u in range(f.w):
                if top_mask is not None and not (v < len(top_mask) and u < len(top_mask[v]) and top_mask[v][u]):
                    canvas.put("body", face_name, u, v, shade(colors["skin"], FACE_SHADE[face_name]), 0)
                    continue
                if tile is not None:
                    c = shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name])
                else:
                    c = _pattern_color(base, alt, u, v, f.w, f.h, p, face_name, thickness)
                canvas.put("body", face_name, u, v, c, 0)
    if top_garment != "none":
        if attrs.get("inner_top") != "none":
            # 겹쳐 입은 상의 (2026-10-21): 목 V·라펠에 안쪽 옷, 타이 1px.
            inner_c = colors["inner"]
            tie_c = colors["tie"] if attrs.get("neckwear") == "tie" else None
            inner_mask = AM.get_mask(masks or {}, "inner_top", attrs.get("inner_top"), "L1", "body", "front")
            tie_mask = AM.get_mask(masks or {}, "neckwear", "tie", "L1", "body", "front") if tie_c is not None else None

            def inner_put(u: int, v: int, c: Color) -> None:
                if inner_mask is not None:
                    if v < 0 or v >= len(inner_mask) or u < 0 or u >= len(inner_mask[v]) or not inner_mask[v][u]:
                        return
                try:
                    canvas.put("body", "front", u, v, c, 0)
                except ValueError:
                    pass

            def tie_put(u: int, v: int, c: Color) -> None:
                if tie_mask is not None:
                    if v < 0 or v >= len(tie_mask) or u < 0 or u >= len(tie_mask[v]) or not tie_mask[v][u]:
                        return
                try:
                    canvas.put("body", "front", u, v, c, 0)
                except ValueError:
                    pass

            for u in (3, 4):
                for v in (0, 1):
                    inner_put(u, v, inner_c)
            for u, c in ((3, inner_c), (4, tie_c or inner_c)):
                if u == 4 and tie_c is not None:
                    tie_put(u, 2, c)
                else:
                    inner_put(u, 2, c)
            if tie_c is not None:
                tie_put(4, 1, tie_c)  # 매듭
        else:
            # 목 (앞 상단 중앙 2px) — 셔츠 위 맨살.
            for u in (3, 4):
                for v in (0, 1):
                    try:
                        canvas.put("body", "front", u, v, shade(colors["skin"], 0.86), 0)
                    except ValueError:
                        continue

    # Structure tags (collar/closure/pockets) are placed per garment by
    # garments.dress_top, after the arms; it skips the hair-drape cells.

    # 관측된 긴 머리만 몸통으로 연장한다. 뒷면/옆면은 턱 아래 마스크 길이,
    # 앞면은 셔츠 중앙을 가리지 않도록 양쪽 바깥 2열에 어깨 가닥만 그린다.
    if drape:
        # Reference long-hair drape (2026-11-01): per-column depth from the
        # reference vote (waist-length back, chest locks, side edge columns),
        # shaded with a reference body tone map.
        cells = set()
        hair_c = colors["hair"]
        for face_name, depth in drape.get("l1_depth", {}).items():
            if hide_body_back_hair and face_name == "back":
                continue
            f = canvas.layout.face("body", face_name, 0)
            for u, rows in enumerate(depth[:f.w]):
                if not _drape_column_visible(face_name, u, f.w, hide_back_drape):
                    continue
                for v in range(min(rows, f.h)):
                    canvas.put("body", face_name, u, v, _hair_tone(hair_c, face_name, u, v, drape_tones), 0)
                    cells.add((face_name, u, v))
        return cells

    back_rows = min(12, max(0, getattr(hair_stencil, "back_body_rows", 0)))
    front_rows = min(12, max(0, getattr(hair_stencil, "front_body_rows", 0)))
    if back_rows or front_rows:
        hair_c = colors["hair"]
        cells = set()
        legacy_faces = () if hide_back_drape else (
            ("right", "left") if hide_body_back_hair else ("back", "right", "left")
        )
        for face_name in legacy_faces:
            f = canvas.layout.face("body", face_name, 0)
            for v in range(min(back_rows, f.h)):
                for u in range(f.w):
                    canvas.put("body", face_name, u, v, shade(hair_c, FACE_SHADE[face_name]), 0)
                    cells.add((face_name, u, v))

        front = canvas.layout.face("body", "front", 0)
        for v, cols in enumerate(HS.front_lock_profile(front_rows)):
            for u in cols:
                if v < front.h:
                    canvas.put("body", "front", u, v, shade(hair_c, FACE_SHADE["front"]), 0)
                    cells.add(("front", u, v))
        return cells
    return set()


def render_arms(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, pattern: str,
                sleeve: str | None = None, *, alt: Color | None = None,
                texture: FabricTexture | None = None, thickness: int = 1,
                masks: dict | None = None) -> None:
    top_garment = attrs.get("top_garment")
    sleeve = sleeve or attrs.get("sleeve_len")
    shirt_end = SLEEVE_ROWS.get(sleeve, 3)
    shirt_base = colors["top"] if top_garment != "none" else None
    use_texture = texture is not None and pattern in COMPLEX_PATTERNS
    pattern_on_sleeve = "plain" if pattern == "graphic" else pattern
    if top_garment in GS.SLEEVELESS_OVER:
        # A vest, overalls or apron has no sleeves: the ones you see belong to
        # the top underneath (they were drawn in the vest's colour).
        shirt_base = colors.get("inner") or shirt_base
        use_texture = False
        pattern_on_sleeve = "plain"
    sleeve_value = attrs.get("sleeve_len") or sleeve
    top_value = attrs.get("top_garment")

    for part in ("r_arm", "l_arm"):
        for face_name in canvas.layout.part(part, 0).faces:
            f = canvas.layout.face(part, face_name, 0)
            grid = AM.get_mask(masks or {}, "sleeve_len", sleeve_value, "L1", part, face_name)
            top_grid = AM.get_mask(masks or {}, "top_garment", top_value, "L1", part, face_name) if top_value != "none" else None

            def top_bit(u: int, v: int) -> bool:
                return top_grid is None or (v < len(top_grid) and u < len(top_grid[v]) and bool(top_grid[v][u]))
            tile = fabric_tile(texture, pattern, (f.w, f.h), face_name, part) if use_texture else None

            def sleeve_color(u: int, v: int) -> Color:
                if tile is not None:
                    return shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name])
                # Patterns continue onto the sleeves (notes 2026-11-02: stripes/
                # graphic on the torso were plain on both arms). Graphic without
                # a crop has no local texture and falls back to the flat top.
                return _pattern_color(shirt_base, alt, u, v, f.w, f.h,
                                      pattern_on_sleeve, face_name, thickness)

            if f.h < 12:
                # 4x4 top/bottom caps. `top` is the shoulder and takes the shirt;
                # `bottom` is the PALM and must stay skin whatever the sleeve does
                # (it used to run the shirt path and paint the garment colour on
                # the hand). `top_bit` was also indexing the torso grid with an
                # arm row, which is unrelated to this face.
                for v in range(f.h):
                    for u in range(f.w):
                        skin = shade(colors["skin"], FACE_SHADE[face_name])
                        if face_name == "bottom" or shirt_base is None:
                            canvas.put(part, face_name, u, v, skin, 0)
                            continue
                        bit = (v < len(grid) and u < len(grid[v]) and grid[v][u]) if grid else True
                        c = sleeve_color(u, v) if bit else skin
                        canvas.put(part, face_name, u, v, c, 0)
                continue
            seam_row = shirt_end if shirt_end < f.h - 1 and sleeve not in ("long", "none") else -1
            for v in range(f.h):
                for u in range(f.w):
                    if grid:
                        bit = v < len(grid) and u < len(grid[v]) and grid[v][u]
                        if bit and shirt_base is not None and top_bit(u, v):
                            c = shade(shirt_base, 0.66) if v == seam_row else sleeve_color(u, v)
                        else:
                            c = shade(colors["skin"], FACE_SHADE[face_name])
                    else:
                        is_shirt = shirt_base is not None and v <= shirt_end and top_bit(u, v)
                        if not is_shirt:
                            c = shade(colors["skin"], FACE_SHADE[face_name])
                        elif v == seam_row:
                            # sleeve-end seam stays a single dark line over the pattern
                            c = shade(shirt_base, 0.66)
                        else:
                            c = sleeve_color(u, v)
                    canvas.put(part, face_name, u, v, c, 0)
    _render_cuffs(canvas, colors, attrs, sleeve, masks=masks)

def _render_cuffs(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, sleeve: str, masks: dict | None = None) -> None:
    """겹쳐 입은 상의: 긴/3-4 소매 끝행에 안쪽 옷(셔츠 커프스)이 보인다 (2026-10-21)."""
    # Only a long-sleeved inner top shows at the wrist: a tee under a jacket
    # has no cuff (it used to draw a white band there).
    if attrs.get("inner_top") not in ("shirt", "knit") or sleeve not in ("long", "three_quarter"):
        return
    row = SLEEVE_ROWS.get(sleeve, -1)
    if row < 0:
        return
    for part in ("r_arm", "l_arm"):
        for face_name in ("front", "back", "right", "left"):
            f = canvas.layout.face(part, face_name, 0)
            grid = AM.get_mask(masks or {}, "inner_top", attrs.get("inner_top"), "L1", part, face_name)
            for u in range(f.w):
                v = min(row, f.h - 1)
                if grid is not None and (v < 0 or v >= len(grid) or u >= len(grid[v]) or not grid[v][u]):
                    continue
                canvas.put(part, face_name, u, v, shade(colors["inner"], FACE_SHADE[face_name]), 0)


def apply_top_leg_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, masks: dict) -> None:
    """Top-garment mask on the leg garment rows (0-8), e.g. a dress silhouette."""
    top = attrs.get("top_garment")
    if not top or top == "none":
        return
    for part in ("r_leg", "l_leg"):
        for face_name in canvas.layout.part(part, 0).faces:
            grid = AM.get_mask(masks or {}, "top_garment", top, "L1", part, face_name)
            if not grid or not any(any(row) for row in grid):
                # A blank top-garment leg grid means "this top does not own the
                # leg"; it must not erase the bottom garment (pants).
                continue
            f = canvas.layout.face(part, face_name, 0)
            for v in range(min(9, f.h)):
                for u in range(f.w):
                    bit = v < len(grid) and u < len(grid[v]) and grid[v][u]
                    c = shade(colors["top"], FACE_SHADE[face_name]) if bit else shade(colors["skin"], FACE_SHADE[face_name])
                    canvas.put(part, face_name, u, v, c, 0)


def apply_bottom_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, masks: dict) -> None:
    """Clip the bottom garment on the leg garment rows (0-8) to a mask.

    Shoes (rows 9-11) stay procedural; the mask edits the garment silhouette
    only. Colour is the sampled bottom colour (patterns are not repainted).
    """
    bottom = attrs.get("bottom_garment")
    if not bottom:
        return
    pants = colors["bottom"]
    for part in ("r_leg", "l_leg"):
        for face_name in canvas.layout.part(part, 0).faces:
            grid = AM.get_mask(masks or {}, "bottom_garment", bottom, "L1", part, face_name)
            if not grid:
                continue
            f = canvas.layout.face(part, face_name, 0)
            for v in range(min(9, f.h)):
                for u in range(f.w):
                    bit = v < len(grid) and u < len(grid[v]) and grid[v][u]
                    c = shade(pants, FACE_SHADE[face_name]) if bit else shade(colors["skin"], FACE_SHADE[face_name])
                    canvas.put(part, face_name, u, v, c, 0)


def render_legs(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes, bottom_garment: str | None = None, *, shoe_two_tone: bool = True,
                skirt_rows: int | None = None, pattern: str | None = None, alt: Color | None = None,
                texture: FabricTexture | None = None) -> None:
    """다리 레이어. jeans/pants/shorts/none 은 기존 경로 그대로 (2026-10-28).

    - dress: 0-8행을 드레스 천으로 연속 채움 (패턴은 몸통에서 이어짐).
    - skirt: 측정된 밑단(skirt_rows)까지만 치마색, 그 아래는 맨다리.
    - complex texture (Phase 3): 크롭 천이 있으면 옷 행을 그 픽셀로 채운다.
    """
    bottom_garment = bottom_garment or attrs.get("bottom_garment")
    pants_c = colors["bottom"]
    use_texture = texture is not None and texture.usable

    def shoe_color(face_name: str, v: int, fh: int) -> Color:
        c = shade(colors["shoe"], FACE_SHADE[face_name])
        if shoe_two_tone:
            # 2톤 신발 (폴리시 C): 바닥 행은 어둡게, 나머지는 밝게.
            return shade(c, 0.62) if v == fh - 1 else shade(c, 1.35)
        return c

    def fabric_color(part: str, face_name: str, u: int, v: int, f) -> Color:
        if use_texture:
            tile = texture.leg.resize((f.w, f.h), Image.NEAREST)
            return shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name])
        return shade(pants_c, FACE_SHADE[face_name])

    if bottom_garment == "dress":
        for part in ("r_leg", "l_leg"):
            for face_name in canvas.layout.part(part, 0).faces:
                f = canvas.layout.face(part, face_name, 0)
                if f.h < 12:
                    if use_texture:
                        tile = texture.leg.resize((f.w, f.h), Image.NEAREST)
                        for v in range(f.h):
                            for u in range(f.w):
                                canvas.put(part, face_name, u, v, shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name]), 0)
                    else:
                        _shaded_face(canvas, part, face_name, pants_c, 0)
                    continue
                for v in range(f.h):
                    if v >= 9:
                        for u in range(f.w):
                            canvas.put(part, face_name, u, v, shoe_color(face_name, v, f.h), 0)
                        continue
                    for u in range(f.w):
                        if use_texture:
                            c = fabric_color(part, face_name, u, v, f)
                        else:
                            c = _pattern_color(pants_c, alt, u, v + 12, f.w, f.h, pattern or "plain", face_name)
                        if v == 8:  # 밑단 그림자
                            c = shade(c, 0.82)
                        canvas.put(part, face_name, u, v, c, 0)
        return

    if bottom_garment == "skirt":
        rows = max(1, min(9, skirt_rows if skirt_rows is not None else DEFAULT_SKIRT_ROWS))
        for part in ("r_leg", "l_leg"):
            for face_name in canvas.layout.part(part, 0).faces:
                f = canvas.layout.face(part, face_name, 0)
                if f.h < 12:
                    if use_texture:
                        tile = texture.leg.resize((f.w, f.h), Image.NEAREST)
                        for v in range(f.h):
                            for u in range(f.w):
                                canvas.put(part, face_name, u, v, shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name]), 0)
                    else:
                        _shaded_face(canvas, part, face_name, pants_c, 0)
                    continue
                for v in range(f.h):
                    if v >= 9:
                        c = shoe_color(face_name, v, f.h)
                    elif v < rows:
                        c = fabric_color(part, face_name, 0, v, f) if use_texture else shade(pants_c, FACE_SHADE[face_name])
                        if use_texture:
                            # fabric_color is per-column; compute per u below
                            pass
                        if v == rows - 1:  # 밑단 그림자
                            c = shade(c, 0.82)
                    else:
                        c = shade(colors["skin"], FACE_SHADE[face_name])
                    for u in range(f.w):
                        if use_texture and v < rows and v < 9:
                            cu = fabric_color(part, face_name, u, v, f)
                            if v == rows - 1:
                                cu = shade(cu, 0.82)
                            canvas.put(part, face_name, u, v, cu, 0)
                        else:
                            canvas.put(part, face_name, u, v, c, 0)
        return

    pants_end, shoe_start = BOTTOM_ROWS.get(bottom_garment, (11, 9))
    for part in ("r_leg", "l_leg"):
        for face_name in canvas.layout.part(part, 0).faces:
            f = canvas.layout.face(part, face_name, 0)
            if f.h < 12:
                if use_texture and pants_end >= 0:
                    tile = texture.leg.resize((f.w, f.h), Image.NEAREST)
                    for v in range(f.h):
                        for u in range(f.w):
                            canvas.put(part, face_name, u, v, shade(tile.getpixel((u, v)) + (255,), FACE_SHADE[face_name]), 0)
                else:
                    _shaded_face(canvas, part, face_name, pants_c if pants_end >= 0 else colors["skin"], 0)
                continue
            for v in range(f.h):
                if v >= shoe_start:
                    c = shoe_color(face_name, v, f.h)
                elif v <= pants_end:
                    c = fabric_color(part, face_name, 0, v, f) if use_texture else shade(pants_c, FACE_SHADE[face_name])
                else:
                    c = shade(colors["skin"], FACE_SHADE[face_name])
                if v == pants_end and 0 <= pants_end < shoe_start - 1 and not use_texture:
                    c = shade(pants_c, 0.66)
                for u in range(f.w):
                    if use_texture and pants_end >= 0 and pants_end >= v and v < shoe_start:
                        cu = fabric_color(part, face_name, u, v, f)
                        canvas.put(part, face_name, u, v, cu, 0)
                    else:
                        canvas.put(part, face_name, u, v, c, 0)


# L2 는 L1 위의 하이라이트 셸이다 (2026-10-27 개정). 실루엣 전체를 복제하면
# 머리가 불투명 블록으로 보인다. 색은 한 톤만 쓴다 — 열마다 밝기를 바꾸면
# 머리에 규칙적인 세로 줄무늬가 생긴다 (2026-10-31 제거).
L2_LIFT = 1.05


def _l2_color(hair_c: Color, face_name: str, tone: int = 100) -> Color:
    """L2 셸 색: L1 음영 + 5% 리프트, 선택적 reference tone (100=중립)."""
    # Reference tone maps are relative to their own face median. Damp them so
    # they read as strands, not as large bright/dark patches.
    mul = L2_LIFT * (1.0 + (tone - 100) / 100.0 * 0.80)
    return hair_shade(hair_shade(hair_c, FACE_SHADE[face_name]), mul)


def hood_variant(seed: str) -> int:
    """Deterministic hood archetype: snug / oversized / fur-lined."""
    return int.from_bytes(hashlib.sha256(seed.encode()).digest()[:2], "big") % 3


def render_hood_overlay(canvas: SkinCanvas, colors: dict[str, Color], hood: str,
                        pack: dict | None = None, seed: str = "",
                        variant: int | None = None, body_hair_cells: set | None = None,
                        masks: dict | None = None) -> None:
    """Clothing hood from the reference pack, drawn over hair on L2.

    Solid shells with a face opening. Three procedural archetypes vary the
    brim depth, seam placement, and trim; top_alt supplies fold/trim colour.
    ``body_hair_cells`` are the L1 body-drape cells: hair falls **over** the hoodie
    cowl at the neckline, so the cowl must not paint those cells (they would
    cut the chest locks two rows below the head).
    """
    if hood not in ("up", "down"):
        return
    # Final head-only masks (2026-11-02) take precedence over the legacy pack
    # cowl/procedural shell. They paint head L1/L2 and a hood-down upper-back
    # fold only; there is no body-front cowl.
    hm = AM.legacy_hood_masks(masks) if masks is not None else load_hood_masks()
    if hm and hood in hm:
        base = colors.get("top") or colors["hair"]
        alt = colors.get("top_alt") or shade(base, 0.72)
        apply_hood_masks(canvas, base, alt, hood, hm[hood])
        return
    pattern = RP.select_hood(pack, hood, seed) if pack else None
    if pattern is None:
        return
    base = colors.get("top") or colors["hair"]
    alt = colors.get("top_alt") or shade(base, 0.72)
    body_hair_cells = body_hair_cells or set()

    def put_cowl(face_name: str, u: int, v: int, color: Color) -> None:
        if (face_name, u, v) in body_hair_cells:
            return
        canvas.put("body", face_name, u, v, color, 1)

    if hood == "down":
        # Reference cowl (2026-11-01): a sparse rim around the neck opening on
        # the front and the folded hood across the shoulders on the back. The
        # old solid 8x3 front band hid the top garment's pattern.
        faces = pattern.get("faces", {})
        for face_name in ("front", "back"):
            mask = faces.get(face_name) or []
            f = canvas.layout.face("body", face_name, 1)
            for v, row in enumerate(mask[:f.h]):
                for u, bit in enumerate(row[:f.w]):
                    if not bit:
                        continue
                    darker = shade(shade(base, FACE_SHADE[face_name]), 0.90)
                    is_top_edge = v == 0 or not (
                        v - 1 < len(mask) and u < len(mask[v - 1]) and mask[v - 1][u]
                    )
                    c = shade(alt, FACE_SHADE[face_name]) if is_top_edge else darker
                    put_cowl(face_name, u, v, c)
        # Down hood must read as fabric behind the neck, not just a rim.
        # 1) nape border below the lowest L2 hair cell (1px sides, 2px back).
        for face_name in ("right", "left", "back"):
            f = canvas.layout.face("head", face_name, 1)
            for u in range(f.w):
                rows = [v for v in range(f.h) if canvas.get("head", face_name, u, v, 1)[3]]
                if not rows:
                    continue
                lowest = max(rows)
                extra = 2 if face_name == "back" else 1
                for k in range(1, extra + 1):
                    v = lowest + k
                    if v < f.h:
                        c = shade(shade(base, FACE_SHADE[face_name]), 0.92)
                        canvas.put("head", face_name, u, v, c, 1)
        # 2) one-row folded hood on the upper back, with a centre shadow. Draw
        #    over hair: the fabric sits behind the neck and must stay visible.
        f = canvas.layout.face("body", "back", 1)
        fold = shade(base, FACE_SHADE["back"])
        for u in range(f.w):
            canvas.put("body", "back", u, 0, fold, 1)
        for u in (2, 3, 4, 5):
            canvas.put("body", "back", u, 1, shade(fold, 0.82), 1)
        return

    variant = hood_variant(seed) if variant is None else variant % 3
    # 2026-11-02: the hood was pulled too deep over the forehead. Open one row
    # earlier (row 2) so the brow/bangs show; the brim sits at row 1.
    opening = 2
    for face_name in RP.HEAD_FACES:
        f = canvas.layout.face("head", face_name, 1)
        face_base = shade(base, FACE_SHADE[face_name])
        for v in range(f.h):
            for u in range(f.w):
                if face_name == "front" and v >= opening and 1 <= u <= 6:
                    # The opening shows the L1 face; hair L2 must not poke through.
                    canvas.put("head", face_name, u, v, (0, 0, 0, 0), 1)
                    continue
                canvas.put("head", face_name, u, v, face_base, 1)

    top = shade(base, FACE_SHADE["top"])
    alt_top = shade(alt, FACE_SHADE["top"])
    dark = shade(top, 0.68)
    light = shade(top, 1.18)
    # crown seam / highlight
    if variant != 2:
        seam_u = 3 if variant != 1 else 4
        for v in range(1, 8):
            canvas.put("head", "top", seam_u, v, shade(alt_top, 0.78), 1)
        for u in range(2, 6):
            canvas.put("head", "top", u, 0, light, 1)
    if variant == 2:
        # Fur is a clean front-brim band. Do not ring the crown: on the cube,
        # a crown band surfaces at the side/back edges as isolated 1px slivers.
        pass

    back = shade(base, FACE_SHADE["back"])
    for v in range(0, 8):
        canvas.put("head", "back", 4, v, shade(back, 0.76), 1)
    if variant == 1:
        for u in (2, 5):
            for v in range(2, 7):
                canvas.put("head", "back", u, v, shade(back, 0.88), 1)

    front_base = shade(base, FACE_SHADE["front"])
    alt_front = shade(alt, FACE_SHADE["front"])
    brim_v = 1
    canvas.put("head", "front", 0, brim_v, shade(front_base, 0.62), 1)
    for u in range(1, 7):
        canvas.put("head", "front", u, brim_v, shade(front_base, 0.66), 1)
    canvas.put("head", "front", 7, brim_v, shade(front_base, 0.62), 1)
    if variant == 2:
        for u in range(8):
            canvas.put("head", "front", u, 1, alt_front, 1)
    for v in range(opening, 7):
        for u in (0, 7):
            canvas.put("head", "front", u, v, shade(front_base, 0.80 if variant != 2 else 0.70), 1)

    # Shoulder cowl + drawstrings.
    for name in ("front", "back"):
        f = canvas.layout.face("body", name, 1)
        cowl = shade(base, FACE_SHADE[name])
        rows = 3 if variant == 1 else 2
        for v in range(rows):
            for u in range(f.w):
                put_cowl(name, u, v, cowl)
        if variant != 2:
            edge = shade(alt, FACE_SHADE[name])
            for u in range(f.w):
                put_cowl(name, u, 1, edge)
    if variant != 2:
        strings = shade(alt, 1.10)
        length = 4 if variant == 1 else 3
        for u in (2, 5):
            for v in range(length):
                canvas.put("body", "front", u, v, strings, 1)

# Reference L2 hair is the same colour as the L1 under it (median ratio 1.00 on
# top/sides/back; front fringe ~1.02-1.12). Volume comes from the shape, not tone.
L2_FRINGE_LIFT = 1.04
LOOSE_STYLES = ("bob", "long_straight", "long_wavy", "curly")


def _template_head_l2(canvas: SkinCanvas, colors: dict[str, Color], stencil, tmpl: dict,
                      hair_length: str, style: str, tones: dict | None = None) -> None:
    """Head L2 from a reference sculpt template (2026-11-01).

    The template is a majority-vote L2 mask over reference skins: fringe arc,
    temple locks, vertical edge strands, back crown corners. It is clipped to
    where the photo says hair is: on top/sides/back/bottom only over L1 hair;
    on the front over L1 hair, inside the style's bang depth, or (loose
    styles) the temple columns. Eye rows 5-6 (u1-6) are never covered.
    """
    hair_c = colors["hair"]
    faces = tmpl.get("faces", {})
    bangs = HS.style_bang_profile(style, stencil)
    rear = HS.bottom_rear_rows(hair_length, stencil)

    def allowed(face_name: str, u: int, v: int) -> bool:
        if face_name == "top":
            return bool(stencil.top_hair)
        if face_name == "front":
            if v >= 5 and 1 <= u <= 6:
                return False
            if stencil.front[v][u] or v < bangs[u]:
                return True
            return style in LOOSE_STYLES and u in (0, 7) and v < 7
        if face_name == "bottom":
            pv = bottom_row(v)  # template rows are texture rows; stencil is physical
            return pv >= 8 - rear and bool(stencil.bottom[pv][u])
        profile = stencil.side_profiles.get(face_name, ())
        return u < len(profile) and v < profile[u]

    for face_name in RP.MASK_FACES:
        mask = faces.get(face_name)
        if not mask:
            continue
        lift = L2_FRINGE_LIFT if face_name == "front" else 1.0
        for v, row in enumerate(mask[:8]):
            for u, bit in enumerate(row[:8]):
                if bit and allowed(face_name, u, v):
                    # Same tone as the L1 cell beneath (reference ratio 1.00).
                    c = _hair_tone(hair_c, face_name, u, v, tones)
                    canvas.put("head", face_name, u, v, hair_shade(c, lift) if lift != 1.0 else c, 1)


def _legacy_head_l2(canvas, put, stencil, hair_length: str, length: str, style: str,
                    pack, seed: str, allow_eye_fringe: bool) -> None:
    """Pre-2026-11-01 solid-shell head L2 (L1 silhouette copy). Fallback when
    the pack has no hair_masks; kept so pack-less renders stay unchanged."""
    if stencil.top_hair:
        top = canvas.layout.face("head", "top", 1)
        for v in range(top.h):
            for u in range(top.w):
                put("head", "top", u, v)

    # 앞면: L1 앞머리 셀 전체 + 긴 머리 프린지. 눈의 아래 행(6)은 항상 보호한다.
    front = canvas.layout.face("head", "front", 1)
    for v, row in enumerate(stencil.front):
        for u, is_hair in enumerate(row[: front.w]):
            if is_hair:
                put("head", "front", u, v)
    profile = HS.style_bang_profile(style, stencil)
    for u, depth in enumerate(profile):
        for v in range(min(depth, 5)):
            put("head", "front", u, v)
    # Additive side locks: one hair column at each front edge for loose styles.
    # They add volume beside the face without erasing the SCHP side silhouette.
    if allow_eye_fringe and style in ("bob", "long_straight", "long_wavy", "curly"):
        for u in (0, 7):
            for v in range(3, 7):
                if canvas.get("head", "front", u, v, 1)[3] == 0:
                    put("head", "front", u, v)
    # Reference-derived bang tips: transparent L2 notches reveal L1 hair, not skin.
    if max(profile) >= 5 and pack:
        tips = RP.select_bang_tips(pack, length, style, seed)
        if tips:
            for u, bit in enumerate(tips[:8]):
                if profile[u] >= 5 and not bit:
                    canvas.put("head", "front", u, 4, (0, 0, 0, 0), 1)
    # Limited L2 eye-top accent for some loose outputs: only row 5, never row 6.
    if allow_eye_fringe and style in ("bob", "long_wavy", "curly"):
        if int.from_bytes(hashlib.sha256(f"eye-fringe:{seed}".encode()).digest()[:2], "big") % 3 == 0:
            for u in (1, 6):
                put("head", "front", u, 5)

    # 옆/뒤: 실루엣의 모든 열을 채운다.
    for face_name in ("right", "back", "left"):
        profile = stencil.side_profiles.get(face_name, ())
        f = canvas.layout.face("head", face_name, 1)
        for u, rows in enumerate(profile[: f.w]):
            for v in range(min(f.h, rows)):
                put("head", face_name, u, v)
    # Reference-derived lower-edge strand notches on the sides/back. Only the
    # lower half is touched, so L1 hair shows through without opening skin.
    if pack:
        cols_for = {"right": (7,), "left": (0,), "back": (0, 7)}
        for face_name in ("right", "left", "back"):
            mask = RP.select_edge_mask(pack, face_name, seed, length)
            if not mask:
                continue
            f = canvas.layout.face("head", face_name, 1)
            for v in range(4, min(8, f.h)):
                if mask[v]:
                    continue
                for u in cols_for[face_name]:
                    if u < f.w and canvas.get("head", face_name, u, v, 1)[3]:
                        canvas.put("head", face_name, u, v, (0, 0, 0, 0), 1)

    # 머리 아래: L1 과 같은 footprint, 뒤쪽 행만.
    bottom = canvas.layout.face("head", "bottom", 1)
    rear = HS.bottom_rear_rows(hair_length, stencil)
    for v in range(bottom.h):
        if v < bottom.h - rear:
            continue
        for u in range(bottom.w):
            if stencil.bottom[v][u]:
                put("head", "bottom", u, bottom_row(v))



def _hair_mask_grid(masks, attrs: Attributes, face: str, layer: str, part: str = "head",
                    style: str | None = None):
    # `style` is the *effective* style the renderer paints (see
    # HS.effective_hair_style). Deriving it here from attrs would disagree with
    # the pixels whenever the VLM's style is missing or coerced: the head is
    # then drawn as the length's fallback style while the masks clip against
    # `short`, so the mask erased hair the renderer had just painted.
    if style is None:
        style = attrs.get("hair_style") or "short"
    length = attrs.get("hair_length") or "short"
    # One key decides the hair: hair_style owns the head silhouette *and* how far
    # the drape/nape reaches at each length (AM.get_hair_mask). The old
    # AND(hair_style, hair_length) split made two keys overlap on body.* — a
    # style-owned drape could never be shortened, and an all-zero length grid
    # vetoed every style's paint. The nape no longer needs a special case: it is
    # simply a per-length face inside the style.
    # No L1 fallback for L2: it made painting L1 paint a second, derived shell on
    # L2, which the user cannot see or edit (they only touched the L1 grid). Each
    # layer now means exactly its own grid.
    return AM.get_hair_mask(masks, style, length, layer, part, face)


def apply_head_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes,
                     masks: dict, style: str, hair_cells: set, tones: dict | None = None) -> None:
    """Clip/add head hair and beard from the general attribute masks.

    Hair masks are keyed by hair_style.value and/or hair_length.value; when both
    exist they intersect. L1 cells outside the mask are restored to skin; L2
    cells outside the mask are cleared. Beard masks add hair-coloured cells on
    the front face (there is no procedural beard).
    """
    hair_c, skin_c = colors["hair"], colors["skin"]
    hood_up = attrs.get("hood") == "up"
    for face in canvas.layout.part("head", 0).faces:
        # A hood-up covers the head; hair masks must not paint through it.
        hgrid = AM.get_mask(masks, "hood", "up", "L1", "head", face) if hood_up else None

        def covered(u: int, v: int) -> bool:
            return hgrid is not None and v < len(hgrid) and u < len(hgrid[v]) and bool(hgrid[v][u])

        l1 = _hair_mask_grid(masks, attrs, face, "L1", "head", style)
        if l1:
            for v, row in enumerate(l1):
                for u, bit in enumerate(row):
                    if bit and not covered(u, v):
                        # Cells the pipeline already painted keep their strand
                        # shading; added cells take the same tone map, so a mask
                        # edit does not leave a flat patch in the strands.
                        if (face, u, v) not in hair_cells:
                            canvas.put("head", face, u, v, _hair_tone(hair_c, face, u, v, tones), 0)
                    elif (face, u, v) in hair_cells:
                        canvas.put("head", face, u, v, shade(skin_c, FACE_SHADE.get(face, 1.0)), 0)
        l2 = _hair_mask_grid(masks, attrs, face, "L2", "head", style)
        if l2:
            for v, row in enumerate(l2):
                for u, bit in enumerate(row):
                    if bit and not covered(u, v):
                        if canvas.get("head", face, u, v, 1)[3] == 0:
                            canvas.put("head", face, u, v,
                                       hair_shade(_hair_tone(hair_c, face, u, v, tones), L2_LIFT), 1)
                    else:
                        canvas.put("head", face, u, v, (0, 0, 0, 0), 1)
    beard = attrs.get("beard") or "none"
    if beard in ("stubble", "full"):
        grid = AM.get_mask(masks, "beard", beard, "L1", "head", "front")
        if grid:
            for v, row in enumerate(grid):
                for u, bit in enumerate(row):
                    if bit:
                        canvas.put("head", "front", u, v,
                                   shade(hair_c, FACE_SHADE.get("front", 1.0) * 0.82), 0)


# The bun's reach from the back/top edge it sits on (rows of each L2 face).
BUN_ROWS = {"back": 5, "top": 4}


def shade_bun(canvas: SkinCanvas, colors: dict[str, Color], style: str) -> None:
    """Give the bun its volume after the masks decided its shape (2026-12-04).

    The bun is the L2 cells touching the back/top edge (row 0 of both faces) and
    connected to it. It used to be a flat bright 4x3 block drawn before the
    masks, so a round mask showed as a light square with darker cells around it.
    Now the colour follows the final shape: a darker rim and a lighter middle.
    """
    if style != "bun":
        return
    hair_c = colors["hair"]
    for face, reach in BUN_ROWS.items():
        f = canvas.layout.face("head", face, 1)
        rows = min(reach, f.h)
        on = {(u, v) for v in range(rows) for u in range(f.w) if canvas.get("head", face, u, v, 1)[3]}
        bun, todo = set(), [(u, 0) for u in range(f.w) if (u, 0) in on]
        while todo:
            cell = todo.pop()
            if cell in bun:
                continue
            bun.add(cell)
            u, v = cell
            todo += [n for n in ((u + 1, v), (u - 1, v), (u, v + 1), (u, v - 1)) if n in on and n not in bun]
        base = hair_shade(hair_c, FACE_SHADE.get(face, 1.0))
        for u, v in bun:
            # Row 0 continues over the edge onto the other face: not a rim there.
            rim = any(n not in bun for n in ((u + 1, v), (u - 1, v), (u, v + 1)) + (((u, v - 1),) if v else ()))
            if rim:
                k = 0.82
            else:
                # Lit from above: the inner cells nearest the crown are lightest.
                k = 1.32 if (face == "top" or v <= 1) else 1.18
            canvas.put("head", face, u, v, hair_shade(base, k), 1)


def apply_body_hair_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes,
                          masks: dict, body_cells: set, hide_back: bool = False,
                          style: str | None = None) -> None:
    """Clip/add the body hair drape from hair_style/hair_length masks.

    L1 hair cells outside the mask are restored to the top colour; mask cells are
    painted hair. L2 body hair is clipped to the same mask (body L2 is hair-only;
    the hood-down fold is added later). The hood-down body-back policy wins.
    """
    hair_c, top_c = colors["hair"], colors["top"]
    for face in ("front", "back", "right", "left"):
        if face == "back" and hide_back:
            continue
        l1 = _hair_mask_grid(masks, attrs, face, "L1", "body", style)
        if l1:
            f = canvas.layout.face("body", face, 0)
            for v in range(min(len(l1), f.h)):
                for u in range(min(len(l1[v]), f.w)):
                    if l1[v][u]:
                        canvas.put("body", face, u, v, shade(hair_c, FACE_SHADE.get(face, 1.0)), 0)
                    elif (face, u, v) in body_cells:
                        canvas.put("body", face, u, v, shade(top_c, FACE_SHADE.get(face, 1.0)), 0)
        l2 = _hair_mask_grid(masks, attrs, face, "L2", "body", style)
        if l2:
            f = canvas.layout.face("body", face, 1)
            for v in range(min(len(l2), f.h)):
                for u in range(min(len(l2[v]), f.w)):
                    if l2[v][u]:
                        canvas.put("body", face, u, v, _l2_color(hair_c, face), 1)
                    else:
                        canvas.put("body", face, u, v, (0, 0, 0, 0), 1)


HAIR_LIMB_PARTS = ("r_arm", "l_arm")



def apply_limb_hair_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes,
                          masks: dict, style: str | None = None) -> set:
    """Hair painted on the arms from the same per-length hair_style masks.

    Hair masks used to be read on the head and the body only, so painting an arm
    cell in the atlas did nothing. Arms are the one limb a long style can
    plausibly reach (a strand falling over the shoulder), so the mask decides:
    L1 cells are hair, everything else on that face keeps whatever the arm
    renderer drew. Returns the painted (part, face, u, v) cells so the noise pass
    can keep their strand colour, matching how body drape cells are treated.
    """
    hair_c = colors["hair"]
    painted: set = set()

    def column(part: str, row: list, width: int, u: int) -> int:
        # A classic (4 px) grid read on a slim (3 px) face keeps the first
        # columns on the right arm, so the LEFT arm must keep the last ones:
        # the pair is stored mirrored, and dropping column 3 on both sides lost
        # the left half of every edge strand. ponytail/medium then failed the
        # slim mirror check while classic passed (2026-12-03, ex3.png).
        return u + max(0, len(row) - width) if part.startswith("l_") else u

    for part in HAIR_LIMB_PARTS:
        for face in canvas.layout.part(part, 0).faces:
            l1 = _hair_mask_grid(masks, attrs, face, "L1", part, style)
            if not l1:
                continue
            f = canvas.layout.face(part, face, 0)
            for v in range(min(len(l1), f.h)):
                for u in range(min(len(l1[v]), f.w)):
                    if not l1[v][column(part, l1[v], f.w, u)]:
                        continue
                    # Mask grids are authored in stored columns (the editor's
                    # atlas), so skip put()'s left-part flip.
                    canvas.put(part, face, u, v,
                               shade(hair_c, FACE_SHADE.get(face, 1.0)), 0, mirror=False)
                    painted.add((part, face, u, v))
            l2 = _hair_mask_grid(masks, attrs, face, "L2", part, style)
            if not l2:
                continue
            f2 = canvas.layout.face(part, face, 1)
            for v in range(min(len(l2), f2.h)):
                for u in range(min(len(l2[v]), f2.w)):
                    if l2[v][column(part, l2[v], f2.w, u)]:
                        canvas.put(part, face, u, v, _l2_color(hair_c, face), 1, mirror=False)
                    else:
                        canvas.put(part, face, u, v, (0, 0, 0, 0), 1, mirror=False)
    return painted


def apply_top_l2_masks(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes,
                       masks: dict) -> None:
    """Paint the top garment's L2 from ``top_garment.<value>.L2``.

    The overlay layer was empty for tops: nothing drew there, so a mask cell is
    the only thing that puts a pixel down (cuffs, trim, a shoulder seam). This
    runs AFTER the hair masks, because those clear body L2 cells they do not own.
    """
    top_value = attrs.get("top_garment")
    if top_value in (None, "none"):
        return
    base = colors["top"]
    # The body amd the sleeves both take garment L2: a cuff or trim runs along the
    # arm, so restricting this to the torso would make the obvious edit impossible.
    for part in ("body", "r_arm", "l_arm"):
        for face_name in canvas.layout.part(part, 0).faces:
            top_l2 = AM.get_mask(masks or {}, "top_garment", top_value, "L2", part, face_name)
            if not top_l2:
                continue
            f2 = canvas.layout.face(part, face_name, 1)
            for v in range(min(len(top_l2), f2.h)):
                for u in range(min(len(top_l2[v]), f2.w)):
                    if top_l2[v][u]:
                        # Mask grids are authored in stored columns, so the left
                        # limb must not be flipped again. Without this, only
                        # l_arm (or only r_arm) matched its twin and the mirror
                        # invariant failed, which made the whole render "invalid"
                        # and the site reported 렌더 실패.
                        canvas.put(part, face_name, u, v,
                                   shade(base, FACE_SHADE.get(face_name, 1.0) * L2_LIFT), 1,
                                   mirror=False)


def render_hair_overlay(canvas: SkinCanvas, colors: dict[str, Color], stencil, hair_length: str = "short",
                        style: str = "short", pack: dict | None = None, seed: str = "",
                        allow_eye_fringe: bool = False, drape: dict | None = None,
                        drape_tones: dict | None = None, hide_back_drape: bool = False,
                        hide_body_back_hair: bool = False) -> None:
    """L2(오버레이) 헤어 (2026-10-29 개정: solid shell, no alpha holes).

    L1 실루엣과 같은 셀을 모두 채운다. 틈(1px hole)을 두지 않고 균일한 5%
    리프트만 준다. 열별 2톤은 규칙적인 세로 줄무늬를 만들어 제거했다.
    """
    hair_c = colors["hair"]
    length = HS.effective_hair_length(hair_length, stencil)
    pattern = RP.select_hair(pack, length, style, seed) if pack else None
    accent: dict[str, tuple[int, int] | None] = {}
    if pattern:
        for face_name, tones in pattern.get("faces", {}).items():
            if not tones:
                continue
            cols = []
            for u in range(1, max(1, len(tones[0]) - 1)):
                vals = [row[u] for row in tones if u < len(row)]
                if vals:
                    cols.append((abs(sum(vals) / len(vals) - 100), u))
            cols.sort(reverse=True)
            if cols and cols[0][0] >= 2:
                dark = cols[:2]
                light = sorted(cols)[:2]
                d = dark[int.from_bytes(hashlib.sha256(f"dark:{face_name}:{seed}".encode()).digest()[:2], "big") % len(dark)][1]
                l = light[int.from_bytes(hashlib.sha256(f"light:{face_name}:{seed}".encode()).digest()[:2], "big") % len(light)][1]
                accent[face_name] = (d, l) if d != l else (d, None)
            else:
                # Flat reference patterns still get readable strands; otherwise a
                # solid dark head has no L2 texture. Keep both accents interior.
                d = 1 + int.from_bytes(hashlib.sha256(f"flat:{face_name}:{seed}".encode()).digest()[:2], "big") % 6
                l = 1 + int.from_bytes(hashlib.sha256(f"lightflat:{face_name}:{seed}".encode()).digest()[:2], "big") % 6
                if l == d:
                    l = (l % 6) + 1
                accent[face_name] = (d, l)

    def put(part: str, face_name: str, u: int, v: int) -> None:
        tone = 100
        if pattern:
            tones = pattern.get("faces", {}).get(face_name)
            if tones and u < len(tones[0]):
                # Column average: reference skins use broad shading; applying
                # the 2D cells directly creates square patches. A damped column
                # tone reads as a vertical strand across the whole face.
                values = [tones[r][u] for r in range(len(tones)) if u < len(tones[r])]
                tone = max(85, min(115, sum(values) / len(values)))
        c = _l2_color(hair_c, face_name, tone)
        if (part == "head" and v >= 2 or part == "body" and style in ("long_straight", "long_wavy", "curly") and v >= 1) and accent.get(face_name):
            dark_u, light_u = accent[face_name]
            if u == dark_u:
                c = shade(c, 0.85)
            elif light_u is not None and u == light_u:
                c = shade(c, 1.12)
        canvas.put(part, face_name, u, v, c, 1)

    tmpl = RP.select_hair_mask(pack, length, style, seed) if pack else None
    if tmpl:
        _template_head_l2(canvas, colors, stencil, tmpl, hair_length, style,
                          tones=RP.select_l1_tones(pack, seed))
    else:
        _legacy_head_l2(canvas, put, stencil, hair_length, length, style, pack, seed, allow_eye_fringe)

    # Reference long-hair drape: L2 is the reference strand template (back:
    # three bands u1 / u3-4 / u6; front: u1/u6 chest strands), clipped to the
    # L1 drape and coloured like the L1 cell beneath — not a solid copy.
    if drape:
        depth = drape.get("l1_depth", {})
        for face_name, mask in drape.get("l2_mask", {}).items():
            if hide_body_back_hair and face_name == "back":
                continue
            cols = depth.get(face_name, [])
            for v, row in enumerate(mask):
                for u, bit in enumerate(row):
                    if (bit and u < len(cols) and v < cols[u]
                            and _drape_column_visible(face_name, u, len(row), hide_back_drape)):
                        canvas.put("body", face_name, u, v,
                                   _hair_tone(hair_c, face_name, u, v, drape_tones), 1)

    # 몸통 드레이프 (legacy, no reference drape): solid rows.
    body_rows = 0 if (drape or hide_back_drape) else min(12, max(0, getattr(stencil, "back_body_rows", 0)))
    front_rows = 0 if drape else min(12, max(0, getattr(stencil, "front_body_rows", 0)))
    if body_rows:
        legacy_faces = ("right", "left") if hide_body_back_hair else ("back", "right", "left")
        for face_name in legacy_faces:
            f = canvas.layout.face("body", face_name, 1)
            for v in range(min(body_rows, f.h)):
                for u in range(f.w):
                    put("body", face_name, u, v)
    if front_rows:
        f = canvas.layout.face("body", "front", 1)
        for v, cols in enumerate(HS.front_lock_profile(front_rows)):
            for u in cols:
                if v < f.h:
                    put("body", "front", u, v)

    # 롱 웨이브 (legacy only): 몸통 끝단을 열마다 1행씩 더 내려 물결 실루엣.
    if style == "long_wavy" and not drape and not hide_back_drape and not hide_body_back_hair:
        back = canvas.layout.face("body", "back", 1)
        extra = min(6, body_rows + 1)
        for u in range(back.w):
            if body_rows < 6 and u % 3 == 0:
                for v in range(body_rows, extra):
                    put("body", "back", u, v)

    # 포니테일: 몸통 뒤 중앙 2열에 꼬리 strip. L1 드레이프는 0.
    if style == "ponytail" and not hide_back_drape and not hide_body_back_hair:
        back = canvas.layout.face("body", "back", 1)
        for v in range(min(5, back.h)):
            for u in (3, 4):
                put("body", "back", u, v)

    # 번: 뒤통수 상단 4×3 밝은 덩어리. L1/실루엣은 그대로, L2 음영으로 묶음 표현.
    if style == "bun":
        back = canvas.layout.face("head", "back", 1)
        bun_c = hair_shade(hair_c, FACE_SHADE["back"] * 1.35)
        for v in range(3):
            for u in range(2, 6):
                canvas.put("head", "back", u, v, bun_c, 1)

    # Connected 1px edge darkening on L2 hair adjacent to the face opening or
    # silhouette. This is colour-only (no alpha holes) and makes the shell read
    # as a layered hairstyle rather than a flat solid block.
    body_edges = () if drape else (("body", ("front",) if hide_body_back_hair else ("front", "back")),)
    edge_parts = body_edges if tmpl else (("head", RP.HEAD_FACES),) + body_edges
    for part, faces in edge_parts:
        for face_name in faces:
            f = canvas.layout.face(part, face_name, 1)
            mask = [[canvas.get(part, face_name, u, v, 1)[3] for u in range(f.w)] for v in range(f.h)]
            for v in range(f.h):
                for u in range(f.w):
                    if not mask[v][u]:
                        continue
                    edge_cell = any(
                        not (0 <= u + du < f.w and 0 <= v + dv < f.h) or not mask[v + dv][u + du]
                        for du, dv in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    )
                    if edge_cell:
                        c = canvas.get(part, face_name, u, v, 1)
                        canvas.put(part, face_name, u, v, shade(c, 0.86), 1)


def _has_hat_mask(masks: dict | None, attrs: Attributes) -> bool:
    """True when the headwear value has any mask cells to paint."""
    value = attrs.get("headwear")
    if value not in ("cap", "beanie"):
        return False
    for layer_name in ("L1", "L2"):
        for face in ("top", "bottom", "right", "front", "left", "back"):
            if AM.get_mask(masks or {}, "headwear", value, layer_name, "head", face):
                return True
    return False


def _clear_l2_under_l1(canvas: SkinCanvas, masks: dict | None, key: str, value: str,
                       keep: tuple[str, str] | None = None) -> None:
    """Clear head L2 wherever ``key.value``'s L1 is on and its own L2 is off.

    A cap/beanie/hood-up L1 is the solid thing on the head; any hair (or other)
    L2 left above it floats over the hat. The covering mask's own L2 cells are
    left alone: they are part of the hat and are painted by the caller.

    ``keep`` preserves a second mask's L2, but ONLY outside the covering L1: the
    hood-up clip keeps the cap brim that shows *around* the hood, not the cap
    cells hidden underneath it. Keeping all of them left stray cap L2 pixels
    floating over the hood after the cap's L2 grew (2026-12-03).
    """
    for face in canvas.layout.part("head", 0).faces:
        l1 = AM.get_mask(masks or {}, key, value, "L1", "head", face)
        if not l1:
            continue
        l2 = AM.get_mask(masks or {}, key, value, "L2", "head", face) or []
        kept = (AM.get_mask(masks or {}, keep[0], keep[1], "L2", "head", face) or []) if keep else []
        # A kept cell may only hide the clip where the KEPT mask does not have its
        # own L1 covering it: the cap brim that shows beside the hood survives,
        # a cap cell hidden UNDER the hood does not. Without this, the cap's L2
        # (grown to 8 front + 3 side cells) left pixels floating over the hood.
        kept_l1 = (AM.get_mask(masks or {}, keep[0], keep[1], "L1", "head", face) or []) if keep else []
        f = canvas.layout.face("head", face, 1)
        for v, row in enumerate(l1[: f.h]):
            for u, bit in enumerate(row[: f.w]):
                if not bit:
                    continue
                if v < len(l2) and u < len(l2[v]) and l2[v][u]:
                    continue
                if v < len(kept) and u < len(kept[v]) and kept[v][u]:
                    if not (v < len(kept_l1) and u < len(kept_l1[v]) and kept_l1[v][u]):
                        continue
                canvas.put("head", face, u, v, (0, 0, 0, 0), 1)


# Garments that render their hand-drawn shading (owner request 2026-12-04; it
# was hats only). key -> the parts the garment's paint may cover.
PAINT_GARMENTS = (
    ("top_garment", ("body", "r_arm", "l_arm", "r_leg", "l_leg"), "top"),
    ("bottom_garment", ("r_leg", "l_leg"), "bottom"),
)


def apply_garment_paint(canvas: SkinCanvas, colors: dict[str, Color], attrs: Attributes,
                        masks: dict | None, layer_name: str) -> dict:
    """Draw the owner's shading (`entry.paint`) of the top and bottom garments.

    Same rule as the hats: the paint stores BRIGHTNESS only and the hue is the
    photo's garment colour, so one drawing fits every photo. A cell is drawn
    only where the garment's mask is on. Grids are in stored atlas columns
    (mirror=False, like every limb mask); a 4 px grid on a 3 px slim LEFT limb
    keeps its last columns so a mirrored pair stays mirrored.

    Returns {(x, y): colour} of the pixels drawn, so the noise pass can leave
    them alone (a drawn shade is deliberate, like the hat's).
    """
    drawn: dict = {}
    layer = 0 if layer_name == "L1" else 1
    for key, parts, colour_key in PAINT_GARMENTS:
        value = attrs.get(key)
        base = colors.get(colour_key)
        if value in (None, "none") or base is None or not AM.has_paint(masks or {}, key, value):
            continue
        for part in parts:
            for face in canvas.layout.part(part, layer).faces:
                paint = AM.get_paint(masks or {}, key, value, part, face, layer_name)
                if not paint:
                    continue
                grid = AM.get_mask(masks or {}, key, value, layer_name, part, face)
                f = canvas.layout.face(part, face, layer)
                for v in range(min(len(paint), f.h)):
                    row = paint[v] or []
                    off = max(0, len(row) - f.w) if part.startswith("l_") else 0
                    for u in range(f.w):
                        su = u + off
                        if su >= len(row) or not row[su]:
                            continue
                        if grid is not None and not (v < len(grid) and su < len(grid[v]) and grid[v][su]):
                            continue
                        c = shade(base, (row[su] / 100.0) * FACE_SHADE.get(face, 1.0))
                        canvas.put(part, face, u, v, c, layer, mirror=False)
                        drawn[(f.x + u, f.y + v)] = c
    return drawn


def _paint_hat(canvas: SkinCanvas, attrs: Attributes, masks: dict | None,
               hat_color: str | None = None, colors: dict | None = None) -> None:
    """Paint the headwear mask cells last, over hair and skin.

    The colour is, in order: an explicit ``hat_color``, the photo's own garment
    sample, then the old fixed grey/black. The photo sample matters because a
    hand-drawn hat should look like it belongs to this person's outfit instead of
    being a flat stock colour.
    """
    value = attrs.get("headwear")
    if value not in ("cap", "beanie"):
        return
    default_hat = rgba("#e9eef3") if value == "cap" else rgba("#1f1f1f")
    # Same rule as render_head: the photo colour is only taken once the mask has a
    # drawing, so an untouched cap keeps its long-standing light look.
    # Any painted cell counts (it used to be head.front only, so a hat drawn on the
    # top/sides alone stayed stock grey/black).
    painted = AM.has_paint(masks or {}, "headwear", value)
    if hat_color:
        base = rgba(hat_color)
    elif painted and colors and colors.get("top"):
        base = colors["top"]
    else:
        base = default_hat
    # Hair L2 must not float over the hat: where the hat's L1 covers the head,
    # the hair shell above it is cleared (cells the hat does not cover keep it).
    _clear_l2_under_l1(canvas, masks, "headwear", value)
    # The owner may draw on either layer (L1 for a solid hat, L2 for the overlay
    # shell), so both are painted. Each layer uses ITS OWN paint: a shared grid
    # made L1 artwork show on the L2 brim and the other way round.
    for face in canvas.layout.part("head", 0).faces:
        for layer_name, layer_index in (("L1", 0), ("L2", 1)):
            paint = AM.get_paint(masks or {}, "headwear", value, "head", face, layer_name)
            grid = AM.get_mask(masks or {}, "headwear", value, layer_name, "head", face)
            if not grid:
                continue
            f = canvas.layout.face("head", face, layer_index)
            color = shade(base, FACE_SHADE.get(face, 1.0))
            for v, row in enumerate(grid[: f.h]):
                for u, bit in enumerate(row[: f.w]):
                    if not bit:
                        continue
                    cell = color
                    if paint is not None and v < len(paint) and u < len(paint[v]):
                        bright = paint[v][u]
                        if bright:
                            cell = shade(base, (bright / 100.0) * FACE_SHADE.get(face, 1.0))
                    canvas.put("head", face, u, v, cell, layer_index)


def render(
    observed: ObservedColors,
    attrs: Attributes,
    degrade: tuple[str, ...] = (),
    model: str = "classic",
    *,
    noise_seed: int | None = None,
    noise_level: float = 1.0,
    shoe_two_tone: bool = True,
    hide_body_back_hair: bool = False,
    mask_override: dict | None = None,
    head_hair_out: set | None = None,
    hat_on_top: bool = False,
    hat_color: str | None = None,
) -> SkinCanvas:
    """S3 진입점. 입력 3개 → 검증 통과하는 캔버스 1개.

    ``head_hair_out``, when given, receives the (face, u, v) L1 head hair cells
    the pipeline painted (the editor seeds hair masks from them).

    noise_seed가 주어지면 마지막에 이산 톤 밴딩 패스 (설계 §2: 거울 대칭·결정론).
    noise_level은 세기 배율 (§9): 0=무노이즈와 바이트 동일, 1=현행. 시드에 안 들어간다
    (패턴 불변). shoe_two_tone=False는 Edit Skin 토글 OFF 변형 (구 단색 신발 블록).
    """
    canvas = SkinCanvas(model)
    colors = resolve_colors(observed)
    masks = mask_override if mask_override is not None else AM.load_masks()
    masks = AM.resolve_model(masks, model)
    # 겉옷색 구조: 재킷류/레이어드는 배경 제거 겉옷 표본 우선 (정장의 흰 셔츠 오염 대응).
    # 단, 단일 겉옷(inner_top=none)에서 outer가 거의 검정이면 그림자/바지를 잡은
    # 것이므로 더 밝고 확신 있는 top 색을 유지한다 (notes 2026-11-02: teal/gray
    # jacket → black). Layered outfits still prefer the outer sample.
    use_outer = (
        (attrs.get("inner_top") != "none" or attrs.get("top_garment") in JACKET_LIKE
         or attrs.get("top_garment") == "hoodie")
        and not observed.outer.missing
    )
    if use_outer and observed.top.confident and not observed.top.missing:
        def _lum(c):
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        outer_dark = _lum(observed.outer.rgb) < 60
        top_brighter = _lum(observed.top.rgb) - _lum(observed.outer.rgb) > 40
        # A dark inner sample (or none) means there is no credible light inner
        # shirt; the top sample is the garment, so the dark outer is shadow.
        inner_weak = (
            observed.inner.missing or not observed.inner.confident
            or _lum(observed.inner.rgb) < 60
        )
        if outer_dark and top_brighter and inner_weak and attrs.get("inner_top") != "none":
            use_outer = False
    if use_outer:
        colors["top"] = _hex_or(observed.outer.hex, DEFAULT_TOP)
    # 승인 규칙: 타이는 색이 실제로 측정된 경우에만 그린다 — 아니면 셔츠로 채운다.
    if attrs.get("neckwear") == "tie" and (observed.tie.missing or not observed.tie.confident):
        colors["tie"] = colors["inner"]
    resolved_bottom, bottom_is_default = resolve_bottom_ex(attrs, observed)
    if bottom_is_default:
        # 하체 미관측 jeans 기본: 관측 '하의' 샘플은 오탐(셔츠 꼬리 등)이므로
        # 측정색 대신 클래식 데님 청색을 쓴다 (사용자 결정 2026-10-13).
        colors["bottom"] = rgba(DEFAULT_JEANS)
    elif resolved_bottom == "dress":
        # 원피스: Dress(7) 마스크 색 > 하의 측정색 > 상의(드레스) 색.
        sample = _pick_color_sample(
            (observed.dress_sample, observed.bottom), observed.bottom_plausible
        )
        colors["bottom"] = _hex_or(sample.hex, DEFAULT_BOTTOM) if sample is not None else colors["top"]
    elif resolved_bottom == "skirt":
        # 치마: Skirt(5) 마스크 색 우선 — 바지 클래스가 맨다리를 덮어도
        # 하의색이 피부색으로 오염되지 않는다 (image405 2026-10-28).
        sample = _pick_color_sample(
            (observed.skirt_sample, observed.dress_sample, observed.bottom),
            observed.bottom_plausible,
        )
        if sample is not None:
            colors["bottom"] = _hex_or(sample.hex, DEFAULT_BOTTOM)
    pattern = effective_pattern(attrs.get("pattern"), observed, attrs, tuple(degrade))
    tex = observed.top_texture
    if (pattern in COMPLEX_PATTERNS and tex is not None and tex.palette
            and not observed.top_confident and attrs.get("top_garment") != "none"):
        # The measured top colour is not trustworthy on a busy print (it was
        # grey on image20's navy floral); the fabric's own base colour is.
        colors["top"] = tuple(int(c) for c in tex.palette[0]) + (255,)
    # 측정 2색(줄무늬)이 있을 때만 실측 보조색. 없으면 합성 음영.
    alt = colors["top_alt"] if not observed.top_alt.missing and pattern in ("vertical_stripe", "horizontal_stripe") else None
    observed_stencil = observed.hair_stencil
    hair_stencil = observed_stencil
    if hair_stencil is None:
        hair_stencil = HS.rule_stencil(attrs.get("hair_length"))
    style_value = attrs.get("hair_style")
    if "hair_style" in attrs.missing or "hair_style" in attrs.coerced:
        style_value = ""
    style = HS.effective_hair_style(style_value, attrs.get("hair_length"), hair_stencil)
    pack = RP.load_pack()
    # Reference L1 silhouette; the photo stencil supplies evidence only.
    shape = RP.select_l1_shape(pack, style) if pack else None
    if shape:
        hair_stencil = HS.reference_stencil(shape, hair_stencil)
    front_rows, back_rows = HS.style_drape(style, attrs.get("hair_length"))
    # rule stencil 의 body_rows 는 길이 규칙이지 관측 증거가 아니다.
    evidence = min(12, max(0, hair_stencil.body_rows)) if observed_stencil is not None else 0
    drape = (pack or {}).get("hair_body") if style in HS.REF_DRAPE_STYLES else None
    if drape:
        # The reference cape is one very-long silhouette; keep only the rows the
        # declared length allows so long/medium are not waist-length.
        drape = HS.cap_drape(drape, front_rows, back_rows)
    if not drape:
        # 마스크 증거는 뒤 드레이프를 최대 1행만 늘린다. 12행 전체를 덮지 않는다.
        back_rows = min(6, max(back_rows, min(evidence, back_rows + 1))) if back_rows else 0
    hair_stencil = replace(hair_stencil, body_rows=back_rows,
                           front_body_rows=front_rows, back_body_rows=back_rows)
    seed = f"{style}:{attrs.get('hair_length')}:{colors['hair'][:3]}"
    hair_cells = render_head(canvas, colors, attrs, hair_stencil, style=style, pack=pack, seed=seed,
                             masks=masks, return_cells=True)
    if head_hair_out is not None:
        head_hair_out.update(hair_cells)
    thickness = observed.stripe_px if pattern in ("vertical_stripe", "horizontal_stripe", "check", "plaid") else 1
    drape_tones = RP.select_body_tones(pack, seed) if drape else None
    # Hood up: the hood covers the back of the head and upper back, so the
    # reference drape is front-only (chest locks). Only hide the drape when a
    # hood template will actually be drawn; otherwise there is nothing to
    # cover it (no pack, or a pack without hood templates).
    hide_back_drape = (attrs.get("hood") == "up" and bool(pack)
                       and RP.select_hood(pack, "up", seed) is not None)
    # Hood-down + long hair: the hood sits behind the neck, so long hair must
    # not be drawn over the body back face (only that face; side locks stay).
    hide_body_back_hair = hide_body_back_hair or (
        attrs.get("hood") in ("up", "down")
        and attrs.get("hair_length") in ("long", "medium", "very_long")
    )
    body_cells = render_body(canvas, colors, attrs, pattern, alt, hair_stencil, thickness,
                drape=drape, drape_tones=drape_tones, hide_back_drape=hide_back_drape,
                hide_body_back_hair=hide_body_back_hair, masks=masks,
                texture=observed.top_texture)
    sleeve = resolve_sleeve(attrs, observed)
    render_arms(canvas, colors, attrs, pattern, sleeve,
                alt=alt, texture=observed.top_texture, thickness=thickness, masks=masks)
    GS.dress_top(canvas, attrs, colors, masks, skip=body_cells or frozenset(),
                 face_shade=FACE_SHADE, sleeve_end=SLEEVE_ROWS.get(sleeve, 3))
    render_legs(
        canvas, colors, attrs, resolved_bottom, shoe_two_tone=shoe_two_tone,
        skirt_rows=observed.skirt_hem_rows, pattern=pattern, alt=alt,
        texture=observed.bottom_texture,
    )
    apply_bottom_masks(canvas, colors, attrs, masks)
    apply_top_leg_masks(canvas, colors, attrs, masks)
    GS.dress_top_legs(canvas, attrs, colors, masks, face_shade=FACE_SHADE)
    # The owner's garment shading, L1 before the hair so strands stay on top.
    garment_paint = apply_garment_paint(canvas, colors, attrs, masks, "L1")
    if observed.hair_overlay:
        render_hair_overlay(canvas, colors, hair_stencil, attrs.get("hair_length"), style,
                            pack=pack, seed=seed, drape=drape, drape_tones=drape_tones,
                            hide_back_drape=hide_back_drape,
                            hide_body_back_hair=hide_body_back_hair,
                            allow_eye_fringe=attrs.get("hood") not in ("up", "down"))
    apply_head_masks(canvas, colors, attrs, masks, style, hair_cells,
                     tones=RP.select_l1_tones(pack, seed) if pack else None)
    shade_bun(canvas, colors, style)
    apply_body_hair_masks(canvas, colors, attrs, masks, body_cells,
                          hide_body_back_hair or hide_back_drape or attrs.get("hood") == "up",
                          style=style)
    # Arms last: a strand on the shoulder must sit above the sleeve.
    apply_limb_hair_masks(canvas, colors, attrs, masks, style=style)
    # Garment L2 after the hair: the hair masks clear body L2 cells they do not
    # own, which erased any top overlay painted earlier.
    apply_top_l2_masks(canvas, colors, attrs, masks)
    garment_paint.update(apply_garment_paint(canvas, colors, attrs, masks, "L2"))
    if noise_seed is not None:
        # Reference-shaded hair keeps its strands: block noise would stamp
        # 2-3px squares over them (refs have no such texture on hair).
        keep = _hair_pixels(canvas, hair_cells, body_cells) if (hair_cells or body_cells) else {}
        # Hand-drawn garment shading is deliberate too (hats are painted after
        # the noise for the same reason). Only cells still showing it: hair
        # drawn over a shaded cell wins.
        px0 = canvas.image.load()
        for xy, c in garment_paint.items():
            if px0[xy] == c:
                keep.setdefault(xy, c)
        _apply_noise(canvas, noise_seed, noise_level)
        px = canvas.image.load()
        for xy, c in keep.items():
            px[xy] = c
    # A hat with a mask is painted even without hat_on_top: the mask is the
    # instruction, and the owner draws hats on L1 as well as L2.
    if hat_on_top or _has_hat_mask(masks, attrs):
        _paint_hat(canvas, attrs, masks, hat_color, colors)
    # Draw the hood AFTER noise: its flat crown must stay solid. Applying the
    # deterministic 1-3px block noise after the hood turns the crown into a
    # grid of isolated light/dark cells.
    render_hood_overlay(canvas, colors, attrs.get("hood"), pack=pack, seed=seed,
                        body_hair_cells=body_cells, masks=masks)
    if attrs.get("hood") == "up":
        # Same rule as the hats: no hair L2 above the hood's L1. The hat's own L2
        # (the cap brim under the hood) is not hair and stays.
        headwear = attrs.get("headwear")
        _clear_l2_under_l1(canvas, masks, "hood", "up",
                           keep=("headwear", headwear) if headwear in ("cap", "beanie") else None)
    # Shallow hood: the ears remain visible at the side-front edge. Drawn after
    # the hood so the final mask does not cover them (notes 2026-11-02,
    # hood_up_short_hair_09).
    if attrs.get("hood") == "up" and attrs.get("hood_fit") == "shallow":
        ear = shade(colors["skin"], 0.82)
        grids = {
            "right": AM.get_mask(masks, "hood_fit", "shallow", "L1", "head", "right"),
            "left": AM.get_mask(masks, "hood_fit", "shallow", "L1", "head", "left"),
        }
        if grids["right"] or grids["left"]:
            for part, grid in grids.items():
                for v, row in enumerate(grid or []):
                    for u, bit in enumerate(row):
                        if bit:
                            canvas.put("head", part, u, v, ear, 0)
        else:
            for part, u in (("right", 6), ("left", 1)):
                for v in (4, 5):
                    canvas.put("head", part, u, v, ear, 0)
    # Sunglasses: all L2, over hair, hats and hood; the L1 eyes stay underneath.
    EW.draw_sunglasses(canvas, attrs, masks, FACE_SHADE)
    # The scarf goes over hair, hats and hood (owner request 2026-12-04).
    SC.draw_scarf(canvas, attrs, colors, masks, FACE_SHADE,
                  tie_measured=not observed.tie.missing and observed.tie.confident)
    # Full-colour artwork from the pixel editor goes down LAST: a hand-drawn pixel
    # beats anything a mask decided, which is the rule the editor advertises.
    apply_overlay(canvas, masks)
    return canvas


def apply_overlay(canvas: SkinCanvas, masks: dict | None) -> None:
    """Stamp the pixel editor's 64x64 artwork onto the finished skin.

    The grid is stored in texture space (not per face), because the pixel editor
    paints without choosing a mask: it addresses the atlas directly. A null cell
    means "leave the render alone".
    """
    stamp_overlay(canvas.image, masks)


def stamp_overlay(image, masks: dict | None) -> None:
    """apply_overlay on a bare PIL image (the editor preview stamps a copy)."""
    overlay = (masks or {}).get(AM.OVERLAY_KEY)
    if not isinstance(overlay, dict):
        return
    grid = overlay.get("grid")
    if not isinstance(grid, list):
        return
    px = image.load()
    for y, row in enumerate(grid[:TEXTURE_SIZE]):
        if not isinstance(row, list):
            continue
        for x, cell in enumerate(row[:TEXTURE_SIZE]):
            if not cell or not isinstance(cell, list) or len(cell) != 4:
                continue
            r, g, b, a = (max(0, min(255, int(c))) for c in cell)
            if a:
                px[x, y] = (r, g, b, a)


# --- 텍스처 노이즈 (스티브류 밴딩; docs/specs/2026-10-12-skin-noise-editor-design.md) ---

NOISE_STEPS: tuple[float, ...] = (0.92, 0.96, 1.0, 1.08)
# eval 프로브 톨러런스: |NOISE_STEPS - 1.0| 최대 0.08 → 채널 최대 드리프트
# round((1 - 0.92) * 255) ≈ 20, 밝기 끝 round((255-255*(1-1.08)*... 상향 여유 → 32 고정.
NOISE_TOL = 32
# 개정 (2026-10-12 사용자 피드백): 노이즈 적용은 좌우 비대칭·불규칙이다.
# 단일 전면 계수 대신 면(face)별 rng 시드로 가변 pitch(1~3px) 파절 + 단계 무작위.
NOISE_CELL_WEIGHTS = ((1.0, 6.0), (0.96, 2.0), (0.92, 1.5), (1.08, 1.5))  # 합계 11


def derive_noise_seed(
    observed: ObservedColors,
    attrs: Attributes,
    degrade: tuple[str, ...] = (),
    index: int = 0,
) -> int:
    """저장 후보 내용에서 결정론 시드. 같은 후보는 언제나 같은 텍스처 (설계 §8.3)."""
    colors = resolve_colors(observed)
    payload = json.dumps({
        "colors": sorted([k, list(v)] for k, v in colors.items()),
        "attrs": sorted(attrs.values.items()),
        "degrade": list(degrade),
        "index": index,
    }, sort_keys=True, default=str)
    return int(hashlib.sha256(payload.encode()).hexdigest()[:16], 16)


def _noise_step(rng: random.Random) -> float:
    x = rng.random() * sum(w for _, w in NOISE_CELL_WEIGHTS)
    cum = 0.0
    for k, w in NOISE_CELL_WEIGHTS:
        cum += w
        if x < cum:
            return k
    return 1.0


def _scaled_step(step: float, level: float) -> float:
    """세기 배율 (설계 §9): s → 1 + (s-1)·level. 0=무노이즈, 1=현행, 패턴 불변."""
    return 1.0 + (step - 1.0) * level


def _hair_pixels(canvas: SkinCanvas, hair_cells: set, body_cells: set = frozenset()) -> dict:
    """Snapshot hair pixels: head L1 hair cells + every opaque head L2 pixel
    (head L2 holds only hair before the hood pass) + reference body drape
    cells on L1 and the L2 strands over them."""
    px = canvas.image.load()
    out = {}
    for face_name, u, v in body_cells:
        for layer in (0, 1):
            f = canvas.layout.face("body", face_name, layer)
            if px[f.x + u, f.y + v][3]:
                out[(f.x + u, f.y + v)] = px[f.x + u, f.y + v]
    for face_name, u, v in hair_cells:
        f = canvas.layout.face("head", face_name, 0)
        out[(f.x + u, f.y + v)] = px[f.x + u, f.y + v]
    for f in canvas.layout.part("head", 1).faces.values():
        for v in range(f.h):
            for u in range(f.w):
                if px[f.x + u, f.y + v][3]:
                    out[(f.x + u, f.y + v)] = px[f.x + u, f.y + v]
    return out


def _apply_noise(canvas: SkinCanvas, seed: int, level: float = 1.0) -> None:
    """면 단위 rng로 불규칙 파절(1~3px) 밴딩. 계수 추출 시 u를 거울 정규화하지
    않으므로 좌우 팔다리는 독립적인 무늬를 얻는다 (기저색은 여전히 대칭, 노이즈만
    비대칭 — validate mirror는 NOISE_TOL 톨러런스로 판정한다).
    level은 계수 크기만 배율한다 (0=무노이즈, 1=현행) — 패턴은 시드에만 의존."""
    px = canvas.image.load()
    for part in canvas.layout.parts.values():
        role = part.name[2:] if part.name.startswith(("l_", "r_")) else part.name
        for fname, face in part.faces.items():
            key = hashlib.md5(f"{seed}|{part.name}|{fname}".encode()).digest()
            rng = random.Random(int.from_bytes(key[:8], "little"))
            assigned: set[tuple[int, int]] = set()
            grid: dict[tuple[int, int], float] = {}
            for v in range(face.h):
                for u in range(face.w):
                    if (v, u) in assigned:
                        continue
                    value = _noise_step(rng)
                    r = rng.random()
                    pitch = 1 if r < 0.35 else (2 if r < 0.85 else 3)
                    for vv in range(v, min(face.h, v + pitch)):
                        for uu in range(u, min(face.w, u + pitch)):
                            grid[(vv, uu)] = value
                            assigned.add((vv, uu))
            for v in range(face.h):
                for u in range(face.w):
                    k = _scaled_step(grid[(v, u)], level)
                    if k == 1.0:
                        continue
                    x, y = face.x + u, face.y + v
                    r, g, b, a = px[x, y]
                    if a == 0:
                        continue
                    px[x, y] = shade((r, g, b, a), k)
    return
