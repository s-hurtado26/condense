"""The project's recordings, always in view (beside Tasks): cards by day (or by group) — a card per group (day), its
session, interviews and other recordings, transcribed or not, with each transcript's progress and episodes. Double-click
opens a transcript; a recording without one has a Transcribe button, and right-click can compress any video."""
import queue as _queue
import threading

from condense.core import project as proj
from condense.gui._common import *  # noqa: F401,F403

ROLE_TITLES = (("session", "Sessions"), ("interview", "Interviews"), ("other", "Other recordings"))


class ProjectPanelMixin:
    """The study as cards: under each day (or, switched, each group) a card per group (or day), its session first, then
    its interviews — each with its length and how far it is checked, or a Transcribe button. Click selects (⌘/Ctrl and ⇧
    for several), double-click opens, right-click for the rest. A day's (group's) heading folds its cards away."""
    PP_OPEN = "#60a5fa"     # the strip beside the transcript that is open
    PP_SELECTED = "#2b3348"

    def _build_project_panel(self, panel):
        T = THEME
        top = tk.Frame(panel, bg=T["bg_panel"])
        top.pack(fill=tk.X)
        self.lbl_pp_name = self._label(top, "", font="title", bg=T["bg_panel"])
        self.lbl_pp_name.pack(side=tk.LEFT)
        btn = self._tool(top, "↻", lambda: self._refresh_project_panel(), tip="Look through the study's folders again")
        btn.configure(width=3)
        btn.pack(side=tk.RIGHT)
        self._tool(top, "Overview…", self._project_button, tip="All recordings with their speakers, codings and episodes").pack(side=tk.RIGHT, padx=(0, 4))
        info = tk.Frame(panel, bg=T["bg_panel"])
        info.pack(fill=tk.X, pady=(4, 0))
        self.lbl_pp_info = self._label(info, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"], anchor="w")
        self.lbl_pp_info.pack(side=tk.LEFT, fill=tk.X, expand=True)
        # by day (default) or by group: the first two folder levels, the other way round
        self.pp_arrange = tk.Frame(info, bg=T["bg_panel"])
        self.pp_arrange_btns = []
        for k in range(2):
            b = ttk.Button(self.pp_arrange, text="", style=rounded.style_for(self.pp_arrange, "Seg"), command=lambda k=k: self._pp_set_arrange(k))
            self._no_focus(b)
            b.pack(side=tk.LEFT)
            self.pp_arrange_btns.append(b)
        self.pp_bar = tk.Canvas(panel, height=3, bg=T["bg_panel"], highlightthickness=0, bd=0)
        self.pp_bar.pack(fill=tk.X, pady=(6, 8))
        self.pp_bar.bind("<Configure>", lambda e: self._pp_draw_bar())
        self._pp_progress = (0.0, 0.0)
        self.pp_none = tk.Frame(panel, bg=T["bg_panel"])
        self._wrapping_label(self.pp_none, "No project open. A project shows all recordings of a study here — transcribed or "
                                           "not — by day and group.", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]
                             ).pack(fill=tk.X)
        row = tk.Frame(self.pp_none, bg=T["bg_panel"])
        row.pack(fill=tk.X, pady=6)
        self._tool(row, "New Project…", self._new_project_dialog, primary=True).pack(side=tk.LEFT)
        self._tool(row, "Open Project…", self._open_project_dialog).pack(side=tk.LEFT, padx=(6, 0))
        frame = ScrollFrame(panel, bg=T["bg_panel"])
        self.pp_frame = frame
        self.pp_scroll = frame
        self.pp_tree = frame  # (the panel is built: other parts check for it)
        self.pp_items: Dict[str, Dict] = {}
        self._pp_rows: Dict[str, Dict] = {}
        self._pp_sel: List[str] = []
        self._pp_anchor: Optional[str] = None
        self._pp_bodies: Dict[str, tk.Frame] = {}
        self._pp_state = {"stop": threading.Event()}
        self._refresh_project_panel()

    # ----- filling -----
    def _refresh_project_panel(self, background: bool = True):
        if self.__dict__.get("pp_tree") is None:
            return None
        project = self._project_dir()
        self._pp_state["stop"].set()
        if project is None:
            self.lbl_pp_name.config(text="")
            self.lbl_pp_info.config(text="")
            self.pp_arrange.pack_forget()
            self.pp_frame.pack_forget()
            self.pp_none.pack(fill=tk.X)
            return None
        self.pp_none.pack_forget()
        self.pp_frame.pack(fill=tk.BOTH, expand=True)
        self.lbl_pp_name.config(text=proj.project_name(project))
        stop = self._pp_state["stop"] = threading.Event()
        if not background:
            items = proj.inventory(project, stop=stop, cache=self._overview_cache(project))
            self._pp_show(project, items)
            return items
        self.lbl_pp_info.config(text="Looking through the study's folders…")
        results: "_queue.Queue" = _queue.Queue()
        threading.Thread(target=lambda: results.put(proj.inventory(project, stop=stop, cache=self._overview_cache(project))), daemon=True).start()

        def poll():
            if stop.is_set():
                return
            try:
                items = results.get_nowait()
            except _queue.Empty:
                self.after(150, poll)
                return
            self._pp_show(project, items)
        self.after(150, poll)
        return None

    def _pp_status(self, it: Dict) -> Tuple[str, str]:
        row = it.get("row")
        if row is None:
            media = str(it["media"]) if it.get("media") else None
            busy = any(media in t["inputs"] for t in self.jobs if t["status"] in ("Pending", "Running")) if media else False
            return ("in Tasks", "queued") if busy else ("not transcribed", "todo")
        if "error" in row:
            return ("⚠ unreadable", "todo")
        pct = row["checked_pct"]
        return (f"✓ {pct}% checked" if pct >= 100 else f"{pct}% checked", "done" if pct >= 100 else "")

    @staticmethod
    def _pp_pretty(name: str) -> str:
        """"Day 1 2026-03-12" → "Day 1 · 2026-03-12": the date set apart from the day."""
        return re.sub(r"^(.*?\d)\s+(\d{4}[-.]\d{2}[-.]\d{2})$", r"\1 · \2", name)

    def _pp_arrangement(self) -> int:
        return 1 if int(self.settings.get("pp_arrange", 0) or 0) == 1 else 0

    def _pp_set_arrange(self, k: int):
        self.settings["pp_arrange"] = k
        project = self._project_dir()
        if project is not None and self.__dict__.get("_pp_last_items") is not None:
            self._pp_show(project, self._pp_last_items)

    def _pp_folded(self) -> List[str]:
        folded = self.settings.get("pp_folded")
        if not isinstance(folded, list):
            folded = self.settings["pp_folded"] = []
        return folded

    def _pp_show(self, project: Path, items: List[Dict]):
        T = THEME
        self._pp_last_items = items
        inner = self.pp_frame.inner
        for w in inner.winfo_children():
            w.destroy()
        self.pp_items, self._pp_rows, self._pp_bodies = {}, {}, {}
        self._pp_sel = []
        order = {"session": 0, "interview": 1, "other": 2}
        # the folder levels, and which two can be swapped (Day ▸ Group  or  Group ▸ Day)
        names = next((([n for n, _ in it["levels"]]) for it in items if len(it["levels"]) >= 2), None)
        arrange = self._pp_arrangement() if names else 0
        if names:
            for k, b in enumerate(self.pp_arrange_btns):
                b.configure(text=names[k] if k < len(names) else "",
                            style=rounded.style_for(self.pp_arrange, "SegOn" if k == arrange else "Seg"))
            self.pp_arrange.pack(side=tk.RIGHT)
        else:
            self.pp_arrange.pack_forget()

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
            card = " · ".join(self._pp_pretty(n) for _, n in lv[1:])
            headings.setdefault(head, {}).setdefault(card, []).append((k, it))
        folded = self._pp_folded()
        for head, cards in headings.items():
            below = [it for c in cards.values() for _, it in c]
            n_rec = sum(1 for it in below if it.get("media"))
            n_tr = sum(1 for it in below if it.get("row"))
            fold_key = f"{arrange}:{head}"
            hrow = tk.Frame(inner, bg=T["bg_panel"], cursor="hand2")
            hrow.pack(fill=tk.X, pady=(8, 4))
            arrow = self._label(hrow, "▸" if fold_key in folded else "▾", font="small", fg=T["fg_dim"], bg=T["bg_panel"], width=2)
            arrow.pack(side=tk.LEFT)
            title = self._label(hrow, self._pp_pretty(head), font="body_bold", bg=T["bg_panel"], anchor="w")
            title.pack(side=tk.LEFT)
            count = self._label(hrow, f"{n_tr} of {n_rec} transcribed" if n_rec else f"{n_tr} transcript(s)", font="small",
                                fg=T["fg_dim"], bg=T["bg_panel"])
            count.pack(side=tk.RIGHT)
            body = tk.Frame(inner, bg=T["bg_panel"])
            self._pp_bodies[fold_key] = body
            # folded: one line saying what is inside
            summary = self._label(inner, "   " + " · ".join(c or "Recordings" for c in cards), font="small", fg=T["fg_dim"],
                                  bg=T["bg_panel"], anchor="w")
            body.condense_summary = summary
            body.condense_arrow = arrow
            body.condense_head = hrow
            for w in (hrow, arrow, title, count):
                w.bind("<Button-1>", lambda e, fk=fold_key: self._pp_toggle_fold(fk))
            if fold_key in folded:
                summary.pack(fill=tk.X)
            else:
                body.pack(fill=tk.X)
            for card_name, rows in cards.items():
                card = tk.Frame(body, bg=T["bg_card"], padx=8, pady=6)
                card.pack(fill=tk.X, pady=(0, 6))
                if card_name:
                    ct = tk.Frame(card, bg=T["bg_card"])
                    ct.pack(fill=tk.X, pady=(0, 2))
                    self._label(ct, card_name, font="small_bold", fg=T["fg_secondary"], anchor="w").pack(side=tk.LEFT)
                    c_rec = sum(1 for _, it in rows if it.get("media"))
                    c_tr = sum(1 for _, it in rows if it.get("row"))
                    if c_rec:
                        self._label(ct, f"{c_tr}/{c_rec}", font="small", fg=T["fg_dim"]).pack(side=tk.RIGHT)
                for k, it in rows:
                    self._pp_add_row(card, f"I:{k}", it)
                    for j, ep in enumerate((it.get("row") or {}).get("episodes") or []):
                        self._pp_add_row(card, f"E:{k}:{j}", dict(it, episode=ep))
        n_rec = sum(1 for it in items if it.get("media"))
        rows = [it["row"] for it in items if it.get("row") and "error" not in it["row"]]
        n_tr = len(rows)
        checked = (sum(r.get("checked_pct", 0) for r in rows) / n_tr) if n_tr else 0.0
        self._pp_progress = (n_tr / n_rec if n_rec else 0.0, checked / 100.0 * (n_tr / n_rec if n_rec else 0.0))
        self.lbl_pp_info.config(text=f"{n_tr} of {n_rec} transcribed" + (f" · {checked:.0f}% checked" if n_tr else ""))
        self._pp_draw_bar()
        self._pp_mark_open()
        self._pp_measure_lengths()

    def _pp_draw_bar(self):
        """The study's progress under its name: transcribed (dim green), checked (green)."""
        cv = self.__dict__.get("pp_bar")
        if cv is None:
            return
        cv.delete("all")
        try:
            w = int(cv.winfo_width())
        except Exception:
            return
        tr, ck = self._pp_progress
        cv.create_rectangle(0, 0, w, 3, fill=THEME["bg_soft"], width=0)
        cv.create_rectangle(0, 0, int(w * tr), 3, fill="#1f5d47", width=0)
        cv.create_rectangle(0, 0, int(w * ck), 3, fill=THEME["ok"], width=0)

    def _pp_toggle_fold(self, fold_key: str):
        """A heading folds its cards into one line (or opens them again); remembered."""
        folded = self._pp_folded()
        body = self._pp_bodies.get(fold_key)
        if body is None:
            return
        if fold_key in folded:
            folded.remove(fold_key)
            body.condense_summary.pack_forget()
            body.pack(fill=tk.X, after=body.condense_head)
            body.condense_arrow.configure(text="▾")
        else:
            folded.append(fold_key)
            body.pack_forget()
            body.condense_summary.pack(fill=tk.X, after=body.condense_head)
            body.condense_arrow.configure(text="▸")

    def _pp_add_row(self, card, iid: str, it: Dict):
        """One recording (or, under it, one of its episodes) in a card."""
        T = THEME
        ep = it.get("episode")
        row = tk.Frame(card, bg=T["bg_card"], cursor="hand2")
        row.pack(fill=tk.X)
        strip = tk.Frame(row, bg=T["bg_card"], width=3)
        strip.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 6))
        widgets = [row]
        if ep is not None:
            name = self._label(row, f"    ▸ {ep['type']} {ep.get('label') or ''}".rstrip(), font="small", fg=T["fg_secondary"], anchor="w")
            name.pack(side=tk.LEFT, fill=tk.X, expand=True)
            length = self._label(row, f"{short_ts(ep['end'] - ep['start'])[:-2]}  at {short_ts(ep['start'])[:-2]}", font="small", fg=T["fg_dim"])
            length.pack(side=tk.RIGHT, pady=1)
            widgets += [name, length]
            chip = None
        else:
            kind = {"session": "S", "interview": "I"}.get(it["role"], "·")
            k = self._label(row, kind, font="small", fg=T["fg_dim"], width=2, anchor="w")
            k.pack(side=tk.LEFT)
            label = it["media"].name if it.get("media") else f"{it['row'].get('name', it['transcript'].name)} (recording not found)"
            status, tag = self._pp_status(it)
            name = self._label(row, label, font="body", fg=T["fg_primary"] if it.get("row") else T["fg_secondary"], anchor="w")
            name.pack(side=tk.LEFT, fill=tk.X, expand=True)
            chip = self._pp_chip(row, iid, it)
            chip.pack(side=tk.RIGHT, pady=2)
            dur = self._pp_durations.get(it["media"]) if it.get("media") else None
            length = self._label(row, short_ts(dur)[:-2] if dur else ("…" if it.get("media") else ""), font="small", fg=T["fg_dim"])
            length.pack(side=tk.RIGHT, padx=(0, 8))
            widgets += [k, name, length]
            if not isinstance(chip, ttk.Button):
                widgets.append(chip)
        self.pp_items[iid] = it
        self._pp_rows[iid] = {"row": row, "strip": strip, "widgets": widgets, "length": length, "chip": chip, "card": card}
        for w in widgets:
            w.bind("<Button-1>", lambda e, i=iid: self._pp_click(i, e))
            w.bind("<Double-Button-1>", lambda e, i=iid: (self._pp_select([i]), self._pp_activate()))
            for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
                w.bind(seq, lambda e, i=iid: self._pp_menu(e, i))

    def _pp_chip(self, row, iid: str, it: Dict):
        """How far a recording is: "27% checked", "✓ checked", "in Tasks" — or, not transcribed yet, a Transcribe button."""
        T = THEME
        status, tag = self._pp_status(it)
        if tag == "todo" and it.get("media") and it.get("row") is None:
            return self._tool(row, "Transcribe", lambda i=iid: self._pp_quick_transcribe(i), tip="Add it to Tasks with the current Settings")
        if tag == "queued":
            bg, fg = "#3d2f12", T["warn"]
        elif tag == "done":
            bg, fg, status = "#0f3b2e", "#34d399", "✓ checked"
        elif it.get("row") and "error" not in it["row"] and it["row"].get("checked_pct", 0) > 0:
            bg, fg = "#0f3b2e", "#34d399"
        elif status.startswith("⚠"):
            bg, fg = "#3b1717", T["err"]
        else:
            bg, fg = T["bg_soft"], T["fg_secondary"]
        return tk.Label(row, text=status, font=self.f["small"], bg=bg, fg=fg, padx=7, pady=1)

    @property
    def _pp_durations(self) -> "proj.DurationCache":
        cache = self.__dict__.get("_pp_duration_cache")
        if cache is None:
            cache = self.__dict__["_pp_duration_cache"] = proj.DurationCache(APP_SUPPORT_DIR / "cache" / "durations.json")
        return cache

    def _pp_measure_lengths(self):
        """Lengths not measured yet are filled in afterwards, in the background (ffprobe, once per file)."""
        todo = [(iid, it["media"]) for iid, it in self.pp_items.items()
                if iid.startswith("I:") and it.get("media") and self._pp_durations.get(it["media"]) is None]
        if not todo:
            return
        stop = self._pp_state["stop"]
        results: "_queue.Queue" = _queue.Queue()

        def work():
            for iid, path in todo:
                if stop.is_set():
                    break
                results.put((iid, self._pp_durations.measure(path)))
            self._pp_durations.save()
            results.put(None)

        def poll():
            while True:
                try:
                    item = results.get_nowait()
                except _queue.Empty:
                    if not stop.is_set():
                        self.after(200, poll)
                    return
                if item is None:
                    return
                iid, dur = item
                r = self._pp_rows.get(iid)
                if not stop.is_set() and r is not None:
                    try:
                        r["length"].configure(text=short_ts(dur)[:-2] if dur else "?")
                    except tk.TclError:
                        pass
        threading.Thread(target=work, daemon=True).start()
        self.after(200, poll)

    def _pp_is_open(self, it: Dict) -> bool:
        doc = self.active_doc
        return (doc is not None and it.get("transcript") is not None and not it.get("episode")
                and Path(it["transcript"]).resolve() == Path(doc.path).resolve())

    def _pp_mark_open(self):
        """The open transcript: a blue strip beside its row."""
        for iid, r in self.__dict__.get("_pp_rows", {}).items():
            self._pp_paint_row(iid)

    def _pp_paint_row(self, iid: str):
        r = self._pp_rows.get(iid)
        it = self.pp_items.get(iid)
        if r is None or it is None:
            return
        T = THEME
        bg = self.PP_SELECTED if iid in self._pp_sel else T["bg_card"]
        try:
            for w in r["widgets"]:
                if w is not r["chip"]:
                    w.configure(bg=bg)
            r["strip"].configure(bg=self.PP_OPEN if self._pp_is_open(it) else bg)
        except tk.TclError:
            pass

    def _pp_update_doc(self, doc):
        """After an edit: the open transcript's progress, without searching the folders again."""
        for iid, it in self.pp_items.items():
            if iid.startswith("I:") and it.get("transcript") is not None and Path(it["transcript"]).resolve() == Path(doc.path).resolve():
                pct = round(doc.checked_fraction() * 100)
                if it.get("row"):
                    if it["row"].get("checked_pct") == pct:
                        continue
                    it["row"]["checked_pct"] = pct
                r = self._pp_rows.get(iid)
                if r is None:
                    continue
                old = r["chip"]
                chip = self._pp_chip(r["row"], iid, it)
                try:
                    chip.pack(side=tk.RIGHT, pady=2, before=old)
                    old.destroy()
                except tk.TclError:
                    continue
                r["widgets"] = [w for w in r["widgets"] if w is not old] + ([chip] if not isinstance(chip, ttk.Button) else [])
                r["chip"] = chip
                for seq, fn in (("<Button-1>", lambda e, i=iid: self._pp_click(i, e)),
                                ("<Double-Button-1>", lambda e, i=iid: (self._pp_select([i]), self._pp_activate()))):
                    chip.bind(seq, fn)
                self._pp_paint_row(iid)

    # ----- selecting -----
    def _pp_click(self, iid: str, event=None):
        """Click: this one; ⌘/Ctrl-click: add or take away; ⇧-click: everything from the last one clicked."""
        state = int(getattr(event, "state", 0) or 0)
        order = list(self._pp_rows)
        if state & 0x0001 and self._pp_anchor in order:  # Shift
            a, b = order.index(self._pp_anchor), order.index(iid)
            self._pp_select(order[min(a, b): max(a, b) + 1], anchor=False)
        elif state & (0x0008 if IS_MAC else 0x0004):  # ⌘ on the Mac, Ctrl elsewhere (not Num Lock, not Alt)
            sel = list(self._pp_sel)
            sel.remove(iid) if iid in sel else sel.append(iid)
            self._pp_select(sel)
        else:
            self._pp_select([iid])
        return "break"

    def _pp_select(self, iids: List[str], anchor: bool = True):
        before = set(self._pp_sel)
        self._pp_sel = [i for i in iids if i in self._pp_rows]
        if anchor and self._pp_sel:
            self._pp_anchor = self._pp_sel[-1]
        for iid in before | set(self._pp_sel):
            self._pp_paint_row(iid)

    # ----- acting -----
    def _pp_selected(self) -> List[Dict]:
        return [self.pp_items[i] for i in self._pp_sel if i in self.pp_items]

    def _pp_activate(self, item: Optional[Dict] = None):
        sel = [item] if item else self._pp_selected()
        if not sel:
            return None
        it = sel[0]
        if it.get("row") and "error" not in it["row"]:
            self._open_at(it["transcript"])
            ep = it.get("episode")
            idx = self.active_doc.episode_segments(ep) if ep is not None and self.active_doc is not None else []
            if idx:
                self._open_at(it["transcript"], idx[0])
            return "opened"
        media = [s["media"] for s in sel if s.get("media") and not s.get("row")]
        if media:
            return self._pp_transcribe(media)
        return None

    def _pp_transcribe(self, media: List[Path]):
        if not messagebox.askyesno("Transcribe", f"Add {len(media)} recording(s) to Tasks, with the current Settings?\n\n"
                                   + "\n".join(f"• {m.name}" for m in media[:8]) + ("\n…" if len(media) > 8 else "")
                                   + "\n\nThe results are saved next to each recording, so they appear here when done.", parent=self):
            return None
        self._enqueue_video_paths([str(m) for m in media])
        self.left_tabs.select(self.tab_tasks)
        self._refresh_project_panel()
        return "queued"

    def _pp_quick_transcribe(self, iid: str):
        """The Transcribe button: into Tasks at once (no question), and the project stays in view."""
        it = self.pp_items.get(iid)
        if it is None or not it.get("media"):
            return None
        n = len(self.jobs)
        self._enqueue_video_paths([str(it["media"])])
        if len(self.jobs) == n:
            return None
        self.lbl_status.config(text=kbd(f"{it['media'].name} is in Tasks — ▶ Run Pending Tasks (⌘R) starts it."))
        self._refresh_project_panel()
        return "queued"

    def _pp_compress(self, items: List[Dict]):
        """A smaller copy of the video (HandBrake, with the current Settings), nothing else: next to the recording's
        transcript if it has one (the editor then plays the copy), else where a new task would put it."""
        items = [it for it in items if it.get("media") and not it.get("episode")]
        if not items:
            return None
        if not messagebox.askyesno("Compress video", f"Make a compressed copy of {len(items)} video(s), with the current Settings?\n\n"
                                   + "\n".join(f"• {it['media'].name}" for it in items[:8]) + ("\n…" if len(items) > 8 else "")
                                   + "\n\nThe originals stay as they are; nothing is transcribed again.", parent=self):
            return None
        queued = {p for t in self.jobs if t["status"] in ("Pending", "Running") for p in t["inputs"]}
        tasks = []
        for it in items:
            media = str(it["media"])
            if media in queued:
                continue
            task = self._new_task([media])
            task["steps"] = {"compress": True, "audio": False, "whisper": False}
            if it.get("transcript") is not None:
                task["output_dir"] = str(Path(it["transcript"]).parent)
                task["output_auto"] = False
            tasks.append(task)
        self._add_tasks(tasks, select=False)
        if tasks:
            self.lbl_status.config(text=kbd(f"{len(tasks)} video(s) to compress are in Tasks — ▶ Run Pending Tasks (⌘R) starts them."))
            self._refresh_project_panel()
        return "queued" if tasks else None

    def _pp_menu(self, event, iid: Optional[str] = None):
        if iid is not None and iid not in self._pp_sel:
            self._pp_select([iid])
        sel = self._pp_selected()
        m = PopupMenu(self)
        first = sel[0] if sel else None
        if first and first.get("row"):
            m.add_command(label="Open Transcript", command=lambda: self._pp_activate(first))
            if first["role"] == "session":
                m.add_command(label="Find Interview Clips in This Session…",
                              command=lambda: (self._pp_activate(first), self._link_clips_dialog()))
        done = [s["transcript"] for s in sel if s.get("row") and "error" not in s["row"] and not s.get("episode")]
        if done:
            m.add_command(label=f"Mark All Checked (100 %){'' if len(done) == 1 else f' — {len(done)} transcripts'}",
                          command=lambda: self._mark_transcripts_checked(done, True))
            m.add_command(label="Mark All Not Checked", command=lambda: self._mark_transcripts_checked(done, False))
            m.add_command(label=f"Video with Subtitles…{'' if len(done) == 1 else f' — {len(done)} transcripts'}",
                          command=lambda: self._subtitles_dialog(done))
            m.add_command(label=f"Copy for MAXQDA (H.264)…{'' if len(done) == 1 else f' — {len(done)} transcripts'}",
                          command=lambda: self._maxqda_copy_dialog(done))
        todo = [s["media"] for s in sel if s.get("media") and not s.get("row")]
        if todo:
            m.add_command(label=f"Transcribe {len(todo)} Recording(s)…", command=lambda: self._pp_transcribe(todo))
        videos = [s for s in sel if s.get("media") and not s.get("episode")]
        if videos:
            m.add_command(label="Compress Video…" if len(videos) == 1 else f"Compress {len(videos)} Videos…",
                          command=lambda: self._pp_compress(videos))
        if first:
            target = first.get("media") or first.get("transcript")
            m.add_command(label="Show in Folder", command=lambda: self._open_externally(Path(target).parent))
        group = None
        if first and (first.get("media") or first.get("transcript")):
            project = self._project_dir()
            group = proj.group_key(project, first.get("media") or first.get("transcript")) if project else None
        m.add_separator()
        if group:
            m.add_command(label=f"Speakers of {group}…", command=lambda: self._project_speakers_dialog(group=group))
        m.add_command(label="Refresh", command=lambda: self._refresh_project_panel())
        m.add_command(label="Project Settings…", command=lambda: self._project_settings_dialog(on_saved=self._refresh_project_panel))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return m
