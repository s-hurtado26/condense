"""Export ▾ ▸ Timeline overview: the project's days, their workshop sections and each group's episodes on one sheet
(core/timeline_export.py) — which days and groups, which kinds of episode, how long a column is, comment counts."""
from condense.core import project as proj
from condense.core import sections as seclib
from condense.core import timeline_export as tx
from condense.gui._common import *  # noqa: F401,F403
from condense.gui.widgets import FlowFrame

SLOT_NAMES = {60: "1 min", 120: "2 min", 300: "5 min", 600: "10 min", 900: "15 min"}


class TimelineExportMixin:
    def _timeline_export_dialog(self):
        project = self._cd_project() if hasattr(self, "_cd_project") else self._project_dir()
        if project is None:
            self.lbl_status.config(text="The timeline overview is of a project: open or start one first.")
            return None
        project = Path(project)
        T = THEME
        bg = T["bg_panel"]
        rows = [r for r in proj.overview(project, cache=self._overview_cache(project)) if "error" not in r]
        levels = proj.project_settings(project)["levels"]
        data = seclib.load(project)
        day_level = data.get("level") or seclib.agenda_level(levels)
        group_level = next((n for n in reversed(levels) if n != day_level), "")
        days = sorted({str(dict(r.get("levels") or []).get(day_level, "")) for r in rows} | set(data.get("days") or {}),
                      key=proj.natural_key)
        groups = sorted({str(dict(r.get("levels") or []).get(group_level, "")) for r in rows} | set(proj.groups_in(project)),
                        key=proj.natural_key) if group_level else []
        types = list(proj.project_settings(project).get("episode_types") or [])
        win = tk.Toplevel(self)
        win.title("Timeline overview")
        win.configure(bg=bg, padx=16, pady=14)
        self._label(win, "The whole project on one sheet: a column per time slot; for each day a row with its workshop "
                         "sections, then a row per group with its episodes and their times. Excel keeps the colours; "
                         "CSV has the same text without them.", font="small", fg=T["fg_secondary"], bg=bg,
                    wraplength=560, justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        st: Dict = {"win": win, "days": {}, "groups": {}, "types": {}}

        def ticks(title: str, values: List[str], store: Dict):
            row = tk.Frame(win, bg=bg)
            row.pack(fill=tk.X, pady=(8, 0))
            self._label(row, title, font="small", fg=T["fg_secondary"], bg=bg, width=9, anchor="w").pack(side=tk.LEFT, anchor="n")
            flow = FlowFrame(row, padx=6, pady=2, bg=bg)
            flow.pack(side=tk.LEFT, fill=tk.X, expand=True)
            for v in values:
                var = tk.BooleanVar(value=True)
                store[v] = var
                flow.add(self._check(flow, v or "(none)", var, bg=bg, font="small"))

        ticks(day_level or "Days", [d for d in days if d], st["days"])
        if groups:
            ticks(group_level or "Groups", [g for g in groups if g], st["groups"])
        if types:
            ticks("Episodes", types, st["types"])
        st["slot"] = tk.IntVar(value=int(self.settings.get("timeline_slot", 300)))
        srow = tk.Frame(win, bg=bg)
        srow.pack(fill=tk.X, pady=(8, 0))
        self._label(srow, "A column", font="small", fg=T["fg_secondary"], bg=bg, width=9, anchor="w").pack(side=tk.LEFT)
        for s, name in SLOT_NAMES.items():
            self._radio(srow, name, st["slot"], s).pack(side=tk.LEFT, padx=(0, 8))
        st["comments"] = tk.BooleanVar(value=bool(self.settings.get("timeline_comments", False)))
        self._check(win, "A row under each group with how many comments each column has", st["comments"], bg=bg,
                    font="small").pack(anchor="w", pady=(8, 0))
        st["msg"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["msg"].pack(anchor="w", pady=(8, 0))
        brow = tk.Frame(win, bg=bg)
        brow.pack(fill=tk.X, pady=(8, 0))

        def go(target: Optional[Path] = None, open_after: bool = True):
            chosen_days = [d for d, v in st["days"].items() if v.get()]
            chosen_groups = [g for g, v in st["groups"].items() if v.get()] if st["groups"] else None
            if not chosen_days:
                st["msg"].config(text="Tick at least one day.")
                return None
            if target is None:
                name = filedialog.asksaveasfilename(parent=win, title="Save the timeline overview", initialdir=str(project),
                                                    initialfile=f"{project.name}_timeline.xlsx", defaultextension=".xlsx",
                                                    filetypes=[("Excel", "*.xlsx"), ("CSV", "*.csv")])
                if not name:
                    return None
                target = Path(name)
            target = Path(target)
            slot = int(st["slot"].get())
            self.settings.update(timeline_slot=slot, timeline_comments=bool(st["comments"].get()))
            st["msg"].config(text="Writing…")
            try:
                win.update_idletasks()
            except Exception:  # noqa: BLE001
                pass
            try:
                grid = tx.build(project, rows, slot_s=slot,
                                episode_types=[t for t, v in st["types"].items() if v.get()] if st["types"] else None,
                                comments=bool(st["comments"].get()), days=chosen_days, groups=chosen_groups)
                if target.suffix.lower() != ".csv" and not _can_xlsx():
                    target = target.with_suffix(".csv")
                tx.write(grid, target, title=f"{project.name} — timeline")
            except Exception as exc:  # noqa: BLE001  (e.g. the file is open in Excel)
                st["msg"].config(text=f"Could not write it: {exc}")
                return None
            text = f"Timeline overview: {len(chosen_days)} day(s), {grid['slots']} columns of {SLOT_NAMES.get(slot, slot)} → {target.name}"
            st["msg"].config(text=text)
            self.lbl_status.config(text=text)
            if open_after:
                self._open_externally(target)
            return grid

        self._tool(brow, "Export…", lambda: go(), primary=True).pack(side=tk.RIGHT)
        self._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        st["go"] = go
        win.bind("<Escape>", lambda e: win.destroy())
        return win, st


def _can_xlsx() -> bool:
    try:
        import openpyxl  # noqa: F401
        return True
    except ImportError:
        return False
