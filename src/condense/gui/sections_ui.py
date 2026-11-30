"""Project ▸ Workshop Sections…: the agenda of each day (named sections with start and end, from the start of the
recording), and for each transcript of that day whether it follows the day as it is, shifted, with its own times, or
not at all. Saved in the project file (core/sections.py); the comment report draws them in its timelines."""
from condense.core import episodes as eplib
from condense.core import project as proj
from condense.core import sections as seclib
from condense.gui._common import *  # noqa: F401,F403
from condense.gui.widgets import ScrollFrame

LIST_MAX_H = 300  # px: the transcripts' list scrolls beyond this (Save stays in view)

MODE_LABELS = {"day": "as the day", "shift": "shifted", "own": "own times", "none": "no sections"}
LABEL_MODES = {v: k for k, v in MODE_LABELS.items()}


def _fmt(t: float) -> str:
    s = int(round(float(t)))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _fmt_shift(t: float) -> str:
    s = int(round(float(t)))
    sign = "-" if s < 0 else "+"
    s = abs(s)
    return f"{sign}{s // 60}:{s % 60:02d}" if s < 3600 else f"{sign}{_fmt(s)}"


def parse_shift(text: str) -> Optional[float]:
    text = str(text).strip()
    sign = -1.0 if text.startswith("-") or text.startswith("−") else 1.0
    t = eplib.parse_time(text.lstrip("+-− "))
    return None if t is None else sign * t


class SectionsMixin:
    def _sections_dialog(self):
        project = self._project_dir() if hasattr(self, "_project_dir") else None
        if project is None:
            self.lbl_status.config(text="Workshop sections belong to a project: open or start one first.")
            return None
        project = Path(project)
        T = THEME
        bg = T["bg_panel"]
        data = seclib.load(project)
        level = data.get("level")
        rows = [r for r in proj.overview(project, cache=self._overview_cache(project)) if "error" not in r]
        days: List[str] = []
        by_day: Dict[str, List[Dict]] = {}
        for r in rows:
            day = dict(r.get("levels") or []).get(level, "") if level else ""
            if day not in days:
                days.append(day)
            by_day.setdefault(day, []).append(r)
        days.sort(key=proj.natural_key)
        win = tk.Toplevel(self)
        win.title("Workshop sections")
        win.configure(bg=bg, padx=16, pady=14)
        st: Dict = {"win": win, "data": data, "day": tk.StringVar(value=days[0] if days else ""), "rows": [],
                    "modes": {}, "shifts": {}, "previews": {}}
        self._label(win, "The agenda of a day — its sections, with times from the start of the recording — for all its "
                         "groups. A group whose recording started later or earlier is shifted; one that ran differently "
                         "gets its own times. Interview clips have none unless you say so. The comment "
                         "report draws them in its timelines.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=600,
                    justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        top = tk.Frame(win, bg=bg)
        top.pack(fill=tk.X, pady=(10, 6))
        self._label(top, level or "Day", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT, padx=(0, 8))
        for d in days:
            self._radio(top, d or "(all)", st["day"], d).pack(side=tk.LEFT, padx=(0, 6))
        copy_items = lambda: [(f"Copy from {d}", (lambda d=d: copy_from(d))) for d in days if d != st["day"].get()
                              and data["days"].get(d)] or [("No other day has sections yet", lambda: None)]
        btn_copy = self._tool(top, "Copy from… ▾", lambda: self._make_menu(copy_items()).tk_popup(
            btn_copy.winfo_rootx(), btn_copy.winfo_rooty() + btn_copy.winfo_height()))
        btn_copy.pack(side=tk.RIGHT)
        table = tk.Frame(win, bg=bg)
        table.pack(fill=tk.X)
        tools = tk.Frame(win, bg=bg)
        tools.pack(fill=tk.X, pady=(4, 10))
        self._tool(tools, "+ Section", lambda: add_row()).pack(side=tk.LEFT)
        self._label(tools, "times like 0:15:00 or 15:00", font="small", fg=T["fg_dim"], bg=bg).pack(side=tk.LEFT, padx=(10, 0))
        self._label(win, "Transcripts of this day", font="small", fg=T["fg_secondary"], bg=bg).pack(anchor="w")
        # Save and Close at the bottom, always in view (packed first: they keep their room however long the list is)
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0), before=table)
        st["msg"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["msg"].pack(side=tk.BOTTOM, anchor="w", pady=(8, 0), before=table)
        # the day's transcripts: its sessions, then — folded — the interview clips and others (no sections unless set)
        scroll = ScrollFrame(win, bg=bg)
        scroll.pack(fill=tk.BOTH, expand=True, pady=(2, 0))
        groups = scroll.inner
        st["scroll"] = scroll
        st["show_clips"] = False
        self.__dict__.setdefault("_extra_scrolls", []).append(scroll)  # (the mouse wheel)

        def section_editor(parent, items: List[Dict], store: List):
            """Rows of name · start · end · ×, kept in store as (frame, name var, start var, end var)."""
            for child in parent.winfo_children():
                child.destroy()
            store.clear()
            head = tk.Frame(parent, bg=bg)
            head.pack(fill=tk.X)
            for text, w in (("", 2), ("Section", 22), ("Start", 9), ("End", 9)):
                self._label(head, text, font="small", fg=T["fg_dim"], bg=bg, width=w, anchor="w").pack(side=tk.LEFT, padx=(0, 4))
            for it in items:
                _row(parent, store, it)

        def _row(parent, store, it=None):
            it = it or {}
            fr = tk.Frame(parent, bg=bg)
            fr.pack(fill=tk.X, pady=1)
            name = tk.StringVar(value=it.get("name", ""))
            a = tk.StringVar(value=_fmt(it["start"]) if "start" in it else "")
            b = tk.StringVar(value=_fmt(it["end"]) if "end" in it else "")
            # the colour you chose for this section (kept with its name when saved); none yet: the next free one
            fr.condense_color = tk.StringVar(value=(data.get("colors") or {}).get(it.get("name", ""), ""))
            sw = tk.Label(fr, text="■", bg=bg, fg=T["fg_dim"], width=2, font=self.f["body"], cursor="hand2")
            sw.pack(side=tk.LEFT, padx=(0, 4))
            sw.bind("<Button-1>", lambda e, fr=fr: choose_color(fr, store))
            self._tip(sw, "Click to choose this section's colour")
            for var, w in ((name, 24), (a, 10), (b, 10)):
                e = tk.Entry(fr, textvariable=var, width=w, bg=T["bg_input"], fg=T["fg_primary"], insertbackground=T["fg_primary"],
                             relief=tk.FLAT, font=self.f["small"])
                e.pack(side=tk.LEFT, padx=(0, 4), ipady=2)
            entry = (fr, name, a, b)
            self._tool(fr, "×", lambda: (store.remove(entry), fr.destroy(), refresh_previews())).pack(side=tk.LEFT)
            for var in (name, a, b):
                var.trace_add("write", lambda *_: refresh_previews())
            name.trace_add("write", lambda *_: recolor(store))
            store.append(entry)
            recolor(store)
            return entry

        def choose_color(fr, store):
            """Ten colours to click, and Other… for any colour."""
            pop = tk.Toplevel(win)
            pop.title("Colour")
            pop.configure(bg=bg, padx=8, pady=8)
            pop.resizable(False, False)
            grid = tk.Frame(pop, bg=bg)
            grid.pack()

            def pick(color):
                if color:
                    fr.condense_color.set(color)
                    recolor(store)
                    refresh_previews()
                pop.destroy()

            for k, color in enumerate(seclib.PALETTE):
                b = tk.Label(grid, text="", bg=color, width=3, height=1, cursor="hand2", relief=tk.FLAT, bd=0)
                b.grid(row=k // 5, column=k % 5, padx=3, pady=3)
                b.bind("<Button-1>", lambda e, c=color: pick(c))

            def other():
                from tkinter import colorchooser
                got = colorchooser.askcolor(color=fr.condense_color.get() or None, parent=pop, title="Section colour")
                pick(got[1] if got and got[1] else None)
            self._tool(pop, "Other…", other).pack(fill=tk.X, pady=(6, 0))
            pop.bind("<Escape>", lambda e: pop.destroy())
            try:
                pop.geometry(f"+{fr.winfo_rootx()}+{fr.winfo_rooty() + fr.winfo_height()}")
            except Exception:  # noqa: BLE001
                pass
            st["color_pop"] = (pop, pick)
            return pop, pick

        def row_colors(store) -> Dict[str, str]:
            """What each row's name will be shown in: its chosen colour, else the one its name has, else the next free
            one (looked up, never handed out — so it doesn't change as you type)."""
            known = dict(data.get("colors") or {})
            for fr, n, _a, _b in store:
                if n.get().strip() and fr.condense_color.get():
                    known[n.get().strip()] = fr.condense_color.get()
            return seclib.peek_colors({"colors": known}, [n.get().strip() for _fr, n, _a, _b in store])

        def recolor(store):
            colors = row_colors(store)
            for fr, n, _a, _b in store:
                nm = n.get().strip()
                try:
                    fr.winfo_children()[0].config(fg=fr.condense_color.get() or colors.get(nm, T["fg_dim"]) if nm or fr.condense_color.get() else T["fg_dim"])
                except Exception:  # noqa: BLE001
                    pass

        def keep_colors(store):
            """The colours chosen in these rows, kept with their names."""
            for fr, n, _a, _b in store:
                if n.get().strip() and fr.condense_color.get():
                    data.setdefault("colors", {})[n.get().strip()] = fr.condense_color.get()

        def read(store) -> Tuple[List[Dict], List[str]]:
            keep_colors(store)
            items, problems = [], []
            for _fr, name, a, b in store:
                n, ta, tb = name.get().strip(), eplib.parse_time(a.get()), eplib.parse_time(b.get())
                if not n and not a.get().strip() and not b.get().strip():
                    continue
                if not n or ta is None or tb is None or tb <= ta:
                    problems.append(n or "(a section without a name)")
                    continue
                items.append({"name": n, "start": ta, "end": tb})
            return seclib.normalized(items), problems

        def add_row():
            prev = read(st["rows"])[0]
            start = prev[-1]["end"] if prev else 0.0
            e = _row(table, st["rows"], {"start": start, "end": start + 900})
            e[1].set("")
            refresh_previews()

        def keep_day():
            items, problems = read(st["rows"])
            d = st.get("shown_day")
            if d is not None:
                data["days"][d] = items
            return problems

        def copy_from(d):
            section_editor(table, data["days"].get(d) or [], st["rows"])
            refresh_previews()

        def transcript_rows(day):
            for child in groups.winfo_children():
                child.destroy()
            st["modes"].clear()
            st["shifts"].clear()
            st["previews"].clear()
            ordered = sorted(by_day.get(day, []), key=lambda r: proj.natural_key(" ".join(
                [str(v) for _n, v in r.get("levels") or []] + [str(r.get("name", ""))])))
            main, clips = [], []
            for r in ordered:  # an interview clip (or other) without sections: folded away until asked for
                cur = seclib.setting_for(project, Path(r["path"]), data, r.get("role") or "session")
                (clips if cur.get("mode") == "none" and (r.get("role") or "session") != "session" else main).append(r)
            for r in main:
                transcript_row(r)
            st["clip_rows"] = clips
            if clips:
                tog = self._label(groups, "", font="small", fg=T["fg_secondary"], bg=bg, cursor="hand2", anchor="w")
                tog.pack(fill=tk.X, pady=(6, 2))

                def show_toggle():
                    arrow = "▾" if st["show_clips"] else "▸"
                    tog.config(text=f"{arrow} {len(clips)} interview clip{'s' if len(clips) != 1 else ''} and other "
                                    f"transcripts (no sections)")

                def toggle(_e=None):
                    st["show_clips"] = not st["show_clips"]
                    transcript_rows(day)
                tog.bind("<Button-1>", toggle)
                st["toggle_clips"] = toggle
                show_toggle()
                if st["show_clips"]:
                    for r in clips:
                        transcript_row(r)
            fit_list()

        def fit_list():
            """As tall as its rows, up to LIST_MAX_H; beyond that it scrolls."""
            try:
                groups.update_idletasks()
                h = int(groups.winfo_reqheight())
                sc = st["scroll"]
                sc.canvas.configure(height=max(20, min(h, LIST_MAX_H)))
                if h > LIST_MAX_H:  # a scrollbar only when there is something to scroll
                    if not sc.vsb.winfo_ismapped():
                        sc.vsb.pack(side=tk.RIGHT, fill=tk.Y, before=sc.canvas)
                else:
                    sc.vsb.pack_forget()
                    sc.canvas.yview_moveto(0)
            except Exception:  # noqa: BLE001
                pass

        def transcript_row(r):
            key = seclib.key_of(project, Path(r["path"]))
            role = r.get("role") or "session"
            cur = seclib.setting_for(project, Path(r["path"]), data, role)
            fr = tk.Frame(groups, bg=bg)
            fr.pack(fill=tk.X, pady=1)
            lv = [v for _n, v in r.get("levels") or [] if _n != level]
            self._label(fr, " · ".join(lv + [str(r.get("name", ""))]), font="small", bg=bg, width=30, anchor="w").pack(side=tk.LEFT)
            mode = tk.StringVar(value=MODE_LABELS.get(cur.get("mode", "day"), "as the day"))
            cb = ttk.Combobox(fr, textvariable=mode, values=list(MODE_LABELS.values()), state="readonly", width=12,
                              font=self.f["small"])
            cb.pack(side=tk.LEFT, padx=(0, 6))
            shift = tk.StringVar(value=_fmt_shift(cur.get("shift", 0.0)))
            ent = tk.Entry(fr, textvariable=shift, width=7, bg=T["bg_input"], fg=T["fg_primary"], relief=tk.FLAT,
                           insertbackground=T["fg_primary"], font=self.f["small"])
            own_btn = self._tool(fr, "Times…", lambda key=key, r=r: own_dialog(key, r))
            cv = tk.Canvas(fr, width=220, height=10, bg=bg, highlightthickness=0, bd=0)
            cv.pack(side=tk.RIGHT, padx=(6, 0))
            st["modes"][key] = mode
            st["shifts"][key] = shift
            st["previews"][key] = (cv, r)

            def show_parts(*_a, mode=mode, ent=ent, own_btn=own_btn, key=key):
                m = LABEL_MODES.get(mode.get(), "day")
                ent.pack_forget()
                own_btn.pack_forget()
                if m == "shift":
                    ent.pack(side=tk.LEFT)
                elif m == "own":
                    own_btn.pack(side=tk.LEFT)
                store_setting(key)
                refresh_previews()
            mode.trace_add("write", show_parts)
            shift.trace_add("write", lambda *_a, key=key: (store_setting(key), refresh_previews()))
            show_parts()

        def store_setting(key):
            m = LABEL_MODES.get(st["modes"][key].get(), "day")
            cur = dict(data["transcripts"].get(key) or {})
            cur["mode"] = m
            if m == "shift":
                v = parse_shift(st["shifts"][key].get())
                cur["shift"] = v if v is not None else cur.get("shift", 0.0)
            data["transcripts"][key] = cur

        def own_dialog(key, r):
            sub = tk.Toplevel(win)
            sub.title(f"Sections of {r.get('name', '')}")
            sub.configure(bg=bg, padx=14, pady=12)
            cur = data["transcripts"].get(key) or {}
            if not cur.get("own"):  # start from the day's
                keep_day()
                cur["own"] = list(data["days"].get(st["day"].get()) or [])
            box = tk.Frame(sub, bg=bg)
            box.pack(fill=tk.X)
            store: List = []
            section_editor(box, cur.get("own") or [], store)
            row = tk.Frame(sub, bg=bg)
            row.pack(fill=tk.X, pady=(6, 0))

            def ok():
                items, problems = read(store)
                if problems:
                    st["msg"].config(text="Check the times of: " + ", ".join(problems))
                    return
                cur.update(mode="own", own=items)
                data["transcripts"][key] = cur
                sub.destroy()
                refresh_previews()
            self._tool(row, "+ Section", lambda: _row(box, store, {"start": 0.0, "end": 900.0})).pack(side=tk.LEFT)
            self._tool(row, "OK", ok, primary=True).pack(side=tk.RIGHT)
            self._tool(row, "Cancel", sub.destroy).pack(side=tk.RIGHT, padx=(0, 6))
            st["own_win"] = (sub, store, ok)
            return sub, store, ok

        def refresh_previews():
            if st.get("shown_day") is not None:
                items, _p = read(st["rows"])
                data["days"][st["shown_day"]] = items
            for key, (cv, r) in st["previews"].items():
                try:
                    secs = seclib.for_transcript(project, Path(r["path"]), data, role=r.get("role") or "session")
                except Exception:  # noqa: BLE001
                    secs = []
                cv.delete("all")
                length = max([float(r.get("length_s") or 0.0)] + [s["end"] for s in secs] + [1.0])
                cv.create_rectangle(0, 2, 220, 9, fill=T["bg_soft"], width=0)
                for s in secs:
                    cv.create_rectangle(220 * s["start"] / length, 2, 220 * s["end"] / length, 9, fill=s["color"], width=0)

        def show_day(*_a):
            problems = keep_day()
            if problems:
                st["msg"].config(text="Check the times of: " + ", ".join(problems))
            day = st["day"].get()
            st["shown_day"] = None
            section_editor(table, data["days"].get(day) or [], st["rows"])
            st["shown_day"] = day
            transcript_rows(day)
            refresh_previews()
        st["day"].trace_add("write", show_day)

        def save():
            for key in list(st["modes"]):  # each transcript's choice as shown (also where no trace told us)
                store_setting(key)
            problems = keep_day()
            if problems:
                st["msg"].config(text="Check the times of: " + ", ".join(problems) + " (a name, and an end after the start)")
                return False
            for d, items in data["days"].items():
                for it in items:
                    seclib.color_for(data, it["name"])
            seclib.save(project, data)
            n = sum(len(v) for v in data["days"].values())
            st["msg"].config(text=f"Saved: {n} section(s) on {sum(1 for v in data['days'].values() if v)} day(s).")
            self.lbl_status.config(text="Workshop sections saved. The comment report draws them in its timelines.")
            return True

        self._tool(bottom, "Save", save, primary=True).pack(side=tk.RIGHT)
        self._tool(bottom, "Close", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        st.update(save=save, add=add_row, own=own_dialog, copy_from=copy_from, show_day=show_day, choose_color=choose_color,
                  recolor=recolor)
        show_day()
        win.bind("<Escape>", lambda e: win.destroy())
        return win, st
