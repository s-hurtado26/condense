"""Drawing long transcripts into a Tk Text widget quickly.

The text is first built in Python as lines of (chars, tags) runs (Lines), then sent to the widget (show_lines). The
first time everything is inserted with a few large insert calls; after that only the block of lines that differs from
what the widget shows is replaced. A correction in a 5-hour session then touches one or two lines instead of 30 000
words, and the view does not jump.
"""
import tkinter as tk
from typing import List, Optional, Tuple

Run = Tuple[str, Tuple[str, ...]]
INSERT_BATCH = 400  # runs per Tk insert call


class Lines:
    """Text being built: lines of runs, and the position (line from 1, column from 0) where the next chars go."""

    def __init__(self):
        self.lines: List[List[Run]] = [[]]
        self.line = 1
        self.col = 0

    @property
    def empty(self) -> bool:
        return self.line == 1 and self.col == 0

    def _add(self, chunk: str, tags: Tuple[str, ...]):
        cur = self.lines[-1]
        if cur and cur[-1][1] == tags:
            cur[-1] = (cur[-1][0] + chunk, tags)  # same tags as the run before: one run
        else:
            cur.append((chunk, tags))

    def put(self, s: str, *tags: str):
        start = 0
        while True:
            j = s.find("\n", start)
            if j < 0:
                if start < len(s):
                    self._add(s[start:], tags)
                    self.col += len(s) - start
                return
            self._add(s[start:j + 1], tags)  # the newline keeps the tags it was inserted with, as in Tk
            self.lines.append([])
            self.line += 1
            self.col = 0
            start = j + 1


def extend_lines(out: "Lines", lines: List[List[Run]]) -> None:
    """Append finished lines (each ending in a newline) at the start of a line — a paragraph kept from the last
    drawing, in one step instead of run by run. The lists are shared, never changed afterwards."""
    assert out.col == 0 and not out.lines[-1], "extend_lines at the start of an empty line only"
    out.lines[-1:] = list(lines) + [[]]
    out.line += len(lines)


def insert_runs(widget, index: str, runs: List[Run]):
    """Insert runs in order at index with few Tk calls. Every run carries its own tags (possibly none), so nothing is
    inherited from the text around it."""
    widget.mark_set("render_at", index)
    widget.mark_gravity("render_at", "right")  # stays after what is inserted at it
    for k in range(0, len(runs), INSERT_BATCH):
        flat: List = []
        for chars, tags in runs[k:k + INSERT_BATCH]:
            flat += [chars, tags]
        widget.insert("render_at", *flat)


_RO_PROC = r"""
rename %W %W__condense_ro
set ::condense_ro_open(%W) 0
proc %W {args} {
    switch -- [lindex $args 0] {
        insert - delete - replace {
            if {!$::condense_ro_open(%W)} { return }
        }
    }
    uplevel 1 [list %W__condense_ro {*}$args]
}
"""


def make_readonly(widget) -> bool:
    """A text that shows but can't be typed into, without state=disabled: switching a Tk text's state (any of its
    options) lays out all of it again — 0.7 s for a 5-hour transcript, twice for every redraw. Its insert and delete
    commands do nothing (typing, pasting, Tk's own key bindings) except while Condense redraws it (show_lines)."""
    if getattr(widget, "_condense_ro", False):
        return True
    w = str(widget)
    try:
        widget.configure(state=tk.NORMAL)
        widget.tk.eval(_RO_PROC.replace("%W", w))
    except Exception:  # noqa: BLE001  (then it stays as it was: disabled while not being redrawn)
        return False
    widget._condense_ro = True

    def gone(event):
        if event.widget is widget:
            try:
                widget.tk.eval(f"catch {{rename {w} {{}}}}; catch {{unset ::condense_ro_open({w})}}")
            except Exception:  # noqa: BLE001
                pass
    widget.bind("<Destroy>", gone, add="+")
    return True


def _open(widget, flag: bool) -> None:
    try:
        widget.tk.eval(f"set ::condense_ro_open({widget}) {1 if flag else 0}")
    except Exception:  # noqa: BLE001
        pass


def show_lines(widget, old: Optional[List[List[Run]]], lines: List[List[Run]]) -> List[List[Run]]:
    """Make the widget show `lines`. old: what it shows now (as returned by the previous call), or None to redraw
    everything. Returns lines, to pass as old next time. Leaves the widget's state as it was — without touching it
    when it can (make_readonly), or when it already allows writing."""
    ro = getattr(widget, "_condense_ro", False)
    state = None
    if ro:
        _open(widget, True)
    else:
        state = str(widget.cget("state"))
        if state != "normal":
            widget.configure(state=tk.NORMAL)
    try:
        return _show_lines(widget, old, lines)
    finally:
        if ro:
            _open(widget, False)
        elif state not in (None, "normal"):
            widget.configure(state=state)


def _show_lines(widget, old, lines):
    if old is None:
        widget.delete("1.0", tk.END)
        insert_runs(widget, tk.END, [run for line in lines for run in line])
    else:
        n_old, n_new = len(old), len(lines)
        p = 0
        while p < n_old and p < n_new and old[p] == lines[p]:
            p += 1
        q = 0
        while q < n_old - p and q < n_new - p and old[n_old - 1 - q] == lines[n_new - 1 - q]:
            q += 1
        if p < n_old - q or p < n_new - q:
            widget.delete(f"{p + 1}.0", f"{n_old - q + 1}.0")
            insert_runs(widget, f"{p + 1}.0", [run for line in lines[p:n_new - q] for run in line])
    return lines
