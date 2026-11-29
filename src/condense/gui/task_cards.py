"""The task list as cards (one canvas): a card per task with its name, how far it is, and a bar per step — merge,
compress, audio, transcribe — that fills as the step runs (green done, blue running, red where it failed). The
selected task's details open under its card. It answers the few calls the queue made on its Treeview (insert,
item, delete, selection…), so the queue's code stays as it was."""
import re
import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from condense.gui.theme import THEME
from condense.gui.widgets import IS_MAC, CanvasScroll

STEP_NAMES = {"merge": "Merge", "compress": "Compress", "audio": "Audio", "whisper": "Transcribe"}
DOTS = {"Pending": "#6b7280", "Running": "#38bdf8", "Completed": "#10b981", "Failed": "#f87171"}


def task_steps(task: Dict) -> List[str]:
    """The steps a task does, in order."""
    steps = task.get("steps") or {}
    out = ["merge"] if len(task.get("inputs") or []) > 1 else []
    out += [k for k in ("compress", "audio", "whisper") if steps.get(k)]
    return out


def step_progress(task: Dict) -> Dict[str, Tuple[str, float]]:
    """step -> (state, fraction): "done", "run" (with how far), "fail", "todo"."""
    steps = task_steps(task)
    st, stage = task.get("status"), str(task.get("stage") or "")
    if st == "Completed":
        return {k: ("done", 1.0) for k in steps}
    if st == "Pending" or not steps:
        return {k: ("todo", 0.0) for k in steps}
    low = stage.lower()
    if "stage 4" in low or "transcrib" in low or "whisper" in low:
        cur = "whisper"
    elif "stage 3" in low or "audio" in low:
        cur = "audio"
    elif "merge & compress" in low:
        cur = "merge"
    elif "stage 1" in low or "merg" in low or "normaliz" in low:
        cur = "merge"
    elif "handbrake" in low or "fps" in low or "quality" in low or "compress" in low or "encod" in low:
        cur = "compress"
    else:
        cur = steps[0]
    if cur not in steps:
        cur = next((k for k in steps if k in ("compress", "audio", "whisper")), steps[0])
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", stage)
    frac = min(1.0, float(m.group(1)) / 100.0) if m else 0.0
    out, seen = {}, False
    for k in steps:
        if k == cur:
            out[k] = ("fail", max(frac, 0.15)) if st == "Failed" else ("run", frac)
            seen = True
        else:
            out[k] = ("todo", 0.0) if seen else ("done", 1.0)
    return out


class TaskCards(tk.Frame):
    """The cards, a scrollbar, and the details of the selected task under its card."""
    SELECTED = "#2b3348"

    def __init__(self, master, app, details=None, bg: Optional[str] = None):
        super().__init__(master, bg=bg or THEME["bg_panel"])
        self.app = app
        self.details = details  # a widget of the panel: shown under the selected card (create_window)
        self.cv = tk.Canvas(self, bg=bg or THEME["bg_panel"], highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scroller = CanvasScroll(self.cv)  # the mouse wheel and the trackpad, over the cards and the details
        self.order: List[str] = []
        self.rows: Dict[str, Dict] = {}
        self._sel: List[str] = []
        self._anchor: Optional[str] = None
        self._spans: List[Tuple[int, int, str]] = []  # (y0, y1, iid) of each card, canvas coordinates
        self._on_select: List[Callable] = []
        self._job = None
        self._last_w = 0
        self._details_h = 0
        self._details_win = None
        self.cv.bind("<Configure>", self._resized)
        self.cv.bind("<Button-1>", self._click)
        if details is not None:
            self.set_details(details)

    def set_details(self, details):
        self.details = details
        details.bind("<Configure>", self._details_resized, add="+")

    # ----- what the queue called on its Treeview -----
    def insert(self, parent, index, iid=None, text="", values=(), tags=(), image=None, **_kw):
        iid = str(iid)
        self.rows[iid] = {"text": text, "values": tuple(values or ()), "tags": tuple(tags or ())}
        if iid not in self.order:
            self.order.append(iid)
        self._later()
        return iid

    def item(self, iid, **kw):
        row = self.rows.get(str(iid))
        if row is None:
            return {}
        for k in ("text", "values", "tags"):
            if k in kw:
                row[k] = tuple(kw[k]) if k != "text" else kw[k]
        self._later()
        return row

    def delete(self, *iids):
        for iid in iids:
            iid = str(iid)
            self.rows.pop(iid, None)
            if iid in self.order:
                self.order.remove(iid)
            if iid in self._sel:
                self._sel.remove(iid)
        self._later()

    def get_children(self, _item=""):
        return tuple(self.order)

    def exists(self, iid) -> bool:
        return str(iid) in self.rows

    def selection(self):
        return tuple(i for i in self._sel if i in self.rows)

    def selection_set(self, *iids):
        ids = iids[0] if len(iids) == 1 and isinstance(iids[0], (list, tuple)) else iids
        self._select([str(i) for i in ids])

    def selection_add(self, *iids):
        ids = iids[0] if len(iids) == 1 and isinstance(iids[0], (list, tuple)) else iids
        self._select(list(self._sel) + [str(i) for i in ids if str(i) not in self._sel])

    def selection_remove(self, *iids):
        ids = {str(i) for i in (iids[0] if len(iids) == 1 and isinstance(iids[0], (list, tuple)) else iids)}
        self._select([i for i in self._sel if i not in ids])

    def see(self, iid):
        for y0, y1, i in self._spans:
            if i == str(iid):
                top, bottom = self.cv.canvasy(0), self.cv.canvasy(self.cv.winfo_height())
                total = max(1, self._total_h)
                if y0 < top:
                    self.cv.yview_moveto(y0 / total)
                elif y1 > bottom:
                    self.cv.yview_moveto(max(0, y1 - self.cv.winfo_height()) / total)
                return

    def identify_row(self, y) -> str:
        cy = self.cv.canvasy(int(y))
        for y0, y1, iid in self._spans:
            if y0 <= cy <= y1:
                return iid
        return ""

    def bind(self, sequence=None, func=None, add=None):
        if sequence == "<<TreeviewSelect>>":
            self._on_select.append(func)
            return None
        return self.cv.bind(sequence, func, add)

    def heading(self, *a, **k):
        return None

    def column(self, *a, **k):
        return None

    def tag_configure(self, *a, **k):
        return None

    def yview(self, *a):
        return self.cv.yview(*a)

    # ----- choosing -----
    def _click(self, event):
        iid = self.identify_row(event.y)
        if not iid:
            return None
        state = int(getattr(event, "state", 0) or 0)
        if state & 0x0001 and self._anchor in self.order:  # Shift: a range
            a, b = self.order.index(self._anchor), self.order.index(iid)
            self._select(self.order[min(a, b): max(a, b) + 1], anchor=False)
        elif state & (0x0008 if IS_MAC else 0x0004):  # ⌘ / Ctrl: one more, or one less
            sel = list(self._sel)
            sel.remove(iid) if iid in sel else sel.append(iid)
            self._select(sel)
        else:
            self._select([iid])
        return None

    def _select(self, iids: List[str], anchor: bool = True):
        new = [i for i in dict.fromkeys(iids) if i in self.rows]
        if new == self._sel:
            return
        self._sel = new
        if anchor and new:
            self._anchor = new[-1]
        self._draw()
        for fn in self._on_select:
            try:
                fn(None)
            except TypeError:
                fn()

    # ----- drawing -----
    def _later(self):
        if self._job is None:
            try:
                self._job = self.after_idle(self._draw)
            except Exception:  # noqa: BLE001
                self._job = None

    def _resized(self, event):
        if abs(int(event.width) - self._last_w) >= 2:
            self._last_w = int(event.width)
            self._later()

    def _details_resized(self, event):
        h = int(event.height)
        if h != self._details_h:
            self._details_h = h
            self._later()

    def _task(self, iid) -> Optional[Dict]:
        return next((t for t in getattr(self.app, "jobs", []) if str(t.get("id")) == iid), None)

    def _fit(self, text: str, font, width: int) -> str:
        measure = getattr(font, "measure", None)
        if measure is None or width <= 0 or measure(text) <= width:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if measure(text[:mid] + "…") <= width:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    def _draw(self):
        self._job = None
        cv, T, f = self.cv, THEME, self.app.f
        try:
            W = int(cv.winfo_width())
            top = cv.yview()[0]
        except Exception:  # noqa: BLE001
            return
        if W <= 1:
            W = 360
        cv.delete("all")
        self._spans = []
        lh = int(f["body"].metrics("linespace"))
        lhs = int(f["small"].metrics("linespace"))
        x0, x1 = 2, W - 4
        y = 2
        rr = lambda a, b, c, d, r, **kw: cv.create_polygon(rounded_points(a, b, c, d, r), smooth=True, **kw)  # noqa: E731
        if not self.order:
            cv.create_text(x0 + 8, y + 10, anchor="nw", width=max(120, x1 - x0 - 16), fill=T["fg_dim"], font=f["small"],
                           text="No tasks yet. + Videos adds one task per video; + Merge Task makes one merged video and "
                                "transcript from several.")
            y += 60
        details_for = self._sel[-1] if self._sel else None
        if self._details_win is not None:
            self._details_win = None
        for iid in self.order:
            row = self.rows[iid]
            task = self._task(iid) or {}
            status = (row["tags"] or ("Pending",))[0]
            selected = iid in self._sel
            y0 = y
            card = rr(x0, y, x1, y + 10, 7, fill=self.SELECTED if selected else T["bg_card"], outline="")
            y += 8
            # name (with its status dot) and how far it is
            cv.create_oval(x0 + 10, y + lh // 2 - 4, x0 + 18, y + lh // 2 + 4, fill=DOTS.get(status, T["fg_dim"]), width=0)
            right = str((row["values"] or ("",))[0])
            r_id = cv.create_text(x1 - 10, y + lh // 2, text=right, anchor="e", font=f["small"],
                                  fill=T["err"] if status == "Failed" else T["fg_secondary"])
            avail = (cv.bbox(r_id) or (x1 - 100, 0, 0, 0))[0] - (x0 + 26) - 10
            cv.create_text(x0 + 26, y + lh // 2, text=self._fit(str(row["text"]), f["body"], avail), anchor="w", font=f["body"],
                           fill=T["fg_primary"])
            y += lh + 6
            # a bar per step, and the steps' names under it
            steps = task_steps(task)
            prog = step_progress(task)
            if steps:
                n, gap = len(steps), 4
                bw = (x1 - x0 - 20 - gap * (n - 1)) / n
                for k, step in enumerate(steps):
                    bx0 = x0 + 10 + k * (bw + gap)
                    bx1 = bx0 + bw
                    rr(bx0, y, bx1, y + 4, 2, fill=T["bg_soft"], outline="")
                    state, frac = prog.get(step, ("todo", 0.0))
                    color = {"done": T["ok"], "run": "#38bdf8", "fail": T["err"]}.get(state)
                    if color and frac > 0:
                        rr(bx0, y, bx0 + max(4, bw * frac), y + 4, 2, fill=color, outline="")
                y += 8
                names = "  ·  ".join(STEP_NAMES[s] for s in steps)
                cv.create_text(x0 + 10, y + lhs // 2, text=self._fit(names, f["small"], x1 - x0 - 20), anchor="w",
                               font=f["small"], fill=T["fg_dim"])
                y += lhs + 2
            y += 6
            cv.coords(card, *rounded_points(x0, y0, x1, y, 7))
            self._spans.append((y0, y, iid))
            if iid == details_for and self.details is not None:
                try:
                    self._details_win = cv.create_window(x0, y + 2, window=self.details, anchor="nw", width=x1 - x0)
                    h = self.details.winfo_reqheight()
                    self._details_h = max(self._details_h, h) if self._details_h else h
                    y += 2 + max(self._details_h, h) + 4
                except tk.TclError:
                    pass
            y += 6
        self._total_h = max(y, 1)
        cv.configure(scrollregion=(0, 0, W, self._total_h))
        try:
            cv.yview_moveto(top)
        except Exception:  # noqa: BLE001
            pass


def rounded_points(x1, y1, x2, y2, r):
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
            x1, y1 + r, x1, y1]
