"""Themed in-window menu bar for Linux and Windows (backed by PopupMenu).

On macOS, Tk's native menu bar renders in the system bar at the top of the screen, so Condense keeps
`tk.Menu` there. On Linux (X11 / XWayland) and Windows, Tk draws `tk.Menu` with a dated Motif/Win95
renderer that ignores Condense's theme and flickers on hover under GNOME XWayland. MenuBar replaces
it with a flat, theme-aware bar using Condense's PopupMenu dropdowns.
"""
from __future__ import annotations

from typing import List, Optional, Tuple
import tkinter as tk

from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME


class MenuBar(tk.Frame):
    """Flat, theme-aware top menu bar implementing `add_cascade(label=..., menu=...)`."""

    def __init__(self, app):
        T = THEME
        super().__init__(app, bg=T["bg_root"], bd=0, highlightthickness=0)
        self.app = app
        self._row = tk.Frame(self, bg=T["bg_root"], padx=6, pady=0, bd=0, highlightthickness=0)
        self._row.pack(fill=tk.X, side=tk.TOP)
        self._line = tk.Frame(self, bg=T["border"], height=1)
        self._line.pack(fill=tk.X, side=tk.BOTTOM)
        self._entries: List[Tuple[str, tk.Label, PopupMenu]] = []
        self._open_idx: Optional[int] = None
        self._hover_idx: Optional[int] = None

    def labels(self) -> List[str]:
        return [label for label, _btn, _menu in self._entries]

    def add_cascade(self, label: str = "", menu: Optional[PopupMenu] = None, **_):
        if menu is None:
            return
        T = THEME
        idx = len(self._entries)
        btn = tk.Label(
            self._row,
            text=label,
            bg=T["bg_root"],
            fg=T["fg_secondary"],
            font=self.app.f["small"],
            padx=9,
            pady=4,
            cursor="hand2",
            bd=0,
            highlightthickness=0,
        )
        btn.pack(side=tk.LEFT)
        btn.bind("<Enter>", lambda _e, i=idx: self._on_enter(i))
        btn.bind("<Leave>", lambda _e, i=idx: self._on_leave(i))
        btn.bind("<ButtonPress-1>", lambda _e, i=idx: self._on_click(i))
        menu._bar_hover = self._on_popup_motion
        menu._bar_press = self._on_popup_press
        menu._bar_step = self._step_menu
        menu._on_close_cb = lambda i=idx: self._on_popup_closed(i)
        self._entries.append((label, btn, menu))

    def _style_button(self, idx: int, active: bool):
        T = THEME
        _label, btn, _menu = self._entries[idx]
        try:
            btn.configure(
                bg=T["bg_soft_hover"] if active else T["bg_root"],
                fg=T["fg_primary"] if active else T["fg_secondary"],
            )
        except tk.TclError:
            pass

    def _index_at(self, x_root: int, y_root: int) -> Optional[int]:
        for idx, (_label, btn, _menu) in enumerate(self._entries):
            try:
                bx, by = btn.winfo_rootx(), btn.winfo_rooty()
                if bx <= x_root < bx + btn.winfo_width() and by <= y_root < by + btn.winfo_height():
                    return idx
            except tk.TclError:
                continue
        return None

    def _on_enter(self, idx: int):
        self._hover_idx = idx
        if self._open_idx is not None:
            if self._open_idx != idx:
                self.open(idx)
            return
        self._style_button(idx, True)

    def _on_leave(self, idx: int):
        if self._hover_idx == idx:
            self._hover_idx = None
        if self._open_idx != idx:
            self._style_button(idx, False)

    def _on_click(self, idx: int):
        if self._open_idx == idx:
            self.close()
        else:
            self.open(idx)
        return "break"

    def _on_popup_motion(self, x_root: int, y_root: int):
        if self._open_idx is None:
            return
        hit = self._index_at(x_root, y_root)
        if hit is not None and hit != self._open_idx:
            self.open(hit)

    def _on_popup_press(self, x_root: int, y_root: int) -> bool:
        hit = self._index_at(x_root, y_root)
        if hit is None:
            return False
        if hit == self._open_idx:
            self.close()
        else:
            self.open(hit)
        return True

    def _on_popup_closed(self, idx: int):
        if self._open_idx == idx:
            self._open_idx = None
        self._style_button(idx, self._hover_idx == idx)

    def _step_menu(self, delta: int):
        if not self._entries or self._open_idx is None:
            return
        nxt = (self._open_idx + delta) % len(self._entries)
        self.open(nxt, highlight_first=True)

    def open(self, idx: int, highlight_first: bool = False):
        if not (0 <= idx < len(self._entries)):
            return
        prev = self._open_idx
        if prev is not None and prev != idx:
            self._open_idx = None
            self._entries[prev][2].unpost()
            self._style_button(prev, False)
        _label, btn, menu = self._entries[idx]
        self._open_idx = idx
        self._style_button(idx, True)
        try:
            x = btn.winfo_rootx()
            y = self.winfo_rooty() + self.winfo_height()
        except tk.TclError:
            self._open_idx = None
            return
        menu.align_right = False
        menu.post(x, y)
        if highlight_first and menu.rows:
            menu._highlight(0)

    def close(self):
        prev = self._open_idx
        self._open_idx = None
        if prev is not None and 0 <= prev < len(self._entries):
            self._entries[prev][2].unpost()
            self._style_button(prev, self._hover_idx == prev)
