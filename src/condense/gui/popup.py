"""Right-click, ▾, and Linux/Windows menu-bar popups drawn by Condense in its own theme.

Tk's popup menus look dated on Linux, and the app released their grab straight after opening them, so on Linux a click
elsewhere did not close them. PopupMenu takes the calls Condense makes on tk.Menu (add_command, add_separator,
add_checkbutton, add_radiobutton, add_cascade, delete, index, tk_popup, grab_release) and draws a themed popup that
closes on a click outside it, Esc, or when the app loses the focus. ↑/↓, Return, → and ← work as in a menu.

On macOS Tk's menus are the system's own menus, which look and behave as Mac users expect: there PopupMenu builds and
shows a native menu instead.
"""
import time
import tkinter as tk
from typing import Callable, Dict, List, Optional

from condense.gui.theme import THEME
from condense.gui.widgets import cancel_later, later


class PopupMenu:
    PAD_X = 14
    ROW_PAD_Y = 3

    def __init__(self, master, font=None, parent: Optional["PopupMenu"] = None):
        self.master = master
        self.font = font if font is not None else (getattr(master, "f", None) or {}).get("body")
        self.parent = parent
        self.items: List[Dict] = []
        self.win = None
        self.align_right = False  # (x is where the menu's right edge goes: a menu at the top right of the window)
        self.rows: List = []      # (item index, row frame, cells) for the rows that can be chosen
        self.active: Optional[int] = None  # index into self.rows
        self.child: Optional["PopupMenu"] = None
        self._poll = None
        self._opened_at = 0.0
        self._bar_hover: Optional[Callable[[int, int], None]] = None
        self._bar_press: Optional[Callable[[int, int], bool]] = None
        self._bar_step: Optional[Callable[[int], None]] = None
        self._on_close_cb: Optional[Callable[[], None]] = None

    # ----- the tk.Menu calls Condense uses -----
    def clear(self):
        self.items.clear()

    def delete(self, start, end=None):
        """Clear all items (delete(0, tk.END)) or slice items, matching tk.Menu.delete."""
        if end in (tk.END, "end", None):
            if start == 0 and end in (tk.END, "end"):
                self.items.clear()
            elif isinstance(start, int):
                del self.items[start:]
        elif isinstance(start, int) and isinstance(end, int):
            del self.items[start:end + 1]

    def index(self, what):
        """Return item index (matching tk.Menu.index('end') -> last index or None)."""
        if what in (tk.END, "end"):
            return len(self.items) - 1 if self.items else None
        if isinstance(what, int):
            return what if 0 <= what < len(self.items) else None
        for idx, it in enumerate(self.items):
            if it.get("label") == what:
                return idx
        return None

    def add_command(self, label: str = "", command: Optional[Callable] = None, state: str = "normal", accelerator: str = "", **_):
        self.items.append({"kind": "command", "label": label, "command": command, "state": str(state), "accel": accelerator})

    def add_separator(self, **_):
        self.items.append({"kind": "separator"})

    def add_checkbutton(self, label: str = "", variable=None, command: Optional[Callable] = None, accelerator: str = "",
                        state: str = "normal", **_):
        self.items.append({"kind": "check", "label": label, "variable": variable, "command": command,
                           "accel": accelerator, "state": str(state)})

    def add_radiobutton(self, label: str = "", variable=None, value=None, command: Optional[Callable] = None,
                        accelerator: str = "", state: str = "normal", **_):
        self.items.append({"kind": "radio", "label": label, "variable": variable, "value": value,
                           "command": command, "accel": accelerator, "state": str(state)})

    def add_cascade(self, label: str = "", menu: Optional["PopupMenu"] = None, state: str = "normal", **_):
        if menu is not None:
            menu.parent = self
        self.items.append({"kind": "cascade", "label": label, "menu": menu, "state": str(state)})

    def tk_popup(self, x: int, y: int, entry=None):
        if self.native():
            self.native_menu().tk_popup(int(x), int(y))  # macOS: the system's own menu
            return
        self.post(x, y)

    def popup_below(self, widget, right: bool = False):
        """A ▾ menu, under its button: the menu starts where the button starts (right: ends where it ends)."""
        try:
            x = widget.winfo_rootx() + (widget.winfo_width() if right and not self.native() else 0)
            y = widget.winfo_rooty() + widget.winfo_height()
        except tk.TclError:
            return  # (the button's window was closed meanwhile)
        self.align_right = right
        self.tk_popup(x, y)

    def popup_at_pointer(self):
        try:
            x, y = self.master.winfo_pointerxy()
        except tk.TclError:
            return
        self.tk_popup(x, y)

    def native(self) -> bool:
        try:
            return str(self.master.tk.call("tk", "windowingsystem")) == "aqua"
        except tk.TclError:
            return False

    def native_menu(self, master=None) -> tk.Menu:
        """The same entries as a Tk (on macOS: system) menu."""
        menu = tk.Menu(master if master is not None else self.master, tearoff=0)
        for it in self.items:
            if it["kind"] == "separator":
                menu.add_separator()
            elif it["kind"] == "check":
                menu.add_checkbutton(label=it["label"], variable=it.get("variable"), command=it.get("command"),
                                     accelerator=it.get("accel", ""))
            elif it["kind"] == "radio":
                menu.add_radiobutton(label=it["label"], variable=it.get("variable"), value=it.get("value"),
                                     command=it.get("command"), accelerator=it.get("accel", ""))
            elif it["kind"] == "cascade":
                if it.get("menu") is not None:
                    menu.add_cascade(label=it["label"], menu=it["menu"].native_menu(menu))
            else:
                menu.add_command(label=it["label"], command=it.get("command"), state=it.get("state", "normal"),
                                 accelerator=it.get("accel", ""))
        return menu

    def grab_release(self):
        pass  # the popup keeps its grab until it closes (releasing it at once is what left Tk's menus open)

    def labels(self) -> List[str]:
        return [it.get("label", "") for it in self.items if it["kind"] != "separator"]

    def invoke(self, label_or_index):
        """Choose an entry, as a click would (tests, keyboard)."""
        it = self._item(label_or_index)
        if it is None or it.get("state") == "disabled":
            return None
        self.unpost(all_levels=True)
        if it["kind"] == "check" and it.get("variable") is not None:
            it["variable"].set(not bool(it["variable"].get()))
        elif it["kind"] == "radio" and it.get("variable") is not None:
            it["variable"].set(it.get("value"))
        cmd = it.get("command")
        return cmd() if cmd else None

    def _item(self, key) -> Optional[Dict]:
        if isinstance(key, int):
            return self.items[key] if 0 <= key < len(self.items) else None
        return next((it for it in self.items if it.get("label") == key), None)

    # ----- showing it -----
    @property
    def is_open(self) -> bool:
        return self.win is not None

    @staticmethod
    def _row_mark(it: Dict) -> str:
        var = it.get("variable")
        if var is None:
            return ""
        try:
            if it["kind"] == "check":
                return "✓" if bool(var.get()) else ""
            if it["kind"] == "radio":
                return "●" if var.get() == it.get("value") else ""
        except Exception:
            return ""
        return ""

    def _populate_rows(self, body: tk.Frame):
        T = THEME
        self.rows, self.active = [], None
        for i, it in enumerate(self.items):
            if it["kind"] == "separator":
                tk.Frame(body, bg=T["border"], height=1).pack(fill=tk.X, padx=6, pady=4)
                continue
            disabled = it.get("state") == "disabled"
            row = tk.Frame(body, bg=T["bg_panel"], cursor="" if disabled else "hand2")
            row.pack(fill=tk.X)
            mark = self._row_mark(it)
            fg = T["fg_dim"] if disabled else T["fg_primary"]
            mark_fg = T["accent"] if it["kind"] == "radio" else T["fg_primary"]
            cells = [
                tk.Label(row, text=mark, width=2, bg=T["bg_panel"], fg=mark_fg, font=self.font, anchor="w"),
                tk.Label(row, text=it.get("label", ""), bg=T["bg_panel"], fg=fg, font=self.font, anchor="w",
                         padx=2, pady=self.ROW_PAD_Y),
            ]
            right = "›" if it["kind"] == "cascade" else it.get("accel", "")
            cells.append(tk.Label(row, text=right, bg=T["bg_panel"], fg=T["fg_dim"], font=self.font, anchor="e",
                                  padx=self.PAD_X // 2))
            cells[0].pack(side=tk.LEFT, padx=(4, 0))
            cells[1].pack(side=tk.LEFT, fill=tk.X, expand=True)
            cells[2].pack(side=tk.RIGHT)
            if disabled:
                continue
            n = len(self.rows)
            self.rows.append((i, row, cells))
            for w in [row] + cells:
                w.bind("<Enter>", lambda _e, n=n: self._highlight(n, open_cascade=True))
                w.bind("<ButtonRelease-1>", lambda _e, i=i: self._choose(i))

    def post(self, x: int, y: int):
        self.unpost()
        T = THEME
        win = tk.Toplevel(self.parent.win if self.parent is not None and self.parent.win is not None else self.master)
        self.win = win
        win.withdraw()
        win.overrideredirect(True)
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
        border = tk.Frame(win, bg=T["border"], padx=1, pady=1)
        border.pack(fill=tk.BOTH, expand=True)
        body = tk.Frame(border, bg=T["bg_panel"], padx=4, pady=4)
        body.pack(fill=tk.BOTH, expand=True)
        self._populate_rows(body)
        win.bind("<ButtonPress>", self._on_press, add="+")
        root_menu = self
        while root_menu.parent is not None:
            root_menu = root_menu.parent
        if root_menu._bar_hover is not None:
            win.bind("<Motion>", self._on_motion, add="+")
        for seq, fn in (
            ("<Escape>", lambda _e: self._escape()),
            ("<Up>", lambda _e: self._move(-1)),
            ("<Down>", lambda _e: self._move(+1)),
            ("<Return>", lambda _e: self._choose_active()),
            ("<KP_Enter>", lambda _e: self._choose_active()),
            ("<Right>", lambda _e: self._open_active_cascade()),
            ("<Left>", lambda _e: self._escape(only_self=True)),
        ):
            win.bind(seq, lambda e, fn=fn: (fn(e), "break")[-1])
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        if self.align_right:
            x = int(x) - w
        x = max(0, min(int(x), sw - w - 2))
        y = int(y) if int(y) + h <= sh else max(0, int(y) - h)
        win.geometry(f"+{x}+{y}")
        win.deiconify()
        win.lift()
        if self.parent is None:
            try:  # where the keys went before: they go back there when the menu closes
                self._prev_focus = self.master.focus_get()
            except (tk.TclError, KeyError):
                self._prev_focus = None
            self._grab()
            self._opened_at = time.monotonic()
            self._poll = later(win, 300, self._check_focus)
        try:
            win.focus_force()
        except tk.TclError:
            pass

    def _grab(self):
        win = self.win
        try:
            if str(win.tk.call("tk", "windowingsystem")) == "x11":
                win.grab_set_global()  # as Tk's own combobox lists do on X11: a click anywhere comes here first
            else:
                win.grab_set()
        except tk.TclError:
            try:
                win.grab_set()
            except tk.TclError:
                pass

    def unpost(self, all_levels: bool = False):
        if self.child is not None:
            self.child.unpost()
            self.child = None
        win, self.win = self.win, None
        self.active = None
        if win is not None:
            if self._poll is not None:
                cancel_later(win, self._poll)
                self._poll = None
            try:
                win.grab_release()
            except tk.TclError:
                pass
            try:
                win.destroy()
            except tk.TclError:
                pass
            prev = self.__dict__.get("_prev_focus")
            self._prev_focus = None
            if self.parent is None and prev is not None:
                try:  # without this the keys went nowhere after a menu (on Linux): no ↑/↓ or Return in the transcript
                    if prev.winfo_exists():
                        prev.focus_force()
                except tk.TclError:
                    pass
            if self.parent is None and self._on_close_cb is not None:
                self._on_close_cb()
        if all_levels and self.parent is not None:
            self.parent.unpost(all_levels=True)

    # ----- events -----
    def _inside(self, x_root: int, y_root: int) -> bool:
        m: Optional[PopupMenu] = self
        while m is not None and m.win is not None:
            wx, wy = m.win.winfo_rootx(), m.win.winfo_rooty()
            if wx <= x_root < wx + m.win.winfo_width() and wy <= y_root < wy + m.win.winfo_height():
                return True
            m = m.child
        return False

    def _on_motion(self, event):
        root = self
        while root.parent is not None:
            root = root.parent
        if root._bar_hover is not None:
            root._bar_hover(event.x_root, event.y_root)

    def _on_press(self, event):
        root = self
        while root.parent is not None:
            root = root.parent
        if not root._inside(event.x_root, event.y_root):
            if root._bar_press is not None and root._bar_press(event.x_root, event.y_root):
                return
            root.unpost()

    def _check_focus(self):
        """Close when another application gets the focus (the grab only covers this one)."""
        self._poll = None
        if self.win is None:
            return
        try:
            focused = self.win.focus_displayof()
        except tk.TclError:
            focused = None
        if focused is None:
            self.unpost()
            return
        self._poll = later(self.win, 300, self._check_focus)

    def _highlight(self, n: Optional[int], open_cascade: bool = False):
        if n == self.active:
            if open_cascade and n is not None:
                it = self.items[self.rows[n][0]]
                if it["kind"] == "cascade":
                    self._open_cascade(n)
            return
        T = THEME
        prev, self.active = self.active, n
        if prev is not None and 0 <= prev < len(self.rows):
            _, row, cells = self.rows[prev]
            for w in [row] + cells:
                w.configure(bg=T["bg_panel"])
        if n is not None and 0 <= n < len(self.rows):
            _, row, cells = self.rows[n]
            hover = T["bg_soft_hover"]
            for w in [row] + cells:
                w.configure(bg=hover)
        if n is None:
            return
        it = self.items[self.rows[n][0]]
        if self.child is not None and (it["kind"] != "cascade" or it.get("menu") is not self.child):
            self.child.unpost()
            self.child = None
        if open_cascade and it["kind"] == "cascade":
            self._open_cascade(n)

    def _open_cascade(self, n: int):
        it = self.items[self.rows[n][0]]
        sub = it.get("menu")
        if sub is None or (self.child is sub and sub.is_open):
            return
        row = self.rows[n][1]
        sub.parent = self
        self.child = sub
        sub.post(row.winfo_rootx() + row.winfo_width() + 4, row.winfo_rooty() - 5)

    def _move(self, d: int):
        if not self.rows:
            return
        n = 0 if self.active is None and d > 0 else (len(self.rows) - 1 if self.active is None else (self.active + d) % len(self.rows))
        self._highlight(n)

    def _choose(self, i: int):
        it = self.items[i]
        if it["kind"] == "cascade":
            self._open_cascade(next(k for k, r in enumerate(self.rows) if r[0] == i))
            return
        self.invoke(i)

    def _choose_active(self):
        if self.active is not None:
            self._choose(self.rows[self.active][0])

    def _open_active_cascade(self):
        if self.active is not None and self.items[self.rows[self.active][0]]["kind"] == "cascade":
            self._open_cascade(self.active)
            if self.child is not None:
                self.child._move(+1)
                try:
                    self.child.win.focus_force()
                except tk.TclError:
                    pass
            return
        root = self
        while root.parent is not None:
            root = root.parent
        if root._bar_step is not None:
            root._bar_step(+1)

    def _escape(self, only_self: bool = False):
        if only_self and self.parent is None:
            if self._bar_step is not None:
                self._bar_step(-1)
            return
        parent = self.parent
        self.unpost()
        if parent is not None:
            parent.child = None
            try:
                parent.win.focus_force()
            except tk.TclError:
                pass
