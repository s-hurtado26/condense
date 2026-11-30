"""Project ▸ Workshop Sections…: the agenda of each day (named sections with start and end, from the start of the
recording), and for each transcript of that day whether it follows the day as it is, shifted, with its own times, or
not at all. Saved in the project file (core/sections.py); the comment report draws them in its timelines."""
from condense.core import episodes as eplib
from condense.core import project as proj
from condense.core import sections as seclib
from condense.gui._common import *  # noqa: F401,F403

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
        groups = tk.Frame(win, bg=bg)
        groups.pack(fill=tk.X, pady=(2, 0))
        st["msg"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["msg"].pack(anchor="w", pady=(8, 0))
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(fill=tk.X, pady=(8, 0))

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
            sw = tk.Label(fr, text="■", bg=bg, fg=seclib.peek_colors(data, [it["name"]])[it["name"]] if it.get("name") else T["fg_dim"],
                          width=2, font=self.f["small"])
            sw.pack(side=tk.LEFT, padx=(0, 4))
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
            return entry

        def recolor(store):
            """Each row's square in the colour its name has, or would get (in the order of the rows)."""
            names = [n.get().strip() for _fr, n, _a, _b in store]
            colors = seclib.peek_colors(data, names)
            for (fr, _n, _a, _b), nm in zip(store, names):
                try:
                    fr.winfo_children()[0].config(fg=colors.get(nm, T["fg_dim"]) if nm else T["fg_dim"])
                except Exception:  # noqa: BLE001
                    pass

        def read(store) -> Tuple[List[Dict], List[str]]:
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
            for r in sorted(by_day.get(day, []), key=lambda r: proj.natural_key(str(r.get("name", "")))):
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
        st.update(save=save, add=add_row, own=own_dialog, copy_from=copy_from, show_day=show_day)
        show_day()
        win.bind("<Escape>", lambda e: win.destroy())
        return win, st
