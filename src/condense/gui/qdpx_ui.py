"""Export ▾ ▸ REFI-QDA Project (.qdpx)…: standalone dialog controller.

Exports a Condense project's codebook, coded passages, memos/comments, and document
attributes to a standards-compliant REFI-QDA `.qdpx` archive for MAXQDA, ATLAS.ti,
NVivo, and QualCoder.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional
import tkinter as tk

from condense.core import project as proj
from condense.core import qdpx as qdpxlib
from condense.gui.theme import THEME
from condense.settings import SettingsStore


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "Condense").strip()).strip(". ")
    return cleaned or "Condense"


def open_qdpx_dialog(app) -> Optional[Dict]:
    doc = app.active_doc
    project = app.code_mode.project()
    if doc is None and project is None:
        app.lbl_status.config(text="Open a transcript (or a project) first.")
        return None

    T = THEME
    bg = T["bg_panel"]
    win = app._dialog("Export REFI-QDA Project (.qdpx)", bg=bg)
    st: Dict = {"win": win, "doc": doc, "project": project, "cb": app.code_mode.codebook()}
    repl = app._comment_report_pseudonyms(project)
    st["repl"] = repl

    app._label(
        win,
        "Exports your codebook, coded passages, memos/comments, and document variables as a "
        "standards-compliant REFI-QDA (.qdpx) project archive for MAXQDA, ATLAS.ti, NVivo, "
        "and QualCoder.",
        font="small", fg=T["fg_secondary"], bg=bg, wraplength=540, justify=tk.LEFT, anchor="w",
    ).pack(fill=tk.X)

    st.update(app._transcript_picker(win, bg))
    if project is not None:
        st["scope"].set("project")

    opts = tk.Frame(win, bg=bg)
    opts.pack(fill=tk.X, pady=(10, 0))
    st["include_memos"] = tk.BooleanVar(value=bool(app.settings.get("qdpx_include_memos")))
    app._check(opts, "Include memos and comments", st["include_memos"], bg=bg, font="small").pack(anchor="w")

    st["pseudonyms"] = tk.BooleanVar(value=bool(repl) and bool(app.settings.get("qdpx_pseudonyms")))
    pseudo_text = (f"Apply project pseudonyms ({len(repl)} name{'s' if len(repl) != 1 else ''})"
                   if repl else "Apply project pseudonyms (none set up yet — Project ▸ Names & Pseudonyms…)")
    chk_pseudo = app._check(opts, pseudo_text, st["pseudonyms"], bg=bg, font="small")
    if not repl:
        chk_pseudo.configure(state=tk.DISABLED)
    chk_pseudo.pack(anchor="w", pady=(2, 0))

    st["msg"] = app._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
    st["msg"].pack(anchor="w", pady=(8, 0))

    def go(target: Optional[Path] = None, wait: bool = False):
        sessions = st["chosen"]()
        if not sessions:
            st["msg"].config(text="No transcript is ticked.")
            return None
        use_memos = bool(st["include_memos"].get())
        use_pseudo = bool(repl) and bool(st["pseudonyms"].get())
        app.settings["qdpx_include_memos"] = use_memos
        app.settings["qdpx_pseudonyms"] = use_pseudo
        try:
            SettingsStore.save(app.settings)
        except Exception:
            pass

        pname = proj.project_name(project) if project is not None else (doc.base_name if doc is not None else "Condense")
        folder = project if project is not None else (doc.out_dir if doc is not None else Path.home())
        suffix = "_pseudonymised" if use_pseudo else ""
        if target is None:
            chosen = app._ask_save_file(
                "Export REFI-QDA Project",
                str(folder),
                f"{_safe_filename(pname)}{suffix}.qdpx",
                ".qdpx",
                [("REFI-QDA Project", "*.qdpx")],
                parent=win,
            )
            if not chosen:
                return None
            target = Path(chosen)
        else:
            target = Path(target)

        win.destroy()
        show = app._report_status()
        show(f"Exporting REFI-QDA project ({len(sessions)} transcript(s))…")

        def work():
            return qdpxlib.export_qdpx(
                sessions,
                target,
                codebook=st["cb"],
                project_name=pname,
                project_dir=project,
                include_memos=use_memos,
                repl=repl if use_pseudo else None,
                progress=lambda k, n: app._on_tk(show, f"Exporting REFI-QDA {k + 1} of {n}…"),
            )

        def done(res):
            msg = (f"Exported {res['path'].name}: {res['sources']} transcript(s), "
                   f"{res['codes']} code(s), {res['codings']} coding(s), {res['notes']} note(s).")
            show(msg)
            app._append_log(f"REFI-QDA export: {res['path']} — {msg}", "SUCCESS")

        app._background(work, done=done, what="REFI-QDA export", wait=wait)
        return target

    brow = tk.Frame(win, bg=bg)
    brow.pack(fill=tk.X, pady=(10, 0))
    app._tool(brow, "Export .qdpx…", lambda: go(), primary=True).pack(side=tk.RIGHT)
    app._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=6)
    st["go"] = go
    app._qdpx_win = st
    return st
