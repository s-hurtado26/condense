"""Project ▸ Workshop Sections…: the agenda of each day (named sections with start and end, from the start of the
recording), and for each transcript of that day whether it follows the day as it is, shifted, with its own times, or
not at all. Saved in the project file (core/sections.py); the comment report draws them in its timelines."""
from condense.core import episodes as eplib
from condense.core import project as proj
from condense.core import sections as seclib
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.gui.theme import THEME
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
        st = SectionsWindow(self, Path(project))
        return st.win, st


class SectionsWindow(dict):
    """The window's state as a dict (what the tests read: "rows", "modes", "save", …), its parts as methods.
    A row of a section editor is (frame, name var, start var, end var)."""

    def __init__(self, app, project: Path):
        super().__init__()
        self.app, self.project = app, project
        T = THEME
        bg = self.bg = T["bg_panel"]
        data = self.data = seclib.load(project)
        level = self.level = data.get("level")
        rows = [r for r in proj.overview(project, cache=app._overview_cache(project)) if "error" not in r]
        days: List[str] = []
        self.by_day: Dict[str, List[Dict]] = {}
        for r in rows:
            day = dict(r.get("levels") or []).get(level, "") if level else ""
            if day not in days:
                days.append(day)
            self.by_day.setdefault(day, []).append(r)
        days.sort(key=proj.natural_key)
        self.days = days
        win = self.win = app._dialog("Workshop sections", bg=bg)
        self.update(win=win, data=data, day=tk.StringVar(value=days[0] if days else ""), rows=[], modes={}, shifts={},
                    previews={})
        app._label(win, "The agenda of a day — its sections, with times from the start of the recording — for all its "
                        "groups. A group whose recording started later or earlier is shifted; one that ran differently "
                        "gets its own times. Interview clips have none unless you say so. The comment "
                        "report draws them in its timelines.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=600,
                   justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        top = tk.Frame(win, bg=bg)
        top.pack(fill=tk.X, pady=(10, 6))
        app._label(top, level or "Day", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT, padx=(0, 8))
        for d in days:
            app._radio(top, d or "(all)", self["day"], d).pack(side=tk.LEFT, padx=(0, 6))
        btn_copy = app._tool(top, "Copy from… ▾", lambda: app._make_menu(self._copy_items()).popup_below(btn_copy))
        btn_copy.pack(side=tk.RIGHT)
        self.table = tk.Frame(win, bg=bg)
        self.table.pack(fill=tk.X)
        tools = tk.Frame(win, bg=bg)
        tools.pack(fill=tk.X, pady=(4, 10))
        app._tool(tools, "+ Section", lambda: self.add_row()).pack(side=tk.LEFT)
        app._label(tools, "times like 0:15:00 or 15:00", font="small", fg=T["fg_dim"], bg=bg).pack(side=tk.LEFT, padx=(10, 0))
        app._label(win, "Transcripts of this day", font="small", fg=T["fg_secondary"], bg=bg).pack(anchor="w")
        # Save and Close at the bottom, always in view (packed first: they keep their room however long the list is)
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0), before=self.table)
        self["msg"] = app._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        self["msg"].pack(side=tk.BOTTOM, anchor="w", pady=(8, 0), before=self.table)
        # the day's transcripts: its sessions, then — folded — the interview clips and others (no sections unless set)
        scroll = ScrollFrame(win, bg=bg)
        scroll.pack(fill=tk.BOTH, expand=True, pady=(2, 0))
        self.groups = scroll.inner
        self["scroll"] = scroll
        self["show_clips"] = False
        app.__dict__.setdefault("_extra_scrolls", []).append(scroll)  # (the mouse wheel)
        self["day"].trace_add("write", self.show_day)
        app._tool(bottom, "Save", self.save, primary=True).pack(side=tk.RIGHT)
        app._tool(bottom, "Close", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        self.update(save=self.save, add=self.add_row, own=self.own_dialog, copy_from=self.copy_from,
                    show_day=self.show_day, choose_color=self.choose_color, recolor=self.recolor)
        self.show_day()

    def _copy_items(self):
        return [(f"Copy from {d}", (lambda d=d: self.copy_from(d))) for d in self.days if d != self["day"].get()
                and self.data["days"].get(d)] or [("No other day has sections yet", lambda: None)]

    def _problems(self, problems: List[str], more: str = ""):
        self["msg"].config(text="Check the times of: " + ", ".join(problems) + more)

    # ----- a list of sections: name · start · end · × -----
    def section_editor(self, parent, items: List[Dict], store: List):
        for child in parent.winfo_children():
            child.destroy()
        store.clear()
        head = tk.Frame(parent, bg=self.bg)
        head.pack(fill=tk.X)
        for text, w in (("", 2), ("Section", 22), ("Start", 9), ("End", 9)):
            self.app._label(head, text, font="small", fg=THEME["fg_dim"], bg=self.bg, width=w,
                            anchor="w").pack(side=tk.LEFT, padx=(0, 4))
        for it in items:
            self.section_row(parent, store, it)

    def section_row(self, parent, store: List, it: Optional[Dict] = None):
        app, bg, T = self.app, self.bg, THEME
        it = it or {}
        fr = tk.Frame(parent, bg=bg)
        fr.pack(fill=tk.X, pady=1)
        name = tk.StringVar(value=it.get("name", ""))
        a = tk.StringVar(value=_fmt(it["start"]) if "start" in it else "")
        b = tk.StringVar(value=_fmt(it["end"]) if "end" in it else "")
        # the colour you chose for this section (kept with its name when saved); none yet: the next free one
        fr.condense_color = tk.StringVar(value=(self.data.get("colors") or {}).get(it.get("name", ""), ""))
        sw = tk.Label(fr, text="■", bg=bg, fg=T["fg_dim"], width=2, font=app.f["body"], cursor="hand2")
        sw.pack(side=tk.LEFT, padx=(0, 4))
        sw.bind("<Button-1>", lambda e, fr=fr: self.choose_color(fr, store))
        app._tip(sw, "Click to choose this section's colour")
        for var, w in ((name, 24), (a, 10), (b, 10)):
            e = tk.Entry(fr, textvariable=var, width=w, bg=T["bg_input"], fg=T["fg_primary"], insertbackground=T["fg_primary"],
                         relief=tk.FLAT, font=app.f["small"])
            e.pack(side=tk.LEFT, padx=(0, 4), ipady=2)
        entry = (fr, name, a, b)
        app._tool(fr, "×", lambda: (store.remove(entry), fr.destroy(), self.refresh_previews())).pack(side=tk.LEFT)
        for var in (name, a, b):
            var.trace_add("write", lambda *_: self.refresh_previews())
        name.trace_add("write", lambda *_: self.recolor(store))
        store.append(entry)
        self.recolor(store)
        return entry

    def choose_color(self, fr, store: List):
        """Ten colours to click, and Other… for any colour."""
        bg = self.bg
        pop = self.app._dialog("Colour", parent=self.win, bg=bg, pad=(8, 8))
        pop.resizable(False, False)
        grid = tk.Frame(pop, bg=bg)
        grid.pack()

        def pick(color):
            if color:
                fr.condense_color.set(color)
                self.recolor(store)
                self.refresh_previews()
            pop.destroy()

        for k, color in enumerate(seclib.PALETTE):
            b = tk.Label(grid, text="", bg=color, width=3, height=1, cursor="hand2", relief=tk.FLAT, bd=0)
            b.grid(row=k // 5, column=k % 5, padx=3, pady=3)
            b.bind("<Button-1>", lambda e, c=color: pick(c))

        def other():
            from tkinter import colorchooser
            got = colorchooser.askcolor(color=fr.condense_color.get() or None, parent=pop, title="Section colour")
            pick(got[1] if got and got[1] else None)
        self.app._tool(pop, "Other…", other).pack(fill=tk.X, pady=(6, 0))
        pop.bind("<Escape>", lambda e: pop.destroy())
        try:
            pop.geometry(f"+{fr.winfo_rootx()}+{fr.winfo_rooty() + fr.winfo_height()}")
        except tk.TclError:
            pass
        self["color_pop"] = (pop, pick)
        return pop, pick

    def row_colors(self, store: List) -> Dict[str, str]:
        """What each row's name will be shown in: its chosen colour, else the one its name has, else the next free
        one (looked up, never handed out — so it doesn't change as you type)."""
        known = dict(self.data.get("colors") or {})
        for fr, n, _a, _b in store:
            if n.get().strip() and fr.condense_color.get():
                known[n.get().strip()] = fr.condense_color.get()
        return seclib.peek_colors({"colors": known}, [n.get().strip() for _fr, n, _a, _b in store])

    def recolor(self, store: List):
        colors = self.row_colors(store)
        for fr, n, _a, _b in store:
            nm = n.get().strip()
            chosen = fr.condense_color.get()
            try:
                fr.winfo_children()[0].config(fg=chosen or colors.get(nm, THEME["fg_dim"]) if nm or chosen else THEME["fg_dim"])
            except (tk.TclError, IndexError):  # (the row is being closed)
                pass

    def keep_colors(self, store: List):
        """The colours chosen in these rows, kept with their names."""
        for fr, n, _a, _b in store:
            if n.get().strip() and fr.condense_color.get():
                self.data.setdefault("colors", {})[n.get().strip()] = fr.condense_color.get()

    def read(self, store: List) -> Tuple[List[Dict], List[str]]:
        self.keep_colors(store)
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

    # ----- the day -----
    def add_row(self):
        prev = self.read(self["rows"])[0]
        start = prev[-1]["end"] if prev else 0.0
        e = self.section_row(self.table, self["rows"], {"start": start, "end": start + 900})
        e[1].set("")
        self.refresh_previews()

    def keep_day(self) -> List[str]:
        items, problems = self.read(self["rows"])
        d = self.get("shown_day")
        if d is not None:
            self.data["days"][d] = items
        return problems

    def copy_from(self, d: str):
        self.section_editor(self.table, self.data["days"].get(d) or [], self["rows"])
        self.refresh_previews()

    def show_day(self, *_a):
        problems = self.keep_day()
        if problems:
            self._problems(problems)
        day = self["day"].get()
        self["shown_day"] = None
        self.section_editor(self.table, self.data["days"].get(day) or [], self["rows"])
        self["shown_day"] = day
        self.transcript_rows(day)
        self.refresh_previews()

    # ----- the day's transcripts: as the day, shifted, own times, or none -----
    def transcript_rows(self, day: str):
        groups, project = self.groups, self.project
        for child in groups.winfo_children():
            child.destroy()
        for k in ("modes", "shifts", "previews"):
            self[k].clear()
        ordered = sorted(self.by_day.get(day, []), key=lambda r: proj.natural_key(" ".join(
            [str(v) for _n, v in r.get("levels") or []] + [str(r.get("name", ""))])))
        main, clips = [], []
        for r in ordered:  # an interview clip (or other) without sections: folded away until asked for
            cur = seclib.setting_for(project, Path(r["path"]), self.data, r.get("role") or "session")
            (clips if cur.get("mode") == "none" and (r.get("role") or "session") != "session" else main).append(r)
        for r in main:
            self.transcript_row(r)
        self["clip_rows"] = clips
        if clips:
            tog = self.app._label(groups, "", font="small", fg=THEME["fg_secondary"], bg=self.bg, cursor="hand2", anchor="w")
            tog.pack(fill=tk.X, pady=(6, 2))
            arrow = "▾" if self["show_clips"] else "▸"
            tog.config(text=f"{arrow} {len(clips)} interview clip{'s' if len(clips) != 1 else ''} and other "
                            f"transcripts (no sections)")

            def toggle(_e=None):
                self["show_clips"] = not self["show_clips"]
                self.transcript_rows(day)
            tog.bind("<Button-1>", toggle)
            self["toggle_clips"] = toggle
            if self["show_clips"]:
                for r in clips:
                    self.transcript_row(r)
        self.fit_list()

    def fit_list(self):
        """As tall as its rows, up to LIST_MAX_H; beyond that it scrolls."""
        try:
            self.groups.update_idletasks()
            h = int(self.groups.winfo_reqheight())
            sc = self["scroll"]
            sc.canvas.configure(height=max(20, min(h, LIST_MAX_H)))
            if h > LIST_MAX_H:  # a scrollbar only when there is something to scroll
                if not sc.vsb.winfo_ismapped():
                    sc.vsb.pack(side=tk.RIGHT, fill=tk.Y, before=sc.canvas)
            else:
                sc.vsb.pack_forget()
                sc.canvas.yview_moveto(0)
        except tk.TclError:  # (closed meanwhile)
            pass

    def transcript_row(self, r: Dict):
        app, bg, T = self.app, self.bg, THEME
        key = seclib.key_of(self.project, Path(r["path"]))
        cur = seclib.setting_for(self.project, Path(r["path"]), self.data, r.get("role") or "session")
        fr = tk.Frame(self.groups, bg=bg)
        fr.pack(fill=tk.X, pady=1)
        lv = [v for _n, v in r.get("levels") or [] if _n != self.level]
        app._label(fr, " · ".join(lv + [str(r.get("name", ""))]), font="small", bg=bg, width=30, anchor="w").pack(side=tk.LEFT)
        mode = tk.StringVar(value=MODE_LABELS.get(cur.get("mode", "day"), "as the day"))
        cb = ttk.Combobox(fr, textvariable=mode, values=list(MODE_LABELS.values()), state="readonly", width=12,
                          font=app.f["small"])
        cb.pack(side=tk.LEFT, padx=(0, 6))
        shift = tk.StringVar(value=_fmt_shift(cur.get("shift", 0.0)))
        ent = tk.Entry(fr, textvariable=shift, width=7, bg=T["bg_input"], fg=T["fg_primary"], relief=tk.FLAT,
                       insertbackground=T["fg_primary"], font=app.f["small"])
        own_btn = app._tool(fr, "Times…", lambda: self.own_dialog(key, r))
        cv = tk.Canvas(fr, width=220, height=10, bg=bg, highlightthickness=0, bd=0)
        cv.pack(side=tk.RIGHT, padx=(6, 0))
        self["modes"][key] = mode
        self["shifts"][key] = shift
        self["previews"][key] = (cv, r)

        def show_parts(*_a):
            m = LABEL_MODES.get(mode.get(), "day")
            ent.pack_forget()
            own_btn.pack_forget()
            if m == "shift":
                ent.pack(side=tk.LEFT)
            elif m == "own":
                own_btn.pack(side=tk.LEFT)
            self.store_setting(key)
            self.refresh_previews()
        mode.trace_add("write", show_parts)
        shift.trace_add("write", lambda *_a: (self.store_setting(key), self.refresh_previews()))
        show_parts()

    def store_setting(self, key: str):
        m = LABEL_MODES.get(self["modes"][key].get(), "day")
        cur = dict(self.data["transcripts"].get(key) or {})
        cur["mode"] = m
        if m == "shift":
            v = parse_shift(self["shifts"][key].get())
            cur["shift"] = v if v is not None else cur.get("shift", 0.0)
        self.data["transcripts"][key] = cur

    def own_dialog(self, key: str, r: Dict):
        app, bg, data = self.app, self.bg, self.data
        sub = app._dialog(f"Sections of {r.get('name', '')}", parent=self.win, bg=bg, pad=(14, 12))
        cur = data["transcripts"].get(key) or {}
        if not cur.get("own"):  # start from the day's
            self.keep_day()
            cur["own"] = list(data["days"].get(self["day"].get()) or [])
        box = tk.Frame(sub, bg=bg)
        box.pack(fill=tk.X)
        store: List = []
        self.section_editor(box, cur.get("own") or [], store)
        row = tk.Frame(sub, bg=bg)
        row.pack(fill=tk.X, pady=(6, 0))

        def ok():
            items, problems = self.read(store)
            if problems:
                self._problems(problems)
                return
            cur.update(mode="own", own=items)
            data["transcripts"][key] = cur
            sub.destroy()
            self.refresh_previews()
        app._tool(row, "+ Section", lambda: self.section_row(box, store, {"start": 0.0, "end": 900.0})).pack(side=tk.LEFT)
        app._tool(row, "OK", ok, primary=True).pack(side=tk.RIGHT)
        app._tool(row, "Cancel", sub.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        self["own_win"] = (sub, store, ok)
        return sub, store, ok

    def refresh_previews(self):
        if self.get("shown_day") is not None:
            items, _p = self.read(self["rows"])
            self.data["days"][self["shown_day"]] = items
        for key, (cv, r) in self["previews"].items():
            try:
                secs = seclib.for_transcript(self.project, Path(r["path"]), self.data, role=r.get("role") or "session")
            except Exception:  # noqa: BLE001  (a transcript that can't be read: no preview, the rest still shown)
                secs = []
            cv.delete("all")
            length = max([float(r.get("length_s") or 0.0)] + [s["end"] for s in secs] + [1.0])
            cv.create_rectangle(0, 2, 220, 9, fill=THEME["bg_soft"], width=0)
            for s in secs:
                cv.create_rectangle(220 * s["start"] / length, 2, 220 * s["end"] / length, 9, fill=s["color"], width=0)

    def save(self) -> bool:
        data = self.data
        for key in list(self["modes"]):  # each transcript's choice as shown (also where no trace told us)
            self.store_setting(key)
        problems = self.keep_day()
        if problems:
            self._problems(problems, " (a name, and an end after the start)")
            return False
        for d, items in data["days"].items():
            for it in items:
                seclib.color_for(data, it["name"])
        seclib.save(self.project, data)
        n = sum(len(v) for v in data["days"].values())
        self["msg"].config(text=f"Saved: {n} section(s) on {sum(1 for v in data['days'].values() if v)} day(s).")
        self.app.lbl_status.config(text="Workshop sections saved. The comment report draws them in its timelines.")
        return True
