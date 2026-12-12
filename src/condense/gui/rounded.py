"""Rounded buttons for ttk. The clam theme draws only square buttons, so each look (quiet, red, the chosen part of a
switch) is a rounded rectangle drawn here as a PNG with an alpha channel: smooth (anti-aliased) corners over any
background. ttk keeps the corners and fills the middle with the image's middle (an image element with a border).

The images are larger than the corners need: ttk fills a button wider than the image's middle by drawing that middle
again and again, and on the Mac each draw is slow. With a 2 px middle a button took dozens of draws, and redrawing
the window cost seconds (80 buttons: 299 ms; with a middle as wide as most buttons: 36 ms). Scrollbars and the slider
likewise."""
import base64
import struct
import zlib
from typing import Dict, Optional, Tuple

RADIUS = 5
SIDE = 2 * RADIUS + 4  # a small square image (the default shape)
BTN_W, BTN_H = 96, 40  # the buttons' images: most buttons fit in their middle, so ttk draws it once
SUPER = 4  # samples per pixel and direction, for the edge's coverage


def _hex(color: str) -> Tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def _coverage(x: int, y: int, box: Tuple[float, float, float, float], r: float) -> float:
    """How much of pixel (x, y) lies inside box (x0, y0, x1, y1) with corners of radius r (0 … 1). Pixels wholly
    outside or wholly inside (away from the corners) are answered at once; only the edge's are sampled."""
    x0, y0, x1, y1 = box
    if x + 1 <= x0 or x >= x1 or y + 1 <= y0 or y >= y1:
        return 0.0
    if (x >= x0 and x + 1 <= x1 and y >= y0 and y + 1 <= y1
            and ((x >= x0 + r and x + 1 <= x1 - r) or (y >= y0 + r and y + 1 <= y1 - r))):
        return 1.0
    return _coverage_sampled(x, y, box, r)


def _coverage_sampled(x: int, y: int, box: Tuple[float, float, float, float], r: float) -> float:
    x0, y0, x1, y1 = box
    inside = 0
    for sy in range(SUPER):
        for sx in range(SUPER):
            px, py = x + (sx + 0.5) / SUPER, y + (sy + 0.5) / SUPER
            if not (x0 <= px <= x1 and y0 <= py <= y1):
                continue
            cx = min(max(px, x0 + r), x1 - r)  # the nearest point of the inner rectangle
            cy = min(max(py, y0 + r), y1 - r)
            if (px - cx) ** 2 + (py - cy) ** 2 <= r * r:
                inside += 1
    return inside / (SUPER * SUPER)


def png(fill: str, alpha: float = 1.0, side: int = SIDE, radius: float = RADIUS, height: Optional[int] = None,
        box: Optional[Tuple[float, float, float, float]] = None) -> bytes:
    """A side×height PNG (square by default): a rounded rectangle (the whole image, or box) in fill, transparent
    outside it."""
    height = height or side
    box = box or (0, 0, side, height)
    rgb = _hex(fill)
    rows = []
    for y in range(height):
        row = bytearray([0])  # filter: none
        for x in range(side):
            a = int(round(255 * alpha * _coverage(x, y, box, radius)))
            row += bytes((*rgb, a))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def photo(master, fill: str, alpha: float = 1.0, **shape):
    import tkinter as tk
    return tk.PhotoImage(master=master, data=base64.b64encode(png(fill, alpha, **shape)).decode("ascii"), format="png")


# ttk fills a widget with its style's background before drawing the images: for the corners to blend into what a
# button sits on, each surface gets its own variant of the style with that background ("On171a22.Tool.TButton").
_style = None
_made = set()


def _bg_of(widget) -> Optional[str]:
    import tkinter as tk  # (here, as in photo(): the images themselves are made without Tk)
    for opt in ("bg", "background"):
        try:
            v = str(widget.cget(opt))
        except (tk.TclError, KeyError):  # noqa: BLE001
            continue
        if v.startswith("#") and len(v) == 7:
            return v.lower()
    return None


def style_for(parent, base: str) -> str:
    """The button style to use on parent: base ("Tool", "SegOn.TButton" …), on parent's background colour."""
    name = base if base.endswith(".TButton") else base + ".TButton"
    if _style is None:
        return name
    bg = _bg_of(parent)
    if bg is None:
        return name
    key = f"On{bg[1:]}.{name}"
    if key not in _made:
        _style.configure(key, background=bg)
        _style.map(key, background=[("disabled", bg), ("pressed", bg), ("active", bg), ("!active", bg)])
        _made.add(key)
    return key


def base_style(style: str) -> str:
    """"On171a22.SegOn.TButton" → "SegOn.TButton"."""
    return style.split(".", 1)[1] if style.startswith("On") and style.count(".") >= 2 else style


# Scrollbars: a 6 px thumb in a faint 6 px track (the same on every system — the Mac's own were thick), 2 px of
# room on each side. Like the buttons, each surface gets its own variant with its background behind the margins.
SB_W, SB_LEN, SB_R = 10, 240, 3  # (long: a thumb or track fits in the image's middle, drawn once)
SB_MIN = 16  # the length a thumb asks for at least (the image's own length before)
_sb_made = set()


def install_scrollbars(style, master, theme: Dict[str, str]) -> Optional[Dict]:
    try:
        imgs = {}
        for orient in ("Vertical", "Horizontal"):
            if orient == "Vertical":
                shape = dict(side=SB_W, height=SB_LEN, box=(2, 0, SB_W - 2, SB_LEN), radius=SB_R)
                border, size = (0, SB_R + 1), dict(width=SB_W, height=SB_MIN)
            else:
                shape = dict(side=SB_LEN, height=SB_W, box=(0, 2, SB_LEN, SB_W - 2), radius=SB_R)
                border, size = (SB_R + 1, 0), dict(width=SB_MIN, height=SB_W)
            track = photo(master, "#1a1e29", **shape)
            thumb = photo(master, "#3a4157", **shape)
            hover = photo(master, "#5a6380", **shape)
            pressed = photo(master, "#6b7491", **shape)
            style.element_create(f"Thin.{orient}.Scrollbar.trough", "image", track, border=border,
                                 sticky="ns" if orient == "Vertical" else "ew", **size)
            style.element_create(f"Thin.{orient}.Scrollbar.thumb", "image", thumb, ("pressed", pressed), ("active", hover),
                                 border=border, sticky="nswe", **size)
            style.layout(f"{orient}.TScrollbar", [(f"Thin.{orient}.Scrollbar.trough", {"sticky": "nswe", "children": [
                (f"Thin.{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
            imgs[orient] = (track, thumb, hover, pressed)
        return imgs
    except Exception:  # noqa: BLE001 — Tk's own scrollbars then
        return None


def surface_style(parent, base: str) -> str:
    """Any style that draws on what is behind it (the thin slider: "Horizontal.TScale"), on parent's colour."""
    if _style is None:
        return base
    bg = _bg_of(parent)
    if bg is None:
        return base
    key = f"On{bg[1:]}.{base}"
    if key not in _sb_made:
        _style.configure(key, background=bg)
        _sb_made.add(key)
    return key


def scrollbar_style(parent, orient: str) -> str:
    """The scrollbar style for parent's surface ("Vertical" / "Horizontal")."""
    name = f"{orient}.TScrollbar"
    if _style is None:
        return name
    bg = _bg_of(parent)
    if bg is None:
        return name
    key = f"On{bg[1:]}.{name}"
    if key not in _sb_made:
        _style.configure(key, background=bg, troughcolor=bg)
        # the margins beside the thumb stay the surface's colour when the mouse is on it (only the thumb lightens)
        _style.map(key, background=[("pressed", bg), ("active", bg), ("!active", bg)])
        _sb_made.add(key)
    return key


KNOB = 12  # the slider's round knob; its line is 3 px


def install_scale(style, master, theme: Dict[str, str]) -> Optional[Dict]:
    """A slider as a thin line with a small round knob (ttk's Horizontal.TScale)."""
    T = theme
    try:
        # the line: rounded ends and a middle that ttk stretches (the image must be wider than its two ends)
        line = photo(master, "#4a5165", side=240, height=KNOB, box=(0, KNOB / 2 - 1.5, 240, KNOB / 2 + 1.5), radius=1.5)
        knob = photo(master, "#c8ccd6", side=KNOB, height=KNOB, radius=KNOB / 2)
        knob_on = photo(master, "#ffffff", side=KNOB, height=KNOB, radius=KNOB / 2)
        style.element_create("Thin.Horizontal.Scale.trough", "image", line, border=(4, 0), sticky="ew", width=KNOB + 8,
                             height=KNOB)
        style.element_create("Thin.Horizontal.Scale.slider", "image", knob, ("pressed", knob_on), ("active", knob_on))
        style.layout("Horizontal.TScale", [("Thin.Horizontal.Scale.trough", {"sticky": "nswe", "children": [
            ("Thin.Horizontal.Scale.slider", {"side": "left", "sticky": ""})]})])
        return {"line": line, "knob": knob, "knob_on": knob_on}
    except Exception:  # noqa: BLE001 — Tk's own slider then
        return None


def install(style, master, theme: Dict[str, str]) -> Optional[Dict]:
    """Rounded backgrounds for the button styles. Returns the images (keep them: Tk forgets an image nobody holds), or
    None where images can't be made (then the buttons stay square, as before)."""
    T = theme
    try:
        made: Dict[Tuple[str, float], object] = {}

        def btn(fill: str, alpha: float = 1.0):
            if (fill, alpha) not in made:  # (one image per look: the same colour is used by several styles)
                made[(fill, alpha)] = photo(master, fill, alpha, side=BTN_W, height=BTN_H)
            return made[(fill, alpha)]

        clear = btn(T["bg_soft"], 0.0)
        looks = {  # style: (normal, hover, pressed, disabled)
            "Tool": (btn(T["bg_soft"]), btn(T["bg_soft_hover"]), btn(T["bg_selected"]), btn(T["bg_soft"], 0.55)),
            "Primary": (btn(T["accent"]), btn(T["accent_hover"]), btn(T["accent_hover"]), btn(T["bg_card"])),
            # a switch: the parts are plain text, the chosen one sits in a pill
            "Seg": (clear, btn(T["bg_soft"]), btn(T["bg_soft_hover"]), clear),
            "SegOn": (btn(T["bg_selected"]),) * 4,
        }
        looks["Play"] = looks["Check"] = looks["CheckOn"] = looks["Tool"]
        for name, (normal, hover, pressed, disabled) in looks.items():
            element = f"Round{name}.background"
            style.element_create(element, "image", normal, ("disabled", disabled), ("pressed", pressed), ("active", hover),
                                 border=RADIUS + 1, padding=0, sticky="nsew", width=SIDE, height=SIDE)  # (the size asked
            # for stays the small image's: a large image would make every button as tall as the image)
            style.layout(f"{name}.TButton", [(element, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        global _style
        _style = style
        return {"looks": looks, "clear": clear}
    except Exception:  # noqa: BLE001 — no images (an old Tk, a test's stand-in): square buttons
        return None
