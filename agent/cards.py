"""Original on-screen graphics rendered with Pillow (1080x1920): big stats, lists, bar charts, titles."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import load_config
from .media import find_font

W, H = 1080, 1920
# Keep graphics in the upper-middle area; captions sit lower and platform UI covers the bottom.
TOP, BOTTOM = 330, 1050


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _font(size: int, black: bool = False) -> ImageFont.FreeTypeFont:
    fam = load_config().visuals.font_bold
    return ImageFont.truetype(find_font(fam, "Black" if black else "Bold"), size)


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    v = load_config().visuals
    bg = _hex(v.background)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    # subtle vertical gradient + accent glow so cards don't look flat
    for y in range(H):
        f = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(c * (1.15 - 0.35 * f)) for c in bg))
    # soft accent glow behind the graphic area
    acc = _hex(v.accent)
    glow = Image.new("RGB", (W, H), bg)
    gd = ImageDraw.Draw(glow)
    for r in range(560, 0, -16):
        mix = 0.22 * (1 - r / 560)
        gd.ellipse([W // 2 - r, 680 - r, W // 2 + r, 680 + r],
                   fill=tuple(int(b * (1 - mix) + a * mix) for b, a in zip(bg, acc)))
    img = Image.blend(img, glow, 0.5)
    return img, ImageDraw.Draw(img)


def _fit(text: str, max_w: int, start: int, black: bool = False, min_size: int = 40) -> ImageFont.FreeTypeFont:
    size = start
    while size > min_size:
        f = _font(size, black)
        if f.getlength(text) <= max_w:
            return f
        size -= 6
    return _font(min_size, black)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = (cur + " " + w).strip()
        if font.getlength(trial) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _center(d, y, text, font, fill):
    w = font.getlength(text)
    d.text(((W - w) / 2, y), text, font=font, fill=fill)


def render(visual, out: Path) -> Path:
    v = load_config().visuals
    acc, fg = _hex(v.accent), _hex(v.text)
    img, d = _canvas()
    kind = visual.kind
    if kind == "stat":
        f = _fit(visual.big_text, W - 140, 300, black=True)
        _center(d, 520, visual.big_text, f, acc)
        sub = _font(64)
        for i, line in enumerate(_wrap(visual.sub_text, sub, W - 180)[:3]):
            _center(d, 560 + f.size + i * 80, line, sub, fg)
    elif kind == "title":
        f = _font(110, black=True)
        lines = _wrap(visual.big_text.upper(), f, W - 160)[:4]
        y = 640 - len(lines) * 62
        for i, line in enumerate(lines):
            _center(d, y + i * 125, line, f, acc if i == 0 else fg)
        if visual.sub_text:
            _center(d, y + len(lines) * 125 + 30, visual.sub_text, _font(56), fg)
    elif kind == "list":
        items = visual.items[:4]
        f = _font(70)
        y = 450
        for i, item in enumerate(items):
            d.rounded_rectangle([110, y - 10, 190, y + 70], radius=18, fill=acc)
            num = _font(56, black=True)
            d.text((150 - num.getlength(str(i + 1)) / 2, y), str(i + 1), font=num, fill=(10, 10, 10))
            for j, line in enumerate(_wrap(item, f, W - 330)[:2]):
                d.text((230, y + j * 80), line, font=f, fill=fg)
            y += 190
    elif kind == "bars":
        bars = visual.bars[:5]
        maxv = max((b.value for b in bars), default=1) or 1
        if visual.sub_text:
            _center(d, TOP + 20, visual.sub_text, _fit(visual.sub_text, W - 160, 64), fg)
        n = len(bars)
        area_top, area_bot = 520, 1000
        bw = min(170, (W - 200) // max(n, 1) - 40)
        gap = (W - 200 - n * bw) / max(n - 1, 1) if n > 1 else 0
        lab_f, val_f = _font(40), _font(54, black=True)
        for i, b in enumerate(bars):
            x = 100 + i * (bw + gap) if n > 1 else (W - bw) / 2
            h = max(12, (area_bot - area_top) * b.value / maxv)
            color = acc if b.value == maxv else (fg[0] * 0.55, fg[1] * 0.55, fg[2] * 0.55)
            d.rounded_rectangle([x, area_bot - h, x + bw, area_bot], radius=14, fill=tuple(int(c) for c in color))
            val = _fmt(b.value, visual.unit)
            vf = _fit(val, bw + 40, val_f.size, black=True, min_size=28)
            d.text((x + bw / 2 - vf.getlength(val) / 2, area_bot - h - 70), val, font=vf, fill=fg)
            for j, line in enumerate(_wrap(b.label, lab_f, bw + 40)[:2]):
                d.text((x + bw / 2 - lab_f.getlength(line) / 2, area_bot + 20 + j * 48), line, font=lab_f, fill=fg)
    else:
        raise ValueError(f"cards.render cannot draw kind '{kind}'")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=95)
    return out


def _fmt(value: float, unit: str) -> str:
    unit = (unit or "").strip()
    cur = next((c for c in ("A$", "C$", "$", "£", "€", "₹") if unit.startswith(c)), "")
    rest = unit[len(cur):].strip()            # e.g. "₹ cr" -> "₹" + "cr"
    money = bool(cur) and not rest
    if value % 1:
        num = f"{value:,.2f}" if money else f"{value:,.2f}".rstrip("0").rstrip(".")
    else:
        num = f"{int(value):,}"
    if cur:
        return f"{cur}{num}" + (f" {rest}" if rest else "")
    return f"{num}{unit}" if unit in ("%", "x") else (f"{num} {unit}" if unit else num)
