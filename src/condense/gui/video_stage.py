"""The video window — beside the transcript, and in a window of its own (⤢): one video big (the stage), the session's
other videos small below it (click one to make it big), and a reference picture (one of the timeline's pictures, the
latest one before the playhead, or a photo from a folder) — so the artifact you are looking for is in view.

Layouts: One big (the others small below) · Side by side (the first other video beside the big one) · Grid (all the
same size). Subtitles from the transcript on the big video. Each video's own things are on it: its name opens its
menu (sync, rename, its episode …), ♪ plays its sound, ‹ › moves its picture against the sound. The window's own
things (add a video, link one, pictures, the reference) are in its ⋯; the window has its own player bar.

The big picture is decoded as before (gui/video.py); each small video has a decoder of its own (gui/video_decoder.py),
smaller and at a lower rate, so three or four play at once on a long session.
"""
from types import SimpleNamespace

from condense.core import captions as caplib
from condense.core import pictures as piclib
from condense.core import videolink
from condense.gui import rounded
from condense.gui._common import *  # noqa: F401,F403
from condense.gui.video_decoder import Decoder
from condense.gui.video_sources import NUDGE_S

LAYOUTS = (("big", "One big"), ("side", "Side by side"), ("grid", "Grid"))
STAGE_BG = "#07080b"
CHIP_BG = "#000000"
TILE_FPS = 8          # a small video below the big one
CELL_FPS = 12         # one beside it, or in the grid
STRIP_TILE_W = {"tx": 148, "pop": 214}
REF_EVERY_S = 0.5     # how often "the latest picture before the playhead" is looked up while playing


class VideoStageMixin:
    # ================================================================== building a screen
    def _build_stage(self, scr: SimpleNamespace):
        """The parts of a video screen around its picture (scr.label): header, stage, the small videos, the reference,
        subtitles, and in the window of its own a player bar."""
        T = THEME
        bg = T["bg_panel"]
        window = scr.name == "pop"
        scr.window = window
        scr.head = tk.Frame(scr.frame, bg=bg)
        scr.head.pack(fill=tk.X, padx=10, pady=(8, 6))
        if window:
            scr.transport = tk.Frame(scr.frame, bg=bg)
            scr.transport.pack(side=tk.BOTTOM, fill=tk.X)
        scr.strip = tk.Frame(scr.frame, bg=bg)
        scr.strip.pack(side=tk.BOTTOM if window else tk.TOP, fill=tk.X, padx=10, pady=(8, 8))
        scr.stage = tk.Frame(scr.frame, bg=STAGE_BG, height=270, width=480)
        scr.stage.grid_propagate(False)
        scr.stage.pack_propagate(False)
        if window:
            scr.stage.pack(fill=tk.BOTH, expand=True, padx=10, before=scr.strip)
        else:
            scr.stage.pack(fill=tk.X, padx=10, before=scr.strip)
        scr.label.grid(in_=scr.stage, row=0, column=0, sticky="nsew")
        scr.label.lift()
        # on the big picture: its name (its menu), ♪, ‹ ›; the subtitles
        scr.chips = tk.Frame(scr.frame, bg=CHIP_BG)
        scr.chips_shown = False
        scr.caption = self._chip(scr.chips, "", lambda: self._video_source_menu(vid=self._stage_big(), at=scr.caption))
        scr.caption.pack(side=tk.LEFT)
        scr.snd_chip = self._chip(scr.chips, "♪", lambda: self._toggle_sound_of(self._stage_big()))
        scr.snd_chip.pack(side=tk.LEFT, padx=(4, 0))
        scr.nudge_chips = [self._chip(scr.chips, "‹", lambda: self._nudge_big(-1)), self._chip(scr.chips, "›", lambda: self._nudge_big(+1))]
        # subtitles: a few plain labels (speaker, the words before, the word now, after) on a line or two — cheap to
        # draw over a picture that changes 25 times a second (a Text there made playing lag on the Mac)
        scr.sub_font = tkfont.Font(family=FONT_UI, size=13)
        scr.sub_font_cur = tkfont.Font(family=FONT_UI, size=13, underline=1)
        scr.sub_size = 13
        scr.sub = tk.Frame(scr.frame, bg=CHIP_BG, padx=12, pady=4)
        scr.sub_lines = []
        for n in range(2):
            line = tk.Frame(scr.sub, bg=CHIP_BG)
            parts = {"frame": line}
            for name, font, fg in (("spk", self.f["small"], T["fg_secondary"]), ("pre", scr.sub_font, "#e5e7eb"),
                                   ("cur", scr.sub_font_cur, "#ffffff"), ("post", scr.sub_font, "#e5e7eb")):
                parts[name] = tk.Label(line, text="", font=font, bg=CHIP_BG, fg=fg, bd=0, padx=0, pady=0)
                parts[name].pack(side=tk.LEFT)
            scr.sub_lines.append(parts)
        scr.sub_key = None
        scr.sub_shown = False
        scr.sub_texts = None
        scr.sub_checked = 0.0
        scr.tiles: Dict[str, SimpleNamespace] = {}
        scr.decoders: Dict[str, Decoder] = {}
        scr.frames: Dict[str, Tuple] = {}  # (size, PhotoImage): a tile's last picture, while the tiles are made again
        scr.ref = None
        scr.ref_img = None
        scr.ref_key = None
        scr.ref_checked = 0.0
        scr.stage_sig = None
        scr.strip_beside = False  # a short, wide column: the small videos beside the big one, not under it
        scr.strip_compact = False  # a small column: only their names under the big one
        self._stage_header(scr)
        if window:
            self._stage_transport(scr)
        scr.frame.bind("<Configure>", lambda e, scr=scr: self._stage_fit(scr), add="+")

    def _chip(self, parent, text: str, cmd, on: bool = False):
        """A small label-button on the picture (white on black; the accent when on)."""
        lbl = tk.Label(parent, text=text, font=self.f["small"], bg=THEME["accent"] if on else CHIP_BG, fg="#ffffff",
                       padx=8, pady=3, cursor="hand2")
        lbl.bind("<Button-1>", lambda e: cmd())
        lbl.cmd = cmd
        return lbl

    def _seg(self, parent, text: str, on: bool, cmd):
        b = ttk.Button(parent, text=text, style=rounded.style_for(parent, "SegOn" if on else "Seg"), command=cmd, takefocus=0)
        return b

    def _stage_header(self, scr: SimpleNamespace):
        for c in scr.head.winfo_children():
            c.destroy()
        T = THEME
        bg = T["bg_panel"]
        lay = self._video_layout()
        if scr.window:
            seg = tk.Frame(scr.head, bg=T["bg_card"])
            seg.pack(side=tk.LEFT)
            scr.layout_btns = {}
            for key, label in LAYOUTS:
                b = self._seg(seg, label, key == lay, lambda k=key: self._set_video_layout(k))
                b.pack(side=tk.LEFT, padx=2, pady=2)
                scr.layout_btns[key] = b
            self._tool(scr.head, "Full screen", self._video_fullscreen, tip="F, or double-click the picture").pack(side=tk.RIGHT)
            self._tool(scr.head, "Back into the window", self._video_pop_in).pack(side=tk.RIGHT, padx=(0, 6))
            more = self._tool(scr.head, "⋯", lambda: None, tip="Add or link videos, pictures, subtitles, the reference")
            more.configure(command=lambda b=more: self._video_menu_popup(b))
            more.pack(side=tk.RIGHT, padx=(0, 6))
            self._tool(scr.head, "+ Reference picture", lambda: self._reference_menu_popup(),
                       tip="A picture to keep in view: one on the timeline, the latest before the playhead, or a photo").pack(side=tk.RIGHT, padx=(0, 6))
            self._tool(scr.head, "+ Video", lambda: self._add_video_dialog(),
                       tip="Another video of this session (an iPad's screen, a phone, a second camera)").pack(side=tk.RIGHT, padx=(0, 6))
        else:
            self._heading(scr.head, "Video", bg=bg).pack(side=tk.LEFT)
            self._tool(scr.head, "⤢", self._video_pop_out, tip="The video in a window of its own").pack(side=tk.RIGHT)
            more = self._tool(scr.head, "⋯", lambda: None, tip="Add or link videos, pictures, subtitles, the reference")
            more.configure(command=lambda b=more: self._video_menu_popup(b))
            more.pack(side=tk.RIGHT, padx=(0, 6))
            lb = self._tool(scr.head, f"{dict(LAYOUTS)[lay]} ▾", lambda: None, tip="One big · Side by side · Grid")
            lb.configure(command=lambda b=lb: self._layout_menu_popup(b))
            lb.pack(side=tk.RIGHT, padx=(0, 6))
            scr.layout_btn = lb
        if not scr.window:  # (in its own window: in the player bar)
            scr.cc_btn = self._cc_button(scr.head)
            scr.cc_btn.pack(side=tk.RIGHT, padx=(0, 6))

    def _cc_button(self, parent):
        b = ttk.Button(parent, text="CC", style=rounded.style_for(parent, "SegOn" if self._subtitles_on() else "Tool"),
                       command=lambda: self._set_subtitles(not self._subtitles_on()), takefocus=0)
        self._tip(b, "Subtitles from the transcript on the big video")
        return b

    def _stage_transport(self, scr: SimpleNamespace):
        """The window's own player bar: where you are (click to go there), back, play, forward, the time, subtitles,
        the sound, the speed."""
        T = THEME
        bar = scr.transport
        scr.progress = tk.Canvas(bar, height=8, bg=T["bg_panel"], highlightthickness=0, bd=0, cursor="hand2")
        scr.progress.pack(fill=tk.X, padx=16, pady=(8, 4))
        scr.progress.bind("<Button-1>", lambda e, scr=scr: self._stage_seek_click(scr, e.x))
        row = tk.Frame(bar, bg=T["bg_panel"])
        row.pack(fill=tk.X, padx=12, pady=(0, 8))
        step = self._skip_step()
        self._tool(row, f"⟲ {step} s", lambda: self._skip(-1)).pack(side=tk.LEFT)
        scr.play_btn = self._tool(row, "▶", self._toggle_play)
        scr.play_btn.pack(side=tk.LEFT, padx=4)
        self._tool(row, f"{step} s ⟳", lambda: self._skip(+1)).pack(side=tk.LEFT)
        scr.time_lbl = self._label(row, "", font="mono_small", fg=T["fg_secondary"], bg=T["bg_panel"])
        scr.time_lbl.pack(side=tk.LEFT, padx=(10, 0))
        scr.where_lbl = self._label(row, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        scr.where_lbl.pack(side=tk.LEFT, padx=(8, 0))
        speed = self._tool(row, f"{self._fmt_speed(self._speed())} ▾", lambda: None)
        speed.configure(command=lambda b=speed: self._speed_menu_popup(b))
        speed.pack(side=tk.RIGHT)
        scr.speed_btn = speed
        snd = self._tool(row, "Sound ▾", lambda: None, tip="Where the sound comes from")
        snd.configure(command=lambda: self._sound_menu_popup())
        snd.pack(side=tk.RIGHT, padx=(0, 6))
        scr.sound_btn = snd
        scr.cc_btn = self._cc_button(row)
        scr.cc_btn.configure(text="CC  Subtitles")
        scr.cc_btn.pack(side=tk.RIGHT, padx=(0, 6))
        scr.transport_state = None

    # ================================================================== layout
    def _video_layout(self) -> str:
        v = self.settings.get("video_layout") or "big"
        return v if v in dict(LAYOUTS) else "big"

    def _set_video_layout(self, key: str):
        if key not in dict(LAYOUTS):
            return None
        self.settings["video_layout"] = key
        for scr in self.__dict__.get("_video_screens", {}).values():
            if getattr(scr, "head", None) is not None:
                self._stage_header(scr)
        self._stage_update(force=True)
        return key

    def _layout_menu_popup(self, btn=None):
        cur = self._video_layout()
        menu = self._make_menu([(("● " if k == cur else "    ") + label, lambda k=k: self._set_video_layout(k)) for k, label in LAYOUTS])
        if btn is not None:
            try:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            except Exception:  # noqa: BLE001
                pass
        return menu

    def _video_beside(self) -> Optional[str]:
        """The video shown big beside the big one (Side by side), as chosen for this transcript."""
        doc = self.active_doc
        return (self.settings.get("video_beside") or {}).get(str(doc.path)) if doc is not None else None

    def _video_beside_now(self) -> Optional[str]:
        """The video beside the big one now (Side by side), if any."""
        if self._video_layout() != "side":
            return None
        others = [k for k in self._stage_sources() if k != self._stage_big()]
        b = self._video_beside()
        return (b if b in others else others[0]) if others else None

    def _show_beside(self, key: str):
        """Side by side with this video beside the big one."""
        doc = self.active_doc
        if doc is None:
            return None
        if key == self._stage_big():  # (the big one asked to go beside itself: the first other one goes big)
            others = [k for k in self._stage_sources() if k != key]
            if not others:
                return None
            self._select_video(others[0] or None)
        allb = dict(self.settings.get("video_beside") or {})
        allb[str(doc.path)] = key
        self.settings["video_beside"] = allb
        return self._set_video_layout("side")

    def _stage_big(self) -> str:
        """The key of the video shown big: "" the transcript's own, else an id of doc.videos()."""
        v = self._selected_video()
        return v["id"] if v is not None else ""

    def _stage_sources(self) -> List[str]:
        doc = self.active_doc
        if doc is None:
            return []
        keys = [""] if doc.find_video() is not None else []
        return keys + [v["id"] for v in doc.videos()]

    def _source_label(self, key: str) -> str:
        if not key:
            return self._main_video_label()
        v = next((x for x in self.active_doc.videos() if x["id"] == key), None) if self.active_doc else None
        return v["label"] if v else "?"

    def _tile_source(self, key: str) -> Tuple[Optional[Path], Optional[List], str]:
        """(file, pieces — None: on the transcript's timeline, []: not lined up —, why there is no picture)."""
        doc = self.active_doc
        if doc is None:
            return None, None, "no transcript"
        if not key:
            media = self._video_media()
            return (media if media is not None and media.exists() else None), self._video_pieces(), "moved or deleted"
        v = next((x for x in doc.videos() if x["id"] == key), None)
        if v is None:
            return None, None, "removed"
        f = doc.video_file(v)
        if f is None or not f.exists():
            return None, None, "moved or deleted"
        return f, list(v.get("pieces") or []), "not lined up yet"

    def _stage_sig(self, scr) -> Tuple:
        doc = self.active_doc
        if doc is None:
            return (None,)
        vids = tuple((v["id"], v["label"], bool(v.get("pieces"))) for v in doc.videos())
        width = 0
        try:
            width = int(scr.frame.winfo_width()) // 40
        except Exception:  # noqa: BLE001
            pass
        return (id(doc), vids, bool(doc.find_video()), self._stage_big(), self._video_layout(), self._sound_choice(),
                self._main_video_label(), repr(self._reference()), width, getattr(scr, "strip_beside", False),
                self._video_beside(), self._video_layout() == "side" and self._side_stacked(scr),
                (int(scr.frame.winfo_height()) // 40) if getattr(scr, "strip_beside", False) else 0,
                getattr(scr, "strip_compact", False))

    def _update_source_bars(self, force: bool = False):
        """(the old name, called wherever the videos or the one shown may have changed)"""
        self._stage_update(force)

    def _stage_update(self, force: bool = False):
        for scr in list(self.__dict__.get("_video_screens", {}).values()):
            if getattr(scr, "stage", None) is None:
                continue
            sig = self._stage_sig(scr)
            if sig == scr.stage_sig and not force:
                continue
            scr.stage_sig = sig
            self._stage_relayout(scr)

    def _stage_relayout(self, scr: SimpleNamespace):
        """Put the videos where the layout says: the big one on the stage; beside it (side by side) or around it
        (grid) the others; the rest small in the strip, then the reference."""
        T = THEME
        for t in scr.tiles.values():
            t.frame.destroy()
        scr.tiles = {}
        for c in scr.strip.winfo_children():
            c.destroy()
        if scr.ref is not None:  # (a child of the screen, placed in the strip: not among the strip's children)
            scr.ref.frame.destroy()
        scr.ref = None
        lay = self._video_layout()
        big = self._stage_big()
        others = [k for k in self._stage_sources() if k != big]
        for gone in [k for k in scr.decoders if k not in others]:
            scr.decoders.pop(gone).stop()
        for i in range(6):
            scr.stage.grid_columnconfigure(i, weight=0, uniform="")
            scr.stage.grid_rowconfigure(i, weight=0, uniform="")
        in_stage: List[str] = []
        cols = 1
        stacked = False
        if lay == "side" and others:
            beside = self._video_beside()
            in_stage, cols = [beside if beside in others else others[0]], 2
            stacked = self._side_stacked(scr)
            if stacked:
                cols = 1
        elif lay == "grid" and others:
            in_stage = list(others)
            cols = 2 if len(others) <= 3 else 3
        rows = (len(in_stage) + 1 + cols - 1) // cols
        scr.side_stacked = stacked
        for c in range(cols):
            scr.stage.grid_columnconfigure(c, weight=1, uniform="cell")
        for r in range(rows):
            scr.stage.grid_rowconfigure(r, weight=1, uniform="cell")
        scr.label.grid(in_=scr.stage, row=0, column=0, sticky="nsew", padx=(0, 4) if cols > 1 else 0,
                       pady=(0, 4) if rows > 1 else 0)
        for n, key in enumerate(in_stage, start=1):
            t = self._make_tile(scr, key, cell=True)
            t.frame.grid(in_=scr.stage, row=n // cols, column=n % cols, sticky="nsew", padx=(0, 4) if n % cols < cols - 1 else 0,
                         pady=(0, 4) if n // cols < rows - 1 else 0)
        rest = [k for k in others if k not in in_stage]
        # the strip: the other videos small, then the reference
        doc = self.active_doc
        if doc is None:
            self._stage_fit(scr)
            return
        beside = getattr(scr, "strip_beside", False)
        tw = STRIP_TILE_W.get(scr.name, 148)
        try:
            width = max(200, int(scr.frame.winfo_width()) - 20)
            height = max(100, int(scr.frame.winfo_height()) - int(scr.head.winfo_reqheight()) - 40)
        except Exception:  # noqa: BLE001
            width, height = 480, 400
        items = [("video", k) for k in rest] + [("ref", None)]
        if getattr(scr, "strip_compact", False) and not scr.window:
            self._strip_compact(scr, rest, width)
            self._stage_overlay(scr)
            self._stage_fit(scr)
            return
        per_row = max(1, width // (tw + 10)) if not scr.window else 99
        per_col = 0
        if beside:  # one column beside the big picture, its videos as small as it takes to fit the height
            ref_h = 34 if not self._reference() else None
            usable = height - 24 - (ref_h or 0)
            k = len(rest) + (0 if ref_h else 1)
            tw = int(min(148, max(72, (usable / max(1, k) - 52) * 16 / 9)))
            tw = min(tw, max(72, int(width * 0.4) - 20))
            per_col = len(items) if k * (tw * 9 // 16 + 52) <= usable or tw > 72 else (len(items) + 1) // 2
        if rest:
            self._label(scr.strip, "Also filmed — click to show big", font="small", fg=T["fg_secondary"],
                        bg=T["bg_panel"], anchor="w", wraplength=tw if beside else 0, justify=tk.LEFT).grid(
                row=0, column=0, columnspan=99, sticky="w", pady=(0, 4))
        for n, (kind, key) in enumerate(items):
            r, c = (1 + n % per_col, n // per_col) if beside else (1 + n // per_row, n % per_row)
            if kind == "video":
                t = self._make_tile(scr, key, cell=False, width=tw)
                t.frame.grid(in_=scr.strip, row=r, column=c, sticky="nw", padx=(0, 10), pady=(0, 6))
            else:
                ref = self._make_ref_tile(scr, width=tw)
                ref.frame.grid(in_=scr.strip, row=r, column=c, sticky="nw", padx=(0, 10), pady=(0, 6))
        self._stage_overlay(scr)
        self._stage_fit(scr)
        try:  # (once Tk has measured the new small videos)
            self.after_idle(lambda: self._stage_fit(scr))
        except Exception:  # noqa: BLE001
            pass
        if scr is self._video_screen():
            pos = self._current_pos()
            if self.__dict__.get("playing"):
                self._tiles_start(pos)
            else:
                self._tiles_still(pos)
            self._reference_refresh(scr, force=True)

    def _strip_mode(self, scr: SimpleNamespace, w: int, frame_h: int) -> str:
        """Where the small videos go beside the transcript: "below" the big picture when a row of them fits under
        it (the big picture keeping at least 60 % of its height); "beside" it (one column, as small as it takes) in a short, wide column; "compact" — their names only, in
        a row under it — when neither fits (a small column: the big picture keeps the room)."""
        head = int(scr.head.winfo_reqheight())
        tw = STRIP_TILE_W.get(scr.name, 148)
        others = len([k for k in self._stage_sources() if k != self._stage_big()])
        per_row = max(1, w // (tw + 10))
        rows = -(-(others + 1) // per_row)  # (the reference, or its button, too)
        strip = 24 + rows * (tw * 9 // 16 + 52)
        if frame_h - head - 30 - strip >= 0.6 * (w * 9 // 16):  # (the big picture a little smaller, if need be)
            return "below"
        n = others + (1 if self._reference() else 0)
        usable = frame_h - head - 40 - 24 - (0 if self._reference() else 34)
        if w > 360 and usable >= max(1, n) * (72 * 9 // 16 + 52) and w * 0.4 >= 72 + 30:
            return "beside"
        return "compact"

    def _stage_pack(self, scr: SimpleNamespace, beside: bool, force: bool = False):
        """The small videos under the big one, or (a short, wide column) beside it."""
        if beside == scr.strip_beside and not force:
            return False
        scr.strip_beside = beside
        scr.stage.pack_forget()
        scr.strip.pack_forget()
        if beside:
            scr.strip.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 10), pady=(0, 8))
            scr.stage.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 8), pady=(0, 8))
        else:
            scr.stage.pack(fill=tk.X, padx=10)
            scr.strip.pack(fill=tk.X, padx=10, pady=(8, 8))
        return True

    def _side_stacked(self, scr: SimpleNamespace) -> bool:
        """Side by side in a column taller than wide (beside the transcript): one above the other, each the column's
        width — next to each other they would be half of it."""
        if scr.window:
            return False
        try:
            w, h = int(scr.frame.winfo_width()), int(scr.frame.winfo_height())
        except Exception:  # noqa: BLE001
            return False
        return w > 100 and h > w * 1.1

    def _strip_compact(self, scr: SimpleNamespace, rest: List[str], width: int):
        """A column too small for the small videos: their names in a row under the big picture (click: show it big;
        an orange one isn't synced yet: click to sync it), and the reference's."""
        T = THEME
        per_row = max(1, width // 120)
        self._label(scr.strip, "Also filmed:", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(
            row=0, column=0, sticky="w", padx=(0, 6))
        n = 1
        for key in rest:
            media, pieces, _why = self._tile_source(key)
            unsynced = bool(key) and media is not None and pieces == []
            b = self._mini(scr.strip, self._fit(self._source_label(key), 112), lambda: None,
                           tip=("Not synced yet: click to sync it" if unsynced else "Click to show it big; "
                                "the column is too small for its picture (widen it, or ⤢)"))
            if unsynced:
                b.configure(bg=T["warn"], fg="#111111")
                b.cmd = lambda k=key, w=b: self._sync_menu_popup(k, w)
            else:
                b.cmd = lambda k=key: self._tile_clicked(k, False)
            b.bind("<Button-1>", lambda e, w=b: w.cmd())
            b.grid(row=n // per_row, column=n % per_row, sticky="w", padx=(0, 4), pady=(0, 4))
            n += 1
        ref = self._reference()
        r = self._mini(scr.strip, "Reference ▾" if ref else "+ Reference picture", lambda: None,
                       tip="The reference picture" if ref else "A picture to keep in view")
        r.cmd = lambda w=r: self._reference_menu_popup(w)
        r.bind("<Button-1>", lambda e, w=r: w.cmd())
        r.grid(row=n // per_row, column=n % per_row, sticky="w", pady=(0, 4))
        scr.compact_items = n

    def _stage_fit(self, scr: SimpleNamespace):
        """Beside the transcript the stage is as tall as the layout needs for the column's width (the small videos and
        the reference under it); in its own window it takes the room there is. A column too short for the small videos
        under the big one has them beside it."""
        if scr.window or getattr(scr, "stage", None) is None:
            return
        try:
            w = int(scr.frame.winfo_width()) - 20
            frame_h = int(scr.frame.winfo_height())
        except Exception:  # noqa: BLE001
            return
        if w < 100:
            return
        has_small = bool(scr.tiles) or scr.ref is not None or scr.strip_compact
        if frame_h > 60 and has_small:
            mode = self._strip_mode(scr, w, frame_h)
            if mode != ("beside" if scr.strip_beside else "compact" if scr.strip_compact else "below"):
                scr.strip_compact = mode == "compact"
                self._stage_pack(scr, mode == "beside", force=True)
                scr.stage_sig = None
                self.after_idle(lambda: self._stage_update())
                return
        if scr.strip_beside:  # (laid out again if the column's height changed: the small videos fit its height)
            if scr.stage_sig is not None and scr.stage_sig != self._stage_sig(scr):
                self.after_idle(lambda: self._stage_update())
            return
        lay = self._video_layout()
        n = 1 + len([k for k in self._stage_sources() if k != self._stage_big()])
        if lay == "side" and n > 1 and self._side_stacked(scr):
            h = 2 * (w * 9 // 16) + 30
        elif lay == "side" and n > 1:
            h = w // 2 * 9 // 16
        elif lay == "grid" and n > 1:
            cols = 2 if n <= 4 else 3
            h = (w // cols * 9 // 16) * ((n + cols - 1) // cols)
        else:
            h = w * 9 // 16
        room = None
        try:  # the header and the small videos below must fit too
            frame_h = int(scr.frame.winfo_height())
            if frame_h > 60:
                room = frame_h - int(scr.head.winfo_reqheight()) - int(scr.strip.winfo_reqheight()) - 30
                h = min(h, room)
        except Exception:  # noqa: BLE001
            pass
        h = max(min(120, room) if room is not None else 120, h, 40)  # (never taller than the room there is)
        if abs(int(scr.stage.cget("height") or 0) - h) > 2:
            scr.stage.configure(height=h)

    # ================================================================== a small video (a tile)
    def _mini(self, parent, text: str, cmd, on: bool = False, tip: str = ""):
        """A small button under a small video (they must fit in its width)."""
        T = THEME
        b = tk.Label(parent, text=text, font=self.f["small"], bg=T["accent"] if on else T["bg_soft"], fg="#ffffff",
                     padx=5, pady=1, cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        b.cmd = cmd
        if tip:
            self._tip(b, tip)
        return b

    @staticmethod
    def _fit(text: str, px: int, char_px: int = 7) -> str:
        n = max(4, px // char_px)
        return text if len(text) <= n else text[: n - 1] + "…"

    def _make_tile(self, scr: SimpleNamespace, key: str, cell: bool, width: int = 148) -> SimpleNamespace:
        """One of the other videos: its picture (click: show it big), under it its name, and how it is synced with ♪,
        ‹ › and ⋯ — all within its width (a long file name is shortened)."""
        T = THEME
        bg = T["bg_panel"]
        frame = tk.Frame(scr.frame, bg=bg)
        box = tk.Frame(frame, bg=STAGE_BG, width=width, height=width * 9 // 16)
        box.pack_propagate(False)
        rows = tk.Frame(frame, bg=bg)
        if cell:
            rows.pack(side=tk.BOTTOM, fill=tk.X, pady=(3, 0))
            box.pack(fill=tk.BOTH, expand=True)
        else:
            box.pack(anchor="w")
            rows.pack(anchor="w", pady=(3, 0))
        img = tk.Label(box, bg=STAGE_BG, fg=T["fg_dim"], font=self.f["small"], text="…", bd=0, cursor="hand2",
                       wraplength=max(100, width - 10))
        img.pack(fill=tk.BOTH, expand=True)
        img.bind("<Button-1>", lambda e, k=key, c=cell: self._tile_clicked(k, c))
        full = self._source_label(key)
        room = width if not cell else 600
        name = tk.Label(rows, text=self._fit(full, room), font=self.f["small"], bg=bg, fg=T["fg_primary"], cursor="hand2",
                        anchor="w")
        name.pack(anchor="w")
        name.bind("<Button-1>", lambda e, k=key, c=cell: self._tile_clicked(k, c))
        if full != name.cget("text"):
            self._tip(name, full)
        row = tk.Frame(rows, bg=bg)
        row.pack(anchor="w", pady=(2, 0))
        tile = SimpleNamespace(key=key, frame=frame, box=box, img=img, name=name, row=row, cell=cell, image=None, size=None)
        media, pieces, why = self._tile_source(key)
        status, color = "", T["fg_secondary"]
        if media is None:
            status, color = why, T["warn"]
        elif pieces == []:
            status = ""  # (the orange “Not synced ▾” says it, and syncs it)
        elif key:
            ep = self._episode_of_video(key)
            status = f"{ep['type']} {ep.get('label') or ''}".strip() if ep is not None else "● synced"
            color = T["fg_secondary"] if ep is not None else T["ok"]
        buttons = 2 + (2 if key and pieces else 0)
        tile.status = tk.Label(row, text=self._fit(status, max(48, room - 21 * buttons - 6), 6), font=self.f["small"], bg=bg,
                               fg=color)
        if status:
            tile.status.pack(side=tk.LEFT, padx=(0, 4))
        on = self._sound_is(key)
        tile.snd = self._mini(row, "♪", lambda k=key: self._toggle_sound_of(k), on=on,
                              tip="Play its sound" if not on else "Its sound plays (click: the transcript's audio)")
        if key and media is not None and pieces == []:  # not synced: sync it (by its sound, or by hand)
            sync = self._mini(row, "Not synced ▾" if width >= 120 or cell else "Sync ▾", lambda: None,
                              tip="Not synced yet: line it up with the transcript — by its sound, or by hand")
            sync.configure(bg=T["warn"], fg="#111111")
            sync.cmd = lambda k=key, b=sync: self._sync_menu_popup(k, b)
            sync.bind("<Button-1>", lambda e, b=sync: b.cmd())
            sync.pack(side=tk.LEFT, padx=(0, 2))
            tile.sync = sync
        tile.snd.pack(side=tk.LEFT, padx=(0, 2))
        if key and pieces:
            self._mini(row, "‹", lambda k=key: self._nudge_key(k, -1), tip="Its picture 0.1 s earlier").pack(side=tk.LEFT, padx=(0, 2))
            self._mini(row, "›", lambda k=key: self._nudge_key(k, +1), tip="Its picture 0.1 s later").pack(side=tk.LEFT, padx=(0, 2))
        more = self._mini(row, "⋯", lambda: None, tip="Its menu: show it big or beside, its sound, sync, rename, remove")
        more.cmd = lambda k=key, b=more: self._video_source_menu(vid=k, at=b)
        more.bind("<Button-1>", lambda e, b=more: b.cmd())
        more.pack(side=tk.LEFT)
        if key not in scr.decoders:
            scr.decoders[key] = Decoder(CELL_FPS if cell else TILE_FPS)
        else:
            scr.decoders[key].fps = CELL_FPS if cell else TILE_FPS
        if cell:
            box.bind("<Configure>", lambda e, t=tile: self._tile_resized(t), add="+")
        tile.dec = scr.decoders[key]
        last = scr.frames.get(key)
        if last is not None:
            tile.image = last[1]
            img.configure(image=last[1], text="")
        scr.tiles[key] = tile
        return tile

    def _tile_clicked(self, key: str, cell: bool):
        """A small video clicked: show it big — in Side by side, in the second big place (beside the big one)."""
        if self._video_layout() == "side" and not cell:
            return self._show_beside(key)
        return self._select_video(key or None)

    def _tile_resized(self, tile: SimpleNamespace):
        """A video beside the big one or in the grid got a new size: its pictures again at that size, once it settles."""
        job = getattr(tile, "resize_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass

        def settle():
            tile.resize_job = None
            try:
                if not tile.box.winfo_exists():
                    return
            except Exception:  # noqa: BLE001
                return
            size = self._tile_size(tile)
            if tile.size is not None and abs(size[0] - tile.size[0]) < 8 and abs(size[1] - tile.size[1]) < 8:
                return
            pos = self._current_pos()
            media, vpos, change_at = self._tile_map(tile, pos)
            if media is None:
                return
            tile.size = size
            if self.__dict__.get("playing"):
                tile.dec.start(media, vpos, pos, size, (change_at - pos) if change_at is not None else None)
                tile.dec.seg_end = change_at
            else:
                tile.dec.still(media, vpos, pos, size)
        tile.resize_settle = settle
        tile.resize_job = self.after(250, settle)

    def _sync_menu_popup(self, key: str, at=None):
        v = next((x for x in self.active_doc.videos() if x["id"] == key), None) if self.active_doc else None
        if v is None:
            return None
        menu = self._make_menu([(f"By its sound (if it recorded the room)", lambda: self._resync_video(key)),
                                (f"By hand… (pick the same moment in both)", lambda: self._sync_by_hand_dialog(key))])
        if at is not None:
            try:
                menu.tk_popup(at.winfo_rootx(), at.winfo_rooty() + at.winfo_height())
            except Exception:  # noqa: BLE001
                pass
        return menu

    def _tile_size(self, tile: SimpleNamespace) -> Tuple[int, int]:
        """A small video's box has its own size; one beside the big one or in the grid: the cell's."""
        w = h = 0
        if tile.cell:
            try:
                w, h = int(tile.box.winfo_width()), int(tile.box.winfo_height())
            except Exception:  # noqa: BLE001
                w = h = 0
        if w <= 40 or h <= 30:
            w = int(tile.box.cget("width") or 148)
            h = int(tile.box.cget("height") or w * 9 // 16)
        return max(96, w) // 2 * 2, max(54, h) // 2 * 2

    def _live_tiles(self) -> List[SimpleNamespace]:
        scr = self._video_screen()
        return list(scr.tiles.values()) if scr is not None and getattr(scr, "tiles", None) else []

    def _tile_text(self, tile, text: str):
        tile.image = None
        tile.img.configure(image="", text=text)

    def _tile_map(self, tile, pos: float):
        """(file, position in it, transcript time where that changes) — or (None, why, None)."""
        media, pieces, why = self._tile_source(tile.key)
        if media is None:
            return None, why, None
        if pieces == []:
            return None, "not synced yet", None
        vpos, change_at = videolink.to_video_time(pieces, pos)
        if vpos is None:
            return None, "no picture for this moment", None
        return media, vpos, change_at

    def _tiles_start(self, pos: float):
        for tile in self._live_tiles():
            media, vpos, change_at = self._tile_map(tile, pos)
            if media is None:
                tile.dec.stop()
                self._tile_text(tile, vpos)
                continue
            tile.size = self._tile_size(tile)
            tile.dec.start(media, vpos, pos, tile.size, (change_at - pos) if change_at is not None else None)
            tile.dec.seg_end = change_at

    def _tiles_stop(self):
        for scr in self.__dict__.get("_video_screens", {}).values():
            for dec in (getattr(scr, "decoders", None) or {}).values():
                dec.stop()

    def _tiles_still(self, pos: float):
        for tile in self._live_tiles():
            media, vpos, _change = self._tile_map(tile, pos)
            if media is None:
                tile.dec.cancel_still()
                self._tile_text(tile, vpos)
                continue
            tile.size = self._tile_size(tile)
            tile.dec.still(media, vpos, pos, tile.size)

    def _tiles_pump(self, now: float, playing: bool):
        scr = self._video_screen()
        if scr is None or not getattr(scr, "tiles", None):
            return
        for tile in list(scr.tiles.values()):
            dec = tile.dec
            if playing and dec.seg_end is not None and now >= dec.seg_end - 0.02:
                media, vpos, change_at = self._tile_map(tile, now)
                if media is None:
                    dec.stop()
                    self._tile_text(tile, vpos)
                else:
                    dec.start(media, vpos, now, tile.size or self._tile_size(tile),
                              (change_at - now) if change_at is not None else None)
                    dec.seg_end = change_at
            got = dec.poll(now, playing)
            if got is not None:
                w, h, data = got[1]
                try:
                    img = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w, h) + data, format="ppm")
                except Exception:  # noqa: BLE001
                    continue
                tile.image = img
                scr.frames[tile.key] = ((w, h), img)
                tile.img.configure(image=img, text="")
            elif dec.error and tile.image is None:
                self._tile_text(tile, f"ffmpeg: {dec.error[:120]}")
                dec.error = ""

    # ================================================================== the big picture's chips, the sound, nudging
    def _stage_overlay(self, scr: SimpleNamespace):
        """The chips on the big picture: its name (▾ its menu), ♪ (its sound; the accent when it plays), ‹ › for a
        video from another device."""
        big = self._stage_big()
        scr.caption.configure(text=f"{self._source_label(big)} ▾" if self.active_doc is not None else "")
        on = self._sound_is(big)
        scr.snd_chip.configure(text="♪ Sound" if on else "♪", bg=THEME["accent"] if on else CHIP_BG)
        v = self._selected_video()
        for ch in scr.nudge_chips:
            if v is not None and v.get("pieces"):
                ch.pack(side=tk.LEFT, padx=(4, 0))
            else:
                ch.pack_forget()

    def _stage_overlay_visible(self, scr: SimpleNamespace):
        has = bool(str(scr.label.cget("image") or ""))
        if has and not scr.chips_shown:
            scr.chips.place(in_=scr.label, x=8, y=8)
            scr.chips.lift()
            scr.chips_shown = True
        elif not has and scr.chips_shown:
            scr.chips.place_forget()
            scr.chips_shown = False

    def _sound_is(self, key: str) -> bool:
        choice = self._sound_choice()
        return choice == key or (choice == "shown" and key == self._stage_big())

    def _toggle_sound_of(self, key: str):
        """♪ on a video: its sound (again: back to the transcript's audio)."""
        if not key:
            return self._set_sound_choice("")
        self._set_sound_choice("" if self._sound_is(key) else key)

    def _nudge_key(self, key: str, direction: int):
        if self._stage_big() != key:
            self._select_video(key)
        self._nudge_video(direction * NUDGE_S)

    def _nudge_big(self, direction: int):
        if self._selected_video() is not None:
            self._nudge_video(direction * NUDGE_S)

    # ================================================================== subtitles
    def _subtitles_on(self) -> bool:
        var = self.__dict__.get("var_subtitles")
        return bool(var.get()) if var is not None else bool(self.settings.get("video_subtitles", False))

    def _set_subtitles(self, on: bool):
        self.settings["video_subtitles"] = bool(on)
        var = self.__dict__.get("var_subtitles")
        if var is not None and bool(var.get()) != bool(on):
            var.set(bool(on))
        for scr in self.__dict__.get("_video_screens", {}).values():
            btn = getattr(scr, "cc_btn", None)
            if btn is not None:
                btn.configure(style=rounded.style_for(btn.master, "SegOn" if on else "Tool"))
            if getattr(scr, "sub", None) is not None:
                scr.sub_key = None
        self._subtitles_update(self._current_pos(), force=True)
        return bool(on)

    def _subtitles_update(self, pos: float, force: bool = False):
        """The words said now on the big picture (looked up at most 12 times a second; labels changed only when the
        words do)."""
        scr = self._video_screen()
        if scr is None or getattr(scr, "sub", None) is None:
            return None
        now = time.monotonic()
        if not force and now - scr.sub_checked < 0.08:
            return None
        scr.sub_checked = now
        doc = self.active_doc
        cap = caplib.caption_at(doc, pos) if doc is not None and self._subtitles_on() and str(scr.label.cget("image") or "") else None
        if cap is None:
            if scr.sub_shown:
                scr.sub.place_forget()
                scr.sub_shown = False
            scr.sub_key = None
            return None
        if cap["key"] == scr.sub_key and scr.sub_shown:
            return cap
        scr.sub_key = cap["key"]
        try:
            h = int(scr.label.winfo_height())
            w = int(scr.label.winfo_width())
        except Exception:  # noqa: BLE001
            h, w = 270, 480
        size = max(11, min(26, h // 22))
        if size != scr.sub_size:
            scr.sub_size = size
            for font in (scr.sub_font, scr.sub_font_cur):
                try:
                    font.configure(size=size)
                except Exception:  # noqa: BLE001
                    pass
        per_line = max(16, int(max(160, w * 0.86 - 30) / (size * 0.56)))
        words, cur = cap["words"], cap["cur"]
        lines: List[List[int]] = [[]]
        n = len(cap["speaker"]) + 2 if cap["speaker"] else 0
        for i, word in enumerate(words):
            if lines[-1] and n + len(word) + 1 > per_line and len(lines) < 2:
                lines.append([])
                n = 0
            lines[-1].append(i)
            n += len(word) + 1
        texts = []
        for k, idx in enumerate(lines):
            spk = (cap["speaker"] + "  ") if k == 0 and cap["speaker"] else ""
            if cur in idx:
                c = idx.index(cur)
                pre = " ".join(words[j] for j in idx[:c]) + (" " if c else "")
                post = (" " if c < len(idx) - 1 else "") + " ".join(words[j] for j in idx[c + 1:])
                texts.append((spk, pre, words[cur], post))
            else:
                texts.append((spk, " ".join(words[j] for j in idx), "", ""))
        if texts != scr.sub_texts:
            scr.sub_texts = texts
            for k, parts in enumerate(scr.sub_lines):
                if k < len(texts):
                    for name, text in zip(("spk", "pre", "cur", "post"), texts[k]):
                        if parts[name].cget("text") != text:
                            parts[name].configure(text=text)
                    parts["frame"].pack(anchor="center")
                else:
                    parts["frame"].pack_forget()
        if not scr.sub_shown:
            scr.sub.place(in_=scr.label, relx=0.5, rely=1.0, y=-10, anchor="s")
            scr.sub.lift()
            scr.sub_shown = True
        return cap

    def _subtitle_text(self, scr=None) -> str:
        """(what the subtitles say now, as text)"""
        scr = scr or self._video_screen()
        return " / ".join("".join(t) for t in (scr.sub_texts or [])) if scr is not None and scr.sub_shown else ""

    # ================================================================== the reference picture
    def _reference(self) -> Dict:
        doc = self.active_doc
        if doc is None:
            return {}
        return dict((self.settings.get("video_reference") or {}).get(str(doc.path)) or {})

    def _set_reference(self, ref: Dict):
        doc = self.active_doc
        if doc is None:
            return None
        allr = dict(self.settings.get("video_reference") or {})
        if ref:
            allr[str(doc.path)] = ref
        else:
            allr.pop(str(doc.path), None)
        self.settings["video_reference"] = allr
        self._stage_update(force=True)
        return ref

    def _reference_choose_file(self):
        path = self._ask_open_file("A reference picture", str(Path(self.active_doc.path).parent) if self.active_doc else str(Path.home()),
                                   [("Pictures", " ".join(f"*{x}" for x in piclib.PHOTO_TYPES)), ("All files", "*")])
        if path:
            return self._set_reference({"file": str(path)})
        return None

    def _reference_menu_items(self) -> List[Tuple]:
        doc = self.active_doc
        cur = self._reference()
        mark = lambda on: "● " if on else "    "
        items: List[Tuple] = [(mark(not cur) + "None", lambda: self._set_reference({})),
                              (mark(bool(cur.get("follow"))) + "The latest picture before the playhead (it follows)",
                               lambda: self._set_reference({"follow": True}))]
        pics = piclib.placed(doc) if doc is not None else []
        if pics:
            items.append(("-",))
            cb = self._cd_codebook()
            for p in pics[:40]:
                codes = [((cb.get(c["code"]) or {}).get("name") if cb else None) for c in piclib.codes_of(doc, p["id"])]
                label = f"{p.get('title') or piclib.when(p)}" + (f" · {', '.join(x for x in codes if x)}" if any(codes) else "")
                items.append((mark(cur.get("pid") == p["id"]) + label, lambda pid=p["id"]: self._set_reference({"pid": pid})))
        items += [("-",), (mark(bool(cur.get("file"))) + "A photo from a folder…", self._reference_choose_file)]
        return items

    def _reference_menu_popup(self, btn=None):
        menu = self._make_menu(self._reference_menu_items())
        try:
            if btn is not None:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            else:
                x, y = self.winfo_pointerxy()
                menu.tk_popup(x, y)
        except Exception:  # noqa: BLE001
            pass
        return menu

    def _reference_now(self, pos: float) -> Tuple[Optional[str], Optional[Dict], Optional[Path]]:
        """What the reference shows now: ("pid", picture, None) · ("file", None, path) · (None, None, None)."""
        doc = self.active_doc
        ref = self._reference()
        if doc is None or not ref:
            return None, None, None
        if ref.get("file"):
            return "file", None, Path(ref["file"])
        if ref.get("pid"):
            p = piclib.get(doc, ref["pid"])
            return ("pid", p, None) if p is not None else (None, None, None)
        before = [p for p in piclib.placed(doc) if float(p["start"]) <= pos + 0.05]
        return ("pid", before[-1], None) if before else (None, None, None)

    def _make_ref_tile(self, scr: SimpleNamespace, width: int = 148) -> SimpleNamespace:
        T = THEME
        bg = T["bg_panel"]
        frame = tk.Frame(scr.frame, bg=bg)
        ref = SimpleNamespace(frame=frame, width=width)
        if not self._reference():
            b = self._tool(frame, "+ Reference picture", lambda: self._reference_menu_popup(b),
                           tip="A picture to keep in view: one on the timeline (a coded one), the latest before the "
                               "playhead, or a photo from a folder")
            b.pack(pady=(width * 9 // 32 - 12, 0))
            ref.button = b
            ref.img = None
            scr.ref = ref
            return ref
        box = tk.Frame(frame, bg="#1e222c", width=width, height=width * 9 // 16)
        box.pack_propagate(False)
        box.pack()
        img = tk.Label(box, bg="#1e222c", fg=T["fg_dim"], font=self.f["small"], text="…", cursor="hand2",
                       wraplength=max(100, width - 10))
        img.pack(fill=tk.BOTH, expand=True)
        img.bind("<Button-1>", lambda e: self._reference_open())
        tag = tk.Label(box, text="Reference", font=self.f["small"], bg=CHIP_BG, fg="#ffffff", padx=6, pady=1)
        tag.place(x=5, y=5)
        row = tk.Frame(frame, bg=bg)
        row.pack(fill=tk.X, pady=(3, 0))
        name = tk.Label(row, text="", font=self.f["small"], bg=bg, fg=T["fg_primary"], anchor="w")
        name.pack(side=tk.LEFT)
        ch = self._tool(row, "▾", lambda: None, tip="Another reference picture")
        ch.configure(command=lambda b=ch: self._reference_menu_popup(b))
        ch.pack(side=tk.RIGHT)
        ref.box, ref.img, ref.name = box, img, name
        scr.ref = ref
        scr.ref_key = None
        return ref

    def _reference_refresh(self, scr: Optional[SimpleNamespace] = None, force: bool = False):
        """Show the reference picture (loaded on a thread, at the tile's size)."""
        scr = scr or self._video_screen()
        if scr is None or scr.ref is None or getattr(scr.ref, "img", None) is None:
            return None
        pos = self._current_pos()
        kind, p, path = self._reference_now(pos)
        key = (kind, p["id"] if p else None, str(path) if path else None, scr.ref.width)
        if key == scr.ref_key and not force:
            return key
        scr.ref_key = key
        doc = self.active_doc
        if kind is None:
            scr.ref.img.configure(image="", text="No picture before this moment yet" if self._reference().get("follow")
                                  else "The picture was removed")
            scr.ref.name.configure(text="")
            scr.ref_img = None
            return key
        if kind == "pid":
            cb = self._cd_codebook()
            codes = [((cb.get(c["code"]) or {}).get("name") if cb else None) for c in piclib.codes_of(doc, p["id"])]
            scr.ref.name.configure(text=self._fit((p.get("title") or piclib.when(p)) + (f" · {codes[0]}" if codes and codes[0] else ""),
                                                  scr.ref.width - 30))
        else:
            scr.ref.name.configure(text=self._fit(path.name if path else "", scr.ref.width - 30))
        w = scr.ref.width
        h = w * 9 // 16
        q = self.__dict__.setdefault("_ref_q", queue.Queue())

        def load():
            try:
                data = piclib.image_bytes(doc, p, w, h, fmt="ppm") if kind == "pid" else piclib._photo_bytes(path, w, h, "ppm")
            except Exception:  # noqa: BLE001
                data = None
            q.put((scr, key, data))

        threading.Thread(target=load, daemon=True).start()
        return key

    def _reference_pump(self):
        q = self.__dict__.get("_ref_q")
        while q is not None:
            try:
                scr, key, data = q.get_nowait()
            except queue.Empty:
                break
            if scr.ref is None or key != scr.ref_key or getattr(scr.ref, "img", None) is None:
                continue
            if not data:
                scr.ref.img.configure(image="", text="The picture could not be read")
                continue
            try:
                img = tk.PhotoImage(data=data, format="ppm")
            except Exception:  # noqa: BLE001
                continue
            scr.ref_img = img
            scr.ref.img.configure(image=img, text="")
        scr = self._video_screen()
        if scr is not None and scr.ref is not None and self._reference().get("follow") \
                and time.monotonic() - scr.ref_checked > REF_EVERY_S:
            scr.ref_checked = time.monotonic()
            self._reference_refresh(scr)

    def _reference_open(self):
        kind, p, path = self._reference_now(self._current_pos())
        if kind == "pid" and p is not None:
            return self._open_picture(p["id"])
        if kind == "file" and path is not None:
            return self._open_externally(path)
        return None

    # ================================================================== the window's ⋯ and its player bar
    def _video_menu_items(self) -> List[Tuple]:
        """Everything about the video window (each video's own things are on it): one list, in ⋯."""
        doc = self.active_doc
        linked = bool(doc.data.get("video_link")) if doc is not None else False
        items: List[Tuple] = [("Add a video from another device…", self._add_video_dialog),
                              ("Videos & clips of this transcript…", self._videos_window),
                              ("Link a video…", self._link_video_dialog)]
        if linked:
            items.append(("Unlink the video", self._unlink_video))
        items += [("check", "Sharper preview: from the original recording", self.var_preview_original),
                  ("-",),
                  ("cascade", "Sound from", self._sound_menu_items()),
                  ("check", "Subtitles", self.var_subtitles),
                  ("cascade", "Reference picture", self._reference_menu_items()),
                  ("-",),
                  ("Picture of this moment (P)", self._picture_now),
                  ("Add photos to place on the timeline…", self._add_photos_dialog),
                  ("Photos to place…", self._photos_to_place),
                  ("-",),
                  ("Open in QuickTime ↗" if IS_MAC_PLATFORM else "Open in a video player ↗", self._open_in_quicktime)]
        if self.__dict__.get("_video_popout") is None:
            items.append(("Video in its own window (⤢)", self._video_pop_out))
        return items

    def _video_menu_popup(self, btn=None):
        menu = self._make_menu(self._video_menu_items())
        if btn is not None:
            try:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            except Exception:  # noqa: BLE001
                pass
        return menu

    def _speed_menu_popup(self, btn=None):
        cur = self._speed()
        items = [(("● " if abs(v - cur) < 1e-6 else "    ") + self._fmt_speed(v), lambda v=v: self._set_speed_value(v))
                 for v in self.SPEED_STEPS]
        menu = self._make_menu(items)
        if btn is not None:
            try:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            except Exception:  # noqa: BLE001
                pass
        return menu

    def _set_speed_value(self, v: float):
        self.var_speed.set(self._fmt_speed(v))
        self._speed_sync_slider()
        self._on_speed_change()

    def _stage_seek_click(self, scr: SimpleNamespace, x: int):
        try:
            w = max(1, int(scr.progress.winfo_width()))
        except Exception:  # noqa: BLE001
            w = 1
        t = max(0.0, min(1.0, x / w)) * self._duration()
        self._seek_rel(t - self._current_pos())
        return t

    def _stage_transport_update(self, now: float, playing: bool):
        scr = self._video_screen()
        if scr is None or not getattr(scr, "window", False):
            return
        dur = self._duration()
        doc = self.active_doc
        ep = next((e for e in (doc.episodes if doc is not None else []) if e["start"] <= now < e["end"]), None)
        where = f"{ep['type']} {ep.get('label') or ''}".strip() if ep else ""
        state = (int(now * 4), playing, round(dur), where, self._speed(), self._sound_choice())
        if state == scr.transport_state:
            return
        scr.transport_state = state
        scr.time_lbl.configure(text=f"{short_ts(now)[:-2]} / {short_ts(dur)[:-2]}")
        scr.where_lbl.configure(text=f"· {where}" if where else "")
        scr.speed_btn.configure(text=f"{self._fmt_speed(self._speed())} ▾")
        choice = self._sound_choice()
        scr.sound_btn.configure(text=f"Sound: {self._source_label(choice) if choice and choice != 'shown' else ('the video shown' if choice else 'transcript')} ▾")
        cv = scr.progress
        try:
            w = int(cv.winfo_width())
        except Exception:  # noqa: BLE001
            w = 0
        cv.delete("all")
        if w > 10 and dur > 0:
            for e in (doc.episodes if doc is not None else []):
                cv.create_rectangle(e["start"] / dur * w, 1, e["end"] / dur * w, 7, fill="#4a3b12", outline="")
            cv.create_rectangle(0, 3, w, 5, fill=THEME["bg_soft"], outline="")
            cv.create_rectangle(0, 3, now / dur * w, 5, fill=THEME["accent"], outline="")

    def _stage_pump(self, frame_tick: bool = True):
        """From the video pump (every 40 ms): the small videos' frames, subtitles, the reference, the player bar —
        while the big picture plays, only on the ticks it shows a new frame (frame_tick): the window is drawn again
        once a frame, not once for each thing that changed."""
        scr = self._video_screen()
        if scr is None or getattr(scr, "stage", None) is None:
            return
        playing = bool(self.__dict__.get("playing", False))
        now = self._current_pos()
        if frame_tick:
            self._tiles_pump(now, playing)
            self._stage_overlay_visible(scr)
            self._subtitles_update(now)
            self._stage_transport_update(now, playing)
        self._reference_pump()
