"""Small timeline pictures for the comment report (PNG, drawn with Pillow):

- overview(): a whole session as a bar, its workshop sections as named stretches, every comment marked and numbered
  above the bar, the times at both ends;
- strip(): the same bar, thin, with one comment highlighted — under each entry, to see where it sits.

Drawn at twice the size they are shown, so they stay sharp when printed.
"""
import io
from typing import Dict, List, Optional, Sequence, Tuple

BG_TRACK = (238, 240, 243)
MARK = (31, 41, 55)
HIGHLIGHT = (37, 99, 235)
TEXT = (55, 65, 81)
GREY = (107, 114, 128)
_FONTS: Dict[int, object] = {}


def _rgb(color: str) -> Tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _tint(color: str, f: float = 0.45) -> Tuple[int, int, int]:
    """The colour laid over white at strength f: soft enough for dark text on it."""
    r, g, b = _rgb(color)
    return tuple(int(round(255 + (x - 255) * f)) for x in (r, g, b))  # type: ignore[return-value]


def _font(size: int):
    if size in _FONTS:
        return _FONTS[size]
    from PIL import ImageFont
    font = None
    for name in ("DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttc", "SegoeUI.ttf", "segoeui.ttf"):
        try:
            font = ImageFont.truetype(name, size)
            break
        except Exception:  # noqa: BLE001
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=size)  # Pillow ≥ 10.1
        except TypeError:
            font = ImageFont.load_default()
    _FONTS[size] = font
    return font


def _text_w(draw, text: str, font) -> int:
    l, _t, r, _b = draw.textbbox((0, 0), text, font=font)
    return r - l


def _hms(seconds: float) -> str:
    s = int(round(max(0.0, float(seconds))))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _bar(img, x0: int, y0: int, w: int, h: int, length: float, sections: Sequence[Dict], radius: int) -> None:
    """The track with its sections, its ends rounded (drawn apart, laid on through a rounded mask)."""
    from PIL import Image, ImageDraw
    layer = Image.new("RGB", (w + 1, h + 1), BG_TRACK)
    ld = ImageDraw.Draw(layer)
    for s in sections:
        a = int(w * max(0.0, s["start"]) / length)
        b = int(w * min(length, s["end"]) / length)
        if b > a:
            ld.rectangle((a, 0, b, h), fill=_tint(s.get("color") or "#94a3b8"))
            if a > 0:
                ld.line((a, 0, a, h), fill=(255, 255, 255), width=2)
    mask = Image.new("L", (w + 1, h + 1), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w, h), radius=radius, fill=255)
    img.paste(layer, (x0, y0), mask)


def _episodes(d, x0: int, y: int, w: int, length: float, episodes: Sequence[Tuple[float, float]], scale: int) -> None:
    """Interviews and other episodes: thin grey lines under the bar."""
    for a, b in episodes or []:
        xa = x0 + int(w * max(0.0, a) / length)
        xb = max(xa + 2 * scale, x0 + int(w * min(length, b) / length))
        d.rectangle((xa, y, xb, y + scale), fill=GREY)


def overview(length: float, sections: Sequence[Dict], marks: Sequence[Tuple[float, float, str]],
             episodes: Sequence[Tuple[float, float]] = (), width: int = 2000, scale: int = 2) -> Tuple[bytes, float]:
    """A session: its sections (named where they fit), each comment marked and labelled above, interviews as thin lines
    under it, the times at both ends. marks: (start, end, label). Returns (png, height/width)."""
    from PIL import Image, ImageDraw
    length = max(1.0, float(length))
    f_num, f_name, f_axis = _font(11 * scale), _font(10 * scale), _font(9 * scale)
    pad = 2 * scale
    x0, w = pad, width - 2 * pad
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    placed: List[Tuple[int, int, str]] = []  # (row, x, label): a second row where labels would touch
    last_end = [-10_000, -10_000]
    for a, b, label in sorted(marks, key=lambda m: m[0]):
        x = x0 + int(w * ((a + b) / 2) / length)
        half = _text_w(probe, str(label), f_num) // 2
        row = 0 if x - half > last_end[0] + 3 * scale else (1 if x - half > last_end[1] + 3 * scale else 0)
        last_end[row] = x + half
        placed.append((row, x, str(label)))
    rows = 1 + any(r == 1 for r, _x, _l in placed)
    row_h, bar_h = 13 * scale, 18 * scale
    top = rows * row_h + 7 * scale
    ep_y = top + bar_h + 3 * scale
    h = ep_y + 2 * scale + 13 * scale
    img = Image.new("RGB", (width, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    _bar(img, x0, top, w, bar_h, length, sections, radius=bar_h // 2)
    for sec in sections:  # names inside their stretch, where they fit
        a = x0 + int(w * max(0.0, sec["start"]) / length)
        b = x0 + int(w * min(length, sec["end"]) / length)
        name = sec["name"]
        while name and _text_w(d, name, f_name) > (b - a) - 8 * scale:
            name = name[:-2] + "…" if len(name) > 3 else ""
        if name:
            d.text((a + 4 * scale, top + bar_h // 2), name, font=f_name, fill=TEXT, anchor="lm")
    for a, b, _label in marks:  # a dark strip just above the bar: the sections under it stay readable
        xa = x0 + int(w * max(0.0, a) / length)
        xb = max(xa + 3 * scale, x0 + int(w * min(length, b) / length))
        d.rounded_rectangle((xa, top - 5 * scale, xb, top - 1 * scale), radius=scale, fill=MARK)
    for row, x, label in placed:
        y = top - 6 * scale - (rows - 1 - row) * row_h
        d.text((x, y), label, font=f_num, fill=TEXT, anchor="mb")
    _episodes(d, x0, ep_y, w, length, episodes, scale)
    d.text((x0, h - 1), "0:00:00", font=f_axis, fill=GREY, anchor="ld")
    d.text((x0 + w, h - 1), _hms(length), font=f_axis, fill=GREY, anchor="rd")
    return _png(img), h / width


def entry(length: float, sections: Sequence[Dict], start: float, end: float,
          episodes: Sequence[Tuple[float, float]] = (), width: int = 2000, scale: int = 2,
          codes: Sequence[Tuple[float, float, str]] = (), pictures: Sequence[float] = ()) -> Tuple[bytes, float]:
    """The same bar, thin, with one entry highlighted: where it sits in the session. With codes [(start, end, colour)]
    a thin lane of the session's codings under it, and pictures [time] small ticks above it — the rest of the timeline
    around the entry. Returns (png, height/width)."""
    from PIL import Image, ImageDraw
    length = max(1.0, float(length))
    bar_h, over = 6 * scale, 3 * scale
    code_h = 3 * scale if codes else 0
    h = bar_h + 2 * over + (3 * scale if episodes else 0) + (code_h + scale if codes else 0)
    img = Image.new("RGB", (width, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    x0, w = 2 * scale, width - 4 * scale
    _bar(img, x0, over, w, bar_h, length, sections, radius=bar_h // 2)
    if episodes:
        _episodes(d, x0, over + bar_h + over, w, length, episodes, scale)
    if codes:
        y = h - code_h
        for a, b, col in codes:
            xa = x0 + int(w * max(0.0, a) / length)
            d.rectangle((xa, y, max(xa + scale, x0 + int(w * min(length, b) / length)), y + code_h - 1), fill=_rgb(col))
    for t in pictures:
        xt = x0 + int(w * max(0.0, min(length, t)) / length)
        d.polygon([(xt - 2 * scale, 0), (xt + 2 * scale, 0), (xt, over)], fill=(245, 158, 11))
    xa = x0 + int(w * max(0.0, start) / length)
    xb = max(xa + 4 * scale, x0 + int(w * min(length, end) / length))
    # the comment: a blue frame, see-through inside (the section under it still shows)
    from PIL import Image as _I
    veil = _I.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(veil).rounded_rectangle((xa, 0, xb, bar_h + 2 * over), radius=2 * scale, fill=HIGHLIGHT + (90,),
                                           outline=HIGHLIGHT + (255,), width=max(2, scale + 1))
    img = _I.alpha_composite(img.convert("RGBA"), veil).convert("RGB")
    return _png(img), h / width
