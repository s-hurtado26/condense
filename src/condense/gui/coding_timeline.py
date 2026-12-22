"""The timeline under the Transcript tab (Code and Edit mode): the recording in time, for coding video and reviewing.

Rows, top to bottom: a time ruler, frames of the video, who speaks (and the episodes behind everything), then one lane
per code — the codes shown on the timeline (codebook: right-click ▸ Show on timeline), or, while none are chosen, the
codes used in view. Time codings are outlined bars, codings of words solid ones.

Zoom: the buttons (whole recording, this episode, this workshop section — ‹ › to the one before or after —, 10 or 2
minutes around the playhead), the mouse wheel (at the mouse), Shift+wheel or dragging the ruler to move along. Click to
jump there. The workshop sections (Project ▸ Workshop Sections…) run as a thin band under the ruler — click a name to
zoom to it — with a faint line through the lanes where each starts; above the timeline, a strip of the whole session
shows them and the part in view (click or drag it to move there).

Coding by time: drag across the lanes (or press I and O at the playhead) to mark a range, then code it like words:
Return for the selected code, 1–9 for the recent ones, N for a new code. Drag a bar's edge to change it; right-click
a bar to play or loop it, write a memo, give it another code, attach it to the words said in it, or delete it.
While the video plays, 1–9 with nothing marked starts a coding at the playhead, and the same key ends it.
"""
import bisect

from condense.core import coding as cod
from condense.core import pictures as piclib
from condense.core import videolink
from condense.core import project as proj
from condense.core import sections as seclib
from condense.media import ff
from condense.core.log import logged
import queue
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.core.util import short_ts
from condense.gui import rounded
from condense.gui.popup import PopupMenu
from condense.gui.theme import SPEAKER_COLORS, THEME
from condense.gui.widgets import IS_MAC, Tooltip

from condense.gui.timeline_geom import (
    COLLAPSED_H, EDGE_PX, FOLDABLE, FRAME_STEP, FRAMES_H, LABEL_W, LANE_H, MAX_LANES, MIN_SPAN, OVERVIEW_H,
    PICTURES_H, RULER_H, SECTIONS_H, SPEAKERS_H, THUMB_W_MAX, TICK_STEPS, VIDEO_LANE_H, TimelineGeomPart,
    tick_label, tick_step,
)
from condense.gui.timeline_draw import TimelineDrawPart


class Timeline(TimelineGeomPart, TimelineDrawPart):
    """The timeline under the Transcript tab (Code and Edit mode): the recording in time — a ruler, frames, who speaks, the episodes, one lane per code — for coding video and reviewing. A part of the main window of its own: the app holds it as app.timeline, and it reaches the rest of the app through self.app. Made of three parts: this module (building, view, sections, interaction), TimelineGeomPart (timeline_geom.py) and TimelineDrawPart (timeline_draw.py)."""
    def __init__(self, app):
        self.app = app
    # ================================================================== building
    def build(self, parent):
        T = THEME
        self.state = {"view": None, "in": None, "out": None, "drag": None, "live": {}, "hits": [], "lanes": [], "loop": None,
                    "thumbs": {}, "thumb_gen": 0, "thumb_q": queue.Queue(), "hover": None, "rows": {}, "lane_mode": "used"}
        bar = self.app._flow(parent, padx=4, pady=2, bg=T["bg_panel"], one_line=True)
        bar.pack(fill=tk.X, pady=(2, 0))
        self._bar = bar
        bar.add(self.app._heading(bar, "Timeline", bg=T["bg_panel"]))
        # the zoom: one switch, the current zoom lighter
        zoom = tk.Frame(bar, bg=T["bg_panel"])
        self._zoom_btns = {}
        for label, kind in (("Whole", "whole"), ("Episode", "episode"), ("Section", "section"), ("10 min", "600"), ("2 min", "120")):
            b = ttk.Button(zoom, text=label, style=rounded.style_for(zoom, "Seg"), command=lambda k=kind: self.zoom(k), takefocus=0)
            b.pack(side=tk.LEFT)
            self._zoom_btns[kind] = b
        bar.add(zoom)
        self._btn_sec_prev = self.app._tool(bar, "‹", lambda: self.step_section(-1))
        self._btn_sec_next = self.app._tool(bar, "›", lambda: self.step_section(+1))
        for b, tip in ((self._btn_sec_prev, "The workshop section before"), (self._btn_sec_next, "The workshop section after")):
            Tooltip(b, tip, font=self.app.f["small"])
            bar.add(b)
        bar.add(self.app._separator(bar))
        self._btn_play = self.app._tool(bar, "▶", self.play_mark)
        self.btn_loop = self.app._tool(bar, "⟳", self.toggle_loop)
        self._btn_clear = self.app._tool(bar, "✕", self.clear_mark)
        self._btn_add = self.app._tool(bar, "+ Add ▾", lambda: None)
        self._btn_add.configure(command=lambda: self._add_to_timeline_menu(self._btn_add))
        for b, tip in ((self._btn_play, "Play the marked range"), (self.btn_loop, "Loop the marked range (L)"),
                       (self._btn_clear, "Clear the mark (X)"),
                       (self._btn_add, "Add to the timeline: a comment, a code, an episode or a picture — on what is "
                                          "selected, the marked range, or the playhead")):
            Tooltip(b, tip, font=self.app.f["small"])
            bar.add(b)
        self.lbl_mark = self.app._label(bar, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        bar.add(self.lbl_mark)
        self._lbl_hint = self.app._label(bar, "", font="small", fg=T["fg_dim"], bg=T["bg_panel"])
        bar.add(self._lbl_hint)
        # the whole session: its sections and the part shown (only while there are sections, or a part is shown)
        ov = tk.Canvas(parent, height=OVERVIEW_H, bg=T["bg_panel"], highlightthickness=0, bd=0, cursor="hand2")
        self.overview = ov
        self.state["overview_shown"] = False
        ov.bind("<Button-1>", self.overview_press)
        ov.bind("<B1-Motion>", self.overview_press)
        ov.bind("<Configure>", lambda e: self._draw_overview())
        Tooltip(ov, lambda: "The whole session: click or drag to move the timeline there.", font=self.app.f["small"])
        cv = tk.Canvas(parent, height=RULER_H + SPEAKERS_H + LANE_H * 2 + 8, bg=T["bg_input"], highlightthickness=0, bd=0,
                       cursor="crosshair", takefocus=1)
        cv.pack(fill=tk.BOTH, expand=True, pady=(2, 0))
        self.canvas = cv
        cv.bind("<Configure>", self._resized)
        cv.bind("<Button-1>", self.press)
        cv.bind("<B1-Motion>", self.motion)
        cv.bind("<ButtonRelease-1>", self.release)
        cv.bind("<Double-Button-1>", self._double)
        cv.bind("<Motion>", self.hover)
        cv.bind("<Leave>", lambda e: self.hover(None))
        cv.bind("<Key>", self.app.code_mode.key)
        Tooltip(cv, lambda: "Drag (or press I and O) to mark a range: ↩ or 1–9 codes it, M comments on it. Drag the playhead "
                            "to scroll. Right-click a code ▸ Show on timeline to choose the lanes.", font=self.app.f["small"])
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
            cv.bind(seq, self.menu)
        cv.bind("<MouseWheel>", self.mousewheel)
        try:  # Tk 9 on the Mac: two fingers on the trackpad are their own event, never the wheel (zoom did nothing)
            cv.bind("<TouchpadScroll>", self.touchpad)
        except tk.TclError:
            pass  # (Tk 8.6 sends the trackpad as the wheel)
        cv.bind("<Shift-MouseWheel>", lambda e: self._pan_steps(-1 if e.delta > 0 else +1))
        cv.bind("<Button-4>", lambda e: self.wheel(e, -1))
        cv.bind("<Button-5>", lambda e: self.wheel(e, +1))
        cv.bind("<Shift-Button-4>", lambda e: self._pan_steps(-1))
        cv.bind("<Shift-Button-5>", lambda e: self._pan_steps(+1))
        self._show_mark()

    # ================================================================== the view (what part of the recording)
    def duration(self) -> float:
        try:
            dur = float(self.app._duration())
        except Exception:
            dur = 0.0
        return max(dur, 1.0)

    def view(self) -> Tuple[float, float]:
        dur = self.duration()
        v = self.state.get("view")
        if not v:
            return 0.0, dur
        a, b = max(0.0, v[0]), min(dur, v[1])
        if b - a < min(MIN_SPAN, dur):
            return 0.0, dur
        return a, b

    def set_view(self, a: float, b: float, zoom: Optional[str] = None):
        dur = self.duration()
        span = min(dur, max(MIN_SPAN, b - a))
        a = max(0.0, min(a, dur - span))
        self.state["view"] = None if span >= dur - 1e-6 else (a, a + span)
        self.state["zoom"] = "whole" if self.state["view"] is None else zoom  # (zoomed by hand: none of the switch's)
        doc = self.app.active_doc
        if doc is not None:  # each transcript's zoom, for when it is opened again
            views = self.app.settings.setdefault("timeline_views", {})
            views.pop(str(doc.path), None)
            views[str(doc.path)] = [list(self.state["view"]) if self.state["view"] else None, self.state["zoom"]]
            while len(views) > 60:
                views.pop(next(iter(views)))
        self._zoom_shown()
        self.draw(request_frames=True)
        return self.view()

    def _zoom_shown(self):
        current = self.state.get("zoom") or ("whole" if self.state.get("view") is None else None)
        for kind, b in (self.__dict__.get("_zoom_btns") or {}).items():
            b.configure(style=rounded.style_for(b.master, "SegOn" if kind == current else "Seg"))

    def zoom(self, kind: str):
        pos = self.app._current_pos() if self.app.active_doc is not None else 0.0
        if kind == "whole":
            return self.set_view(0.0, self.duration())
        if kind == "episode":
            doc = self.app.active_doc
            mark = self.mark()
            at = mark[0] if mark else pos
            ep = next((e for e in (doc.episodes if doc is not None else []) if e["start"] - 0.5 <= at <= e["end"] + 0.5), None)
            if ep is None:
                self.app.lbl_status.config(text="The playhead is not in an episode — mark interviews and phases as episodes (E) to zoom to them.")
                return None
            pad = max(2.0, (ep["end"] - ep["start"]) * 0.02)
            return self.set_view(ep["start"] - pad, ep["end"] + pad, zoom="episode")
        if kind == "section":
            mark = self.mark()
            at = mark[0] if mark else pos
            secs = self.sections()
            sec = seclib.at(secs, at) or next((s for s in secs if s["start"] > at), None) or (secs[-1] if secs else None)
            if sec is None:
                self.app.lbl_status.config(text="No workshop sections for this recording — set its day's agenda in Project ▸ Workshop Sections….")
                return None
            return self._zoom_to_section(sec)
        span = float(kind)
        return self.set_view(pos - span * 0.25, pos + span * 0.75, zoom=kind)

    # ================================================================== workshop sections
    def sections(self) -> List[Dict]:
        """This recording's workshop sections (its day's agenda, shifted or its own), read again only when the project
        file changed."""
        doc = self.app.active_doc
        project = self.app.code_mode.project() if doc is not None else None
        if doc is None or project is None:
            return []
        try:
            stamp = (Path(project) / proj.PROJECT_FILE).stat().st_mtime_ns
        except OSError:
            return []
        key = (str(doc.path), str(project), stamp)
        hit = self.state.get("sec_cache")
        if hit and hit[0] == key:
            return hit[1]
        try:
            settings = proj.project_settings(project)
            clip = bool((doc.data.get("provenance") or {}).get("episode_of"))
            role = "interview" if clip else proj.role_for(project, Path(doc.path), settings)
            secs = seclib.for_transcript(project, Path(doc.path), None, role)
        except Exception:  # noqa: BLE001
            secs = []
        self.state["sec_cache"] = (key, secs)
        return secs

    def _zoom_to_section(self, sec: Dict):
        pad = max(2.0, (sec["end"] - sec["start"]) * 0.02)
        self.state["section"] = sec["name"]
        view = self.set_view(sec["start"] - pad, sec["end"] + pad, zoom="section")
        self.app.lbl_status.config(text=f"{sec['name']}: {short_ts(sec['start'])[:-2]} – {short_ts(sec['end'])[:-2]}")
        return view

    def step_section(self, d: int):
        """Zoom to the section before or after the one in view (or at the playhead)."""
        secs = self.sections()
        if not secs:
            self.app.lbl_status.config(text="No workshop sections for this recording — set its day's agenda in Project ▸ Workshop Sections….")
            return None
        a, b = self.view()
        mid = (a + b) / 2 if self.state.get("zoom") == "section" else self.app._current_pos()
        cur = next((k for k, s in enumerate(secs) if s["start"] <= mid < s["end"]), None)
        if cur is None:
            cur = next((k for k, s in enumerate(secs) if s["start"] > mid), len(secs)) - (1 if d > 0 else 0)
            k = cur + (1 if d > 0 else 0) if d > 0 else cur
        else:
            k = cur + d
        k = max(0, min(len(secs) - 1, k))
        return self._zoom_to_section(secs[k])

    def overview_press(self, event):
        """Click or drag in the overview strip: the part in view moves there (it keeps its length)."""
        w = max(1, int(self.overview.winfo_width()) - LABEL_W)
        dur = self.duration()
        t = max(0.0, min(dur, (event.x - LABEL_W) / w * dur))
        a, b = self.view()
        span = b - a if self.state.get("view") is not None else min(dur, 600.0)
        zoom = self.state.get("zoom") if self.state.get("view") is not None else None
        return self.set_view(t - span / 2, t + span / 2, zoom=zoom if zoom not in ("section", "episode") else None)

    def _draw_overview(self):
        ov = self.__dict__.get("overview")
        if ov is None:
            return
        secs = self.sections() if self.app.active_doc is not None else []
        want = self.app.active_doc is not None and (bool(secs) or self.state.get("view") is not None)
        if want != self.state.get("overview_shown"):
            self.state["overview_shown"] = want
            if want:
                ov.pack(fill=tk.X, pady=(2, 0), before=self.canvas)
            else:
                ov.pack_forget()
        if not want:
            return
        T = THEME
        ov.delete("all")
        w = int(ov.winfo_width())
        dur = self.duration()
        x0, x1 = LABEL_W, max(LABEL_W + 10, w - 8)
        X = lambda t: x0 + (x1 - x0) * max(0.0, min(dur, t)) / dur
        ov.create_text(6, OVERVIEW_H / 2, anchor="w", text="Session", fill=T["fg_dim"], font=self.app.f["small"])
        ov.create_rectangle(x0, 2, x1, OVERVIEW_H - 2, fill=T["bg_input"], outline="")
        for s in secs:
            ov.create_rectangle(X(s["start"]), 2, max(X(s["start"]) + 1, X(s["end"])), OVERVIEW_H - 2,
                                fill=self._dim(s["color"], 0.55), outline="")
        if self.state.get("view") is not None:
            a, b = self.view()
            ov.create_rectangle(X(a), 1, max(X(a) + 3, X(b)), OVERVIEW_H - 1, outline=T["fg_primary"], width=1)
        try:
            px = X(self.app._current_pos())
            self.state["ov_playhead"] = (ov.create_line(px, 0, px, OVERVIEW_H, fill="#f87171", width=2), x0, x1, dur)
        except Exception:  # noqa: BLE001
            pass

    def zoom_at(self, t: float, factor: float):
        """Zoom in (factor < 1) or out around time t, which stays under the mouse."""
        a, b = self.view()
        f = (t - a) / max(b - a, 1e-6)
        span = (b - a) * factor
        return self.set_view(t - f * span, t - f * span + span)

    def mousewheel(self, event):
        d = int(getattr(event, "delta", 0) or 0)
        if not d:
            return "break"
        if IS_MAC and abs(d) < 120:  # the Mac's wheel (and Tk 8.6's trackpad): small steps, many of them
            t = self.t(event.x) if event.x >= LABEL_W else sum(self.view()) / 2
            self.zoom_at(t, 1.07 ** max(-6, min(6, -d)))
            return "break"
        self.wheel(event, -1 if d > 0 else +1)
        return "break"

    @staticmethod
    def touchpad_deltas(delta: int) -> Tuple[int, int]:
        """Tk 9's <TouchpadScroll>: dx and dy, two signed 16-bit numbers in one (high and low)."""
        d = int(delta) & 0xFFFFFFFF
        dx, dy = d >> 16, d & 0xFFFF
        return (dx - 0x10000 if dx >= 0x8000 else dx), (dy - 0x10000 if dy >= 0x8000 else dy)

    def touchpad(self, event):
        """Two fingers on the trackpad: up and down zoom at the pointer, sideways moves the timeline."""
        dx, dy = self.touchpad_deltas(getattr(event, "delta", 0) or 0)
        if abs(dx) > abs(dy):
            a, b = self.view()
            x0, x1 = self.plot()
            step = -dx * (b - a) / max(1, x1 - x0)
            self.set_view(a + step, b + step)
        elif dy:
            t = self.t(event.x) if event.x >= LABEL_W else sum(self.view()) / 2
            self.zoom_at(t, 1.012 ** max(-40, min(40, -dy)))
        return "break"

    def wheel(self, event, direction: int):
        t = self.t(event.x) if event is not None and event.x >= LABEL_W else sum(self.view()) / 2
        return self.zoom_at(t, 1.25 if direction > 0 else 0.8)

    def _pan_steps(self, direction: int):
        a, b = self.view()
        step = (b - a) * 0.15 * direction
        return self.set_view(a + step, b + step)

    # ================================================================== the marked range
    def mark(self) -> Optional[Tuple[float, float]]:
        cdt = self.__dict__.get("state") or {}
        a, b = cdt.get("in"), cdt.get("out")
        if a is None or b is None:
            return None
        a, b = sorted((a, b))
        return (a, b) if b - a >= 0.2 else None

    def set_mark(self, a: Optional[float], b: Optional[float]):
        self.state["in"], self.state["out"] = a, b
        self._show_mark()
        self.draw()
        return self.mark()

    def _show_mark(self):
        mark = self.mark()
        lbl = self.__dict__.get("lbl_mark")
        if lbl is None:
            return
        if mark:
            lbl.config(text=f"Marked {short_ts(mark[0])[:-2]} – {short_ts(mark[1])[:-2]} ({mark[1] - mark[0]:.1f} s): ↩ or 1–9 codes it")
        elif self.state.get("in") is not None:
            lbl.config(text=f"From {short_ts(self.state['in'])[:-2]} — press O at the end")
        else:
            lbl.config(text="")  # (how to mark: the timeline's tooltip)
        loop = self.state.get("loop")
        self.btn_loop.config(text="⟳ Looping" if loop else "⟳", style=rounded.style_for(self.btn_loop.master, "SegOn" if loop else "Tool"))

    def mark_in(self):
        pos = self.app._current_pos()
        out = self.state.get("out")
        self.state["out"] = out if out is not None and out > pos else None
        return self.set_mark(pos, self.state["out"])

    def mark_out(self):
        pos = self.app._current_pos()
        a = self.state.get("in")
        if a is None:
            a = max(0.0, pos - 5.0)  # O alone: the last 5 seconds
        return self.set_mark(a, pos)

    def clear_mark(self):
        self.state["loop"] = None
        return self.set_mark(None, None)

    def play_mark(self):
        mark = self.mark()
        if mark is None:
            r = next((r for r in self.app.code_mode.state.get("resolved") or [] if r["id"] == self.app.code_mode.state.get("sel")), None)
            mark = (r["start"], r["end"]) if r else None
        if mark is None:
            self.app.lbl_status.config(text="Mark a range on the timeline first (drag, or I and O).")
            return None
        self.app._player_start(max(0.0, mark[0]), max(0.5, mark[1] - mark[0]))
        return mark

    def toggle_loop(self):
        """Play the marked range (or the selected coding) over and over, until L again."""
        if self.state.get("loop"):
            self.state["loop"] = None
            self._show_mark()
            if self.app.__dict__.get("playing"):
                self.app._toggle_play()
            return None
        mark = self.mark()
        if mark is None:
            r = next((r for r in self.app.code_mode.state.get("resolved") or [] if r["id"] == self.app.code_mode.state.get("sel")), None)
            mark = (r["start"], r["end"]) if r else None
        if mark is None:
            self.app.lbl_status.config(text="Mark a range (or select a coding) to loop it.")
            return None
        self.state["loop"] = mark
        self._show_mark()
        self.app._player_start(mark[0])
        return mark

    def code_mark(self, code_id: str, memo: str = "") -> Optional[str]:
        """Code the marked range with a code: a time coding (it doesn't need the transcript's words)."""
        doc, cb = self.app.code_mode.current(), self.app.code_mode.codebook()
        mark = self.mark()
        if doc is None or cb is None or mark is None or cb.get(code_id) is None:
            return None
        kid = cod.add_coding(doc, code_id, mark[0], mark[1], memo=memo)
        self.app.code_mode.commit(f"Coded “{cb.get(code_id)['name']}”: {short_ts(mark[0])[:-2]} – {short_ts(mark[1])[:-2]} (by time)")
        self.app.code_mode.count(code_id, +1)
        self.app.code_mode.use_recent(code_id)
        if self.state.get("lane_mode") == "chosen" and code_id not in self.shown_codes():
            self.set_shown(code_id, True)  # a code used on the timeline gets its lane
        self.state["loop"] = None
        self.state["in"] = self.state["out"] = None
        self._show_mark()
        self.app.code_mode.render(doc)
        self.app.code_mode.fill_codebook()
        self.app.code_mode.select_coding(kid)
        return kid

    # ================================================================== coding while watching
    def live_toggle(self, code_id: str) -> Optional[str]:
        """While the video plays: the first press starts a coding at the playhead, the second ends it there."""
        cb = self.app.code_mode.codebook()
        if cb is None or cb.get(code_id) is None:
            return None
        live = self.state.setdefault("live", {})
        pos = self.app._current_pos()
        name = cb.get(code_id)["name"]
        if code_id not in live:
            live[code_id] = pos
            self.app.lbl_status.config(text=f"● “{name}” from {short_ts(pos)[:-2]} — press the same key again to end it.")
            self.draw()
            return "started"
        start = live.pop(code_id)
        if pos - start < 0.3:
            self.draw()
            return None
        self.state["in"], self.state["out"] = start, pos
        return self.code_mark(code_id)

    # ================================================================== mouse
    def hit(self, x: float, y: float) -> Optional[Tuple[str, str, Optional[str]]]:
        """(coding id, kind, 'start'/'end' if on an edge else None) under the mouse."""
        best = None
        for x0, y0, x1, y1, kid, kind in self.state.get("hits") or []:
            if y0 - 2 <= y <= y1 + 2 and x0 - EDGE_PX <= x <= x1 + EDGE_PX:
                edge = "start" if abs(x - x0) <= EDGE_PX else "end" if abs(x - x1) <= EDGE_PX else None
                if x1 - x0 < 3 * EDGE_PX:
                    edge = None if x0 <= x <= x1 else edge
                cand = (x1 - x0, kid, kind, edge)
                if best is None or cand[0] < best[0]:
                    best = cand
        return (best[1], best[2], best[3]) if best else None

    def press(self, event):
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        if self.app.active_doc is None:
            return None
        whole = self.state.get("view") is None
        if event.y < RULER_H and not whole:
            self.state["drag"] = {"mode": "pan", "x": event.x, "view": self.view(), "moved": False}
            return "pan"
        rows_now = self.state.get("rows") or {}
        if event.x < LABEL_W:  # a row's name: fold it away, or open it again
            for key, rk in (("sections", "sections"), ("frames", "frames"), ("videos", "videos_head"), ("pictures", "pictures"),
                            ("codes", "codes_head")):
                r = rows_now.get(rk)
                if r and r[0] <= event.y < r[1]:
                    self.state["drag"] = None
                    self.toggle_fold(key)
                    return "fold"
        prow = rows_now.get("pictures")
        if prow and prow[0] <= event.y < prow[1] and event.x >= LABEL_W:  # a picture: open it
            hit = [pid for x0, x1, pid in self.state.get("picture_hits") or [] if x0 <= event.x <= x1]
            if hit:  # a click opens it; a drag moves it along the timeline (its codes come along)
                p = piclib.get(self.app.active_doc, hit[-1])
                self.state["drag"] = {"mode": "picture", "pid": hit[-1], "x": event.x, "moved": False,
                                    "dt": self.t(event.x) - float(p["start"])}
                return "picture"
        vrow = rows_now.get("videos")
        if vrow and vrow[0] <= event.y < vrow[1]:  # a video's lane: show that video (here, if clicked on its time)
            k = int((event.y - vrow[0]) // VIDEO_LANE_H)
            vl = self.state.get("video_lanes") or []
            if 0 <= k < len(vl):
                self.state["drag"] = None
                self.app.video.select_video(vl[k][0])
                if event.x >= LABEL_W:
                    self.jump(self.t(event.x))
                self.draw()
                return "video"
        srow = (self.state.get("rows") or {}).get("sections")
        if srow and srow[0] <= event.y < srow[1] and event.x >= LABEL_W:
            sec = next((s for x0, x1, s in self.state.get("section_hits") or [] if x0 <= event.x <= x1), None)
            if sec is not None:
                self.state["drag"] = None
                self._zoom_to_section(sec)
                return "section"
        hit = self.hit(event.x, event.y) if event.x >= LABEL_W else None
        if hit and hit[2]:
            self.state["drag"] = {"mode": "edge", "kid": hit[0], "edge": hit[2], "t": None}
            return "edge"
        # scrub: grab the playhead, or the ruler when the whole recording is shown (nothing to pan) — the playhead
        # follows the mouse and Condense jumps once; dragging anywhere else still marks a range to code
        near_playhead = event.x >= LABEL_W and abs(event.x - self.x(self.app._current_pos())) <= 6
        if event.y < RULER_H or near_playhead:
            self.state["drag"] = {"mode": "scrub", "x": event.x, "moved": False}
            return "scrub"
        self.state["drag"] = {"mode": "range", "t0": self.t(event.x), "x": event.x, "kid": hit[0] if hit else None, "moved": False}
        return "range"

    def motion(self, event):
        d = self.state.get("drag")
        if not d:
            return None
        if d["mode"] == "pan":
            a, b = d["view"]
            x0, x1 = self.plot()
            dt = (event.x - d["x"]) / max(x1 - x0, 1) * (b - a)
            d["moved"] = d["moved"] or abs(event.x - d["x"]) > 3
            self.state["view"] = None
            self.set_view(a - dt, b - dt)
            self.state["drag"] = d
        elif d["mode"] == "edge":
            d["t"] = self.t(event.x)
            self.draw()
        elif d["mode"] == "scrub":
            d["moved"] = d["moved"] or abs(event.x - d["x"]) > 3
            self._scrub_to(self.t(event.x))
        elif d["mode"] == "picture":
            if abs(event.x - d["x"]) > 3:
                d["moved"] = True
                d["t"] = max(0.0, self.t(event.x) - d["dt"])
                try:
                    self.canvas.configure(cursor="sb_h_double_arrow")
                except tk.TclError:  # noqa: BLE001
                    pass
        else:
            if abs(event.x - d["x"]) > 3:
                d["moved"] = True
                self.state["in"], self.state["out"] = d["t0"], self.t(event.x)
                self._show_mark()
                self.draw()
        return d["mode"]

    def release(self, event):
        d = self.state.get("drag")
        self.state["drag"] = None
        if not d:
            return None
        if d["mode"] == "pan":
            if not d["moved"]:
                self.jump(self.t(event.x))
            self.draw(request_frames=True)
            return "pan"
        if d["mode"] == "edge":
            t = self.t(event.x)
            return self._move_edge(d["kid"], d["edge"], t)
        if d["mode"] == "picture":
            if not d["moved"]:
                self.app._open_picture(d["pid"])
                return "picture"
            doc = self.app.active_doc
            p = piclib.get(doc, d["pid"])
            if p is None:
                return None
            length = float(p.get("end") or p["start"]) - float(p["start"])
            start = min(max(0.0, d["t"]), max(0.0, self.duration() - length))
            piclib.update(doc, d["pid"], start=start, end=start + length)
            self.app.code_mode.commit(f"Moved the picture {p.get('title') or ''} to {piclib.when(piclib.get(doc, d['pid']))}.".replace("  ", " "))
            self.app._after_picture_codes()
            return "moved"
        if d["mode"] == "scrub":
            job = self.__dict__.get("_scrub_job")
            if job is not None:
                try:
                    self.app.after_cancel(job)
                except tk.TclError:
                    pass
            self._scrub_job = self.scrub_target = None
            return self.jump(self.t(event.x))
        if not d["moved"]:  # a click: select the coding there, or jump
            if d.get("kid"):
                self.app.code_mode.select_coding(d["kid"])
                self.draw()
                return d["kid"]
            self.jump(self.t(event.x))
            return "jump"
        self.state["in"], self.state["out"] = d["t0"], self.t(event.x)
        self._show_mark()
        self.draw()
        return self.mark()

    def _scrub_to(self, t: float):
        """While dragging: only the playhead and the time move; the jump (text, video frame, playback) waits until the
        mouse rests or is released — a drag over hours doesn't start dozens of ffmpeg/ffplay processes."""
        self.scrub_target = t
        cv, ph = self.__dict__.get("canvas"), self.state.get("playhead")
        if cv is not None and ph is not None:
            x = self.x(t)
            cv.coords(ph, x, 0, x, (self.state.get("rows") or {}).get("bottom", (0, 60))[1])
        try:
            self.app.lbl_time.configure(text=f"{short_ts(t)[:-2]} / {short_ts(self.app._duration())[:-2]}")
        except tk.TclError:
            pass
        job = self.__dict__.get("_scrub_job")
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass
        self._scrub_job = self.app.after(180, self.settle)
        return t

    def _double(self, event):
        srow = (self.state.get("rows") or {}).get("sections")
        if srow and srow[0] <= event.y < srow[1]:  # a section's name: play from its start
            sec = next((s for x0, x1, s in self.state.get("section_hits") or [] if x0 <= event.x <= x1), None)
            if sec is not None:
                self.jump(sec["start"])
                if not self.app.playing:
                    self.app._player_start(sec["start"])
                return "play"
        hit = self.hit(event.x, event.y)
        if hit:
            return self.app.code_mode.play_coding(hit[0])
        return None

    def hover(self, event):
        cv, item = self.__dict__.get("canvas"), (self.__dict__.get("state") or {}).get("hover_item")
        if cv is None or item is None:
            return
        if event is None or event.x < LABEL_W or self.app.active_doc is None:
            cv.itemconfigure(item, text="")
            return
        t = self.t(event.x)
        x0, x1 = self.plot()
        left = event.x > x1 - 80
        label = short_ts(t)[:-2]
        rows = self.state.get("rows") or {}
        pr, sr = rows.get("pictures"), rows.get("sections")
        if pr and pr[0] <= event.y < pr[1]:
            hit = [pid for x0, x1, pid in self.state.get("picture_hits") or [] if x0 <= event.x <= x1]
            p = piclib.get(self.app.active_doc, hit[-1]) if hit else None
            if p is not None:
                label = f"{piclib.when(p)} · {p.get('title') or piclib.source_label(self.app.active_doc, p)}"
        elif sr and sr[0] <= event.y < sr[1]:
            sec = next((x for x in self.sections() if x["start"] <= t < x["end"]), None)
            if sec is not None:
                label = f"{label} · {sec['name']} ({short_ts(sec['start'])[:-2]}–{short_ts(sec['end'])[:-2]})"
        cv.itemconfigure(item, text=label, anchor="ne" if left else "nw")
        cv.coords(item, event.x - 6 if left else event.x + 6, RULER_H + 1)
        hit = self.hit(event.x, event.y)
        try:
            cv.configure(cursor="sb_h_double_arrow" if hit and hit[2] else "hand2" if hit else "crosshair")
        except Exception:
            pass

    def jump(self, t: float):
        self.seek(t)
        self.app.code_mode.follow(t)
        self.playhead(t)
        return t

    def _move_edge(self, kid: str, edge: str, t: float) -> Optional[str]:
        doc = self.app.code_mode.current()
        c = cod.get_coding(doc, kid) if doc is not None else None
        r = next((r for r in self.app.code_mode.state.get("resolved") or [] if r["id"] == kid), None)
        if c is None or r is None:
            self.draw()
            return None
        start, end = (t, r["end"]) if edge == "start" else (r["start"], t)
        if not cod.set_coding_span(doc, kid, start, end):
            self.draw()
            return None
        self.app.code_mode.commit(f"Coding moved: {short_ts(min(start, end))[:-2]} – {short_ts(max(start, end))[:-2]}")
        self.app.code_mode.render(doc) if c.get("kind") == "time" else self.app.code_mode.refresh_codings(doc)
        self.app.code_mode.select_coding(kid)
        return kid

    def menu(self, event):
        hit = self.hit(event.x, event.y) if event.x >= LABEL_W else None
        m = PopupMenu(self.app)
        cb = self.app.code_mode.codebook()
        if hit:
            kid, kind, _edge = hit
            self.app.code_mode.select_coding(kid)
            m.add_command(label="▶ Play", command=lambda: self.app.code_mode.play_coding(kid))
            m.add_command(label="⟳ Loop", command=lambda: (self.clear_mark(), self.toggle_loop()))
            if kid and (cod.get_coding(self.app.active_doc, kid) or {}).get("code") == cod.COMMENT:
                m.add_command(label="Edit comment…", command=lambda: self.app._comment_dialog(kid))
                m.add_command(label="Code it (turn the comment into a coding)…", command=lambda: self.app.code_mode.change_code(kid))
            else:
                m.add_command(label="Memo…", command=lambda: self.app.code_mode.memo(kid))
                m.add_command(label="Change code…", command=lambda: self.app.code_mode.change_code(kid))
            if kind == "time":
                m.add_command(label="Attach to the words said in it", command=lambda: self._attach(kid))
            else:
                m.add_command(label="Keep by time only (not tied to the words)", command=lambda: self._detach(kid))
            m.add_separator()
            m.add_command(label="Delete coding", command=lambda: self.app.code_mode.remove(kid))
        else:
            mark = self.mark()
            code = self.app.code_mode.selected_code()
            if mark:
                if code and cb and cb.get(code):
                    m.add_command(label=f"Code with “{cb.get(code)['name']}”", command=lambda: self.code_mark(code))
                m.add_command(label="New code for the marked range…", command=lambda: self.app.code_mode.new_code(parent=code, apply=True))
                for k, cid in enumerate(self.app.code_mode.state["recent"][:9]):
                    if cb and cb.get(cid):
                        m.add_command(label=f"{k + 1}  {cb.get(cid)['name']}", command=lambda cid=cid: self.code_mark(cid))
                m.add_command(label="Code with a description…", command=lambda: self.app.code_mode.time_dialog(*mark))
                m.add_command(label="✎ Comment on the marked range…  (M)", command=lambda: self.app._comment_dialog())
                m.add_separator()
                m.add_command(label="▶ Play the marked range", command=self.play_mark)
                m.add_command(label="Clear the mark", command=self.clear_mark)
                m.add_separator()
            t = self.t(event.x)
            doc = self.app.active_doc
            pr = (self.state.get("rows") or {}).get("pictures")
            phit = [pid for x0, x1, pid in self.state.get("picture_hits") or [] if x0 <= event.x <= x1] \
                if pr and pr[0] <= event.y < pr[1] else []
            if phit and doc is not None:  # a picture: open, code, remove
                pid = phit[-1]
                p = piclib.get(doc, pid)
                m.add_command(label=f"Open the picture {p.get('title') or piclib.when(p)}", command=lambda: self.app._open_picture(pid))
                choices = self.app.code_mode.code_choices()
                if choices:
                    sub = PopupMenu(self.app, parent=m)
                    for cid, cname in choices:
                        sub.add_command(label=cname, command=lambda k=cid: self.code_picture_here(pid, k))
                    m.add_cascade(label="Code the picture with", menu=sub)
                for c in piclib.codes_of(doc, pid):
                    cname = (cb.get(c["code"]) or {}).get("name", "?") if cb else "?"
                    m.add_command(label=f"Remove “{cname}” from the picture", command=lambda k=c["code"]: self._uncode_picture_here(pid, k))
                m.add_command(label="Move it to the playhead", command=lambda: self._move_picture_here(pid))
                m.add_command(label="Remove the picture", command=lambda: self._remove_picture_here(pid))
                m.add_separator()
            for e in (doc.episodes if doc is not None else []):  # an episode here: code it (its codes go with it)
                if e["start"] <= t <= e["end"]:
                    name = f"{e['type']} {e.get('label') or ''}".strip()
                    choices = self.app.code_mode.code_choices()
                    if choices:
                        sub = PopupMenu(self.app, parent=m)
                        for cid, cname in choices:
                            sub.add_command(label=cname, command=lambda k=cid, eid=e["id"]: self.code_episode(eid, k))
                        m.add_cascade(label=f"Code the episode “{name}” with", menu=sub)
                    for c in doc.episode_codes(e["id"]):
                        cname = (cb.get(c["code"]) or {}).get("name", "?") if cb else "?"
                        m.add_command(label=f"Remove “{cname}” from the episode “{name}”",
                                      command=lambda k=c["code"], eid=e["id"]: self.uncode_episode(eid, k))
                    src = e.get("source") or {}
                    if src.get("transcript"):
                        m.add_command(label=f"Open its transcript (the episode “{name}”)",
                                      command=lambda eid=e["id"]: self.app._open_episode_transcript(eid))
                    vids = [v for v in doc.videos() if v.get("pieces")]
                    if vids and not src.get("clip"):
                        sub = PopupMenu(self.app, parent=m)
                        for v in vids:
                            sub.add_command(label=v["label"] + ("  ✓" if src.get("video") == v["id"] else ""),
                                            command=lambda vid=v["id"], eid=e["id"]: self.app._link_episode_video(eid, vid))
                        if src.get("video"):
                            sub.add_separator()
                            sub.add_command(label="None", command=lambda eid=e["id"]: self.app._unlink_episode_video(eid))
                        m.add_cascade(label=f"Its own video (the episode “{name}”)", menu=sub)
                    m.add_separator()
            bm = self.app._comment_minutes() * 60
            ba = int(t // bm) * bm
            m.add_command(label=f"✎ Comment on this {bm // 60}-minute block ({short_ts(ba)[:-2]} – "
                                f"{short_ts(min(ba + bm, self.app._duration()))[:-2]})…", command=lambda: self.app._comment_on_block(t))
            m.add_command(label=f"Mark from here ({short_ts(t)[:-2]})", command=lambda: self.set_mark(t, self.state.get("out")))
            m.add_command(label="Zoom in here", command=lambda: self.zoom_at(t, 0.5))
            m.add_command(label="Zoom out", command=lambda: self.zoom_at(t, 2.0))
            m.add_command(label="Whole recording", command=lambda: self.zoom("whole"))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return m

    def _attach(self, kid: str) -> bool:
        doc = self.app.code_mode.current()
        if doc is None or not cod.attach_to_words(doc, kid):
            self.app.lbl_status.config(text="No words in that stretch — it stays a time coding.")
            return False
        self.app.code_mode.commit("Time coding attached to its words")
        self.app.code_mode.render(doc)
        self.app.code_mode.select_coding(kid)
        return True

    def _detach(self, kid: str) -> bool:
        doc = self.app.code_mode.current()
        if doc is None or not cod.detach_from_words(doc, kid):
            return False
        self.app.code_mode.commit("Coding kept by time only")
        self.app.code_mode.render(doc)
        self.app.code_mode.select_coding(kid)
        return True

    # ================================================================== keys (from _cd_key)
    def key(self, k: str) -> bool:
        """Timeline keys in the Coding tab. True if handled."""
        if k in ("i", "I"):
            self.mark_in()
        elif k in ("o", "O"):
            self.mark_out()
        elif k in ("l", "L"):
            self.toggle_loop()
        elif k in ("x", "X"):
            self.clear_mark()
        elif k in ("m", "M"):
            self.app._comment_dialog()
        elif k in ("p", "P"):
            self.app._picture_now()
        elif k in ("comma", "period", "less", "greater"):
            step = {"comma": -FRAME_STEP, "period": FRAME_STEP, "less": -1.0, "greater": 1.0}[k]
            if self.app.__dict__.get("playing"):
                self.app._toggle_play()
            self.jump(max(0.0, min(self.duration(), self.app._current_pos() + step)))
        else:
            return False
        return True

    @staticmethod
    def _dim(color: str, f: float = 0.45, bg: Optional[str] = None) -> str:
        """Mix a colour towards the timeline background (default THEME['bg_input'])."""
        bg = bg or THEME["bg_input"]
        c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{int(b[k] + (c[k] - b[k]) * f):02x}" for k in range(3))

    def redraw_soon(self):
        """Redraw the timeline once things have settled: a change (save) and the transcript's redraw that follows both
        ask for it — one drawing for the two (each took ~0.15 s on a 5-hour session)."""
        if self.__dict__.get("_redraw_job"):
            return None

        def run():
            self._redraw_job = None
            self.draw()
        try:
            self._redraw_job = self.app.after_idle(run)
        except tk.TclError:  # noqa: BLE001
            self._redraw_job = None
            return self.draw()
        return None

    def playhead_moved(self):
        return self.playhead()

    def settle(self):
        """The mouse rested (or was released) after dragging along the timeline: jump there once."""
        self._scrub_job = None
        pos = self.__dict__.get("scrub_target")
        self.scrub_target = None
        if pos is not None:
            self.seek(pos)

    def seek(self, pos: float):
        import bisect

        i = max(0, bisect.bisect_right(self.app.editor.span_starts, pos) - 1) if self.app.editor.span_starts else None
        if i is not None and i < len(self.app.editor.word_spans):
            self.app.editor.select_span(i)
        if self.app.playing:
            self.app._player_start(pos)
        else:
            self.app.play_pos = pos
            self.app._update_time_label()
            self.app.video.still(pos)
