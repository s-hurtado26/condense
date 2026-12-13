"""Project ▸ Name Recordings by Pattern…: names that say what a recording is (G4_Day3_2026.08.10_Session.mp4) without
looking at the folders. Only when asked: a preview to check and edit first, then Rename; Undo takes it back."""
import queue
import threading

from condense.core import project as proj
from condense.core import renaming as rn
from condense.core.transcript import TranscriptDocument
from condense.core import patterns as patlib
from condense.core.log import logged
import os
from pathlib import Path
from typing import Dict, Optional
import tkinter as tk
from tkinter import simpledialog, ttk
from condense.gui.theme import THEME
from condense.gui.widgets import later

TOKENS_HELP = patlib.HELP  # (core/patterns.py: the same placeholders as the study's folder template)


class RenamingMixin:
    def _rename_dialog(self):
        project = self._cd_project() if hasattr(self, "_cd_project") else None
        if project is None:
            self.lbl_status.config(text="Open the study's project first (Project ▸ Open Project…).")
            return None
        st = RenameWindow(self, project)
        return st.win, st

    def _rename_before(self) -> bool:
        """The open transcript saved first (renaming rewrites the files). False: it couldn't be, and you chose to stop."""
        if self.active_doc is not None:
            if not self._save_before("renaming", doc_too=True):
                return False
            self._rename_open = rn.real(self.active_doc.path)
        else:
            self._rename_open = None
        return True

    def _rename_after(self, moves):
        """Open the transcript again where it is now; the project panel shows the new names."""
        old = self.__dict__.get("_rename_open")
        if old and moves:
            new = Path(rn._map(old, moves))
            if os.path.normcase(str(new)) != os.path.normcase(old) and new.exists():
                with logged(f"Opening {new.name} again after renaming"):
                    doc = TranscriptDocument.load(new)
                    self.active_doc = None  # (not another document to save first: it was saved, then renamed)
                    self._render_doc(doc)
        with logged("Showing the new names in the project panel"):
            self._refresh_project_panel()


class RenameWindow(dict):
    """Name recordings by pattern: the patterns, the preview of every recording's new name (tick, double-click to
    change), Rename and Undo. The window's state as a dict (what the tests read: "rows", "preview", "rename", …)."""

    def __init__(self, app, project: Path):
        super().__init__(rows=[], project=project)
        self.app, self.project = app, project
        T = THEME
        bg = self.bg = T["bg_panel"]
        saved = proj.load_project(project / proj.PROJECT_FILE).get("rename_patterns") or {}
        structure = proj.project_settings(project).get("structure")
        self.clip_pattern = structure.name_alts[0] if structure is not None and structure.name_alts else ""
        win = self.win = self["win"] = app._dialog("Name recordings by pattern")
        app._label(win, "Names that say what a recording is — group, day and date — so a file makes sense without its "
                        "folders. Its transcript, results folder and copies are renamed with it, and every link to it is "
                        "updated. Nothing changes until you press Rename, and it can be undone.",
                   font="small", fg=T["fg_secondary"], bg=bg, wraplength=760, justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        self._build_patterns(saved)
        self._build_preview()
        self["info"] = app._label(win, "Press Preview to see the new names.", font="small", fg=T["fg_secondary"], bg=bg,
                                  anchor="w")
        self["info"].pack(fill=tk.X, pady=(6, 0))
        brow = tk.Frame(win, bg=bg)
        brow.pack(fill=tk.X, pady=(10, 0))
        self.btn_go = app._tool(brow, "Rename", lambda: self.rename(), primary=True)
        self.btn_go.pack(side=tk.RIGHT)
        app._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        app._tool(brow, "Preview", lambda: self.preview()).pack(side=tk.LEFT)
        self.btn_undo = app._tool(brow, "Undo the last renaming", lambda: self.undo())
        self.btn_undo.pack(side=tk.LEFT, padx=(6, 0))
        if not rn.last_was_rename(project):
            self.btn_undo.configure(state=tk.DISABLED)
        self.update(preview=self.preview, toggle=self.toggle, edit=self.edit, rename=self.rename, undo=self.undo)
        later(win, 50, self.preview)

    def _build_patterns(self, saved: Dict):
        """Sessions / Interviews: ticked, and their pattern (Enter shows the new names; it never renames)."""
        app, bg = self.app, self.bg
        grid = tk.Frame(self.win, bg=bg)
        grid.pack(fill=tk.X, pady=(10, 0))
        self["use_session"] = tk.BooleanVar(value=True)
        self["use_interview"] = tk.BooleanVar(value=False)
        self["session"] = tk.StringVar(value=saved.get("session") or rn.DEFAULT_PATTERNS["session"])
        self["interview"] = tk.StringVar(value=saved.get("interview") or self.clip_pattern or "G{group}D{day}_I{n}")
        for r, (key, label) in enumerate((("session", "Sessions"), ("interview", "Interviews"))):
            app._check(grid, label, self[f"use_{key}"], bg=bg, font="small").grid(row=r, column=0, sticky="w")
            e = tk.Entry(grid, textvariable=self[key], width=46, font=app.f["mono_small"], bg=THEME["bg_input"],
                         fg=THEME["fg_primary"], insertbackground=THEME["fg_primary"], relief=tk.FLAT)
            e.grid(row=r, column=1, sticky="we", padx=(8, 0), pady=2)
            e.bind("<Return>", lambda ev: (self.preview(), "break")[-1])
        grid.columnconfigure(1, weight=1)
        self["new_clips"] = tk.BooleanVar(value=False)
        app._check(self.win, f"Name new interview clips this way too (now: {self.clip_pattern or '—'})",
                   self["new_clips"], bg=bg, font="small").pack(anchor="w", pady=(4, 0))
        app._label(self.win, TOKENS_HELP, font="small", fg=THEME["fg_dim"], bg=bg, wraplength=760, justify=tk.LEFT,
                   anchor="w").pack(fill=tk.X, pady=(6, 0))

    def _build_preview(self):
        box = tk.Frame(self.win, bg=self.bg)
        box.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        cols = ("use", "type", "where", "old", "new", "note")
        tree = self.tree = self["tree"] = ttk.Treeview(box, columns=cols, show="headings", height=14, selectmode="browse",
                                                       style="Queue.Treeview")
        for c, w, label in (("use", 34, "✓"), ("type", 80, "Type"), ("where", 150, "Day · Group"),
                            ("old", 210, "Now"), ("new", 260, "New name (double-click to change)"), ("note", 230, "")):
            tree.heading(c, text=label)
            tree.column(c, width=w, stretch=c in ("old", "new", "note"), anchor="center" if c == "use" else "w")
        sb = ttk.Scrollbar(box, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.bind("<Button-1>", self.click, add="+")
        tree.bind("<Double-1>", self.double)

    # ----- the preview -----
    def show(self) -> int:
        tree, rows = self.tree, self["rows"]
        tree.delete(*tree.get_children())
        for i, r in enumerate(rows):
            where = " · ".join(v for _lv, v in r.get("levels") or [])
            use = "✓" if r.get("ok") and r.get("use", True) else ("–" if r.get("ok") else "")
            tree.insert("", tk.END, iid=str(i), values=(use, r["role"].capitalize(), where, r["old"], r["new"],
                                                        r.get("note", "")))
        n = sum(1 for r in rows if r.get("ok") and r.get("use", True))
        self["info"].config(text=f"{n} of {len(rows)} recording(s) will be renamed." if rows
                            else "No recordings found in the session / interview folders.")
        self.btn_go.configure(text=f"Rename {n}" if n else "Rename")
        return n

    def _patterns(self) -> Dict[str, str]:
        return {"session": self["session"].get().strip(), "interview": self["interview"].get().strip()}

    def preview(self, wait: bool = False):
        pats, project = self._patterns(), self.project
        which = [k for k in ("session", "interview") if self[f"use_{k}"].get()]  # (Tk's variables: read here)
        self["info"].config(text="Looking at the recordings…")
        return self.app._background(lambda: {"rows": rn.plan(project, pats, roles=which)}, self.finish,
                                    failed=lambda exc: self.finish({"error": str(exc)}),
                                    what="Planning the new names", wait=wait)

    def finish(self, out: Dict) -> int:
        if not self.win.winfo_exists():
            return 0  # (closed while it looked)
        if "error" in out:
            self["info"].config(text=f"Could not read the project: {out['error']}")
            return 0
        self["rows"] = out["rows"]
        return self.show()

    def toggle(self, iid: str):
        r = self["rows"][int(iid)]
        if r.get("ok"):
            r["use"] = not r.get("use", True)
            self.show()

    def edit(self, iid: str, name: Optional[str] = None):
        r = self["rows"][int(iid)]
        if name is None:
            name = simpledialog.askstring("New name", f"New name for {r['old']} (without the extension):",
                                          initialvalue=r["new"], parent=self.win)
        if name is None:
            return None
        rn.set_name(r, name)
        rn._check_clashes(self["rows"])
        self.show()
        return r

    def click(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid and self.tree.identify_column(ev.x) == "#1":
            self.toggle(iid)

    def double(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid:
            self.edit(iid)

    # ----- renaming, and taking it back -----
    def rename(self, wait: bool = False):
        app, project, info = self.app, self.project, self["info"]
        todo = [r for r in self["rows"] if r.get("ok") and r.get("use", True)]
        if not todo:
            info.config(text="Nothing to rename: press Preview, and tick the recordings to rename.")
            return None
        if any(t.get("status") == "Running" for t in getattr(app, "jobs", []) or []):
            info.config(text="A task is running: rename when the queue is done (it may be using these files).")
            return None
        if not wait and not app._confirm(
                "Rename recordings", f"Rename {len(todo)} recording(s) and what belongs to them?\n\nIt can be undone "
                "here (Undo the last renaming). Programs that link these files by name (e.g. a MAXQDA project) "
                "would need the new names.", parent=self.win, danger=True):
            return None
        if not app._rename_before():
            return None
        proj.update_project(project, rename_patterns=self._patterns())
        res = rn.apply(project, self["rows"], progress=lambda m: info.config(text=m))
        if self["new_clips"].get() and self["use_interview"].get():
            rn.use_for_new_clips(project, self["interview"].get().strip())
        app._rename_after(res.get("moves") or [])
        info.config(text=f"Renamed {res['renamed']} recording(s): {res['files']} files and folders, "
                         f"{res['relinked']} transcript(s) updated.")
        app.lbl_status.config(text=info.cget("text"))
        self.btn_undo.configure(state=tk.NORMAL)
        self["rows"] = []
        self.show()
        return res

    def undo(self):
        app = self.app
        if not app._rename_before():
            return None
        moves = rn.undo(self.project)
        n = len(moves)
        app._rename_after(moves)
        self["info"].config(text=f"Undone: {n} files and folders have their old names again." if n else "Nothing to undo.")
        self.btn_undo.configure(state=tk.DISABLED)
        return n

