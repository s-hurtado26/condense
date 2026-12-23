"""Command Palette (⌘K / Ctrl+K): fuzzy-search actions, project transcripts, and codebook codes."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple
import tkinter as tk
from tkinter import ttk

from condense.gui.theme import THEME, THEME_META
from condense.gui.widgets import IS_MAC, kbd


def fuzzy_score(query: str, text: str) -> Optional[int]:
    """Return a match score (higher is better) if every query word/subsequence matches `text`, else None."""
    q = " ".join(query.lower().split())
    if not q:
        return 0
    hay = text.lower()
    words = q.split()
    if all(w in hay for w in words):
        # Exact prefix > word-boundary match > substring match
        score = 100
        if hay.startswith(q):
            score += 60
        for w in words:
            idx = hay.find(w)
            if idx == 0 or (idx > 0 and hay[idx - 1] in " /·-:(["):
                score += 20
            score -= min(idx, 40) // 4
        return score
    # Fallback: ordered character subsequence across compact query
    compact = q.replace(" ", "")
    pos, streak, bonus = 0, 0, 0
    for ch in compact:
        idx = hay.find(ch, pos)
        if idx < 0:
            return None
        if idx == pos:
            streak += 1
            bonus += 4 * streak
        else:
            streak = 0
        pos = idx + 1
    return 10 + bonus - min(pos, 50) // 5


def fuzzy_filter(items: Sequence[Dict], query: str) -> List[Dict]:
    """Filter and rank palette entries (`{"category", "label", "shortcut", "run"}`) by `query`."""
    if not query.strip():
        return list(items)
    scored: List[Tuple[int, int, Dict]] = []
    for idx, item in enumerate(items):
        hay = f"{item.get('category', '')} {item.get('label', '')} {item.get('keywords', '')}"
        sc = fuzzy_score(query, hay)
        if sc is not None:
            scored.append((sc, -idx, item))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [t[2] for t in scored]


def _acc(mac_text: str, other_text: str) -> str:
    return mac_text if IS_MAC else other_text


def collect_commands(app) -> List[Dict]:
    """Build the full list of runnable items: app actions, exports, open project transcripts, and codebook codes."""
    items: List[Dict] = []

    def add(category: str, label: str, fn: Callable, shortcut: str = "", keywords: str = ""):
        items.append({"category": category, "label": label, "shortcut": shortcut, "run": fn, "keywords": keywords})

    # File & Queue
    add("File", "Add Videos…", app.queue.add_videos, _acc("⌘O", "Ctrl+O"), "import media")
    add("File", "New Merge Task…", app.queue.add_merge_task, keywords="combine clips")
    add("File", "Add Folder…", app.queue.add_folder)
    add("File", "Open Transcript…", app._open_transcript, _acc("⇧⌘O", "Ctrl+Shift+O"))
    add("File", "Show Output Folder", app.queue.open_selected_folder)
    add("Queue", "Run Pending Tasks", app.queue.start, _acc("⌘R", "Ctrl+R"), "transcribe compress")
    add("Queue", "Stop Running Tasks", app.queue.stop, _acc("⌘.", "Ctrl+."))

    # View & Navigation
    add("View", "Settings Tab", lambda: app.notebook.select(app.tab_settings), _acc("⌘1", "Ctrl+1"))
    add("View", "Console Tab", lambda: app.notebook.select(app.tab_console), _acc("⌘2", "Ctrl+2"))
    add("View", "Transcript: Edit Mode", lambda: app._set_tx_mode("edit"), _acc("⌘3", "Ctrl+3"))
    add("View", "Transcript: Code Mode", lambda: app._set_tx_mode("code"), _acc("⌘4", "Ctrl+4"))
    add("View", "Switch Code / Edit Mode", lambda: app._set_tx_mode(), _acc("⌘E", "Ctrl+E"))
    add("View", "Toggle Tasks & Project Panel", lambda: app._toggle_side_panel(), _acc("⌘B", "Ctrl+B"), "sidebar")
    add("View", "Larger Text", lambda: app._set_zoom(app.ui_scale + 0.1), _acc("⌘+", "Ctrl++"), "zoom")
    add("View", "Smaller Text", lambda: app._set_zoom(app.ui_scale - 0.1), _acc("⌘-", "Ctrl+-"), "zoom")
    add("View", "Actual Size", lambda: app._set_zoom(1.0), _acc("⌘0", "Ctrl+0"), "zoom reset")
    for key, label, is_light in THEME_META:
        add("View", f"Switch Theme: {label}", lambda k=key: app._set_appearance(k),
            keywords=f"appearance theme palette {'light' if is_light else 'dark'} {key}")
    add("View", "Keyboard Shortcuts", app.editor.show_shortcuts, _acc("⌘/", "Ctrl+/"))

    # Edit & Review
    add("Edit", "Find & Replace…", app._toggle_find, _acc("⌘F", "Ctrl+F"))
    add("Edit", "Search All Transcripts…", app._search_all_dialog, keywords="grep find project")
    add("Edit", "Go to Time…", app._goto_time_dialog, _acc("⌘J", "Ctrl+J"), "jump seek")
    add("Edit", "Episodes (Interviews, Phases)…", app._episodes_dialog)
    add("Edit", "Find Interview Clips in This Recording…", app._link_clips_dialog)
    add("Edit", "Re-transcribe Passage…", app._retranscribe_dialog, _acc("⇧⌘R", "Ctrl+Shift+R"), "translate whisper")
    add("Edit", "Re-run Speaker Detection…", app._rediarize_dialog, keywords="diarize speakers")
    add("Edit", "Customise Transcription Markers…", app._markers_dialog, keywords="markers laughs inaudible")
    add("Edit", "Restore Backup…", app._restore_backup)
    add("Edit", "Show Backups Folder", app._show_backups)

    # Project tools
    proj_dir = app._project_dir()
    add("Project", "New Project…", app._new_project_dialog)
    add("Project", "Open Project…", app._open_project_dialog)
    if proj_dir is not None:
        add("Project", "Project Overview…", app._project_overview, keywords="table attributes csv")
        add("Project", "Coded Passages…", app._retrieval_window, keywords="retrieval matrix cooccurrence")
        add("Project", "Project Settings…", app._project_settings_dialog)
        add("Project", "Speakers (Project and Groups)…", app._project_speakers_dialog)
        add("Project", "Names & Pseudonyms…", lambda p=proj_dir: app._names_dialog(p), keywords="anonymise anonymize")
        add("Project", "Tidy Unsorted Folders…", app._tidy_dialog)
        add("Project", "Name Recordings by Pattern…", app._rename_dialog, keywords="rename")
        add("Project", "Storage (Backups, Leftovers)…", app._storage_dialog, keywords="disk clean")

    # Dynamic exports from app._export_items()
    for entry in app._export_items():
        if entry is None:
            continue
        label, menu_label, fn = entry
        if fn is None:
            continue
        extra_kw = " qdpx refi qda maxqda atlas nvivo qualcoder" if "qdpx" in (label or "").lower() else ""
        add("Export", menu_label or label, fn, keywords=f"export save write{extra_kw}")

    # Help & Diagnostics
    add("Help", "Test GPU…", app._test_gpu, keywords="rocm cuda metal")
    add("Help", "Setup & Status…", app._show_setup_modal)
    add("Help", "Memory & Restart…", app._memory_dialog, keywords="ram")
    add("Help", "Check for Updates…", app._check_updates)
    add("Help", "Install Another Version…", app._show_versions, keywords="rollback downgrade")

    # Open project transcripts (fast jump)
    if proj_dir is not None:
        try:
            from condense.core import coding as codelib
            from condense.core.transcript import TranscriptDocument

            def _open_path(tp: Path):
                try:
                    doc = TranscriptDocument.load(tp)
                except Exception as exc:
                    app._report_error("Could not open transcript", str(exc), parent=app)
                    return
                app.editor.render_doc(doc)
                app.notebook.select(app.tab_preview)

            for tp in sorted(codelib.project_transcripts(Path(proj_dir)))[:200]:
                name = tp.name[:-len(".transcript.json")] if tp.name.endswith(".transcript.json") else tp.stem
                try:
                    rel = str(tp.parent.relative_to(Path(proj_dir)))
                except ValueError:
                    rel = tp.parent.name
                display = f"{name}  ({rel})" if rel and rel != "." else name
                add("Transcript", display, lambda p=tp: _open_path(p), keywords=str(tp))
        except Exception:
            pass

    # Codebook codes (jump to Coded Passages for that code)
    try:
        cb = app.code_mode.codebook()
        if cb is not None:
            for _depth, code in cb.ordered():
                cid, cname = code["id"], code["name"]
                add("Code", cname, lambda c=cid: app._retrieval_window([c]), keywords="codebook coding")
    except Exception:
        pass

    return items


def open_command_palette(app) -> Dict:
    """Open the Command Palette modal (`⌘K` / `Ctrl+K`) and return its state dict for testing."""
    T = THEME
    win = app._dialog("Command Palette", bg=T["bg_panel"], pad=(12, 10))
    win.geometry("620x440")

    all_items = collect_commands(app)
    shown: List[Dict] = []

    q_var = tk.StringVar(value="")
    entry = app._entry(win, q_var, width=54, font="body")
    entry.pack(fill=tk.X, pady=(0, 8), ipady=4)

    hint = app._label(win, f"Type to search {len(all_items)} commands, transcripts & codes  ·  Enter to run  ·  Esc to close",
                      font="small", bg=T["bg_panel"], fg=T["fg_dim"])
    hint.pack(anchor="w", pady=(0, 6))

    frame = tk.Frame(win, bg=T["bg_panel"])
    frame.pack(fill=tk.BOTH, expand=True)
    lb = tk.Listbox(frame, bg=T["bg_input"], fg=T["fg_primary"], selectbackground=T["accent"],
                    selectforeground="#ffffff", font=app.f["body"], relief=tk.FLAT, highlightthickness=1,
                    highlightbackground=T["border"], activestyle="none", exportselection=False)
    sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=lb.yview)
    lb.configure(yscrollcommand=sb.set)
    lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    def fmt(item: Dict) -> str:
        cat = f"[{item['category']}]"
        sc = f"   {item['shortcut']}" if item.get("shortcut") else ""
        return f" {cat:<13} {item['label']}{sc}"

    def refresh(*_args):
        nonlocal shown
        shown = fuzzy_filter(all_items, q_var.get())
        lb.delete(0, tk.END)
        for it in shown:
            lb.insert(tk.END, fmt(it))
        if shown:
            lb.selection_clear(0, tk.END)
            lb.selection_set(0)
            lb.activate(0)
            lb.see(0)

    def move(delta: int):
        if not shown:
            return "break"
        sel = lb.curselection()
        cur = sel[0] if sel else 0
        nxt = max(0, min(len(shown) - 1, cur + delta))
        lb.selection_clear(0, tk.END)
        lb.selection_set(nxt)
        lb.activate(nxt)
        lb.see(nxt)
        return "break"

    def run_selected(_event=None):
        if not shown:
            return "break"
        sel = lb.curselection()
        idx = sel[0] if sel else 0
        if 0 <= idx < len(shown):
            fn = shown[idx]["run"]
            win.destroy()
            fn()
        return "break"

    q_var.trace_add("write", refresh)
    entry.bind("<Down>", lambda e: move(+1))
    entry.bind("<Up>", lambda e: move(-1))
    entry.bind("<Return>", run_selected)
    entry.bind("<KP_Enter>", run_selected)
    lb.bind("<Return>", run_selected)
    lb.bind("<Double-Button-1>", run_selected)

    refresh()
    try:
        entry.focus_set()
    except Exception:
        pass
    return {"win": win, "query": q_var, "listbox": lb, "refresh": refresh, "run_selected": run_selected,
            "items": all_items, "shown": lambda: list(shown)}
