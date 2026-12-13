"""The project's recordings, always in view (beside Tasks): cards by day (or by group) — a card per group (day), its
session, interviews and other recordings, transcribed or not, with each transcript's progress and episodes. Double-click
opens a transcript; a recording without one has a Transcribe button, and right-click can compress any video."""
import queue as _queue
import threading

from condense.core import project as proj
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.core.util import short_ts
from condense.gui import rounded
from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME, VIDEO_EXTS
from condense.gui.widgets import IS_MAC, kbd
from condense.platform import APP_SUPPORT_DIR
from condense.gui.widgets import CanvasScroll

ROLE_TITLES = (("session", "Sessions"), ("interview", "Interviews"), ("other", "Other recordings"))


class ProjectPanel:
    """The project panel: the study's recordings and transcripts as rows (by group or by day), each with its state, and what can be done with them. A part of the main window of its own: the app holds it as app.project_panel, and the panel reaches the rest of the app through self.app."""

    OPEN = "#60a5fa"        # the strip beside the transcript that is open
    SELECTED = "#2b3348"

    def __init__(self, app):
        self.app = app

    @property
    def ready(self) -> bool:
        """Built (its tree exists): the panel is built with the window's left side, after the app starts."""
        return self.__dict__.get("tree") is not None


    def build(self, panel):
        T = THEME
        top = tk.Frame(panel, bg=T["bg_panel"])
        top.pack(fill=tk.X)
        self.lbl_name = self.app._label(top, "", font="title", bg=T["bg_panel"])
        self.lbl_name.pack(side=tk.LEFT)
        btn = self.app._tool(top, "↻", lambda: self.refresh(), tip="Look through the study's folders again")
        btn.configure(width=3)
        btn.pack(side=tk.RIGHT)
        self.app._tool(top, "Overview…", self.app._project_button, tip="All recordings with their speakers, codings and episodes").pack(side=tk.RIGHT, padx=(0, 4))
        info = tk.Frame(panel, bg=T["bg_panel"])
        info.pack(fill=tk.X, pady=(4, 0))
        self.lbl_info = self.app._label(info, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"], anchor="w")
        self.lbl_info.pack(side=tk.LEFT, fill=tk.X, expand=True)
        # by day (default) or by group: the first two folder levels, the other way round
        self.arrange = tk.Frame(info, bg=T["bg_panel"])
        self.arrange_btns = []
        for k in range(2):
            b = ttk.Button(self.arrange, text="", style=rounded.style_for(self.arrange, "Seg"), command=lambda k=k: self.set_arrange(k))
            self.app._no_focus(b)
            b.pack(side=tk.LEFT)
            self.arrange_btns.append(b)
        self.bar = tk.Canvas(panel, height=3, bg=T["bg_panel"], highlightthickness=0, bd=0)
        self.bar.pack(fill=tk.X, pady=(6, 8))
        self.bar.bind("<Configure>", lambda e: self._draw_bar())
        self._progress = (0.0, 0.0)
        self.lbl_none = tk.Frame(panel, bg=T["bg_panel"])
        self.app._wrapping_label(self.lbl_none, "No project open. A project shows all recordings of a study here — transcribed or "
                                           "not — by day and group.", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]
                             ).pack(fill=tk.X)
        row = tk.Frame(self.lbl_none, bg=T["bg_panel"])
        row.pack(fill=tk.X, pady=6)
        self.app._tool(row, "New Project…", self.app._new_project_dialog, primary=True).pack(side=tk.LEFT)
        self.app._tool(row, "Open Project…", self.app._open_project_dialog).pack(side=tk.LEFT, padx=(6, 0))
        # one canvas draws all the cards: a big study is a few thousand drawn items, not thousands of widgets (those
        # were laid out again on every pixel of a resize). It is drawn again only once a resize rests.
        frame = tk.Frame(panel, bg=T["bg_panel"])
        cv = tk.Canvas(frame, bg=T["bg_panel"], highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        cv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.frame = frame
        self.canvas = cv
        self.scroll = CanvasScroll(cv)  # (the mouse wheel)
        self.tree = frame  # (the panel is built: other parts check for it)
        cv.bind("<Configure>", lambda e: self._resized(e.width))
        cv.bind("<Button-1>", lambda e: self._canvas_event(e, "click"))
        cv.bind("<Double-Button-1>", lambda e: self._canvas_event(e, "double"))
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
            cv.bind(seq, lambda e: self._canvas_event(e, "menu"))
        cv.bind("<Motion>", lambda e: self._hover(e))
        cv.bind("<Leave>", lambda e: self._hover(None))
        self._model: List = []
        self._drawn_w = 0
        self._redraw_job = None
        self.hit: Dict[str, Tuple[str, str]] = {}
        self._hover_btn: Optional[str] = None
        self.items: Dict[str, Dict] = {}
        self.rows: Dict[str, Dict] = {}
        self.sel: List[str] = []
        self._anchor: Optional[str] = None
        self.bodies: Dict[str, tk.Frame] = {}
        self._state = {"stop": threading.Event()}
        self.refresh()

    # ----- filling -----
    def refresh(self, background: bool = True):
        if self.__dict__.get("tree") is None:
            return None
        project = self.app._project_dir()
        self._state["stop"].set()
        if project is None:
            self.lbl_name.config(text="")
            self.lbl_info.config(text="")
            self.arrange.pack_forget()
            self.frame.pack_forget()
            self.lbl_none.pack(fill=tk.X)
            return None
        self.lbl_none.pack_forget()
        self.frame.pack(fill=tk.BOTH, expand=True)
        self.lbl_name.config(text=proj.project_name(project))
        stop = self._state["stop"] = threading.Event()
        if not background:
            items = proj.inventory(project, stop=stop, cache=self.app._overview_cache(project))
            self._show(project, items)
            return items
        self.lbl_info.config(text="Looking through the study's folders…")
        results: "_queue.Queue" = _queue.Queue()
        self.app._background(lambda: proj.inventory(project, stop=stop, cache=self.app._overview_cache(project)), results.put,
                         failed=lambda exc: (results.put([]), self.app._append_log(f"The project panel: {exc}", "ERROR")),
                         what="Looking through the study's folders")

        def poll():
            if stop.is_set():
                return
            try:
                items = results.get_nowait()
            except _queue.Empty:
                self.app.after(150, poll)
                return
            self._show(project, items)
        self.app.after(150, poll)
        return None

    def session_of(self, it: Dict) -> Optional[Dict]:
        """The transcribed session in the same card as this recording (the group's day), or None."""
        iid = next((k for k, v in self.items.items() if v is it), None)
        if iid is None:  # (a row from before the panel was refreshed: the same file now)
            key = it.get("media") or it.get("transcript")
            iid = next((k for k, v in self.items.items() if k.startswith("I:") and (v.get("media") or v.get("transcript")) == key), None)
        for k in (self.__dict__.get("_card_of") or {}).get(iid, []):
            other = self.items.get(k)
            if other is not None and other is not it and other.get("role") == "session" and other.get("row") \
                    and "error" not in other["row"] and not other.get("episode"):
                return other
        return None

    def on_session(self, it: Dict) -> Optional[Dict]:
        """The session whose timeline already shows this recording (Add to the Session's Timeline), or None."""
        media = it.get("media")
        if not media or it.get("role") == "session":
            return None
        ses = self.session_of(it)
        if ses is None:
            return None
        try:
            mine = str(Path(media).resolve())
        except OSError:
            mine = str(media)
        return ses if mine in ((ses.get("row") or {}).get("videos") or []) else None

    def add_to_session(self, items: List[Dict], wait: bool = False):
        """These recordings (an iPad's screen, a phone, a second camera) shown with their session: its transcript is
        opened, and each is lined up by its sound (or by hand) — Playback ▾ ▸ Add a video from another device…"""
        ses = self.session_of(items[0]) if items else None
        if ses is None:
            return None
        self.activate(ses)
        if not self._is_doc(ses):
            self.app.lbl_status.config(text="Open the session's transcript first, then add the video.")
            return None
        paths = [str(it["media"]) for it in items if it.get("media") and self.on_session(it) is None]
        self.app.video.add_session_videos(paths, wait=wait, then=(lambda: self.refresh(background=not wait)))
        return paths

    def _is_doc(self, it: Dict) -> bool:
        """Is this row's transcript the one open now (the same file: on macOS /tmp is /private/tmp)?"""
        doc = self.app.active_doc
        if doc is None or not it.get("transcript"):
            return False
        try:
            return os.path.samefile(doc.path, it["transcript"])
        except OSError:
            return False

    def remove_from_session(self, it: Dict):
        ses = self.on_session(it)
        if ses is None:
            return False
        self.activate(ses)
        doc = self.app.active_doc
        mine = str(Path(it["media"]).resolve())
        v = next((x for x in doc.videos() if doc.video_file(x) is not None and str(doc.video_file(x).resolve()) == mine), None)
        if v is None:
            return False
        self.app.video.remove_video(v["id"])
        self.refresh()
        return True

    def status(self, it: Dict) -> Tuple[str, str]:
        if self.on_session(it) is not None and not it.get("row"):
            return ("▣ on the session's timeline", "done")
        row = it.get("row")
        if row is None:
            media = str(it["media"]) if it.get("media") else None
            busy = any(media in t["inputs"] for t in self.app.queue.jobs if t["status"] in ("Pending", "Running")) if media else False
            return ("in Tasks", "queued") if busy else ("not transcribed", "todo")
        if "error" in row:
            return ("⚠ unreadable", "todo")
        pct = row["checked_pct"]
        mark = "▣ " if self.on_session(it) is not None else ""  # (also shown with its session)
        return (f"{mark}✓ {pct}% checked" if pct >= 100 else f"{mark}{pct}% checked", "done" if pct >= 100 else "")

    @staticmethod
    def _pretty(name: str) -> str:
        """"Day 1 2026-03-12" → "Day 1 · 2026-03-12": the date set apart from the day."""
        return re.sub(r"^(.*?\d)\s+(\d{4}[-.]\d{2}[-.]\d{2})$", r"\1 · \2", name)

    def _arrangement(self) -> int:
        return 1 if int(self.app.settings.get("pp_arrange") or 0) == 1 else 0

    def set_arrange(self, k: int):
        self.app.settings["pp_arrange"] = k
        project = self.app._project_dir()
        if project is not None and self.__dict__.get("_last_items") is not None:
            self._show(project, self._last_items)

    def folded(self) -> List[str]:
        folded = self.app.settings.get("pp_folded")
        if not isinstance(folded, list):
            folded = self.app.settings["pp_folded"] = []
        return folded

    def _show(self, project: Path, items: List[Dict]):
        """The cards' contents (as data); then drawn."""
        self._last_items = items
        self.items, self.bodies = {}, {}
        self._card_of: Dict[str, List[str]] = {}  # a row → the rows of its card (a group's day: its session …)
        self.sel = []
        order = {"session": 0, "interview": 1, "other": 2}
        # the folder levels, and which two can be swapped (Day ▸ Group  or  Group ▸ Day)
        names = next(([n for n, _ in it["levels"]] for it in items if len(it["levels"]) >= 2), None)
        arrange = self._arrangement() if names else 0
        if names:
            for k, b in enumerate(self.arrange_btns):
                b.configure(text=names[k] if k < len(names) else "",
                            style=rounded.style_for(self.arrange, "SegOn" if k == arrange else "Seg"))
            self.arrange.pack(side=tk.RIGHT)
        else:
            self.arrange.pack_forget()

        def path_of(it):
            lv = list(it["levels"])
            if arrange == 1 and len(lv) >= 2:
                lv = [lv[1], lv[0]] + lv[2:]
            return lv
        keyed = sorted(enumerate(items), key=lambda ki: ([proj.natural_key(n) for _, n in path_of(ki[1])], order[ki[1]["role"]],
                                                         proj.natural_key((ki[1]["media"] or ki[1]["transcript"]).name)))
        headings: Dict[str, Dict[str, List[Tuple[int, Dict]]]] = {}
        for k, it in keyed:
            lv = path_of(it)
            head = lv[0][1] if lv else proj.project_name(project)
            card = " · ".join(self._pretty(n) for _, n in lv[1:])
            headings.setdefault(head, {}).setdefault(card, []).append((k, it))
        model = []
        for head, cards in headings.items():
            below = [it for c in cards.values() for _, it in c]
            n_rec = sum(1 for it in below if it.get("media"))
            n_tr = sum(1 for it in below if it.get("row"))
            fold_key = f"{arrange}:{head}"
            self.bodies[fold_key] = True
            card_list = []
            for card_name, rows in cards.items():
                c_rec = sum(1 for _, it in rows if it.get("media"))
                c_tr = sum(1 for _, it in rows if it.get("row"))
                row_list = []
                for k, it in rows:
                    self.items[f"I:{k}"] = it
                    row_list.append(f"I:{k}")
                    for j, ep in enumerate((it.get("row") or {}).get("episodes") or []):
                        self.items[f"E:{k}:{j}"] = dict(it, episode=ep)
                        row_list.append(f"E:{k}:{j}")
                card_list.append((card_name, f"{c_tr}/{c_rec}" if c_rec else "", row_list))
                for iid in row_list:
                    self._card_of[iid] = row_list
            model.append((fold_key, self._pretty(head), f"{n_tr} of {n_rec} transcribed" if n_rec else f"{n_tr} transcript(s)",
                          " · ".join(c or "Recordings" for c in cards), card_list))
        self._model = model
        n_rec = sum(1 for it in items if it.get("media"))
        rows = [it["row"] for it in items if it.get("row") and "error" not in it["row"]]
        n_tr = len(rows)
        checked = (sum(r.get("checked_pct", 0) for r in rows) / n_tr) if n_tr else 0.0
        self._progress = (n_tr / n_rec if n_rec else 0.0, checked / 100.0 * (n_tr / n_rec if n_rec else 0.0))
        self.lbl_info.config(text=f"{n_tr} of {n_rec} transcribed" + (f" · {checked:.0f}% checked" if n_tr else ""))
        self._draw_bar()
        self._draw()
        self._measure_lengths()

    def _draw_bar(self):
        """The study's progress under its name: transcribed (dim green), checked (green)."""
        cv = self.__dict__.get("bar")
        if cv is None:
            return
        cv.delete("all")
        try:
            w = int(cv.winfo_width())
        except tk.TclError:
            return
        tr, ck = self._progress
        cv.create_rectangle(0, 0, w, 3, fill=THEME["bg_soft"], width=0)
        cv.create_rectangle(0, 0, int(w * tr), 3, fill="#1f5d47", width=0)
        cv.create_rectangle(0, 0, int(w * ck), 3, fill=THEME["ok"], width=0)

    # ----- drawing (one canvas) -----
    def _resized(self, width: int):
        """A new width: drawn again once the resize rests (not for every pixel of a drag)."""
        if abs(int(width) - self._drawn_w) < 2:
            return
        if self._redraw_job is not None:
            try:
                self.app.after_cancel(self._redraw_job)
            except tk.TclError:
                pass
        self._redraw_job = self.app.after(160 if self._drawn_w else 1, self._draw)

    def _fit(self, text: str, font, width: int) -> str:
        """text, shortened with … to fit width pixels."""
        measure = getattr(font, "measure", None)
        if measure is None or width <= 0:
            return text
        if measure(text) <= width:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if measure(text[:mid] + "…") <= width:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    @staticmethod
    def _rrect(cv, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return cv.create_polygon(pts, smooth=True, **kw)

    def _chip_look(self, it: Dict) -> Tuple[str, str, str, bool]:
        """(text, background, foreground, is_button) for a recording's status on the right of its row."""
        T = THEME
        status, tag = self.status(it)
        if tag == "todo" and it.get("media") and it.get("row") is None:
            return ("Transcribe", T["bg_soft"], T["fg_primary"], True)
        if tag == "queued":
            return (status, "#3d2f12", T["warn"], False)
        if tag == "done":
            return ("✓ checked", "#0f3b2e", "#34d399", False)
        if it.get("row") and "error" not in it["row"] and it["row"].get("checked_pct", 0) > 0:
            return (status, "#0f3b2e", "#34d399", False)
        if status.startswith("⚠"):
            return (status, "#3b1717", T["err"], False)
        return (status, T["bg_soft"], T["fg_secondary"], False)

    def _draw(self):
        self._redraw_job = None
        cv = self.__dict__.get("canvas")
        if cv is None:
            return
        T, f = THEME, self.app.f
        try:
            W = int(cv.winfo_width())
            top = cv.yview()[0]
        except Exception:
            return
        if W <= 1:
            W = 360
        self._drawn_w = W
        cv.delete("all")
        self.hit, self.rows = {}, {}
        lh = int(f["body"].metrics("linespace"))
        lhs = int(f["small"].metrics("linespace"))
        folded = self.folded()
        x0, x1 = 2, W - 4
        y = 0
        n = 0
        for fold_key, title, count, summary, cards in self._model:
            y += 8
            tag = f"h{n}"
            n += 1
            self.hit[tag] = ("head", fold_key)
            cv.create_rectangle(x0, y, x1, y + lh + 4, fill=T["bg_panel"], width=0, tags=("head", tag))
            cv.create_text(x0 + 4, y + (lh + 4) // 2, text="▸" if fold_key in folded else "▾", fill=T["fg_dim"], font=f["small"],
                           anchor="w", tags=("head", tag))
            cv.create_text(x0 + 20, y + (lh + 4) // 2, text=title, fill=T["fg_primary"], font=f["body_bold"], anchor="w", tags=("head", tag))
            cv.create_text(x1, y + (lh + 4) // 2, text=count, fill=T["fg_dim"], font=f["small"], anchor="e", tags=("head", tag))
            y += lh + 8
            if fold_key in folded:
                cv.create_text(x0 + 20, y + lhs // 2, text=self._fit(summary, f["small"], x1 - x0 - 24), fill=T["fg_dim"],
                               font=f["small"], anchor="w", tags=("head", tag))
                y += lhs + 4
                continue
            for card_name, card_count, rows in cards:
                cy0 = y
                card = self._rrect(cv, x0, y, x1, y + 10, 7, fill=T["bg_card"], outline="")
                y += 6
                if card_name:
                    cv.create_text(x0 + 10, y + lhs // 2, text=card_name, fill=T["fg_secondary"], font=f["small_bold"], anchor="w")
                    if card_count:
                        cv.create_text(x1 - 10, y + lhs // 2, text=card_count, fill=T["fg_dim"], font=f["small"], anchor="e")
                    y += lhs + 4
                for iid in rows:
                    y = self._draw_row(cv, iid, x0 + 4, x1 - 4, y, lh, lhs)
                y += 6
                cv.coords(card, *self._rrect_points(x0, cy0, x1, y, 7))
                y += 6
        cv.configure(scrollregion=(0, 0, W, max(y, 1)))
        try:
            cv.yview_moveto(top)
        except tk.TclError:
            pass
        for iid in self.rows:
            self._paint_row(iid)

    @staticmethod
    def _rrect_points(x1, y1, x2, y2, r):
        return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]

    def _draw_row(self, cv, iid: str, x0: int, x1: int, y: int, lh: int, lhs: int) -> int:
        """One recording (or, under it, one of its episodes); returns where the next row starts."""
        T, f = THEME, self.app.f
        it = self.items[iid]
        ep = it.get("episode")
        tag = f"r{len(self.hit)}"
        self.hit[tag] = ("row", iid)
        h = (lhs + 6) if ep is not None else (lh + 8)
        mid = y + h // 2
        bg = self._rrect(cv, x0, y, x1, y + h, 4, fill=T["bg_card"], outline="", tags=("row", tag))
        strip = cv.create_rectangle(x0 + 2, y + 3, x0 + 5, y + h - 3, fill=T["bg_card"], width=0, tags=("row", tag))
        info = {"bg": bg, "strip": strip, "length": None, "chip": None, "chip_bg": None, "button": False, "tag": tag}
        if ep is not None:
            right = f"{short_ts(ep['end'] - ep['start'])[:-2]}  at {short_ts(ep['start'])[:-2]}"
            r_id = cv.create_text(x1 - 6, mid, text=right, fill=T["fg_dim"], font=f["small"], anchor="e", tags=("row", tag))
            avail = (cv.bbox(r_id) or (x1 - 120, 0, 0, 0))[0] - (x0 + 36) - 10
            cv.create_text(x0 + 36, mid, text=self._fit(f"▸ {ep['type']} {ep.get('label') or ''}".rstrip(), f["small"], avail),
                           fill=T["fg_secondary"], font=f["small"], anchor="w", tags=("row", tag))
            info["length"] = r_id
        else:
            text, cbg, cfg, is_btn = self._chip_look(it)
            font = f["small_bold"] if is_btn else f["small"]
            measure = getattr(font, "measure", None)
            tw = measure(text) if measure else len(text) * 7
            cx1 = x1 - 6
            cx0 = cx1 - tw - 16
            ctag = f"b{len(self.hit)}" if is_btn else tag
            if is_btn:
                self.hit[ctag] = ("button", iid)
            chip_bg = self._rrect(cv, cx0, mid - lhs // 2 - 3, cx1, mid + lhs // 2 + 3, 5, fill=cbg, outline="",
                                     tags=(("button", ctag) if is_btn else ("row", tag)))
            chip = cv.create_text((cx0 + cx1) // 2, mid, text=text, fill=cfg, font=font, tags=(("button", ctag) if is_btn else ("row", tag)))
            dur = self._length(it)
            length = cv.create_text(cx0 - 10, mid, text=short_ts(dur)[:-2] if dur else ("…" if it.get("media") else ""),
                                    fill=T["fg_dim"], font=f["small"], anchor="e", tags=("row", tag))
            kind = {"session": "S", "interview": "I"}.get(it["role"], "·")
            cv.create_text(x0 + 12, mid, text=kind, fill=T["fg_dim"], font=f["small"], anchor="w", tags=("row", tag))
            label = it["media"].name if it.get("media") else f"{it['row'].get('name', it['transcript'].name)} (recording not found)"
            lw = (getattr(f["small"], "measure", None) or (lambda s: len(s) * 7))("0:00:00")
            avail = cx0 - 10 - lw - 10 - (x0 + 28)
            cv.create_text(x0 + 28, mid, text=self._fit(label, f["body"], avail), anchor="w", font=f["body"],
                           fill=T["fg_primary"] if it.get("row") else T["fg_secondary"], tags=("row", tag))
            info.update(length=length, chip=chip, chip_bg=chip_bg, button=is_btn, chip_tag=ctag)
        self.rows[iid] = info
        return y + h

    # ----- clicks on the canvas -----
    def _target(self, event) -> Optional[Tuple[str, str]]:
        cv = self.canvas
        try:
            items = cv.find_overlapping(cv.canvasx(event.x), cv.canvasy(event.y), cv.canvasx(event.x), cv.canvasy(event.y))
        except Exception:
            return None
        best = None
        for item in reversed(items or ()):
            for t in cv.gettags(item):
                hit = self.hit.get(t)
                if hit is not None and (best is None or hit[0] == "button"):
                    best = hit
            if best is not None and best[0] == "button":
                break
        return best

    def _canvas_event(self, event, what: str):
        hit = self._target(event)
        if hit is None:
            return None
        kind, key = hit
        if kind == "head":
            if what == "click":
                self.toggle_fold(key)
            return "break"
        if kind == "button":
            if what == "click":
                self.quick_transcribe(key)
            return "break"
        if what == "click":
            return self._click(key, event)
        if what == "double":
            self.select([key])
            self.activate()
            return "break"
        if what == "menu":
            self.menu(event, key)
            return "break"
        return None

    def _hover(self, event):
        """A hand over what can be clicked; the Transcribe button lights up under the mouse."""
        cv = self.canvas
        hit = self._target(event) if event is not None else None
        btn = hit[1] if hit and hit[0] == "button" else None
        if btn != self._hover_btn:
            for iid, light in ((self._hover_btn, False), (btn, True)):
                r = self.rows.get(iid) if iid else None
                if r and r.get("chip_bg") is not None:
                    try:
                        cv.itemconfigure(r["chip_bg"], fill=THEME["bg_soft_hover"] if light else THEME["bg_soft"])
                    except Exception:
                        pass
            self._hover_btn = btn
        try:
            cv.configure(cursor="hand2" if hit else "")
        except tk.TclError:
            pass

    def row_text(self, iid: str, which: str) -> str:
        """What a row shows: its "length" or its "chip" (status or button) — for tests."""
        r = self.rows.get(iid)
        item = r.get(which) if r else None
        return str(self.canvas.itemcget(item, "text")) if item is not None else ""

    def row_is_button(self, iid: str) -> bool:
        r = self.rows.get(iid)
        return bool(r and r.get("button"))

    def toggle_fold(self, fold_key: str):
        """A heading folds its cards into one line (or opens them again); remembered."""
        folded = self.folded()
        if fold_key not in self.__dict__.get("bodies", {}):
            return
        if fold_key in folded:
            folded.remove(fold_key)
        else:
            folded.append(fold_key)
        self._draw()

    def _length(self, it: Dict) -> Optional[float]:
        """A recording's length, looked up once per refresh (the look-up checks the file on disk)."""
        if not it.get("media"):
            return None
        if "_length" not in it:
            it["_length"] = self._durations.get(it["media"])
        return it["_length"]

    @property
    def _durations(self) -> "proj.DurationCache":
        cache = self.__dict__.get("_duration_cache")
        if cache is None:
            cache = self.__dict__["_duration_cache"] = proj.DurationCache(APP_SUPPORT_DIR / "cache" / "durations.json")
        return cache

    def _measure_lengths(self):
        """Lengths not measured yet are filled in afterwards, in the background (ffprobe, once per file)."""
        todo = [(iid, it["media"]) for iid, it in self.items.items()
                if iid.startswith("I:") and it.get("media") and self._length(it) is None]
        if not todo:
            return
        stop = self._state["stop"]
        results: "_queue.Queue" = _queue.Queue()

        def work():
            for iid, path in todo:
                if stop.is_set():
                    break
                results.put((iid, self._durations.measure(path)))
            self._durations.save()
            results.put(None)

        def poll():
            while True:
                try:
                    item = results.get_nowait()
                except _queue.Empty:
                    if not stop.is_set():
                        self.app.after(200, poll)
                    return
                if item is None:
                    return
                iid, dur = item
                it = self.items.get(iid)
                if it is not None:
                    it["_length"] = dur
                r = self.rows.get(iid)
                if not stop.is_set() and r is not None and r.get("length") is not None:
                    try:
                        self.canvas.itemconfigure(r["length"], text=short_ts(dur)[:-2] if dur else "?")
                    except tk.TclError:
                        pass
        self.app._background(work, what="The recordings' lengths")
        self.app.after(200, poll)

    def _open_path(self) -> Optional[str]:
        """The open transcript's path, resolved once per document (on an external drive every resolve is a disk look-up)."""
        doc = self.app.active_doc
        if doc is None:
            return None
        cache = self.__dict__.get("_open_cache")
        if cache is None or cache[0] != str(doc.path):
            try:
                cache = (str(doc.path), str(Path(doc.path).resolve()))
            except Exception:
                cache = (str(doc.path), str(doc.path))
            self._open_cache = cache
        return cache[1]

    @staticmethod
    def _resolved(it: Dict) -> Optional[str]:
        if it.get("transcript") is None:
            return None
        r = it.get("_resolved")
        if r is None:
            try:
                r = str(Path(it["transcript"]).resolve())
            except Exception:
                r = str(it["transcript"])
            it["_resolved"] = r
        return r

    def _is_open(self, it: Dict) -> bool:
        target = self._open_path()
        return target is not None and not it.get("episode") and self._resolved(it) == target

    def mark_open(self):
        """The open transcript: a blue strip beside its row."""
        for iid in self.__dict__.get("rows", {}):
            self._paint_row(iid)

    def _paint_row(self, iid: str):
        r = self.rows.get(iid)
        it = self.items.get(iid)
        if r is None or it is None:
            return
        T = THEME
        bg = self.SELECTED if iid in self.sel else T["bg_card"]
        try:
            self.canvas.itemconfigure(r["bg"], fill=bg)
            self.canvas.itemconfigure(r["strip"], fill=self.OPEN if self._is_open(it) else bg)
        except tk.TclError:
            pass

    def update_doc(self, doc):
        """After an edit: the open transcript's progress, without searching the folders again."""
        try:
            target = str(Path(doc.path).resolve())
        except Exception:
            return
        for iid, it in self.items.items():
            if iid.startswith("I:") and it.get("row") and self._resolved(it) == target:
                pct = round(doc.checked_fraction() * 100)
                if it["row"].get("checked_pct") == pct:
                    continue
                it["row"]["checked_pct"] = pct
                r = self.rows.get(iid)
                if r is None or r.get("chip") is None:
                    continue
                text, cbg, cfg, _btn = self._chip_look(it)
                try:
                    self.canvas.itemconfigure(r["chip"], text=text, fill=cfg)
                    self.canvas.itemconfigure(r["chip_bg"], fill=cbg)
                except tk.TclError:
                    pass

    # ----- selecting -----
    def _click(self, iid: str, event=None):
        """Click: this one; ⌘/Ctrl-click: add or take away; ⇧-click: everything from the last one clicked."""
        state = int(getattr(event, "state", 0) or 0)
        order = list(self.rows)
        if state & 0x0001 and self._anchor in order:  # Shift
            a, b = order.index(self._anchor), order.index(iid)
            self.select(order[min(a, b): max(a, b) + 1], anchor=False)
        elif state & (0x0008 if IS_MAC else 0x0004):  # ⌘ on the Mac, Ctrl elsewhere (not Num Lock, not Alt)
            sel = list(self.sel)
            sel.remove(iid) if iid in sel else sel.append(iid)
            self.select(sel)
        else:
            self.select([iid])
        return "break"

    def select(self, iids: List[str], anchor: bool = True):
        before = set(self.sel)
        self.sel = [i for i in iids if i in self.rows]
        if anchor and self.sel:
            self._anchor = self.sel[-1]
        for iid in before | set(self.sel):
            self._paint_row(iid)

    # ----- acting -----
    def _selected(self) -> List[Dict]:
        return [self.items[i] for i in self.sel if i in self.items]

    def activate(self, item: Optional[Dict] = None):
        sel = [item] if item else self._selected()
        if not sel:
            return None
        it = sel[0]
        if it.get("row") and "error" not in it["row"]:
            self.app.editor.open_at(it["transcript"])
            ep = it.get("episode")
            idx = self.app.active_doc.episode_segments(ep) if ep is not None and self.app.active_doc is not None else []
            if idx:
                self.app.editor.open_at(it["transcript"], idx[0])
            return "opened"
        media = [s["media"] for s in sel if s.get("media") and not s.get("row")]
        if media:
            return self._transcribe(media)
        return None

    def _transcribe(self, media: List[Path]):
        if not self.app._confirm("Transcribe", f"Add {len(media)} recording(s) to Tasks, with the current Settings?\n\n"
                                   + "\n".join(f"• {m.name}" for m in media[:8]) + ("\n…" if len(media) > 8 else "")
                                   + "\n\nThe results are saved next to each recording, so they appear here when done.", parent=self.app):
            return None
        self.app.queue.enqueue_video_paths([str(m) for m in media])
        self.app.left_tabs.select(self.app.tab_tasks)
        self.refresh()
        return "queued"

    def quick_transcribe(self, iid: str):
        """The Transcribe button: into Tasks at once (no question), and the project stays in view."""
        it = self.items.get(iid)
        if it is None or not it.get("media"):
            return None
        n = len(self.app.queue.jobs)
        self.app.queue.enqueue_video_paths([str(it["media"])])
        if len(self.app.queue.jobs) == n:
            return None
        self.app.lbl_status.config(text=kbd(f"{it['media'].name} is in Tasks — ▶ Run Pending Tasks (⌘R) starts it."))
        self.refresh()
        return "queued"

    def compress(self, items: List[Dict]):
        """A smaller copy of the video (HandBrake, with the current Settings), nothing else: next to the recording's
        transcript if it has one (the editor then plays the copy), else where a new task would put it."""
        items = [it for it in items if it.get("media") and not it.get("episode")]
        if not items:
            return None
        if not self.app._confirm("Compress video", f"Make a compressed copy of {len(items)} video(s), with the current Settings?\n\n"
                                   + "\n".join(f"• {it['media'].name}" for it in items[:8]) + ("\n…" if len(items) > 8 else "")
                                   + "\n\nThe originals stay as they are; nothing is transcribed again.", parent=self.app):
            return None
        queued = {p for t in self.app.queue.jobs if t["status"] in ("Pending", "Running") for p in t["inputs"]}
        tasks = []
        for it in items:
            media = str(it["media"])
            if media in queued:
                continue
            task = self.app.queue.new_task([media])
            task["steps"] = {"compress": True, "audio": False, "whisper": False}
            if it.get("transcript") is not None:
                task["output_dir"] = str(Path(it["transcript"]).parent)
                task["output_auto"] = False
            tasks.append(task)
        self.app.queue.add_tasks(tasks, select=False)
        if tasks:
            self.app.lbl_status.config(text=kbd(f"{len(tasks)} video(s) to compress are in Tasks — ▶ Run Pending Tasks (⌘R) starts them."))
            self.refresh()
        return "queued" if tasks else None

    def menu(self, event, iid: Optional[str] = None):
        if iid is not None and iid not in self.sel:
            self.select([iid])
        sel = self._selected()
        m = PopupMenu(self.app)
        first = sel[0] if sel else None
        if first and first.get("row"):
            m.add_command(label="Open Transcript", command=lambda: self.activate(first))
            if first["role"] == "session":
                m.add_command(label="Videos & Clips…", command=lambda: (self.activate(first), self.app._videos_window()))
                m.add_command(label="Find Interview Clips in This Recording…",
                              command=lambda: (self.activate(first), self.app._link_clips_dialog()))
        done = [s["transcript"] for s in sel if s.get("row") and "error" not in s["row"] and not s.get("episode")]
        if done:
            m.add_command(label=f"Mark All Checked (100 %){'' if len(done) == 1 else f' — {len(done)} transcripts'}",
                          command=lambda: self.app.editor.mark_transcripts_checked(done, True))
            m.add_command(label="Mark All Not Checked", command=lambda: self.app.editor.mark_transcripts_checked(done, False))
            # mirrors Export ▾ ▸ Video… with its names (the kinds that work on several transcripts)
            from condense.gui.video_export_ui import SHORT
            vid = PopupMenu(self.app)
            vid.add_command(label=f"{SHORT['maxqda']}…", command=lambda: self.app._maxqda_copy_dialog(done))
            vid.add_command(label=f"{SHORT['subtitles']}…", command=lambda: self.app._subtitles_dialog(done))
            m.add_cascade(label=f"Export Video{'' if len(done) == 1 else f' — {len(done)} transcripts'}", menu=vid)
        others = [s for s in sel if s.get("media") and s.get("role") != "session" and not s.get("episode")
                  and Path(s["media"]).suffix.lower() in VIDEO_EXTS]
        if others and self.session_of(others[0]) is not None:
            ses = self.session_of(others[0])
            new = [s for s in others if self.on_session(s) is None]
            sname = Path(ses.get("transcript") or ses.get("media")).name.replace(".transcript.json", "")
            if new:
                m.add_command(label=(f"Add to the Session's Timeline ({sname})" if len(new) == 1 else
                                     f"Add {len(new)} Videos to the Session's Timeline ({sname})"),
                              command=lambda: self.add_to_session(new))
            if len(others) == 1 and self.on_session(others[0]) is not None:
                m.add_command(label="Remove from the Session's Timeline",
                              command=lambda: self.remove_from_session(others[0]))
            m.add_separator()
        todo = [s["media"] for s in sel if s.get("media") and not s.get("row")]
        if todo:
            m.add_command(label=f"Transcribe {len(todo)} Recording(s)…", command=lambda: self._transcribe(todo))
        videos = [s for s in sel if s.get("media") and not s.get("episode")]
        if videos:
            m.add_command(label="Compress Video…" if len(videos) == 1 else f"Compress {len(videos)} Videos…",
                          command=lambda: self.compress(videos))
        if first:
            target = first.get("media") or first.get("transcript")
            m.add_command(label="Show in Folder", command=lambda: self.app.video.open_externally(Path(target).parent))
        group = None
        if first and (first.get("media") or first.get("transcript")):
            project = self.app._project_dir()
            group = proj.group_key(project, first.get("media") or first.get("transcript")) if project else None
        m.add_separator()
        if group:
            m.add_command(label=f"Speakers of {group}…", command=lambda: self.app._project_speakers_dialog(group=group))
        m.add_command(label="Refresh", command=lambda: self.refresh())
        m.add_command(label="Project Settings…", command=lambda: self.app._project_settings_dialog(on_saved=self.refresh))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return m
