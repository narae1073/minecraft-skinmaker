"""Link previews (2026-12-12): what KakaoTalk, Discord and others show for a
shared link. Their crawlers do not run JavaScript, so the server writes Open
Graph tags into the app page itself, and draws a 1200x630 picture of the
character. Only what anyone can already see is used: a hidden or missing outfit
gets the site's own preview.
"""
from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from PIL import Image

from backend.community import auth as AUTH
from backend.community import db as DB
from backend.community import images as IM
from backend.community import routes as R
from backend.community import store as ST
from skinmaker import compose as CO

router = APIRouter()

SITE_TITLE = "스킨메이커 · 마크 의상 갤러리"
SITE_DESCRIPTION = "마인크래프트 의상을 직접 그리고, 입혀 보고, 공유하는 곳. 사진으로 스킨을 만들 수도 있어요."
# The site's category colours (frontend/src/site/categories.js).
CATEGORY = {
    "hair": ("헤어", "#835432"), "hat": ("모자", "#b02e26"), "top": ("상의", "#3ab3da"),
    "bottom": ("하의", "#3c44aa"), "onepiece": ("원피스", "#c74ebd"), "shoes": ("신발", "#474f52"),
    "accessory": ("액세서리", "#fed83d"),
}
LOOK_ORDER = ("onepiece", "top", "bottom", "hair", "hat", "shoes", "accessory")
SLOT = (139, 139, 139)
WIDTH, HEIGHT, FLOOR = 1200, 630, 96


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(round(x * t + y * (1 - t)) for x, y in zip(a, b))


def card(figures: list[Image.Image], dye: str | None, *, site: bool = False) -> Image.Image:
    """The preview picture: figures (16x32 views) standing on a block of the dye,
    in an item slot tinted by it, the way the gallery shows them. The site's own
    picture stands on grass in the light-grey panel."""
    tint = _rgb(dye) if dye else SLOT
    image = Image.new("RGB", (WIDTH, HEIGHT), (198, 198, 198) if site else _mix(tint, SLOT, 0.22))
    floor = (93, 156, 58) if site else _mix(tint, (58, 58, 58), 0.7)
    image.paste(floor, (0, HEIGHT - FLOOR, WIDTH, HEIGHT))
    image.paste(_mix(floor, (255, 255, 255), 0.7), (0, HEIGHT - FLOOR, WIDTH, HEIGHT - FLOOR + 6))
    scale = 15
    gap = 4 * scale
    w = 16 * scale
    total = len(figures) * w + (len(figures) - 1) * gap
    x = (WIDTH - total) // 2
    top = HEIGHT - FLOOR + 6 - 32 * scale + 2 * scale
    for fig in figures:
        big = fig.resize((w, 32 * scale), Image.NEAREST)
        image.paste(big, (x, top), big)
        x += w + gap
    return image


def _front_back(skin: Image.Image, model: str) -> list[Image.Image]:
    skin = skin.convert("RGBA")
    return [CO._view(skin, model, "front"), CO._view(skin, model, "back")]


def _look_dye(slots: dict) -> str | None:
    for key in LOOK_ORDER:
        value = (slots or {}).get(key)
        if value and (not isinstance(value, list) or value):
            return CATEGORY[key][1]
    return None


# Paths must not end in .png: the CDN edge would cache them as static files.
@router.get("/api/v1/og/site")
def og_site():
    data = R._cached_thumb(("og-site",), lambda: card(
        [CO._view(CO.dress(CO.load_base(b), []), CO.load_base(b).model, "front") for b in CO.base_ids()], None, site=True))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/api/v1/og/items/{item_id}")
def og_item(item_id: str):
    with DB.connect() as conn:
        row = R._call(ST.item_row, conn, item_id, None)
    data = R._cached_thumb(("og-item", row["id"], row["updated_at"]), lambda: card(
        _front_back(R._item_skin(row), row["model"]), CATEGORY.get(row["category"], ("", None))[1]))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/api/v1/og/outfits/{outfit_id}")
def og_outfit(outfit_id: str):
    with DB.connect() as conn:
        row = R._call(ST.outfit_row, conn, outfit_id, None)
        outfit = ST.get_outfit(conn, outfit_id, None)
        items = ST.outfit_items(conn, row, None)
        key = ("og-outfit", row["id"], row["updated_at"], tuple((i["id"], i["updated_at"]) for i in items))
        model = ST.base_model(row["base"])
        data = R._cached_thumb(key, lambda: card(
            _front_back(R._outfit_skin(conn, row, None), model), _look_dye(outfit.get("slots"))))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


# ---- the page with its tags --------------------------------------------------------

def _meta(kind: str, ident: str | None) -> dict:
    """title / description / image path for a page; the site's own when the
    outfit is missing or hidden (nothing private leaves through a preview)."""
    site = {"title": SITE_TITLE, "description": SITE_DESCRIPTION, "image": "/api/v1/og/site"}
    if not ident or "/" in ident:
        return site
    try:
        with DB.connect() as conn:
            if kind == "items":
                item = ST.get_item(conn, ident, None)
                label = CATEGORY.get(item["category"], ("의상", None))[0]
                return {"title": f"{item['name']} · 스킨메이커",
                        "description": f"{item['owner']['name']}님이 그린 {label}. 3D로 돌려 보고 PNG로 받아 바로 입어 보세요.",
                        "image": f"/api/v1/og/items/{item['id']}?v={item['updated_at']}"}
            outfit = ST.get_outfit(conn, ident, None)
            return {"title": f"{outfit['name']} · 스킨메이커",
                    "description": f"{outfit['owner']['name']}님의 코디. 3D로 돌려 보고 PNG로 받아 바로 입어 보세요.",
                    "image": f"/api/v1/og/outfits/{outfit['id']}?v={outfit['updated_at']}"}
    except (ST.NotFound, HTTPException, KeyError):
        return site


def _tags(meta: dict, base: str, url: str) -> str:
    esc = lambda s: html.escape(s, quote=True)  # noqa: E731
    tags = [
        ("property", "og:site_name", "스킨메이커"), ("property", "og:type", "website"),
        ("property", "og:title", meta["title"]), ("property", "og:description", meta["description"]),
        ("property", "og:image", base + meta["image"]), ("property", "og:image:width", str(WIDTH)),
        ("property", "og:image:height", str(HEIGHT)), ("property", "og:url", url),
        ("name", "twitter:card", "summary_large_image"),
    ]
    return "".join(f'<meta {attr}="{name}" content="{esc(value)}" />' for attr, name, value in tags)


def page(request: Request, index: Path, kind: str = "", ident: str | None = None,
         status_code: int = 200) -> HTMLResponse:
    """The app page (index.html) with this page's preview tags."""
    if not index.is_file():
        raise HTTPException(404, "Not Found")
    text = index.read_text(encoding="utf-8")
    meta = _meta(kind, ident) if kind else {"title": SITE_TITLE, "description": SITE_DESCRIPTION,
                                             "image": "/api/v1/og/site"}
    base = AUTH.public_url(request)
    url = base + request.url.path
    text = text.replace("</head>", _tags(meta, base, url) + "</head>", 1)
    if meta["title"] != SITE_TITLE:
        # The tab title before the app starts (the app keeps it in step after that).
        text = text.replace("<title>스킨메이커</title>", f"<title>{html.escape(meta['title'])}</title>", 1)
    return HTMLResponse(text, status_code=status_code, headers={"Cache-Control": "no-cache"})
