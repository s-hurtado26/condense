"""Shared Condense app icon: SVG for macOS/Linux, Pillow-rendered PNG/ICO for Windows and window iconphoto."""
from __future__ import annotations

import io
import math
import struct
from typing import Sequence, Tuple

# Option D1 geometry on a 128x128 canvas (shared 1:1 between SVG and the Pillow rasterizer below):
# - Deep charcoal-slate squircle (#1e222f -> #0e1016) with a subtle #384056 hairline border
# - Spacious 2-arc crimson "C" with rounded caps (evoking acoustic waves and Condense's monogram)
# - Vertical qualitative-coding stripes (amber, violet, sky, emerald) + crisp white accent bar inside the opening
_CX, _CY = 56.0, 64.0
_ANGLE_START_DEG, _ANGLE_END_DEG = 52.0, 308.0
_ARCS: Tuple[Tuple[float, float, Tuple[int, int, int], Tuple[int, int, int]], ...] = (
    (36.0, 7.0, (244, 63, 94), (206, 20, 64)),
    (24.0, 7.0, (240, 52, 86), (188, 17, 58)),
)
# (x0, y0, x1, y1, rgb)
_PILLS: Tuple[Tuple[float, float, float, float, Tuple[int, int, int]], ...] = (
    # Coding track 1 (amber, violet)
    (78.5, 45.0, 84.1, 63.0, (245, 158, 11)),
    (78.5, 68.5, 84.1, 83.0, (167, 139, 250)),
    # Coding track 2 (sky, emerald)
    (89.5, 45.0, 95.1, 57.0, (56, 189, 248)),
    (89.5, 62.5, 95.1, 83.0, (16, 185, 129)),
    # Crisp vertical white accent bar
    (100.5, 50.0, 106.1, 78.0, (232, 234, 239)),
)


def _arc_svg_path(r: float) -> str:
    a0 = math.radians(_ANGLE_START_DEG)
    a1 = math.radians(_ANGLE_END_DEG)
    x0, y0 = _CX + r * math.cos(a0), _CY + r * math.sin(a0)
    x1, y1 = _CX + r * math.cos(a1), _CY + r * math.sin(a1)
    return f"M {x0:.2f} {y0:.2f} A {r:.2f} {r:.2f} 0 1 1 {x1:.2f} {y1:.2f}"


def _build_svg() -> str:
    arc_lines = "\n".join(
        f'  <path d="{_arc_svg_path(r)}" fill="none" stroke="url(#crimson)" stroke-width="{w:.1f}" stroke-linecap="round"/>'
        for r, w, _c0, _c1 in _ARCS
    )
    pill_lines = "\n".join(
        f'  <rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" '
        f'rx="{min(x1 - x0, y1 - y0) / 2.0:.2f}" fill="#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"/>'
        for x0, y0, x1, y1, rgb in _PILLS
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">\n'
        '  <defs>\n'
        '    <linearGradient id="bg" x1="0%" y1="0%" x2="0%" y2="100%">\n'
        '      <stop offset="0%" stop-color="#1e222f"/>\n'
        '      <stop offset="100%" stop-color="#0e1016"/>\n'
        '    </linearGradient>\n'
        '    <linearGradient id="crimson" x1="0%" y1="0%" x2="0%" y2="100%">\n'
        '      <stop offset="0%" stop-color="#f43f5e"/>\n'
        '      <stop offset="100%" stop-color="#bc113a"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        '  <rect x="2" y="2" width="124" height="124" rx="28" fill="url(#bg)" stroke="#384056" stroke-width="1.8"/>\n'
        f"{arc_lines}\n"
        f"{pill_lines}\n"
        "</svg>"
    )


ICON_SVG = _build_svg()


def render_icon_image(size: int):
    """Render the Condense icon at `size`x`size` RGBA with supersampled anti-aliasing (Pillow)."""
    from PIL import Image, ImageDraw

    sub = 4 if size <= 128 else 2
    w = size * sub
    s = w / 128.0
    im = Image.new("RGBA", (w, w), (0, 0, 0, 0))

    # Vertical charcoal-slate gradient masked to the rounded squircle
    grad = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    c0, c1 = (30, 34, 47), (14, 16, 22)
    denom = max(1, w - 1)
    for y in range(w):
        t = y / denom
        gd.line([(0, y), (w, y)], fill=(int(c0[0] + (c1[0] - c0[0]) * t),
                                        int(c0[1] + (c1[1] - c0[1]) * t),
                                        int(c0[2] + (c1[2] - c0[2]) * t), 255))
    mask = Image.new("L", (w, w), 0)
    inset = 2.0 * s
    ImageDraw.Draw(mask).rounded_rectangle([inset, inset, w - inset, w - inset], radius=28.0 * s, fill=255)
    im.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(im)
    d.rounded_rectangle([inset, inset, w - inset, w - inset], radius=28.0 * s,
                        outline=(56, 64, 86, 255), width=max(1, int(round(1.8 * s))))

    # Two concentric crimson arcs with rounded caps forming the geometric C
    cx, cy = _CX * s, _CY * s
    a_start, a_end = math.radians(_ANGLE_START_DEG), math.radians(_ANGLE_END_DEG)
    segs = 48
    for r_u, w_u, top_c, bot_c in _ARCS:
        r_out = (r_u + w_u / 2.0) * s
        r_in = (r_u - w_u / 2.0) * s
        for k in range(segs):
            ang0 = a_start + (a_end - a_start) * (k / segs)
            ang1 = a_start + (a_end - a_start) * ((k + 1) / segs)
            mid_y = min(1.0, max(0.0, (cy + r_u * s * math.sin((ang0 + ang1) / 2.0)) / w))
            col = (int(top_c[0] + (bot_c[0] - top_c[0]) * mid_y),
                   int(top_c[1] + (bot_c[1] - top_c[1]) * mid_y),
                   int(top_c[2] + (bot_c[2] - top_c[2]) * mid_y), 255)
            pts = [(cx + r_out * math.cos(ang0 + (ang1 - ang0) * (j / 4.0)),
                    cy + r_out * math.sin(ang0 + (ang1 - ang0) * (j / 4.0))) for j in range(5)]
            pts += [(cx + r_in * math.cos(ang0 + (ang1 - ang0) * (j / 4.0)),
                     cy + r_in * math.sin(ang0 + (ang1 - ang0) * (j / 4.0))) for j in range(4, -1, -1)]
            d.polygon(pts, fill=col)
        cap_r = (w_u / 2.0) * s
        for ang in (a_start, a_end):
            ex, ey = cx + r_u * s * math.cos(ang), cy + r_u * s * math.sin(ang)
            my = min(1.0, max(0.0, ey / w))
            col = (int(top_c[0] + (bot_c[0] - top_c[0]) * my),
                   int(top_c[1] + (bot_c[1] - top_c[1]) * my),
                   int(top_c[2] + (bot_c[2] - top_c[2]) * my), 255)
            d.ellipse([ex - cap_r, ey - cap_r, ex + cap_r, ey + cap_r], fill=col)

    # Vertical qualitative coding stripes + white accent bar
    for x0, y0, x1, y1, rgb in _PILLS:
        rad = min(x1 - x0, y1 - y0) * s / 2.0
        d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s], radius=rad, fill=(*rgb, 255))

    return im.resize((size, size), Image.Resampling.LANCZOS)


def render_icon_png(size: int = 64) -> bytes:
    """PNG bytes of the Condense icon (used by Windows .ico and Tk iconphoto)."""
    buf = io.BytesIO()
    render_icon_image(size).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def build_ico(sizes: Sequence[int] = (16, 32, 48, 256)) -> bytes:
    """A Windows .ico with embedded PNG images (supported since Windows Vista)."""
    images = [render_icon_png(n) for n in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for n, img in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    return header + entries + b"".join(images)
