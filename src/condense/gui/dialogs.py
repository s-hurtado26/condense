"""Every window Condense opens besides the main one, made the same way: ``win = self._dialog("Title")``.

Each one
- stays above the main window (except on the Mac: _tie), with the same background and padding;
- closes on Escape, as its close button does (the same clean-up, if it has one);
- does its main thing on Enter: the one primary (blue) button, when there is exactly one and you aren't typing in a
  box that takes Enter itself (a text box; a field that runs its own search or step stops the key there);
- opens centred over the main window, a little above the middle, on the screen the main window is on — unless it
  places itself (place=False: a window that remembers where you put it, or a pop-up beside a button).

Messages go one way too: ``_confirm`` asks (danger=True for what deletes, replaces, renames or moves: a warning, and
No is the default, so a stray Enter does nothing), ``_inform`` tells, ``_report_error`` says what failed and writes it
to the Console tab as well. Before, every question defaulted to Yes — on the Mac, Enter answered Yes to "Delete
code?" and "Replace … in all transcripts?".

Before, about half the windows closed on Escape, eight did anything on Enter, half could go behind the main window,
and each opened wherever the system put it."""
import tkinter as tk
from tkinter import messagebox
from typing import Optional, Tuple

from condense.gui.theme import THEME
from condense.gui.widgets import later

TYPES_RETURN = ("Text",)  # (in a text box Enter is a new line; Entry/Combobox fields hand it to the window)


class DialogMixin:
    def _dialog(self, title: str, parent=None, bg: Optional[str] = None, pad: Tuple[int, int] = (16, 14),
                place: bool = True, free: bool = False) -> tk.Toplevel:
        """free: a window of its own (a comment, the video, a picture), not kept above the main one: on the Mac a tied
        window can't go to another screen. (raise_new in app.py brings it up.)"""
        win = tk.Toplevel(parent or self)
        if free:
            win.condense_free = True
        else:
            self._tie(win, parent)
        win.title(title)
        win.configure(bg=bg or THEME["bg_panel"], padx=pad[0], pady=pad[1])
        win.bind("<Escape>", lambda e: self._dialog_close(win))
        win.bind("<Return>", lambda e: self._dialog_enter(win, e))
        win.bind("<KP_Enter>", lambda e: self._dialog_enter(win, e))
        if place:
            later(win, 0, self._dialog_place, win, parent)
        return win

    def _dialog_close(self, win) -> str:
        """As the window's close button: its own clean-up (WM_DELETE_WINDOW) if it set one, else closed."""
        try:
            cmd = win.protocol("WM_DELETE_WINDOW")
            if cmd:
                win.tk.call(cmd)
            else:
                win.destroy()
        except tk.TclError:
            pass  # (already closed)
        return "break"

    def _dialog_enter(self, win, event=None) -> Optional[str]:
        widget = getattr(event, "widget", None)
        try:
            if widget is not None and widget.winfo_class() in TYPES_RETURN:
                return None
        except (tk.TclError, AttributeError):
            pass
        primary = self._dialog_primary(win)
        if primary is None:
            return None
        primary.invoke()
        return "break"

    def _dialog_primary(self, win):
        """The window's one primary button that can be pressed now (shown, not disabled); None if none or several."""
        found = []

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Toplevel):
                    continue
                try:
                    if (c.winfo_class() == "TButton" and str(c.cget("style")).endswith("Primary.TButton")
                            and c.winfo_ismapped() and not c.instate(["disabled"])):
                        found.append(c)
                except (tk.TclError, AttributeError):
                    pass
                walk(c)
        try:
            walk(win)
        except tk.TclError:
            return None
        return found[0] if len(found) == 1 else None

    def _dialog_place(self, win, parent=None):
        """Centred over the window it was opened from, a third of the way down, kept on that window's screen."""
        try:
            if not win.winfo_exists():
                return
            over = parent or self
            win.update_idletasks()
            w = max(win.winfo_width(), win.winfo_reqwidth())
            h = max(win.winfo_height(), win.winfo_reqheight())
            ox, oy, ow, oh = over.winfo_rootx(), over.winfo_rooty(), over.winfo_width(), over.winfo_height()
            x = ox + (ow - w) // 2
            y = oy + max(30, (oh - h) // 3)
            x = max(ox - w // 2, x)  # (a window wider than the main one still starts near it)
            win.geometry(f"+{max(0, x)}+{max(0, y)}")
        except tk.TclError:
            pass

    # ----- messages -----
    def _confirm(self, title: str, message: str, danger: bool = False, parent=None, cancel: bool = False, **kw):
        """Yes/No (cancel=True: Yes/No/Cancel → True/False/None). danger: what can't simply be taken back — deleting,
        replacing files or text, renaming or moving files, stopping work: a warning, and No is the default."""
        if danger:
            kw.setdefault("icon", "warning")
            kw.setdefault("default", "no")
        ask = messagebox.askyesnocancel if cancel else messagebox.askyesno
        return ask(title, message, parent=parent or self, **kw)

    def _inform(self, title: str, message: str, parent=None, **kw):
        return messagebox.showinfo(title, message, parent=parent or self, **kw)

    def _warn(self, title: str, message: str, parent=None, **kw):
        return messagebox.showwarning(title, message, parent=parent or self, **kw)

    def _report_error(self, title: str, message: str, parent=None, **kw):
        """What failed, in a message — and on the Console tab, where it stays after the message is closed."""
        try:
            self._append_log(f"{title}: {message}", "ERROR")
        except Exception:  # noqa: BLE001  (the message is what matters)
            pass
        return messagebox.showerror(title, message, parent=parent or self, **kw)
