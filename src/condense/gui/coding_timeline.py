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

LABEL_W = 128         # the lane names
RULER_H = 18
SECTIONS_H = 19       # the workshop sections: a thin band under the ruler, with their names
OVERVIEW_H = 12       # the whole session above the timeline (its sections, and the part shown)
FRAMES_H = 40
SPEAKERS_H = 12
LANE_H = 17
VIDEO_LANE_H = 11     # a session's videos (when it has more than one): where each has a picture
THUMB_W_MAX = 60      # a picture's thumbnail on the timeline: at most this wide
COLLAPSED_H = 12      # a row folded away by clicking its name: a thin strip (its colours, no names or pictures)
FOLDABLE = ("sections", "frames", "videos", "pictures", "codes")
PICTURES_H = 36       # photos and video frames placed on the timeline (see core/pictures.py)
MAX_LANES = 14
MIN_SPAN = 4.0        # seconds: the closest zoom
EDGE_PX = 5           # how near a bar's edge grabs it
FRAME_STEP = 0.04     # one frame at 25 fps
TICK_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200)


def tick_step(span: float, plot_w: float, min_px: float = 90.0) -> int:
    """Seconds between ruler ticks, so that they are at least min_px apart."""
    for step in TICK_STEPS:
        if step / max(span, 1e-6) * plot_w >= min_px:
            return step
    return TICK_STEPS[-1]


def tick_label(t: float, step: int) -> str:
    t = int(round(t))
    h, m, s = t // 3600, t // 60 % 60, t % 60
    if step >= 60:
        return f"{h}:{m:02d}" if h else f"0:{m:02d}"
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Timeline:
    """The timeline under the Transcript tab (Code and Edit mode): the recording in time — a ruler, frames, who speaks, the episodes, one lane per code — for coding video and reviewing. A part of the main window of its own: the app holds it as app.timeline, and it reaches the rest of the app through self.app."""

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

    # ================================================================== geometry (pure: testable)
    def plot(self) -> Tuple[int, int]:
        w = max(LABEL_W + 60, int(self.canvas.winfo_width()))
        return LABEL_W, w - 8

    def x(self, t: float) -> float:
        a, b = self.view()
        x0, x1 = self.plot()
        return x0 + (t - a) / max(b - a, 1e-6) * (x1 - x0)

    def _xfun(self):
        """_cdt_x for many shapes at once: the view and the width looked up once."""
        a, b = self.view()
        x0, x1 = self.plot()
        k = (x1 - x0) / max(b - a, 1e-6)
        return lambda t: x0 + (t - a) * k

    def t(self, x: float) -> float:
        a, b = self.view()
        x0, x1 = self.plot()
        return a + max(0.0, min(1.0, (x - x0) / max(x1 - x0, 1))) * (b - a)

    def _has_video(self) -> bool:
        try:
            return self.app.video.media() is not None
        except Exception:
            return False

    def shown_codes(self) -> List[str]:
        """The codes chosen for the timeline in this project (right-click a code ▸ Show on timeline)."""
        project, cb = self.app.code_mode.project(), self.app.code_mode.codebook()
        if project is None or cb is None:
            return []
        ids = (self.app.settings.get("timeline_codes") or {}).get(str(project)) or []
        return [c["id"] for _d, c in cb.ordered() if c["id"] in ids]

    def set_shown(self, code_id: str, shown: bool):
        project = self.app.code_mode.project()
        if project is None or not code_id:
            return None
        allv = self.app.settings.setdefault("timeline_codes", {})
        ids = [i for i in allv.get(str(project)) or [] if i != code_id]
        if shown:
            ids.append(code_id)
        allv[str(project)] = ids
        self.app._save_settings()
        self.app.code_mode.fill_codebook()
        self.draw()
        return ids

    def lane_codes(self, resolved: List[Dict]) -> List[str]:
        """One lane per code shown on the timeline; while none are chosen, the codes used in view (codebook order)."""
        cb = self.app.code_mode.codebook()
        if cb is None:
            return []
        comments = [cod.COMMENT] if any(r["code"] == cod.COMMENT for r in resolved) else []  # always, while there are any
        shown = [c for c in self.shown_codes() if c != cod.COMMENT]
        if shown:
            self.state["lane_mode"] = "chosen"
            return (comments + shown)[:MAX_LANES]
        self.state["lane_mode"] = "used"
        a, b = self.view()
        used = {r["code"] for r in resolved if r["end"] >= a and r["start"] <= b and not r.get("orphan")}
        used |= set(self.state.get("live") or {})
        return (comments + [c["id"] for _d, c in cb.ordered() if c["id"] in used])[:MAX_LANES]

    def add_to_timeline_items(self) -> List[Tuple]:
        """What + Add ▾ offers, for what is selected (words), the marked range, or the playhead."""
        mark = self.mark()
        where = (f"{short_ts(mark[0])[:-2]}–{short_ts(mark[1])[:-2]}" if mark else
                 "the selection" if (self.app.code_mode.visible() and self.app.code_mode.selection_words()) or self.app.editor.selected_segments() else
                 f"the playhead ({short_ts(self.app._current_pos())[:-2]})")
        codes = [(name, lambda k=cid: self._add_code_here(k)) for cid, name in self.app.code_mode.code_choices()]
        items: List[Tuple] = [(f"Comment on {where}…", lambda: self.app._comment_dialog(target=self.app._comment_target()))]
        if codes:
            items.append(("cascade", f"Code {where} with", codes))
        items += [(f"Episode over {where}…" if mark or where == "the selection" else "Episode…", self._add_episode_here),
                  ("Picture of this moment (from the shown video)" if not mark else f"Picture over {where}",
                   self.app._picture_now),
                  ("Add photos to place on the timeline…", self.app._add_photos_dialog)]
        return items

    def code_picture_here(self, pid: str, code_id: str) -> Optional[str]:
        doc, cb = self.app.active_doc, self.app.code_mode.codebook()
        if doc is None or cb is None or cb.get(code_id) is None:
            return None
        before = len(piclib.codes_of(doc, pid))
        kid = piclib.code_picture(doc, pid, code_id)
        if kid and len(piclib.codes_of(doc, pid)) > before:
            p = piclib.get(doc, pid)
            self.app.code_mode.commit(f"Coded the picture {p.get('title') or piclib.when(p)}: “{cb.get(code_id)['name']}”")
            self.app.code_mode.count(code_id, +1)
            self.app.code_mode.use_recent(code_id)
            self.app._after_picture_codes()
        return kid

    def _uncode_picture_here(self, pid: str, code_id: str) -> bool:
        doc = self.app.active_doc
        if doc is None or not piclib.uncode_picture(doc, pid, code_id):
            return False
        self.app.code_mode.commit("Removed a code from the picture")
        self.app.code_mode.count(code_id, -1)
        self.app._after_picture_codes()
        return True

    def _move_picture_here(self, pid: str):
        doc = self.app.active_doc
        p = piclib.get(doc, pid)
        length = float(p.get("end") or p["start"]) - float(p["start"])
        t = self.app._current_pos()
        piclib.update(doc, pid, start=t, end=t + length)
        self.app.code_mode.commit(f"Moved the picture to {piclib.when(piclib.get(doc, pid))}.")
        self.app._after_picture_codes()

    def _remove_picture_here(self, pid: str):
        doc = self.app.active_doc
        p = piclib.get(doc, pid)
        piclib.remove(doc, pid)
        self.app.code_mode.commit(f"Removed the picture at {piclib.when(p)} (the photo file is not deleted).")
        self.app._after_picture_codes()

    def code_episode(self, ep_id: str, code_id: str) -> Optional[str]:
        doc = self.app.active_doc
        cb = self.app.code_mode.codebook()
        if doc is None or cb is None or cb.get(code_id) is None:
            return None
        before = len(doc.episode_codes(ep_id))
        kid = doc.code_episode(ep_id, code_id)
        if kid and len(doc.episode_codes(ep_id)) > before:
            e = doc.get_episode(ep_id)
            self.app.code_mode.commit(f"Coded the episode {e['type']} {e.get('label') or ''}: “{cb.get(code_id)['name']}”".replace("  ", " "))
            self.app.code_mode.count(code_id, +1)
            self.app.code_mode.use_recent(code_id)
            self.app._after_picture_codes()
        return kid

    def uncode_episode(self, ep_id: str, code_id: str) -> bool:
        doc = self.app.active_doc
        if doc is None or not doc.uncode_episode(ep_id, code_id):
            return False
        cb = self.app.code_mode.codebook()
        self.app.code_mode.commit(f"Removed the code “{(cb.get(code_id) or {}).get('name', code_id) if cb else code_id}” from the episode")
        self.app.code_mode.count(code_id, -1)
        self.app._after_picture_codes()
        return True

    def _add_to_timeline_menu(self, btn=None):
        menu = self.app._make_menu(self.add_to_timeline_items())
        if btn is not None:
            menu.popup_below(btn)
        return menu

    def _add_code_here(self, code_id: str):
        """Code the selected words (Code mode), else the marked range, by this code."""
        if self.app.code_mode.visible() and self.app.code_mode.selection_words():
            return self.app.code_mode.apply(code_id)
        if self.mark() is not None:
            return self.code_mark(code_id)
        self.app.lbl_status.config(text="Select the words to code, or mark a stretch on the timeline (drag on it), first.")
        return None

    def _add_episode_here(self):
        mark = self.mark()
        if mark is not None:
            return self.app._episodes_dialog(preset={"type": self.app._episode_types()[0], "label": "", "start": mark[0], "end": mark[1]})
        if self.app.editor.selected_segments():
            return self.app._mark_episode()
        return self.app._episodes_dialog()

    def _video_lanes(self, doc) -> List[Tuple]:
        """(video id or None for the main one, label, transcript stretches it has a picture for, shown now) — only when
        the transcript has more than one video."""
        extras = doc.videos()
        if not extras:
            return []
        dur = self.app._duration()
        sel = self.app.video.selected_video()
        out = []
        if doc.find_video() is not None:
            out.append((None, self.app.video.main_video_label(), videolink.covered(doc.video_pieces(), dur), sel is None))
        for v in extras:
            out.append((v["id"], v["label"], videolink.covered(v.get("pieces"), dur) if v.get("pieces") else [],
                        sel is not None and sel["id"] == v["id"]))
        return out

    def _folded(self) -> set:
        """The rows folded away (clicking a row's name folds it, or opens it again): kept between sessions."""
        return set(self.app.settings.get("timeline_folded") or [])

    def toggle_fold(self, key: str):
        folded = self._folded()
        folded ^= {key}
        self.app.settings["timeline_folded"] = sorted(folded)
        self.draw()
        if key == "frames" and key not in folded:
            with logged("Getting the timeline's frames"):
                self._request_frames()

    def _rows(self, n_lanes: int) -> Dict[str, Tuple[int, int]]:
        y = 0
        rows = {"ruler": (0, RULER_H)}
        y = RULER_H
        folded = self._folded()
        rows["folded"] = folded  # (not a row: which rows are folded)
        if self.state.get("has_sections"):
            h = COLLAPSED_H if "sections" in folded else SECTIONS_H
            rows["sections"] = (y, y + h)
            y += h
        if self._has_video():
            if "frames" in folded:
                rows["frames"] = (y + 1, y + COLLAPSED_H - 1)
                y += COLLAPSED_H
            else:
                rows["frames"] = (y + 2, y + 2 + FRAMES_H)
                y += FRAMES_H + 4
        if self.state.get("n_pictures"):
            h = COLLAPSED_H if "pictures" in folded else PICTURES_H
            rows["pictures"] = (y + 1, y + 1 + h)
            y += h + 3
        nv = len(self.state.get("video_lanes") or [])
        if nv:
            rows["videos_head"] = (y, y + COLLAPSED_H)
            y += COLLAPSED_H
            if "videos" not in folded:
                rows["videos"] = (y, y + nv * VIDEO_LANE_H)
                y += nv * VIDEO_LANE_H + 3
        rows["speakers"] = (y + 1, y + 1 + SPEAKERS_H)
        rows["checked"] = (y + SPEAKERS_H + 2, y + SPEAKERS_H + 5)
        y += SPEAKERS_H + 8
        if n_lanes:
            rows["codes_head"] = (y, y + COLLAPSED_H)
            y += COLLAPSED_H
            if "codes" in folded:  # all the codes' bars in the group's one line
                rows["lanes"] = rows["codes_head"]
                rows["bottom"] = (0, y + 4)
                return rows
        rows["lanes"] = (y, y + max(1, n_lanes) * LANE_H)
        rows["bottom"] = (0, y + max(1, n_lanes) * LANE_H + 4)
        return rows

    def items(self) -> List[Tuple]:
        """Everything to draw, as plain shapes (the tests check these):
        ('episode', x0, x1, colour) · ('tick', x, label) · ('speaker', x0, x1, colour) · ('lane', y0, y1, code, name, colour)
        · ('bar', x0, x1, y0, y1, colour, kind, coding_id, selected) · ('live', x0, x1, y0, y1, colour) · ('mark', x0, x1)
        · ('in', x) · ('frame', x0, x1, t)."""
        doc = self.app.active_doc
        if doc is None:
            self.state["hits"], self.state["lanes"] = [], []
            return []
        if self.state.get("path") != str(doc.path):  # another transcript: as you left it (zoom), nothing marked
            saved = (self.app.settings.get("timeline_views") or {}).get(str(doc.path)) or [None, None]
            self.state.update(view=tuple(saved[0]) if saved[0] else None, zoom=saved[1] if saved[0] else "whole",
                            live={}, loop=None, thumbs={}, path=str(doc.path))
            self.state["in"] = self.state["out"] = None
            self._show_mark()
        a, b = self.view()
        x0p, x1p = self.plot()
        X = self._xfun()
        cb = self.app.code_mode.codebook()
        cd = self.app.code_mode.__dict__.get("state") or {}
        if cd.get("doc") is doc and self.app.code_mode.visible() and cd.get("resolved") is not None:
            resolved = cd["resolved"]           # the Coding tab has just worked them out
        else:
            resolved = cod.resolve(doc)         # e.g. after editing in the Transcript tab: where they are now
        lanes = self.lane_codes(resolved)
        self.state["lanes"] = lanes
        secs = self.sections()
        self.state["has_sections"] = bool(secs)
        self.state["video_lanes"] = self._video_lanes(doc)
        pics = piclib.placed(doc)
        self.state["n_pictures"] = len(pics)
        rows = self._rows(len(lanes))
        self.state["rows"] = rows
        view = (a, b, x0p, x1p, X)
        items: List[Tuple] = []
        self._band_items(items, doc, view, secs, pics, rows)
        self._ruler_items(items, view, rows)
        items += self._speaker_items(doc, view)
        # (words Whisper was unsure of are no longer ticked here: in most sessions that was every sentence, and the
        # ticks hid the speakers. The transcript still marks them, and ◀ ▶ (← →) in the review bar go through them.)
        self.state["hits"] = self._code_items(items, view, resolved, lanes, cb, rows)
        mark = self.mark()
        if mark:
            items.append(("mark", max(x0p, X(mark[0])), min(x1p, X(mark[1]))))
        elif self.state.get("in") is not None:
            items.append(("in", X(self.state["in"])))
        return items

    def _band_items(self, items: List[Tuple], doc, view, secs, pics, rows):
        """Episodes, workshop sections, pictures, where each video has a picture, and the cut parts (their hit areas
        kept for clicks)."""
        a, b, x0p, x1p, X = view
        for ep in doc.episodes:
            if ep["end"] >= a and ep["start"] <= b:
                items.append(("episode", max(x0p, X(ep["start"])), min(x1p, max(X(ep["start"]) + 2, X(ep["end"]))),
                              self.app._episode_color(ep["type"]), bool(ep.get("approx"))))
        sec_hits = []
        for s in secs:                          # workshop sections: a band under the ruler, a line where each starts
            if s["end"] >= a and s["start"] <= b:
                sx0, sx1 = max(x0p, X(s["start"])), min(x1p, max(X(s["start"]) + 2, X(s["end"])))
                items.append(("section", sx0, sx1, s["color"], s["name"], s["start"] >= a))
                sec_hits.append((sx0, sx1, s))
        self.state["section_hits"] = sec_hits
        pic_hits = []
        for p in pics:                          # photos and frames placed on the timeline
            s0, s1 = p["start"], p.get("end") or p["start"]
            if s1 >= a and s0 <= b:
                px0, px1 = max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))
                items.append(("picture", px0, px1, p["id"], s1 - s0 >= 1.0))
                pic_hits.append((px0 - 3, px1 + (THUMB_W_MAX if "pictures" not in rows["folded"] else 3), p["id"]))
        self.state["picture_hits"] = pic_hits
        for k, (vid, _label, spans, on) in enumerate(self.state["video_lanes"]):  # where each video has a picture
            for s0, s1 in spans:
                if s1 >= a and s0 <= b:
                    if "videos" in rows:
                        items.append(("video", k, max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1))), on))
                    elif on:  # folded: only the shown one, in the group's line
                        items.append(("videohead", max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))))
        for s0, s1 in doc.cuts:                 # cut parts: hatched over everything
            if s1 >= a and s0 <= b:
                items.append(("cut", max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))))

    def _ruler_items(self, items: List[Tuple], view, rows):
        """The ruler's ticks, and the row of video frames under it."""
        a, b, x0p, x1p, X = view
        step = tick_step(b - a, x1p - x0p)
        t = (int(a) // step) * step
        while t <= b:
            if t >= a:
                items.append(("tick", X(t), tick_label(t, step)))
            t += step
        if "frames" in rows and "frames" not in rows["folded"]:
            n = max(1, int((x1p - x0p) // 72))
            w = (x1p - x0p) / n
            span = (b - a) / max(x1p - x0p, 1)
            for k in range(n):
                fx0 = x0p + k * w
                items.append(("frame", fx0, fx0 + w, round(a + (k * w + w / 2) * span, 1)))

    def _speaker_items(self, doc, view) -> List[Tuple]:
        """Who speaks (one rectangle per run of pixels with the same speaker), and the checked segments under them."""
        a, b, x0p, x1p, X = view
        roster = self.app._roster()
        colors = {spk: SPEAKER_COLORS[i % len(SPEAKER_COLORS)] for i, spk in enumerate(roster)}
        checks: List[List] = []                 # segments marked as checked: a green bar under the speakers
        cover: Dict[int, Dict[str, float]] = {}  # pixel column → speaker colour → how much of it they fill
        whole: set = set()  # columns holding a whole (short) segment: shown even if it fills little of them
        for seg in doc.segments:
            s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
            if s1 < a or s0 > b:
                continue
            sx0, sx1 = max(x0p, X(s0)), min(x1p, max(X(s0) + 1, X(s1)))
            col = colors.get(seg.get("speaker"), "#64748b")
            fx0, fx1 = max(float(x0p), X(s0)), min(float(x1p), X(s1))
            c0 = int(fx0)
            if int(fx1) == c0:  # within one column (zoomed out: most segments): it shows there, at least a little
                cell = cover.setdefault(c0, {})
                cell[col] = cell.get(col, 0.0) + max(fx1 - fx0, 1e-3)
                whole.add(c0)
            else:
                for c in range(c0, int(fx1) + 1):
                    part = min(fx1, c + 1) - max(fx0, c)
                    if part > 0:
                        cell = cover.setdefault(c, {})
                        cell[col] = cell.get(col, 0.0) + part
            if seg.get("checked"):
                if checks and sx0 <= checks[-1][2] + 1:
                    checks[-1][2] = max(checks[-1][2], sx1)
                else:
                    checks.append(["checked", sx0, sx1])
        # one rectangle per run of pixels with the same speaker (who speaks most there), not one per segment: at a
        # 5-hour view 2,000 segments of alternating speakers share ~900 pixels (thousands of canvas items to draw)
        merged: List[List] = []
        for c in sorted(cover):
            cell = cover[c]
            if c not in whole and sum(cell.values()) < 0.35:
                continue  # mostly a pause between turns
            col = max(cell, key=cell.get)
            if merged and merged[-1][3] == col and c <= merged[-1][2]:
                merged[-1][2] = c + 1
            else:
                merged.append(["speaker", c, c + 1, col])
        return [tuple(m) for m in merged] + [tuple(c) for c in checks]
        # (words Whisper was unsure of are no longer ticked here: in most sessions that was every sentence, and the
        # ticks hid the speakers. The transcript still marks them, and ◀ ▶ (← →) in the review bar go through them.)

    def _code_items(self, items: List[Tuple], view, resolved, lanes, cb, rows) -> List[Tuple]:
        """A lane per code with its bars (overlapping bars of one code drawn as one when zoomed out), and the codings
        being recorded live. Returns the bars' hit areas (each coding clickable on its own)."""
        a, b, x0p, x1p, X = view
        ly0 = rows["lanes"][0]
        hits = []
        lane_of = {cid: k for k, cid in enumerate(lanes)}
        codes_folded = "codes" in rows["folded"] and "codes_head" in rows
        lane_y = (lambda k: (rows["codes_head"][0] + 2, rows["codes_head"][1] - 2)) if codes_folded else \
            (lambda k: (ly0 + k * LANE_H + 3, ly0 + (k + 1) * LANE_H - 3))
        for k, cid in enumerate(lanes if not codes_folded else []):
            c = cb.get(cid) if cb else None
            items.append(("lane", ly0 + k * LANE_H, ly0 + (k + 1) * LANE_H, cid, c["name"] if c else "?", c["color"] if c else THEME["fg_dim"]))
        sel = self.app.code_mode.state.get("sel")
        bar_end: Dict[int, int] = {}  # lane → its last bar in items
        resolved = sorted(resolved, key=lambda r: r["start"])
        for r in resolved:
            k = lane_of.get(r["code"])
            if k is None or r.get("orphan") or r["end"] < a or r["start"] > b:
                continue
            c = cb.get(r["code"]) if cb else None
            col = c["color"] if c else THEME["fg_dim"]
            bx0, bx1 = max(x0p, X(r["start"])), min(x1p, max(X(r["start"]) + 3, X(r["end"])))
            y0, y1 = lane_y(k)
            kind = "time" if r.get("kind") == "time" else "words"
            last = bar_end.get(k)
            if last is not None and not (r["id"] == sel) and items[last][5] == col and items[last][6] == kind \
                    and not items[last][8] and bx0 <= items[last][2] + 1 and bx1 - bx0 < 8:
                it = items[last]  # overlapping bars of one code, zoomed out: drawn as one (each is still clicked on its own)
                items[last] = it[:2] + (max(it[2], bx1),) + it[3:]
            else:
                bar_end[k] = len(items)
                items.append(("bar", bx0, bx1, y0, y1, col, kind, r["id"], r["id"] == sel))
            hits.append((bx0, y0, bx1, y1, r["id"], kind))
        pos = self.app._current_pos()
        for cid, start in (self.state.get("live") or {}).items():
            k = lane_of.get(cid)
            c = cb.get(cid) if cb else None
            if k is None or c is None:
                continue
            items.append(("live", max(x0p, X(start)), min(x1p, max(X(start) + 2, X(max(pos, start)))), *lane_y(k), c["color"]))
        return hits

    # ================================================================== drawing
    def draw(self, request_frames: bool = False):
        cv = self.__dict__.get("canvas")
        if cv is None or self.__dict__.get("state") is None:
            return None
        cv.delete("all")
        items = self.items()
        self.state["frame_slots"] = {}  # t -> the placeholder drawn for its frame (a frame that arrives replaces only that)
        self.state["frame_want"] = [it[3] for it in items if it[0] == "frame"]
        rows = self.state.get("rows") or self._rows(0)
        height = rows["bottom"][1]
        try:
            if int(cv.cget("height")) != height:
                cv.configure(height=height)
        except tk.TclError:
            pass
        self._draw_items(cv, items, rows, height)
        self._draw_labels(cv, rows)
        T, f = THEME, self.app.f
        drag = self.state.get("drag") or {}
        if drag.get("mode") == "edge" and drag.get("t") is not None:
            x = self.x(drag["t"])
            cv.create_line(x, RULER_H, x, height, fill=T["fg_primary"], width=2)
        self.state["playhead"] = cv.create_line(0, 0, 0, height, fill="#f87171", width=2)
        self.state["hover_item"] = cv.create_text(0, RULER_H + 2, text="", anchor="nw", fill=T["fg_primary"], font=f["mono_small"])
        self.playhead()
        if height != self.state.get("fit_h"):  # more or fewer lanes: the timeline's height follows (a dragged one stays)
            self.state["fit_h"] = height
            self.app.after_idle(lambda h=height: self.fit_height(h))
        mode = self.state.get("lane_mode")
        self._lbl_hint.config(text="" if mode == "chosen" or not self.state.get("lanes") else "Lanes: codes used here")
        if request_frames:
            self._request_frames()
        self._draw_overview()
        return items

    def _draw_items(self, cv, items: List[Tuple], rows: Dict, height: int):
        """Each shape of _cdt_items on the canvas, in its row (folded rows: only their colours)."""
        T, f = THEME, self.app.f
        x0p, x1p = self.plot()
        last_thumb_x = -1e9
        for it in items:
            kind = it[0]
            if kind == "episode":
                approx = len(it) > 4 and it[4]
                cv.create_rectangle(it[1], RULER_H, it[2], height, fill=self._dim(it[3], 0.10 if approx else 0.16), outline="")
                cv.create_rectangle(it[1], RULER_H, it[2], RULER_H + 2, fill=self._dim(it[3], 0.6) if approx else it[3], outline="")
            elif kind == "section":
                y0, y1 = rows["sections"]
                _k, sx0, sx1, col, name, starts_here = it
                cv.create_rectangle(sx0, y0 + 1, sx1, y0 + 5, fill=col, outline="")
                if "sections" in rows["folded"]:
                    continue  # folded: only their colours
                if starts_here and sx0 > x0p + 1:  # a faint line through every lane where it starts
                    cv.create_line(sx0, RULER_H, sx0, height, fill=self._dim("#e6e9f0", 0.28))
                label, room = name, sx1 - sx0 - 6
                while label and len(label) * 6.2 > room:
                    label = label[:-2] + "…" if len(label) > 3 else ""
                if label:
                    cv.create_text(sx0 + 3, y0 + 6, anchor="nw", text=label, fill=self._dim(col, 0.85), font=f["small"])
            elif kind == "picture":
                y0, y1 = rows["pictures"]
                _k, px0, px1, pid, stretch = it
                if stretch:
                    cv.create_rectangle(px0, y0 + 1, px1, y0 + 4, fill="#f59e0b", outline="")
                cv.create_line(px0, y0, px0, y1, fill="#f59e0b")
                if "pictures" in rows["folded"]:
                    continue
                p = piclib.get(self.app.active_doc, pid)
                img = self.app._picture_thumb(p) if p is not None else None
                if img and px0 + 2 >= last_thumb_x:  # (zoomed out, a picture over the one before shows as its line)
                    cv.create_image(px0 + 2, y0 + 5, image=img, anchor="nw")
                    last_thumb_x = px0 + 2 + int(img.width()) + 2
                elif img is None and px0 + 2 >= last_thumb_x:
                    cv.create_rectangle(px0 + 2, y0 + 5, px0 + 30, y1 - 1, fill=T["bg_text"], outline=T["border"])
                    last_thumb_x = px0 + 32
            elif kind == "videohead":
                y0, y1 = rows["videos_head"]
                cv.create_rectangle(it[1], y0 + 3, it[2], y1 - 3, outline="", fill=self._dim("#60a5fa", 0.7))
            elif kind == "video":
                y0 = rows["videos"][0] + it[1] * VIDEO_LANE_H
                cv.create_rectangle(it[2], y0 + 2, it[3], y0 + VIDEO_LANE_H - 2, outline="",
                                    fill="#60a5fa" if it[4] else self._dim("#60a5fa", 0.45))
            elif kind == "cut":
                cv.create_rectangle(it[1], RULER_H, it[2], height, fill="#000000", stipple="gray50", outline="#f59e0b")
            elif kind == "checked":
                y0, y1 = rows["checked"]
                cv.create_rectangle(it[1], y0, it[2], y1, fill=T["ok"], outline="")
            elif kind == "tick":
                cv.create_line(it[1], RULER_H - 5, it[1], height, fill=T["border"])
                cv.create_text(it[1] + 3, 2, anchor="nw", text=it[2], fill=T["fg_dim"], font=f["mono_small"])
            elif kind == "frame":
                y0, y1 = rows["frames"]
                img = self.state["thumbs"].get(it[3])
                if isinstance(img, tk.PhotoImage):
                    cv.create_image((it[1] + it[2]) / 2, (y0 + y1) / 2, image=img)
                else:
                    ph = cv.create_rectangle(it[1] + 1, y0, it[2] - 1, y1, fill=T["bg_text"], outline=T["border"])
                    self.state["frame_slots"][it[3]] = (ph, (it[1] + it[2]) / 2, (y0 + y1) / 2)
            elif kind == "speaker":
                y0, y1 = rows["speakers"]
                cv.create_rectangle(it[1], y0, it[2], y1, fill=self._dim(it[3]), outline="")
            elif kind == "lane":
                cv.create_line(0, it[1], x1p + 8, it[1], fill=T["border"])
                cv.create_text(6, (it[1] + it[2]) / 2, anchor="w", text=it[4][:18], fill=it[5], font=f["small"])
            elif kind == "bar":
                _, bx0, bx1, y0, y1, col, bkind, _kid, sel = it
                if bkind == "time":
                    cv.create_rectangle(bx0, y0, bx1, y1, fill=self._dim(col, 0.45), outline=T["fg_primary"] if sel else col, width=2 if sel else 1)
                else:
                    cv.create_rectangle(bx0, y0 + 2, bx1, y1 - 2, fill=col, outline=T["fg_primary"] if sel else col, width=2 if sel else 1)
            elif kind == "live":
                cv.create_rectangle(it[1], it[3], it[2], it[4], fill=self._dim(it[5], 0.45), outline=it[5], dash=(3, 2))
            elif kind == "mark":
                cv.create_rectangle(it[1], RULER_H, it[2], height - 1, outline=T["fg_primary"], dash=(4, 2), width=1)
            elif kind == "in":
                cv.create_line(it[1], RULER_H, it[1], height, fill=T["fg_primary"], dash=(4, 2))

    def _draw_labels(self, cv, rows: Dict):
        """The rows' names on the left (▸ folded, ▾ open), the videos' names, and a hint while no code has a lane."""
        T, f = THEME, self.app.f
        lanes_y = rows["lanes"]
        if not self.state.get("lanes"):
            cv.create_text(LABEL_W + 6, (lanes_y[0] + lanes_y[1]) / 2, anchor="w", fill=T["fg_dim"], font=f["small"],
                           text="Drag here to mark a range, then press ↩ or 1–9 to code it")
        cv.create_text(6, 2, anchor="nw", text="", fill=T["fg_dim"])
        fold = lambda key: "▸ " if key in rows["folded"] else "▾ "
        if "frames" in rows:
            cv.create_text(6, (rows["frames"][0] + rows["frames"][1]) / 2, anchor="w", text=fold("frames") + "Video",
                           fill=T["fg_dim"], font=f["small"])
        cv.create_text(6, (rows["speakers"][0] + rows["speakers"][1]) / 2, anchor="w", text="Speakers", fill=T["fg_dim"], font=f["small"])
        if "sections" in rows:
            cv.create_text(6, (rows["sections"][0] + rows["sections"][1]) / 2, anchor="w", text=fold("sections") + "Sections",
                           fill=T["fg_dim"], font=f["small"])
        if "codes_head" in rows:
            cv.create_text(6, (rows["codes_head"][0] + rows["codes_head"][1]) / 2, anchor="w",
                           text=fold("codes") + f"Codes ({len(self.state.get('lanes') or [])})", fill=T["fg_dim"], font=f["small"])
        if "pictures" in rows:
            cv.create_text(6, (rows["pictures"][0] + rows["pictures"][1]) / 2, anchor="w",
                           text=fold("pictures") + f"Pictures ({self.state.get('n_pictures', 0)})", fill=T["fg_dim"], font=f["small"])
        if "videos_head" in rows:
            nv = len(self.state.get("video_lanes") or [])
            cv.create_text(6, (rows["videos_head"][0] + rows["videos_head"][1]) / 2, anchor="w",
                           text=fold("videos") + f"Videos ({nv})", fill=T["fg_dim"], font=f["small"])
        for k, (_vid, label, _spans, on) in enumerate(self.state.get("video_lanes") if "videos" in rows else []):
            y0 = rows["videos"][0] + k * VIDEO_LANE_H
            cv.create_text(6, y0 + VIDEO_LANE_H / 2, anchor="w", text=("▶ " if on else "   ") + label[:16],
                           fill=T["fg_primary"] if on else T["fg_dim"], font=f["small"])

    def keep(self) -> int:
        """Height the Transcript tab keeps above the timeline: toolbars, player and a few lines of text — in Edit mode
        also the segment editor. On a short screen the timeline gets the rest (at least 110 px: ruler, frames, speakers)."""
        return 500 if self.app.__dict__.get("tx_mode", "edit") == "edit" else 300

    def fit_height(self, height: int):
        """Make room for every lane: the line between the tab and the timeline moves up (to half the tab at most, and
        never so far that the tab's text loses its room — Edit mode needs more, for the segment editor)."""
        area, frame = self.app.__dict__.get("right_area"), self.app.__dict__.get("tl_frame")
        if area is None or frame is None or not self.app.__dict__.get("tl_shown"):
            return None
        try:
            area_h = int(area.winfo_height())
            if area_h < 200:
                return None
            bar_h = int(self._bar.winfo_reqheight())
            # the tab keeps room for its toolbars and the text — in Edit mode also the segment editor
            want = max(110, min(height + bar_h + 16, area_h // 2, area_h - self.keep()))  # 110: ruler, frames, speakers
            have = int(frame.winfo_height())
            if want > have or want < have - 40:
                area.sash_place(0, 0, max(300, area_h - want))
                return want
        except Exception:
            return None
        return None

    def playhead(self, pos: Optional[float] = None):
        cv, ph = self.__dict__.get("canvas"), (self.__dict__.get("state") or {}).get("playhead")
        if cv is None or ph is None or self.__dict__.get("scrub_target") is not None:
            return  # (being dragged: the playhead is under the mouse)
        pos = self.app._current_pos() if pos is None else pos
        a, b = self.view()
        x = self.x(pos) if a <= pos <= b else -10
        h = (self.state.get("rows") or {}).get("bottom", (0, 60))[1]
        cv.coords(ph, x, 0, x, h)
        oph = self.state.get("ov_playhead")
        if oph and self.state.get("overview_shown"):
            item, x0, x1, dur = oph
            ox = x0 + (x1 - x0) * max(0.0, min(dur, pos)) / max(dur, 1e-6)
            try:
                self.overview.coords(item, ox, 0, ox, OVERVIEW_H)
            except tk.TclError:  # noqa: BLE001
                pass

    def tick(self, pos: float):
        """While playing: the playhead, a zoomed view that follows it, running codings, the loop."""
        if self.__dict__.get("state") is None or not self.app._tl_visible():
            return
        if not self.app.__dict__.get("playing"):
            self.playhead(pos)
            return
        loop = self.state.get("loop")
        if loop and pos >= loop[1] - 0.05:
            self.app._player_start(loop[0])
            return
        a, b = self.view()
        if self.state.get("view") and not (a <= pos <= b) and not self.state.get("drag"):
            span = b - a
            self.set_view(pos - span * 0.1, pos + span * 0.9)  # page along with the playback
            return
        if self.state.get("live"):
            self.draw()
        else:
            self.playhead(pos)

    def _resized(self, event):
        """A new size: drawn again once the resize rests (a 2-hour session is thousands of shapes; not for every
        pixel of a drag). The first time at once."""
        size = (int(event.width), int(event.height))
        last = self.__dict__.get("_size")
        if size == last:
            return
        self._size = size
        job = self.__dict__.get("_resize_job")
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass

        def settle():
            self._resize_job = None
            self.draw(request_frames=True)
        self._resize_job = self.app.after(160 if last else 1, settle)

    # ================================================================== frames
    def _request_frames(self):
        """Small frames for the visible part, grabbed one by one in the background (a quick seek each)."""
        if self.__dict__.get("state") is None or not self._has_video():
            return []
        want = [it[3] for it in self.items() if it[0] == "frame"]
        missing = [t for t in want if t not in self.state["thumbs"]]
        self.state["thumb_gen"] += 1
        gen = self.state["thumb_gen"]
        if not missing or not ff.available():
            return missing
        media = self.app.video.media()
        mapped = [(t, videolink.to_video_time(self.app.video.pieces(), t)[0]) for t in missing]  # (the main video's pictures)
        q = self.state["thumb_q"]

        def work():
            for t, vt in mapped:
                if self.state.get("thumb_gen") != gen:
                    return
                data = None
                if vt is not None:
                    data = ff.frame(media, vt, ff.height(FRAMES_H), "ppm", timeout=20)
                q.put((gen, t, data))

        self.app._background(work, what="The timeline’s video frames")
        self.app.after(150, self._frames_drain)
        return missing

    def _frames_drain(self):
        got = False
        try:
            while True:
                gen, t, data = self.state["thumb_q"].get_nowait()
                if data:
                    try:
                        self.state["thumbs"][t] = tk.PhotoImage(data=data, format="ppm")
                        got = True
                    except Exception:
                        self.state["thumbs"][t] = None
                else:
                    self.state["thumbs"][t] = None
        except queue.Empty:
            pass
        thumbs = self.state["thumbs"]
        while len(thumbs) > 240:  # oldest first
            thumbs.pop(next(iter(thumbs)))
        if got:
            # only the frames that arrived are drawn, where their placeholder was (the whole timeline — thousands
            # of shapes and the codings worked out again — was drawn for every one of them)
            cv = self.__dict__.get("canvas")
            slots = self.state.get("frame_slots") or {}
            for t in [t for t in slots if isinstance(thumbs.get(t), tk.PhotoImage)]:
                ph, x, y = slots.pop(t)
                try:
                    img = cv.create_image(x, y, image=thumbs[t])
                    cv.tag_raise(img, ph)  # where the placeholder was in the drawing order (the playhead stays above)
                    cv.delete(ph)
                except tk.TclError:
                    pass
        want = self.state.get("frame_want") or []
        if any(t not in thumbs for t in want):
            self.app.after(200, self._frames_drain)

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
