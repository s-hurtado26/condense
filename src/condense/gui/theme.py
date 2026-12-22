"""Colours, fonts, markers and other GUI constants."""
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from condense.core.markers import DEFAULT_MARKERS

# Shared semantic highlight tokens for dark vs. light reading surfaces
_DARK_HIGHLIGHTS = {
    "sel_bg": "#3b4a63",
    "edit_seg_bg": "#1c2a40",
    "playing_bg": "#1d3a2e",
    "current_bg": "#3b4a63",
    "found_bg": "#5c4a12",
    "multisel_bg": "#3a2f5c",
    "conf_med": "#f5c56b",
    "conf_low": "#fb923c",
    "conf_poor": "#f87171",
    "marker_fg": "#8fb3ff",
    "note_fg": "#c4b5fd",
    "cut_fg": "#5b6475",
}

_LIGHT_HIGHLIGHTS = {
    "sel_bg": "#bfdbfe",
    "edit_seg_bg": "#dbeafe",
    "playing_bg": "#d1fae5",
    "current_bg": "#bfdbfe",
    "found_bg": "#fde68a",
    "multisel_bg": "#e9d5ff",
    "conf_med": "#a16207",
    "conf_low": "#c2410c",
    "conf_poor": "#b91c1c",
    "marker_fg": "#1d4ed8",
    "note_fg": "#6d28d9",
    "cut_fg": "#9ca3af",
}

DARK_THEME = {
    "bg_root": "#0f1117",
    "bg_panel": "#171a22",
    "bg_card": "#1e222c",
    "bg_input": "#11141b",
    "bg_text": "#0b0d13",        # transcript reading & coding margin surface
    "bg_console": "#0a0c10",     # console & setup log background
    "fg_primary": "#e8eaef",
    "fg_secondary": "#9aa3b2",
    "fg_dim": "#6b7280",
    "accent": "#e11d48",
    "accent_hover": "#be123c",
    "ok": "#10b981",
    "warn": "#f59e0b",
    "err": "#ef4444",
    "border": "#2a3040",
    "bg_soft": "#262b38",        # quiet buttons: a soft fill, no outline
    "bg_soft_hover": "#30364a",
    "bg_selected": "#3a4157",    # the chosen part of a switch (Code | Edit, timeline zoom)
    **_DARK_HIGHLIGHTS,
}

DUSK_THEME = {
    "bg_root": "#1c212b",
    "bg_panel": "#232936",
    "bg_card": "#2b3242",
    "bg_input": "#1a202a",
    "bg_text": "#181d26",
    "bg_console": "#151a22",
    "fg_primary": "#e5e9f0",
    "fg_secondary": "#9aa7bd",
    "fg_dim": "#728099",
    "accent": "#e05a6d",
    "accent_hover": "#c44557",
    "ok": "#34d399",
    "warn": "#ebcb8b",
    "err": "#f87171",
    "border": "#364054",
    "bg_soft": "#323b4d",
    "bg_soft_hover": "#3c475c",
    "bg_selected": "#47556e",
    **_DARK_HIGHLIGHTS,
}

OCEAN_THEME = {
    "bg_root": "#0c1820",
    "bg_panel": "#11212c",
    "bg_card": "#172c3a",
    "bg_input": "#0d1a23",
    "bg_text": "#09131a",
    "bg_console": "#081016",
    "fg_primary": "#e3f1f5",
    "fg_secondary": "#8fb2c2",
    "fg_dim": "#5f8294",
    "accent": "#0d9488",
    "accent_hover": "#0f766e",
    "ok": "#2dd4bf",
    "warn": "#f59e0b",
    "err": "#f87171",
    "border": "#223e50",
    "bg_soft": "#1b3344",
    "bg_soft_hover": "#234257",
    "bg_selected": "#2b526b",
    **_DARK_HIGHLIGHTS,
    "sel_bg": "#1e4b5e",
    "edit_seg_bg": "#143445",
    "playing_bg": "#123d3b",
    "current_bg": "#1e4b5e",
}

STANDARD_LIGHT_THEME = {
    "bg_root": "#e9ecf0",
    "bg_panel": "#f3f5f8",
    "bg_card": "#ffffff",
    "bg_input": "#ffffff",
    "bg_text": "#ffffff",
    "bg_console": "#f1f3f6",
    "fg_primary": "#111827",
    "fg_secondary": "#4b5563",
    "fg_dim": "#6b7280",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "ok": "#059669",
    "warn": "#d97706",
    "err": "#dc2626",
    "border": "#d1d5db",
    "bg_soft": "#e5e7eb",
    "bg_soft_hover": "#d6dae0",
    "bg_selected": "#334155",
    **_LIGHT_HIGHLIGHTS,
}

PAPER_THEME = {
    "bg_root": "#eceae3",
    "bg_panel": "#f4f2ec",
    "bg_card": "#ffffff",
    "bg_input": "#fbfaf7",
    "bg_text": "#faf9f5",        # warm paper surface for long transcript review
    "bg_console": "#f1efe8",
    "fg_primary": "#1a1d26",
    "fg_secondary": "#4b5563",
    "fg_dim": "#6b7280",
    "accent": "#d41942",
    "accent_hover": "#b01235",
    "ok": "#059669",
    "warn": "#d97706",
    "err": "#dc2626",
    "border": "#d6d3cb",
    "bg_soft": "#e5e3dc",
    "bg_soft_hover": "#d7d4cb",
    "bg_selected": "#3a4157",    # dark pill with crisp white text for active switches
    **_LIGHT_HIGHLIGHTS,
}

SEPIA_THEME = {
    "bg_root": "#e5dcc8",
    "bg_panel": "#efe7d6",
    "bg_card": "#f8f3e8",
    "bg_input": "#fbf7ee",
    "bg_text": "#fbf7ee",
    "bg_console": "#ebe2cf",
    "fg_primary": "#2c241b",
    "fg_secondary": "#6b5c49",
    "fg_dim": "#85745e",
    "accent": "#b83b2e",
    "accent_hover": "#982e23",
    "ok": "#2f7d57",
    "warn": "#b45309",
    "err": "#b91c1c",
    "border": "#d4c7ae",
    "bg_soft": "#e4dac6",
    "bg_soft_hover": "#d6cab2",
    "bg_selected": "#4a3d2f",
    **_LIGHT_HIGHLIGHTS,
    "edit_seg_bg": "#efe1c3",
    "playing_bg": "#d8eadb",
    "current_bg": "#e7d5b1",
}

SAGE_THEME = {
    "bg_root": "#e3ebe6",
    "bg_panel": "#eef4f0",
    "bg_card": "#ffffff",
    "bg_input": "#f7fbf8",
    "bg_text": "#f7fbf8",
    "bg_console": "#e9f0ec",
    "fg_primary": "#18241e",
    "fg_secondary": "#4b6156",
    "fg_dim": "#687f73",
    "accent": "#0f766e",
    "accent_hover": "#115e59",
    "ok": "#15803d",
    "warn": "#b45309",
    "err": "#dc2626",
    "border": "#c9d8cf",
    "bg_soft": "#dce6e0",
    "bg_soft_hover": "#cddbd3",
    "bg_selected": "#28443a",
    **_LIGHT_HIGHLIGHTS,
    "edit_seg_bg": "#d7efe6",
    "playing_bg": "#ccebd9",
    "current_bg": "#c7e6dc",
}

# Backwards-compatible alias ("light" saved before multiple light themes maps to "paper")
LIGHT_THEME = PAPER_THEME

# Ordered metadata: (key, menu label, is_light)
THEME_META: List[Tuple[str, str, bool]] = [
    ("dark", "Dark (Default)", False),
    ("dusk", "Dusk (Soft Dark)", False),
    ("ocean", "Ocean (Dark Teal)", False),
    ("standard_light", "Standard Light", True),
    ("paper", "Paper (Warm Light)", True),
    ("sepia", "Sepia (Study)", True),
    ("sage", "Sage (Calm Light)", True),
]

THEMES: Dict[str, Dict[str, str]] = {
    "dark": DARK_THEME,
    "dusk": DUSK_THEME,
    "ocean": OCEAN_THEME,
    "standard_light": STANDARD_LIGHT_THEME,
    "paper": PAPER_THEME,
    "sepia": SEPIA_THEME,
    "sage": SAGE_THEME,
}
_THEME_ALIASES = {"light": "paper"}
_LIGHT_KEYS = {k for k, _lbl, is_l in THEME_META if is_l}

SPEAKER_COLORS_DARK = ["#a78bfa", "#38bdf8", "#f472b6", "#34d399", "#fbbf24", "#60a5fa", "#fb7185", "#a3e635"]
SPEAKER_COLORS_LIGHT = ["#6d28d9", "#0369a1", "#be185d", "#047857", "#b45309", "#1d4ed8", "#be123c", "#4d7c0f"]

# Mutated in-place by apply_theme() so modules that imported THEME / SPEAKER_COLORS stay in sync
THEME = dict(DARK_THEME)
SPEAKER_COLORS = list(SPEAKER_COLORS_DARK)
_CURRENT_THEME = "dark"


def theme_label(name: str) -> str:
    key = normalize_theme_name(name)
    return next((lbl for k, lbl, _l in THEME_META if k == key), "Dark (Default)")


def normalize_theme_name(name: str) -> str:
    raw = str(name or "").strip().lower()
    raw = _THEME_ALIASES.get(raw, raw)
    return raw if raw in THEMES else "dark"


def apply_theme(name: str) -> str:
    """Switch the active palette in-place and return its normalized key."""
    global _CURRENT_THEME
    key = normalize_theme_name(name)
    THEME.clear()
    THEME.update(THEMES[key])
    SPEAKER_COLORS[:] = SPEAKER_COLORS_LIGHT if key in _LIGHT_KEYS else SPEAKER_COLORS_DARK
    _CURRENT_THEME = key
    return key


def current_theme_name() -> str:
    return _CURRENT_THEME


# Fonts follow the real OS (missing families fall back to Tk's default, which is not monospaced on Linux)
if sys.platform == "darwin":
    FONT_UI, FONT_MONO = "Helvetica Neue", "Menlo"
elif sys.platform.startswith("win"):
    FONT_UI, FONT_MONO = "Segoe UI", "Consolas"
else:
    FONT_UI, FONT_MONO = "DejaVu Sans", "DejaVu Sans Mono"  # installed on Ubuntu/Debian/Fedora by default
# name -> (family, base size, weight). Every widget uses these named fonts, so View > Larger/Smaller Text
# (⌘+ / ⌘− / ⌘0) resizes the whole window live.
FONT_SPECS = {
    "body": (FONT_UI, 10, "normal"),
    "body_bold": (FONT_UI, 10, "bold"),
    "small": (FONT_UI, 9, "normal"),
    "small_bold": (FONT_UI, 9, "bold"),
    "title": (FONT_UI, 13, "bold"),
    "section": (FONT_UI, 9, "bold"),
    "mono": (FONT_MONO, 10, "normal"),
    "mono_small": (FONT_MONO, 9, "normal"),
    "mono_small_bold": (FONT_MONO, 9, "bold"),
    "transcript": (FONT_UI, 12, "normal"),
    "marker": (FONT_UI, 12, "normal"),
}
FONT_SLANTS = {"marker": "italic"}

# Default transcription markers: (menu label, text, Ctrl+Shift key). {t} = current playback time.
MARKERS = list(DEFAULT_MARKERS)

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".ts", ".m4v", ".mts"}
MEDIA_FILETYPES = [("Video Files", "*.mp4 *.mkv *.mov *.webm *.avi *.flv *.ts *.m4v *.mts"), ("All Files", "*.*")]

WHISPER_LANGUAGES = [
    "auto (Auto-Detect)", "de (German)", "en (English)", "fr (French)", "es (Spanish)", "it (Italian)",
    "nl (Dutch)", "pt (Portuguese)", "pl (Polish)", "tr (Turkish)", "ru (Russian)", "uk (Ukrainian)",
    "ar (Arabic)", "zh (Chinese)", "ja (Japanese)", "ko (Korean)", "sv (Swedish)", "da (Danish)",
]
