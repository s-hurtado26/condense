"""Dialog for customising transcription markers (global defaults or per-project)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List
import tkinter as tk
from tkinter import ttk

from condense.core import markers as mlib
from condense.core import project as proj
from condense.gui.theme import THEME
from condense.gui.widgets import IS_MAC
from condense.settings import SettingsStore


class MarkersWindow(dict):
    """Modal editor for global or per-project transcription markers."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.bg = THEME["bg_panel"]
        self.win = app._dialog("Transcription Markers", bg=self.bg, pad=(14, 12))
        self.win.geometry("640x480")

        self.proj_dir = app._project_dir()
        self.has_proj = self.proj_dir is not None and (Path(self.proj_dir) / proj.PROJECT_FILE).is_file()
        self.scope_var = tk.StringVar(value="project" if (self.has_proj and mlib.project_markers(self.proj_dir)) else "global")
        self.rows: List[mlib.Marker] = list(app._active_markers())

        self._build_header()
        self._build_table()
        self._build_form()
        self._build_buttons()
        self.redraw(0 if self.rows else -1)
        self.update(
            win=self.win, rows=self.rows, label=self.v_label, text=self.v_text, key=self.v_key,
            scope=self.scope_var, add_or_update=self.add_or_update, remove=self.remove_sel,
            reset=self.reset_defaults, save=self.save,
        )

    def _build_header(self):
        T = THEME
        self.app._label(
            self.win, "Insert quick markers while editing transcripts. Use {t} for the current timestamp.",
            font="small", bg=self.bg, fg=T["fg_secondary"],
        ).pack(anchor="w", pady=(0, 8))
        if not self.has_proj:
            return
        sf = tk.Frame(self.win, bg=self.bg)
        sf.pack(fill=tk.X, pady=(0, 8))
        self.app._label(sf, "Save to:", font="small", bg=self.bg, fg=T["fg_secondary"]).pack(side=tk.LEFT, padx=(0, 8))
        choices = (("global", "Default for all projects"), ("project", f"This project ({Path(self.proj_dir).name})"))
        for val, text in choices:
            tk.Radiobutton(
                sf, text=text, variable=self.scope_var, value=val, bg=self.bg, fg=T["fg_primary"],
                selectcolor=T["bg_input"], activebackground=self.bg, activeforeground=T["fg_primary"],
                font=self.app.f["small"], highlightthickness=0,
            ).pack(side=tk.LEFT, padx=(0, 12))

    def _build_table(self):
        body = tk.Frame(self.win, bg=self.bg)
        body.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(body, columns=("label", "text", "key"), show="headings", height=10, selectmode="browse")
        self.tree.heading("label", text="Label")
        self.tree.heading("text", text="Inserted text")
        self.tree.heading("key", text="Key (" + ("⌃⇧" if IS_MAC else "Ctrl+Shift+") + ")")
        self.tree.column("label", width=210, anchor="w")
        self.tree.column("text", width=250, anchor="w")
        self.tree.column("key", width=110, anchor="center")
        sb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    def _build_form(self):
        T = THEME
        form = tk.Frame(self.win, bg=T["bg_card"], padx=10, pady=8)
        form.pack(fill=tk.X, pady=(10, 8))
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)
        self.v_label, self.v_text, self.v_key = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.app._label(form, "Label", font="small", bg=T["bg_card"], fg=T["fg_secondary"]).grid(row=0, column=0, padx=(0, 6), sticky="w")
        self.app._entry(form, self.v_label, width=18, font="small").grid(row=0, column=1, sticky="ew", padx=(0, 10))
        self.app._label(form, "Text", font="small", bg=T["bg_card"], fg=T["fg_secondary"]).grid(row=0, column=2, padx=(0, 6), sticky="w")
        self.app._entry(form, self.v_text, width=18, font="mono_small").grid(row=0, column=3, sticky="ew", padx=(0, 10))
        self.app._label(form, "Key", font="small", bg=T["bg_card"], fg=T["fg_secondary"]).grid(row=0, column=4, padx=(0, 6), sticky="w")
        self.app._entry(form, self.v_key, width=4, font="mono_small").grid(row=0, column=5, sticky="w")

    def _build_buttons(self):
        btns = tk.Frame(self.win, bg=self.bg)
        btns.pack(fill=tk.X)
        self.app._tool(btns, "+ Add / Update", self.add_or_update).pack(side=tk.LEFT, padx=(0, 6))
        self.app._tool(btns, "Remove", self.remove_sel).pack(side=tk.LEFT, padx=(0, 6))
        self.app._tool(btns, "Reset Defaults", self.reset_defaults).pack(side=tk.LEFT)
        self.app._tool(btns, "Save", self.save, primary=True).pack(side=tk.RIGHT)
        self.app._tool(btns, "Cancel", self.win.destroy).pack(side=tk.RIGHT, padx=(0, 6))

    def redraw(self, select_idx: int = -1):
        self.tree.delete(*self.tree.get_children())
        for i, (lbl, txt, key) in enumerate(self.rows):
            self.tree.insert("", tk.END, iid=str(i), values=(lbl, txt, key or "—"))
        if 0 <= select_idx < len(self.rows):
            self.tree.selection_set(str(select_idx))

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        i = int(sel[0])
        if 0 <= i < len(self.rows):
            self.v_label.set(self.rows[i][0])
            self.v_text.set(self.rows[i][1])
            self.v_key.set(self.rows[i][2])

    def add_or_update(self):
        cleaned = mlib.normalize_markers([(self.v_label.get(), self.v_text.get(), self.v_key.get())])
        if not cleaned:
            return
        m = cleaned[0]
        sel = self.tree.selection()
        if sel and self.rows[int(sel[0])][0] == m[0]:
            idx = int(sel[0])
            self.rows[idx] = m
        else:
            self.rows.append(m)
            idx = len(self.rows) - 1
        self.rows[:] = mlib.normalize_markers(self.rows)
        self.redraw(min(idx, len(self.rows) - 1))

    def remove_sel(self):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.rows):
            self.rows.pop(idx)
            self.redraw(min(idx, len(self.rows) - 1))

    def reset_defaults(self):
        self.rows[:] = list(mlib.DEFAULT_MARKERS)
        self.redraw(0)

    def save(self):
        cleaned = mlib.normalize_markers(self.rows) or list(mlib.DEFAULT_MARKERS)
        if self.has_proj and self.scope_var.get() == "project":
            proj.update_project(Path(self.proj_dir), markers=mlib.serialize_markers(cleaned))
        else:
            self.app.settings["markers"] = mlib.serialize_markers(cleaned)
            SettingsStore.save(self.app.settings)
            if self.has_proj and self.scope_var.get() == "global" and mlib.project_markers(self.proj_dir):
                proj.update_project(Path(self.proj_dir), markers=[])
        self.app._refresh_markers()
        self.win.destroy()


def open_markers_dialog(app) -> Dict:
    return MarkersWindow(app)
