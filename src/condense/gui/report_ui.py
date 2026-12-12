"""Export ▾ ▸ Report…: one dialog for every report of what you wrote and coded —

- which transcripts: this one, or the project's ticked by Day, Group, Type (the shared picker);
- what goes in: comments, coding memos, the codings of chosen codes, pictures, episodes;
- how it is laid out: one entry each (Word), by code — a code report (Word), the codes workbook (spreadsheet), in
  blocks of a few minutes (spreadsheet), or the overview of days, sections and episodes (spreadsheet) — each with its
  own few options under it;
- the screenshots of each entry: 1–3 frames, from every video of the session side by side, the photos placed in its
  stretch, a filmstrip across a long one, and the timeline around it (sections, episodes, codes, pictures).

The Word layouts are written by core/comment_report.py, the blocks by core/commentary.py, the workbook by
core/retrieval.py, the overview by core/timeline_export.py. Every file is chosen with the one save dialog
(file_dialogs.py).
"""
from condense.core import commentary as cm
from condense.core import project as proj
from condense.core import sections as seclib
from condense.core import timeline_export as tx
from pathlib import Path
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import ttk
from condense.gui.theme import THEME
from condense.gui.widgets import FlowFrame, ScrollFrame

LAYOUTS = (("entries", "One entry each (Word)"), ("code", "By code — a code report (Word)"),
           ("workbook", "Codes workbook — every coded passage, counts per transcript, Group, Day …, co-occurrence (spreadsheet)"),
           ("blocks", "In blocks of a few minutes (spreadsheet)"), ("overview", "Overview: days, sections, episodes (spreadsheet)"))
KINDS = (("comment", "comments"), ("memo", "coding memos"), ("coding", "codings of the codes ticked below"),
         ("picture", "pictures"), ("episode", "episodes"))
FILMSTRIP = ((0, "no filmstrip"), (4, "4"), (6, "6"), (8, "8 small frames across a long entry"))
SLOT_NAMES = {60: "1 min", 120: "2 min", 300: "5 min", 600: "10 min", 900: "15 min"}


class ReportMixin:
    def _report_dialog(self, preset: Optional[Dict] = None):
        """preset (from Coded passages): {"layout", "codes", "scope", "filters": {level: {value: bool}}, "only": (rows
        → the rows shown there, a description)} — the dialog opened as it was chosen there."""
        doc = self.active_doc
        project = self._cd_project()
        if doc is None and project is None:
            self.lbl_status.config(text="Open a transcript (or a project) first.")
            return None
        T = THEME
        bg = T["bg_panel"]
        win = self._dialog("Report", bg=bg)
        st: Dict = {"win": win, "doc": doc, "project": project, "cb": self._cd_codebook(),
                    "repl": self._comment_report_pseudonyms(project), "only": None}
        outer = ScrollFrame(win, bg=bg, height=560)
        outer.pack(fill=tk.BOTH, expand=True)
        box = outer.inner
        self._label(box, "What you wrote and coded, with screenshots: as a Word document to read and share, or as a "
                         "spreadsheet to sort.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=600,
                    justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        st.update(self._transcript_picker(box, bg, order_key="report_order"))
        self._report_build_contents(box, bg, st)
        st["layout"] = tk.StringVar(value=self.settings.get("report_layout") or "entries")
        self._label(box, "Laid out", font="small", bg=bg).pack(anchor="w", pady=(10, 0))
        for key, label in LAYOUTS:
            self._radio(box, label, st["layout"], key).pack(anchor="w")
        self._report_layout_options(box, bg, st, project)
        self._report_build_screenshots(box, bg, st)
        if preset:
            self._report_apply_preset(box, bg, st, preset)
        st["progress"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["progress"].pack(anchor="w", pady=(8, 0))
        brow = tk.Frame(win, bg=bg)
        brow.pack(fill=tk.X, pady=(8, 0))
        go = lambda target=None, wait=False, open_after=True: self._report_go(st, target, wait, open_after)
        self._tool(brow, "Write the report…", lambda: go(), primary=True).pack(side=tk.RIGHT)
        self._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=6)
        st["go"], st["chosen_codes"] = go, lambda: self._report_chosen_codes(st)
        self._report_win = st
        return st

    def _report_build_contents(self, box, bg: str, st: Dict):
        """With: comments, memos, codings (of the codes ticked under it), pictures (and their files), episodes."""
        s, cb = self.settings, st["cb"]
        inc = s.get("report_include") or ["comment"]
        st["include"] = {}
        self._label(box, "With", font="small", bg=bg).pack(anchor="w", pady=(10, 0))
        line = tk.Frame(box, bg=bg)
        line.pack(fill=tk.X)
        for key, label in KINDS:
            v = tk.BooleanVar(value=key in inc)
            st["include"][key] = v
            self._check(line, label, v, bg=bg, font="small").pack(side=tk.LEFT, padx=(0, 10))
        st["picture_files"] = tk.BooleanVar(value=bool(s.get("report_picture_files", False)))
        self._check(box, "Word: the pictures also full size, in a folder beside the report", st["picture_files"], bg=bg,
                    font="small").pack(anchor="w", padx=(22, 0))
        st["codes"] = {}
        st["subcodes"] = tk.BooleanVar(value=bool(s.get("report_subcodes", True)))
        if cb is not None and cb.codes:
            cbox = tk.Frame(box, bg=bg)
            cbox.pack(fill=tk.X, padx=(22, 0), pady=(2, 0))
            saved = set(s.get("report_codes") or [])
            for depth, c in cb.ordered():
                v = tk.BooleanVar(value=c["id"] in saved)
                st["codes"][c["id"]] = v
                self._check(cbox, ("    " * depth) + c["name"], v, bg=bg, font="small").pack(anchor="w")
            self._check(cbox, "with their subcodes", st["subcodes"], bg=bg, font="small").pack(anchor="w", pady=(2, 0))

    def _report_build_screenshots(self, box, bg: str, st: Dict):
        """Screenshots (Word): how many frames, from which videos, photos, the timeline, a filmstrip; the transcript of
        the stretch; pseudonyms; a spreadsheet beside it."""
        from condense.gui.comment_report_ui import FRAME_CHOICES, PASSAGE_CHOICES
        s, doc, repl = self.settings, st["doc"], st["repl"]
        self._label(box, "Screenshots (Word)", font="small", bg=bg).pack(anchor="w", pady=(10, 0))
        st["frames"] = tk.IntVar(value=int(s.get("comment_report_frames", 2)))
        frow = tk.Frame(box, bg=bg)
        frow.pack(fill=tk.X)
        for n, label in FRAME_CHOICES:
            self._radio(frow, label, st["frames"], n).pack(side=tk.LEFT, padx=(0, 8))
        st["all_videos"] = tk.BooleanVar(value=bool(s.get("report_all_videos", False)))
        st["photos"] = tk.BooleanVar(value=bool(s.get("report_photos", True)))
        st["context"] = tk.BooleanVar(value=bool(s.get("report_context", True)))
        n_extra = len(doc.videos()) if doc is not None else 0
        self._check(box, "from every video of the session, side by side (the room, an iPad, a phone …)"
                    + (f" — this transcript has {n_extra + 1}" if n_extra else ""), st["all_videos"], bg=bg,
                    font="small").pack(anchor="w")
        self._check(box, "the photos and pictures placed in each entry's stretch", st["photos"], bg=bg, font="small").pack(anchor="w")
        self._check(box, "the timeline around each entry: sections, episodes, codes, pictures", st["context"], bg=bg,
                    font="small").pack(anchor="w")
        st["filmstrip"] = tk.IntVar(value=int(s.get("report_filmstrip", 0)))
        frow2 = tk.Frame(box, bg=bg)
        frow2.pack(fill=tk.X)
        self._label(frow2, "Filmstrip", font="small", bg=bg).pack(side=tk.LEFT, padx=(0, 6))
        for n, label in FILMSTRIP:
            self._radio(frow2, label, st["filmstrip"], n).pack(side=tk.LEFT, padx=(0, 6))
        st["passage"] = tk.StringVar(value=s.get("comment_report_passage") or "short")
        prow = tk.Frame(box, bg=bg)
        prow.pack(fill=tk.X, pady=(8, 0))
        self._label(prow, "Transcript of the stretch", font="small", bg=bg).pack(side=tk.LEFT)
        for key, label in PASSAGE_CHOICES:
            self._radio(prow, label, st["passage"], key).pack(side=tk.LEFT, padx=(8, 0))
        st["pseudo"] = tk.BooleanVar(value=bool(repl) and bool(s.get("comment_report_pseudonyms", True)))
        cb_pseudo = self._check(box, f"With pseudonyms ({len(repl)} set in Project ▸ Names)" if repl
                                else "With pseudonyms (none set yet: Project ▸ Names)", st["pseudo"], bg=bg, font="small")
        cb_pseudo.pack(anchor="w", pady=(8, 0))
        if not repl:
            cb_pseudo.configure(state=tk.DISABLED)
        st["sheet"] = tk.BooleanVar(value=bool(s.get("comment_report_sheet", True)))
        self._check(box, "Also a spreadsheet with the same entries, beside the Word file", st["sheet"], bg=bg,
                    font="small").pack(anchor="w")

    def _report_apply_preset(self, box, bg: str, st: Dict, preset: Dict):
        """Opened from Coded passages: its layout, codes, transcripts and filters (and only the passages shown there)."""
        if preset.get("layout"):
            st["layout"].set(preset["layout"])
        if preset.get("codes") is not None:
            for cid, v in st["codes"].items():
                v.set(cid in set(preset["codes"]))
            st["subcodes"].set(False)  # (the codes as chosen there, subcodes included if they were)
        if preset.get("scope"):
            st["scope"].set(preset["scope"])
        for level, vals in (preset.get("filters") or {}).items():
            for val, on in vals.items():
                if val in st["filters"].get(level, {}):
                    st["filters"][level][val].set(on)
        if preset.get("only"):
            st["only_var"] = tk.BooleanVar(value=True)
            st["only"] = preset["only"][0]
            self._check(box, f"Only the passages shown in Coded passages ({preset['only'][1]})", st["only_var"], bg=bg,
                        font="small").pack(anchor="w", pady=(8, 0))

    def _report_chosen_codes(self, st: Dict) -> List[str]:
        cb = st["cb"]
        ids = [cid for cid, v in st["codes"].items() if v.get()]
        if st["subcodes"].get() and cb is not None:
            kids = {c["id"]: c.get("parent") for c in cb.codes}
            more = set(ids)
            changed = True
            while changed:
                changed = False
                for cid, parent in kids.items():
                    if parent in more and cid not in more:
                        more.add(cid)
                        changed = True
            ids = [c["id"] for _d, c in cb.ordered() if c["id"] in more]
        return ids

    def _report_remember(self, st: Dict, include, layout: str):
        s = self.settings
        s.update(report_include=list(include), report_layout=layout, report_codes=[c for c, v in st["codes"].items() if v.get()],
                 report_subcodes=st["subcodes"].get(), report_all_videos=st["all_videos"].get(),
                 report_photos=st["photos"].get(), report_context=st["context"].get(),
                 report_filmstrip=st["filmstrip"].get(), comment_report_frames=st["frames"].get(),
                 comment_report_passage=st["passage"].get(), comment_report_sheet=st["sheet"].get(),
                 comment_report_pseudonyms=st["pseudo"].get(), report_order=st["order"].get(),
                 report_picture_files=bool(st["picture_files"].get()), commentary_minutes=int(st["minutes"].get() or 5),
                 commentary_per_sheet=bool(st["per_sheet"].get()), timeline_slot=int(st["slot"].get()),
                 timeline_comments=bool(st["comment_rows"].get()))

    def _report_go(self, st: Dict, target: Optional[Path] = None, wait: bool = False, open_after: bool = True):
        """Write the report as chosen: checks first (something ticked, codes for codings, transcripts), then the save
        window, then the layout's writer."""
        doc, project, repl, win = st["doc"], st["project"], st["repl"], st["win"]
        layout = st["layout"].get()
        include = [k for k, v in st["include"].items() if v.get()]
        codes = self._report_chosen_codes(st)
        if layout in ("code", "workbook") and "coding" not in include:
            include.append("coding")
        if layout == "overview":
            self._report_remember(st, include, layout)
            return self._report_write_overview(st, target, open_after)
        if not include:
            st["progress"].config(text="Tick at least one of comments, memos, codings, pictures, episodes.")
            return None
        if "coding" in include and not codes:
            st["progress"].config(text="Tick the codes whose codings go in (under “codings of the codes ticked”).")
            return None
        sessions = st["chosen"]()
        if not sessions:
            st["progress"].config(text="No transcript is ticked.")
            return None
        self._report_remember(st, include, layout)
        scope = st["scope"].get()
        base = (doc.base_name if scope == "doc" and doc is not None else (project.name if project else "report"))
        folder = (Path(doc.path).parent if scope == "doc" and doc is not None else project) or Path.home()
        pseudo = st["pseudo"].get() and bool(repl)
        if layout == "workbook":
            return self._report_write_workbook(st, sessions, codes, base, folder, pseudo, target)
        if layout == "blocks":
            kinds = [k for k in include if k in ("comment", "memo")]
            if not kinds:
                st["progress"].config(text="The blocks have comments and coding memos: tick one of them.")
                return None
            minutes = int(st["minutes"].get() or 5)
            if target is None:
                xlsx = cm.can_write_xlsx()
                target = self._ask_save_file("Report in blocks (spreadsheet)", str(folder),
                                             f"{base}_commentary_{minutes}min.{'xlsx' if xlsx else 'csv'}",
                                             ".xlsx" if xlsx else ".csv",
                                             ([("Excel", "*.xlsx")] if xlsx else []) + [("CSV", "*.csv")], parent=st["win"])
                if not target:
                    return None
            target = Path(target)
            return self._commentary_export(sessions, target, minutes, kinds,
                                           bool(st["frames"].get()) and target.suffix.lower() == ".xlsx",
                                           bool(st["per_sheet"].get()) and len(sessions) > 1,
                                           st.get("attributes") or [], label=st["progress"], wait=wait,
                                           open_after=open_after)
        if target is None:
            suffix = "_codes" if layout == "code" else "_report"
            target = self._ask_save_file("Report (Word)", str(folder), f"{base}{suffix}.docx", ".docx",
                                         [("Word", "*.docx")], parent=st["win"])
            if not target:
                return None
        target = Path(target)
        images_dir = (target.with_name(target.stem + "_images")
                      if st["picture_files"].get() and "picture" in include else None)
        sheet = target.with_suffix(".xlsx" if cm.can_write_xlsx() else ".csv") if st["sheet"].get() else None
        shots = {"frames": st["frames"].get(), "all_videos": st["all_videos"].get(), "photos": st["photos"].get(),
                 "filmstrip": st["filmstrip"].get(), "context": st["context"].get()}
        title = ("Codes" if layout == "code" else "Report") + (f" — {base}" if base else "")
        return self._comment_report_export(sessions, target, tuple(include), st["frames"].get(), st["passage"].get(),
                                           repl if pseudo else {}, st["levels"] if st["order"].get() == "project"
                                           else list(reversed(st["levels"])), sheet, st.get("attributes") or [], title,
                                           label=st["progress"], wait=wait, open_after=open_after, shots=shots,
                                           codes=codes, group_by="code" if layout == "code" else "transcript",
                                           images_dir=images_dir)

    def _report_write_workbook(self, st: Dict, sessions, codes, base, folder, pseudo, target):
        cb, project, repl, win = st["cb"], st["project"], st["repl"], st["win"]
        from condense.core import retrieval as rt
        if not cm.can_write_xlsx():
            st["progress"].config(text="The codes workbook needs openpyxl (pip install openpyxl).")
            return None
        if target is None:
            target = self._ask_save_file("Codes workbook (spreadsheet)", str(folder), f"{base}_codes.xlsx", ".xlsx",
                                         [("Excel", "*.xlsx")], parent=st["win"])
            if not target:
                return None
        st["progress"].config(text="Reading the transcripts…")
        rows = rt.collect(sessions, project, self.__dict__.setdefault("_retrieval_cache", rt.RowsCache()))
        rows = rt.filter_rows(rows, codes)
        if st["only"] is not None and st["only_var"].get():
            rows = st["only"](rows)
        path = rt.write_workbook(Path(target), rows, cb, codes, st["levels"], repl if pseudo else {})
        st["progress"].config(text=f"Wrote {path.name}: {len(rows)} coded passage(s) in {len({r['path'] for r in rows})} "
                                   f"transcript(s), their counts, co-occurrence and the codebook.")
        return {"path": path, "rows": len(rows)}

    def _report_write_overview(self, st: Dict, target, open_after: bool):
        project, win = st["project"], st["win"]
        if project is None:
            st["progress"].config(text="The overview is of a project: open or start one first.")
            return None
        ov = self._report_overview_choices(st, project)
        if not ov["days"]:
            st["progress"].config(text="Tick at least one day.")
            return None
        if target is None:
            target = self._ask_save_file("Overview: days, sections, episodes (spreadsheet)", str(project),
                                         f"{project.name}_timeline.xlsx", ".xlsx",
                                         [("Excel", "*.xlsx"), ("CSV", "*.csv")], parent=st["win"])
            if not target:
                return None
        target = Path(target)
        slot = int(st["slot"].get())
        st["progress"].config(text="Writing…")
        try:
            grid = tx.build(project, ov["rows"], slot_s=slot, episode_types=ov["types"],
                            comments=bool(st["comment_rows"].get()), days=ov["days"], groups=ov["groups"])
            if target.suffix.lower() != ".csv" and not cm.can_write_xlsx():
                target = target.with_suffix(".csv")
            tx.write(grid, target, title=f"{project.name} — timeline")
        except Exception as exc:  # noqa: BLE001  (e.g. the file is open in Excel)
            st["progress"].config(text=f"Could not write it: {exc}")
            return None
        text = (f"Overview: {len(ov['days'])} day(s), {grid['slots']} columns of {SLOT_NAMES.get(slot, slot)} "
                f"→ {target.name}")
        st["progress"].config(text=text)
        self.lbl_status.config(text=text)
        if open_after:
            self._open_externally(target)
        return grid

    def _report_layout_options(self, box, bg: str, st: Dict, project) -> None:
        """The few options of the spreadsheet layouts, shown under the layouts while one of them is chosen: the blocks'
        length and a sheet per transcript; the overview's column length, comment rows and kinds of episode (its days and
        groups are the project's ticked above)."""
        T = THEME
        s = self.settings
        st["minutes"] = tk.StringVar(value=str(int(s.get("commentary_minutes", 5))))
        st["per_sheet"] = tk.BooleanVar(value=bool(s.get("commentary_per_sheet", False)))
        st["slot"] = tk.IntVar(value=int(s.get("timeline_slot", 300)))
        st["comment_rows"] = tk.BooleanVar(value=bool(s.get("timeline_comments", False)))
        st["types"] = {}
        holder = tk.Frame(box, bg=bg)
        holder.pack(fill=tk.X, padx=(22, 0))
        blocks = tk.Frame(holder, bg=bg)
        row = tk.Frame(blocks, bg=bg)
        row.pack(fill=tk.X, pady=(2, 0))
        self._label(row, "Blocks of", font="small", bg=bg).pack(side=tk.LEFT)
        ttk.Combobox(row, textvariable=st["minutes"], values=[str(m) for m in cm.BLOCK_MINUTES], width=4, state="readonly",
                     font=self.f["small"]).pack(side=tk.LEFT, padx=6)
        self._label(row, "minutes", font="small", bg=bg).pack(side=tk.LEFT)
        self._check(blocks, "Several transcripts: also a sheet for each", st["per_sheet"], bg=bg,
                    font="small").pack(anchor="w")
        overview = tk.Frame(holder, bg=bg)
        self._label(overview, "The project's days ticked above: a row for each with its workshop sections, then a row per "
                              "group with its episodes. Excel keeps the colours; CSV has the same text without them.",
                    font="small", fg=T["fg_secondary"], bg=bg, wraplength=540, justify=tk.LEFT,
                    anchor="w").pack(fill=tk.X, pady=(2, 0))
        srow = tk.Frame(overview, bg=bg)
        srow.pack(fill=tk.X, pady=(2, 0))
        self._label(srow, "A column", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT, padx=(0, 6))
        for sec, name in SLOT_NAMES.items():
            self._radio(srow, name, st["slot"], sec).pack(side=tk.LEFT, padx=(0, 8))
        types = list(proj.project_settings(project).get("episode_types") or []) if project is not None else []
        if types:
            trow = tk.Frame(overview, bg=bg)
            trow.pack(fill=tk.X, pady=(2, 0))
            self._label(trow, "Episodes", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT, anchor="n",
                                                                                         padx=(0, 6))
            flow = FlowFrame(trow, padx=6, pady=2, bg=bg)
            flow.pack(side=tk.LEFT, fill=tk.X, expand=True)
            for t in types:
                st["types"][t] = tk.BooleanVar(value=True)
                flow.add(self._check(flow, t, st["types"][t], bg=bg, font="small"))
        self._check(overview, "A row under each group with how many comments each column has", st["comment_rows"],
                    bg=bg, font="small").pack(anchor="w")

        def show(*_a):
            layout = st["layout"].get()
            for key, frame in (("blocks", blocks), ("overview", overview)):
                if layout == key:
                    frame.pack(fill=tk.X, pady=(2, 4))
                else:
                    frame.pack_forget()
        st["layout_options"] = {"blocks": blocks, "overview": overview}
        st["layout"].trace_add("write", show)
        show()

    def _report_overview_choices(self, st: Dict, project) -> Dict:
        """The overview's rows, days, groups and kinds of episode: the project's days and groups as ticked in the
        transcript boxes (a day with sections but no transcript yet is in, unless a box says otherwise)."""
        project = Path(project)
        rows = [r for r in proj.overview(project, cache=self._overview_cache(project)) if "error" not in r]
        levels = proj.project_settings(project)["levels"]
        data = seclib.load(project)
        day_level = data.get("level") or seclib.agenda_level(levels)
        group_level = next((n for n in reversed(levels) if n != day_level), "")
        filters = st.get("filters") or {}

        def ticked(level: str, value: str) -> bool:
            var = filters.get(level, {}).get(value)
            return True if var is None else bool(var.get())

        days = sorted({str(dict(r.get("levels") or []).get(day_level, "")) for r in rows} | set(data.get("days") or {}),
                      key=proj.natural_key)
        groups = (sorted({str(dict(r.get("levels") or []).get(group_level, "")) for r in rows} | set(proj.groups_in(project)),
                         key=proj.natural_key) if group_level else [])
        return {"rows": rows, "days": [d for d in days if d and ticked(day_level, d)],
                "groups": [g for g in groups if g and ticked(group_level, g)] if groups else None,
                "types": [t for t, v in st["types"].items() if v.get()] if st["types"] else None}
