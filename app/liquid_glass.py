"""Liquid-glass drawing primitives for the Codex UNLOCK GUI (Pillow)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 920, 700
STATUS_BOX = (24, 104, W - 24, 262)
LOG_BOX = (24, 438, W - 24, H - 24)
LOG_INNER_X = 44
LOG_INNER_Y = 478
LOG_INNER_W = W - 88
LOG_INNER_H = LOG_BOX[3] - 16 - LOG_INNER_Y

_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_FONTS_BOLD = ("msyhbd.ttc", "Dengb.ttf", "segoeuib.ttf", "arialbd.ttf")
_FONTS_REG = ("msyh.ttc", "Deng.ttf", "segoeui.ttf", "arial.ttf")

_BTN = {
    "mint": {
        "top": (86, 245, 200), "bottom": (14, 150, 130),
        "glow": (52, 245, 197), "text": (3, 24, 22), "border": (220, 255, 245),
    },
    "rose": {
        "top": (255, 130, 162), "bottom": (178, 42, 96),
        "glow": (255, 95, 162), "text": (255, 246, 250), "border": (255, 225, 235),
    },
    "indigo": {
        "top": (132, 122, 255), "bottom": (66, 54, 180),
        "glow": (130, 110, 255), "text": (245, 245, 255), "border": (225, 220, 255),
    },
    "violet": {
        "top": (180, 140, 255), "bottom": (100, 70, 205),
        "glow": (167, 139, 250), "text": (250, 245, 255), "border": (232, 224, 255),
    },
    "ghost": {
        "top": (255, 255, 255), "bottom": (255, 255, 255),
        "glow": (150, 190, 255), "text": (225, 235, 255), "border": (255, 255, 255),
    },
}


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False):
    for name in (_FONTS_BOLD if bold else _FONTS_REG):
        path = _FONT_DIR / name
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fit_text(draw, text: str, fnt, max_width: float) -> str:
    if draw.textlength(text, font=fnt) <= max_width:
        return text
    ell = "…"
    while text and draw.textlength(text + ell, font=fnt) > max_width:
        text = text[:-1]
    return text + ell


def make_backdrop() -> Image.Image:
    base = Image.new("RGBA", (W, H), (5, 9, 22, 255))
    d = ImageDraw.Draw(base)
    top, bottom = (5, 9, 22), (9, 18, 48)
    for y in range(H):
        t = y / max(1, H - 1)
        d.line([(0, y), (W, y)], fill=(*_lerp(top, bottom, t), 255))

    blobs = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    db = ImageDraw.Draw(blobs)
    for cx, cy, r, col in (
        (120, 92, 330, (40, 200, 255, 150)),
        (820, 80, 310, (140, 90, 255, 140)),
        (710, 630, 370, (255, 84, 170, 110)),
        (150, 640, 300, (45, 240, 200, 105)),
    ):
        db.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    blobs = blobs.filter(ImageFilter.GaussianBlur(95))
    base.alpha_composite(blobs)

    accents = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    da = ImageDraw.Draw(accents)
    da.ellipse([520, 360, 800, 540], fill=(90, 160, 255, 50))
    da.ellipse([40, 250, 360, 470], fill=(255, 120, 220, 40))
    accents = accents.filter(ImageFilter.GaussianBlur(70))
    base.alpha_composite(accents)
    return base


def draw_glass_panel(img: Image.Image, box, radius: int = 28) -> Image.Image:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0

    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [x0, y0 + 10, x1, y1 + 10], radius=radius, fill=(0, 0, 0, 130)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    img.alpha_composite(shadow)

    body = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle(box, radius=radius, fill=(255, 255, 255, 16))
    img.alpha_composite(body)

    sheen = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sheen)
    for yy in range(h):
        t = yy / max(1, h - 1)
        alpha = int(30 * (1 - t) ** 1.6)
        ds.line([(0, yy), (w, yy)], fill=(255, 255, 255, alpha))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    sheen.putalpha(Image.composite(sheen.getchannel("A"), Image.new("L", (w, h), 0), mask))
    img.alpha_composite(sheen, dest=(x0, y0))

    border = Image.new("RGBA", img.size, (0, 0, 0, 0))
    bdr = ImageDraw.Draw(border)
    bdr.rounded_rectangle(box, radius=radius, outline=(255, 255, 255, 58), width=1)
    bdr.line([(x0 + radius, y0 + 1), (x1 - radius, y0 + 1)], fill=(255, 255, 255, 95), width=1)
    img.alpha_composite(border)
    return img


def glow_text(img: Image.Image, xy, text, fnt, fill, glow, blur: int = 12) -> Image.Image:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=fnt, fill=glow)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(layer)
    ImageDraw.Draw(img).text(xy, text, font=fnt, fill=fill)
    return img


def render_screen(backdrop: Image.Image, st: dict) -> Image.Image:
    img = backdrop.copy()
    img = draw_glass_panel(img, STATUS_BOX)
    img = draw_glass_panel(img, LOG_BOX)

    inset = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(inset).rounded_rectangle(
        [LOG_INNER_X - 6, LOG_INNER_Y - 8,
         LOG_INNER_X + LOG_INNER_W + 6, LOG_INNER_Y + LOG_INNER_H + 6],
        radius=16, fill=(4, 8, 22, 85), outline=(255, 255, 255, 28), width=1,
    )
    img.alpha_composite(inset)

    f_title = font(32, True)
    f_sub = font(12)
    f_status = font(44, True)
    f_label = font(11)
    f_val = font(12)
    f_log = font(12, True)
    f_small = font(10)

    img = glow_text(
        img, (30, 16), "Codex UNLOCK", f_title,
        (246, 250, 255, 255), (62, 232, 255, 120), 12,
    )
    d = ImageDraw.Draw(img)
    d.text(
        (32, 66), "本地提示层 · 一键启停 · Liquid Glass",
        font=f_sub, fill=(160, 180, 220, 235),
    )
    ver = "LIQUID GLASS · UNLOCK"
    d.text(
        (W - 30 - d.textlength(ver, font=f_small), 30), ver,
        font=f_small, fill=(150, 170, 210, 210),
    )

    on = bool(st.get("state"))
    if on:
        img = glow_text(
            img, (52, 130), "已开启", f_status,
            (150, 255, 225, 255), (52, 245, 197, 150), 16,
        )
    else:
        img = glow_text(
            img, (52, 130), "已关闭", f_status,
            (255, 160, 182, 255), (255, 95, 162, 130), 16,
        )
    d = ImageDraw.Draw(img)

    lay = st.get("layers", {}) or {}
    on_count = sum(1 for v in lay.values() if v)
    rows = [
        ("通道", f'{st.get("provider", "openai")}  ·  {st.get("base_url", "") or "—"}', (226, 236, 255, 245)),
        ("配置目录", st.get("home", ""), (226, 236, 255, 245)),
        ("注入层", None, None),
        ("安装时间", st.get("installed_at", "") or "—", (226, 236, 255, 245)),
    ]
    xl, xv, y = 300, 392, 120
    for label_text, value_text, color in rows:
        d.text((xl, y), label_text, font=f_label, fill=(150, 165, 200, 230))
        if value_text is not None:
            value = fit_text(d, value_text, f_val, W - 46 - xv)
            d.text((xv, y), value, font=f_val, fill=color)
        else:
            count_color = (150, 255, 225, 245) if on_count == 4 else (255, 205, 150, 245)
            d.text((xv, y), f"{on_count}/4", font=f_val, fill=count_color)
            cx = xv + 64
            for name, flag in lay.items():
                dot = (90, 245, 195, 255) if flag else (118, 132, 164, 220)
                d.ellipse([cx, y + 7, cx + 6, y + 13], fill=dot)
                d.text((cx + 11, y), name, font=f_val, fill=(200, 215, 240, 230))
                cx += 11 + d.textlength(name, font=f_val) + 14
        y += 30

    d.text(
        (96, 281), "切换后自动重启 Codex 应用（让新配置立即生效）",
        font=f_val, fill=(195, 208, 238, 235),
    )
    d.text((46, 452), "运行日志", font=f_log, fill=(200, 215, 245, 235))
    hint = "hover · press · glass"
    d.text(
        (W - 46 - d.textlength(hint, font=f_small), 454), hint,
        font=f_small, fill=(130, 150, 190, 200),
    )
    return img


def render_button(
    text: str, w: int, h: int, style: str,
    level: float = 0.0, pressed: bool = False, font_size: int = 15,
) -> Image.Image:
    st = _BTN[style]
    S = 12
    rad = max(6, min(18, (h - 2) // 2))
    img = Image.new("RGBA", (w + 2 * S, h + 2 * S), (0, 0, 0, 0))
    off = 2 if pressed else 0

    # hover / press glow
    ga = int((30 + 70 * level) if not pressed else 95)
    if style == "ghost":
        ga = int(40 * level) if not pressed else 55
    if ga > 0:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle(
            [S, S + 2, S + w, S + h + 2], radius=rad, fill=(*st["glow"], ga)
        )
        glow = glow.filter(ImageFilter.GaussianBlur(12))
        img.alpha_composite(glow)

    # drop shadow
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [S, S + 7, S + w, S + h + 7], radius=rad, fill=(0, 0, 0, 120)
    )
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    img.alpha_composite(sh)

    # body
    if style == "ghost":
        alpha = int(22 + 26 * level)
        if pressed:
            alpha = int(18 + 20 * level)
        body = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(body).rounded_rectangle(
            [0, 0, w - 1, h - 1], radius=rad, fill=(255, 255, 255, alpha)
        )
        img.alpha_composite(body, dest=(S, S + off))
    else:
        top, bottom = st["top"], st["bottom"]
        if pressed:
            top = tuple(int(c * 0.78) for c in top)
            bottom = tuple(int(c * 0.68) for c in bottom)
        else:
            top = tuple(int(c + (255 - c) * 0.10 * level) for c in top)
            bottom = tuple(int(c + (255 - c) * 0.06 * level) for c in bottom)
        grad = Image.new("RGBA", (w, h))
        dg = ImageDraw.Draw(grad)
        for yy in range(h):
            t = yy / max(1, h - 1)
            dg.line([(0, yy), (w, yy)], fill=(*_lerp(top, bottom, t), 255))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=rad, fill=255)
        grad.putalpha(mask)
        img.alpha_composite(grad, dest=(S, S + off))

    # borders / highlight
    d = ImageDraw.Draw(img)
    ba = int(70 + 80 * level) if style != "ghost" else int(50 + 60 * level)
    d.rounded_rectangle(
        [S, S + off, S + w - 1, S + off + h - 1], radius=rad,
        outline=(*st["border"], ba), width=1,
    )
    d.line(
        [(S + 22, S + off + 2), (S + w - 22, S + off + 2)],
        fill=(255, 255, 255, int(60 + 90 * level)), width=1,
    )
    if pressed:
        d.line(
            [(S + 24, S + off + 4), (S + w - 24, S + off + 4)],
            fill=(0, 0, 0, 70), width=1,
        )

    # label
    f = font(font_size, True)
    bbox = d.textbbox((0, 0), text, font=f)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = S + (w - tw) / 2 - bbox[0]
    ty = S + off + (h - th) / 2 - bbox[1] + (1 if pressed else 0)
    fill = (230, 240, 255, 240) if style == "ghost" else (*st["text"], 255)
    d.text((tx, ty), text, font=f, fill=fill)
    return img


def render_switch(t: float, w: int = 54, h: int = 30) -> Image.Image:
    S = 8
    img = Image.new("RGBA", (w + 2 * S, h + 2 * S), (0, 0, 0, 0))
    bg = _lerp((70, 80, 112), (36, 220, 180), t)
    if t > 0:
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle(
            [S, S + 2, S + w, S + h + 2], radius=h // 2,
            fill=(52, 245, 197, int(70 * t)),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(8))
        img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([S, S + 4, S + w, S + h + 4], radius=h // 2, fill=(0, 0, 0, 100))
    d.rounded_rectangle(
        [S, S, S + w, S + h], radius=h // 2,
        fill=(*bg, 235), outline=(255, 255, 255, 90), width=1,
    )
    kd = h - 8
    kx = S + 4 + int((w - kd - 8) * t)
    ky = S + 4
    d.ellipse([kx, ky, kx + kd, ky + kd], fill=(250, 252, 255, 250))
    d.ellipse([kx + 4, ky + 4, kx + 12, ky + 12], fill=(255, 255, 255, 255))
    return img


def make_sheen(size: int = 420) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([size * 0.12, size * 0.12, size * 0.88, size * 0.88], fill=(160, 220, 255, 20))
    d.ellipse([size * 0.32, size * 0.32, size * 0.68, size * 0.68], fill=(255, 255, 255, 26))
    return img.filter(ImageFilter.GaussianBlur(58))


def make_icon(size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / max(1, size - 1)
        d.line([(0, y), (size, y)], fill=(*_lerp((80, 240, 210), (120, 90, 250), t), 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=16, fill=255)
    grad.putalpha(mask)
    img.alpha_composite(grad)
    d = ImageDraw.Draw(img)
    f = font(int(size * 0.52), True)
    bbox = d.textbbox((0, 0), "U", font=f)
    tx = (size - (bbox[2] - bbox[0])) / 2 - bbox[0]
    ty = (size - (bbox[3] - bbox[1])) / 2 - bbox[1]
    d.text((tx, ty), "U", font=f, fill=(5, 18, 30, 255))
    return img


def region_hex(img: Image.Image, box) -> str:
    c = img.crop(box).convert("RGB").resize((1, 1)).getpixel((0, 0))
    return "#%02x%02x%02x" % c
