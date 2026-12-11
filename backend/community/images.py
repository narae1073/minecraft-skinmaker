"""Uploaded item layers: decode, check, and re-encode before anything is stored.

An item is one 64x64 RGBA PNG. The upload is never stored as sent: it is decoded
(size checked from the header first, so a decompression bomb never expands),
alpha is snapped to 0/255 (Minecraft has no partial transparency), fully
transparent pixels lose their colour, and the result is re-encoded without any
metadata chunks. Texels no face of the model reads are cleared first.
"""
from __future__ import annotations

import base64
import binascii
import io

from PIL import Image

from skinmaker import compose as CO
from skinmaker.format import TEXTURE_SIZE

MAX_PNG_BYTES = 32 * 1024
DATA_URL_PREFIX = "data:image/png;base64,"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class BadImage(ValueError):
    """The upload is not a usable item layer; the message is shown to the user."""


def decode_data(value) -> bytes:
    """PNG bytes from a ``data:image/png;base64,...`` string (or bare base64)."""
    if not isinstance(value, str) or not value:
        raise BadImage("그림 데이터가 없어요.")
    if value.startswith("data:"):
        if not value.startswith(DATA_URL_PREFIX):
            raise BadImage("PNG 그림만 올릴 수 있어요.")
        value = value[len(DATA_URL_PREFIX):]
    if len(value) > (MAX_PNG_BYTES * 4) // 3 + 8:
        raise BadImage("그림 파일이 너무 커요.")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise BadImage("그림 데이터를 읽지 못했어요.") from None
    return data


def normalize(data: bytes, model: str = "classic") -> bytes:
    """The stored form of an item layer for this body model, or ``BadImage``."""
    if len(data) > MAX_PNG_BYTES:
        raise BadImage("그림 파일이 너무 커요.")
    if not data.startswith(PNG_SIGNATURE):
        raise BadImage("PNG 그림만 올릴 수 있어요.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format != "PNG":
                raise BadImage("PNG 그림만 올릴 수 있어요.")
            if probe.size != (TEXTURE_SIZE, TEXTURE_SIZE):
                raise BadImage("그림은 64x64 크기여야 해요.")
            image = probe.convert("RGBA")
    except BadImage:
        raise
    except Exception:  # noqa: BLE001 - any decoder failure is a bad upload
        raise BadImage("그림 데이터를 읽지 못했어요.") from None
    return encode(snap(CO.clear_unused(image, model)))


def snap(image: Image.Image) -> Image.Image:
    """Alpha 0 or 255; a transparent pixel carries no colour."""
    rgba = image.convert("RGBA")
    # A fresh image: no info dict, so no ICC profile, text or EXIF is re-encoded.
    out = Image.frombytes("RGBA", rgba.size, rgba.tobytes())
    px = out.load()
    painted = 0
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a >= 128:
                px[x, y] = (r, g, b, 255)
                painted += 1
            elif (r, g, b, a) != (0, 0, 0, 0):
                px[x, y] = (0, 0, 0, 0)
    if not painted:
        raise BadImage("빈 그림은 올릴 수 없어요. 한 칸 이상 그려주세요.")
    return out


def encode(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def load(data: bytes) -> Image.Image:
    """A stored layer (already normalized) as an RGBA image."""
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGBA")
