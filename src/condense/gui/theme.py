"""Colours, fonts, markers and other GUI constants."""
import sys
from pathlib import Path

from condense.core.markers import DEFAULT_MARKERS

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
}

LIGHT_THEME = {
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
}

THEMES = {"dark": DARK_THEME, "light": LIGHT_THEME}

SPEAKER_COLORS_DARK = ["#a78bfa", "#38bdf8", "#f472b6", "#34d399", "#fbbf24", "#60a5fa", "#fb7185", "#a3e635"]
SPEAKER_COLORS_LIGHT = ["#6d28d9", "#0369a1", "#be185d", "#047857", "#b45309", "#1d4ed8", "#be123c", "#4d7c0f"]

# Mutated in-place by apply_theme() so modules that imported THEME / SPEAKER_COLORS stay in sync
THEME = dict(DARK_THEME)
SPEAKER_COLORS = list(SPEAKER_COLORS_DARK)
_CURRENT_THEME = "dark"


def apply_theme(name: str) -> str:
    """Switch the active palette in-place ('dark' or 'light') and return the normalized theme name."""
    global _CURRENT_THEME
    key = "light" if str(name or "").strip().lower() == "light" else "dark"
    THEME.clear()
    THEME.update(THEMES[key])
    SPEAKER_COLORS[:] = SPEAKER_COLORS_LIGHT if key == "light" else SPEAKER_COLORS_DARK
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
