"""Project ▸ Overview: every transcript of the study as one table — day, group, type, date, length, how much is checked
and coded, speakers, and the project's own attributes. Sort by a column, filter by typing (e.g. "group 3 interview
clay"), set attributes for many transcripts at once, keep the names list (rename throughout, pseudonyms) and export
copies with pseudonyms."""
import hashlib
import queue as _queue
import re
import threading
from datetime import date
from typing import Sequence

from condense.core import attributes as attrlib
from condense.core import names as nameslib
from condense.core import project as proj
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import simpledialog, ttk
from condense.core.transcript import TranscriptDocument
from condense.core.util import short_ts
from condense.gui.theme import THEME
from condense.gui.widgets import later
from condense.platform import APP_SUPPORT_DIR


class OverviewMixin:
    # ================================================================== the table
    def _overview_cache(self, project: Path) -> "proj.RowCache":
        key = hashlib.sha1(str(Path(project).resolve()).encode("utf-8")).hexdigest()[:16]
        caches = self.__dict__.setdefault("_overview_caches", {})
        if key not in caches:
            caches[key] = proj.RowCache(APP_SUPPORT_DIR / "cache" / "overview" / f"{key}.json")
        return caches[key]

    def _overview_rows(self, project: Path, stop=None) -> List[Dict]:
        return proj.overview(project, stop=stop, cache=self._overview_cache(project))

    @staticmethod
    def _row_value(r: Dict, col: str):
        """A cell's value for display, filtering and sorting."""
        if col == "name":
            return r.get("name", "")
        if col == "length":
            return r.get("length_s", 0.0)
        if col == "checked":
            return r.get("checked_pct", 0)
        if col == "codings":
            return r.get("codings", 0)
        if col == "speakers":
            return ", ".join(n for n in r.get("speaker_names") or [] if not n.startswith(proj.GENERIC_SPEAKER))
        if col.startswith("a:"):
            name = col[2:]
            return (r.get("auto") or {}).get(name) or (r.get("attributes") or {}).get(name) or ""
        return ""

    def _project_overview(self):
        project = self._project_dir()
        if project is None and self.active_doc is not None:
            f = proj.find_project_file(Path(self.active_doc.path).parent)
            if f is not None:
                self._set_project(f.parent)
                project = f.parent
        if project is None:
            return self._project_start_dialog()
        state = OverviewWindow(self, Path(project))
        return state.win, state

    # ================================================================== attributes
    def _apply_attribute(self, paths: List[Path], name: str, value: str) -> int:
        """Set an attribute on transcripts (the open one through its undo history). Returns how many changed."""
        n = 0
        active = self.active_doc
        for p in paths:
            try:
                if active is not None and Path(active.path).resolve() == Path(p).resolve():
                    self.editor.autosave_edit(rerender=False)
                    if attrlib.set_value(active, name, value) and self._commit(f"{name}: {value or '(none)'}") is not None:
                        n += 1
                    continue
                doc = TranscriptDocument.load(Path(p))
                if attrlib.set_value(doc, name, value):
                    doc.save(backup=True)
                    n += 1
            except Exception as exc:
                self._append_log(f"Could not set {name} on {Path(p).name}: {exc}", "ERROR")
        return n

    def _set_attribute_dialog(self, project: Path, paths: List[Path], on_done=None):
        T = THEME
        defs = attrlib.definitions(proj.load_project(project / proj.PROJECT_FILE))
        win = self._dialog("Set attribute")
        self._label(win, f"For {len(paths)} transcript(s)", font="body_bold", bg=T["bg_panel"]).grid(row=0, column=0, columnspan=2, sticky="w")
        v_name = tk.StringVar(value=defs[0]["name"] if defs else "")
        v_val = tk.StringVar(value="")
        self._label(win, "Attribute", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=1, column=0, sticky="w", pady=(10, 0))
        cb_name = ttk.Combobox(win, textvariable=v_name, values=[d["name"] for d in defs], width=28, font=self.f["small"])
        cb_name.grid(row=1, column=1, sticky="we", padx=(8, 0), pady=(10, 0))
        self._label(win, "Value", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=2, column=0, sticky="w", pady=(6, 0))
        cb_val = ttk.Combobox(win, textvariable=v_val, width=28, font=self.f["small"])
        cb_val.grid(row=2, column=1, sticky="we", padx=(8, 0), pady=(6, 0))
        self._label(win, "A new attribute name is added to the project. An empty value removes it from these transcripts.",
                    font="small", fg=T["fg_dim"], bg=T["bg_panel"], wraplength=360, justify=tk.LEFT).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        lbl = self._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        lbl.grid(row=4, column=0, columnspan=2, sticky="w")

        def offer(*_):
            name = v_name.get().strip()
            d = next((d for d in defs if d["name"] == name), None)
            rows = [proj.overview_row(Path(p)) for p in paths[:50]]
            cb_val.configure(values=(d["choices"] if d and d["choices"] else []) + [v for v in attrlib.used_values(rows, name)
                                                                                     if not d or v not in d["choices"]])

        def apply():
            name = " ".join(v_name.get().split())
            if not name:
                lbl.config(text="Name the attribute.")
                return None
            if name in attrlib.AUTO:
                lbl.config(text=f"{name} comes from the folders and cannot be set here.")
                return None
            if all(d["name"] != name for d in defs):
                proj.update_project(project, attributes=defs + [{"name": name, "choices": []}])
            n = self._apply_attribute(paths, name, v_val.get())
            self.lbl_status.config(text=f"{name} = {attrlib.clean_value(v_val.get()) or '(none)'} for {n} transcript(s).")
            win.destroy()
            if on_done:
                on_done()
            return n

        v_name.trace_add("write", offer)
        offer()
        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
        self._tool(bar, "Cancel", win.destroy).pack(side=tk.RIGHT)
        self._tool(bar, f"Set for {len(paths)}", apply, primary=True).pack(side=tk.RIGHT, padx=(0, 6))
        return win, {"name": v_name, "value": v_val, "apply": apply}

    def _attributes_dialog(self, project: Path, on_saved=None):
        """The project's own attributes: names and (optionally) the values to choose from."""
        T = THEME
        defs = attrlib.definitions(proj.load_project(project / proj.PROJECT_FILE))
        win = self._dialog("Attributes")
        self._label(win, "Facts about each transcript to filter and compare by — like MAXQDA's document variables. Day, "
                         "group, type and date come from the folders; add your own here (Activity, Condition, "
                         "Facilitator …), optionally with the values to choose from.", font="small", fg=T["fg_secondary"],
                    bg=T["bg_panel"], wraplength=460, justify=tk.LEFT).pack(anchor="w")
        lst = tk.Listbox(win, height=8, font=self.f["small"], bg=T["bg_input"], fg=T["fg_primary"], selectbackground="#3b4a63",
                         relief=tk.FLAT, highlightthickness=0, exportselection=False)
        lst.pack(fill=tk.BOTH, expand=True, pady=(8, 4))
        form = tk.Frame(win, bg=T["bg_panel"])
        form.pack(fill=tk.X)
        v_name, v_choices = tk.StringVar(value=""), tk.StringVar(value="")
        self._label(form, "Name", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=0, column=0, sticky="w")
        self._entry(form, v_name, font="small", width=30).grid(row=0, column=1, sticky="we", padx=6)
        self._label(form, "Values (optional, comma-separated)", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=1, column=0, sticky="w", pady=(4, 0))
        self._entry(form, v_choices, font="small", width=30).grid(row=1, column=1, sticky="we", padx=6, pady=(4, 0))
        lbl = self._label(win, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        lbl.pack(anchor="w", pady=(4, 0))
        st = {"defs": defs}

        def fill():
            lst.delete(0, tk.END)
            for d in st["defs"]:
                lst.insert(tk.END, d["name"] + (f"   ({', '.join(d['choices'])})" if d["choices"] else ""))

        def pick(_e=None):
            sel = lst.curselection()
            if sel:
                d = st["defs"][sel[0]]
                v_name.set(d["name"])
                v_choices.set(", ".join(d["choices"]))

        def save_defs():
            proj.update_project(project, attributes=st["defs"])
            fill()
            if on_saved:
                on_saved()

        def follow(old: str, new: Optional[str]) -> int:
            n = 0
            for p in proj.transcripts_under(project):
                if self.active_doc is not None and Path(self.active_doc.path).resolve() == Path(p).resolve():
                    if attrlib.rename_key(self.active_doc, old, new) and self._commit(f"Attribute {old} → {new or '(deleted)'}") is not None:
                        n += 1
                    continue
                try:
                    doc = TranscriptDocument.load(p)
                    if attrlib.rename_key(doc, old, new):
                        doc.save(backup=True)
                        n += 1
                except Exception as exc:
                    self._append_log(f"Could not change {Path(p).name}: {exc}", "ERROR")
            return n

        def add_or_update():
            name = " ".join(v_name.get().split())
            if not name or name in attrlib.AUTO:
                lbl.config(text="Choose a name (Day, Group, Type and Date come from the folders).")
                return None
            choices = [c.strip() for c in v_choices.get().split(",") if c.strip()]
            sel = lst.curselection()
            old = st["defs"][sel[0]]["name"] if sel else None
            if old is not None and old != name:
                if any(d["name"] == name for d in st["defs"]):
                    lbl.config(text=f"There is already an attribute {name}.")
                    return None
                n = follow(old, name)
                st["defs"][sel[0]] = {"name": name, "choices": choices}
                lbl.config(text=f"Renamed {old} to {name} (in {n} transcript(s)).")
            elif old is not None:
                st["defs"][sel[0]] = {"name": name, "choices": choices}
                lbl.config(text=f"Saved {name}.")
            elif any(d["name"] == name for d in st["defs"]):
                idx = next(i for i, d in enumerate(st["defs"]) if d["name"] == name)
                st["defs"][idx] = {"name": name, "choices": choices}
                lbl.config(text=f"Saved {name}.")
            else:
                st["defs"].append({"name": name, "choices": choices})
                lbl.config(text=f"Added {name}.")
            save_defs()
            return True

        def delete():
            sel = lst.curselection()
            if not sel:
                return None
            name = st["defs"][sel[0]]["name"]
            if not self._confirm("Delete attribute", f"Delete {name} and its values in every transcript?", parent=win, danger=True):
                return None
            n = follow(name, None)
            del st["defs"][sel[0]]
            save_defs()
            lbl.config(text=f"Deleted {name} (from {n} transcript(s)).")
            return n

        def new():
            lst.selection_clear(0, tk.END)
            v_name.set("")
            v_choices.set("")

        lst.bind("<<ListboxSelect>>", pick)
        fill()
        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.pack(fill=tk.X, pady=(10, 0))
        self._tool(bar, "New", new).pack(side=tk.LEFT)
        self._tool(bar, "Save", add_or_update, primary=True).pack(side=tk.LEFT, padx=(6, 0))
        self._tool(bar, "Delete…", delete).pack(side=tk.LEFT, padx=(6, 0))
        self._tool(bar, "Close", win.destroy).pack(side=tk.RIGHT)
        return win, {"name": v_name, "choices": v_choices, "save": add_or_update, "delete": delete, "new": new, "list": lst, "state": st}

    # ================================================================== names and pseudonyms
    def _project_people(self, project: Path, rows: Optional[List[Dict]] = None) -> List[str]:
        data = proj.load_project(project / proj.PROJECT_FILE)
        people = list(data.get("speakers") or [])
        for lst in (data.get("group_speakers") or {}).values():
            people += lst
        for r in rows if rows is not None else self._overview_rows(project):
            people += r.get("speaker_names") or []
        return people

    def _names_dialog(self, project: Path, paths: Optional[List[Path]] = None, on_saved=None):
        """The study's names: rename someone throughout, give pseudonyms, export copies with pseudonyms."""
        api = NamesWindow(self, project, paths, on_saved)
        return api.win, api

    def _rename_throughout(self, project: Path, paths: List, old: str, new: str, protect: List[str] = ()) -> int:
        """Rename a person in these transcripts (speakers and text); each gets a backup and new exports. The open
        transcript gets an undo step."""
        changed = 0
        active = self.active_doc
        for p in paths:
            try:
                if active is not None and Path(active.path).resolve() == Path(p).resolve():
                    self.editor.autosave_edit(rerender=False)
                    res = nameslib.rename_in_doc(active, old, new, protect=protect)
                    if (res["speaker"] or res["text"]) and self._commit(f"Renamed {old} to {new} throughout") is not None:
                        changed += 1
                    continue
                doc = TranscriptDocument.load(Path(p))
                res = nameslib.rename_in_doc(doc, old, new, protect=protect)
                if res["speaker"] or res["text"]:
                    doc.save(backup=True)
                    doc.export_all()
                    changed += 1
            except Exception as exc:
                self._append_log(f"Could not rename in {Path(p).name}: {exc}", "ERROR")
        if active is not None:
            self.editor.render_doc(TranscriptDocument.load(Path(active.path)))
        self._append_log(f"Renamed {old} to {new} in {changed} transcript(s).", "SUCCESS")
        return changed

    def _export_pseudonymised(self, paths: List[Path], repl: Dict[str, str], target: Path) -> int:
        """Copies with pseudonyms (transcript file and its exports) into target/<name>/, the originals untouched."""
        n = 0
        target.mkdir(parents=True, exist_ok=True)
        for p in paths:
            try:
                doc = TranscriptDocument.load(Path(p))
                twin = nameslib.pseudonymised(doc, repl)
                base = doc.base_name
                for old, new in sorted(repl.items(), key=lambda kv: len(kv[0]), reverse=True):
                    base = nameslib.name_rx(old).sub(new, base)
                folder = target / base
                folder.mkdir(parents=True, exist_ok=True)
                twin.path = folder / f"{base}{TranscriptDocument.SUFFIX}"
                twin.data["base_name"] = base
                twin.save()
                twin.export_all()
                n += 1
            except Exception as exc:
                self._append_log(f"Could not export {Path(p).name} with pseudonyms: {exc}", "ERROR")
        self._append_log(f"Exported {n} transcript(s) with pseudonyms into {target}", "SUCCESS")
        return n


def overview_cell(r: Dict, c: str) -> str:
    """A cell of the overview as shown (and as the filter reads it)."""
    v = OverviewMixin._row_value(r, c)
    if c == "length":
        return short_ts(v)[:-2] if v else ""
    if c == "checked":
        return f"{v}%"
    if c == "codings":
        return str(v) if v else ""
    return str(v)


def overview_matches(r: Dict, words: List[str], cols: Sequence[str]) -> bool:
    """Every word of the filter must start a word of the row; a word followed by a number must be followed by it there
    too ("group 3" is Group 3, not Group 1 of a 13-minute session)."""
    if not words:
        return True
    hay = " | ".join(overview_cell(r, c) for c in cols).lower()
    i = 0
    while i < len(words):
        w = words[i]
        if i + 1 < len(words) and not w.isdigit() and words[i + 1].isdigit():
            if not re.search(r"(?<![\w])" + re.escape(w) + r"\s+" + re.escape(words[i + 1]) + r"(?!\d)", hay):
                return False
            i += 2
            continue
        if not re.search(r"(?<![\w])" + re.escape(w), hay):
            return False
        i += 1
    return True


def overview_sort_key(r: Dict, col: str):
    """Numbers before text, text in natural order (Group 2 before Group 10); ties by Day, Group, name."""
    v = OverviewMixin._row_value(r, col)
    tie = [proj.natural_key(str(OverviewMixin._row_value(r, c))) for c in ("a:Day", "a:Group", "name")]
    return ((0, v) if isinstance(v, (int, float)) else (1, proj.natural_key(str(v))), tie)


class OverviewWindow(dict):
    """Project ▸ Overview: the study's transcripts as one table (episodes folded under each), a filter, and what to do
    with the rows chosen. The window's state as a dict (what the tests read: "rows", "shown", "refresh", …)."""

    def __init__(self, app, project: Path):
        super().__init__(rows=[], shown=[], stop=threading.Event(), project=project, sort=("a:Day", False), iids={})
        self.app, self.project = app, project
        T = THEME
        bg = T["bg_panel"]
        win = self.win = app._dialog(f"Project — {proj.project_name(project)}", pad=(14, 12))
        top = tk.Frame(win, bg=bg)
        top.pack(fill=tk.X)
        app._label(top, proj.project_name(project), font="body_bold", bg=bg).pack(side=tk.LEFT)
        app._label(top, f"   {project}", font="small", fg=T["fg_dim"], bg=bg).pack(side=tk.LEFT)
        frow = tk.Frame(win, bg=bg)
        frow.pack(fill=tk.X, pady=(8, 0))
        app._label(frow, "Filter", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT)
        self.v_filter = tk.StringVar(value="")
        app._entry(frow, self.v_filter, font="small", width=40).pack(side=tk.LEFT, padx=6)
        app._label(frow, "e.g.  group 3 interview   ·   day 2   ·   clay", font="small", fg=T["fg_dim"],
                   bg=bg).pack(side=tk.LEFT)
        self.lbl_total = app._label(win, "", font="small_bold", bg=bg)
        self.lbl_total.pack(anchor="w", pady=(8, 4))
        self.body = tk.Frame(win, bg=bg)
        self.body.pack(fill=tk.BOTH, expand=True)
        self.v_filter.trace_add("write", lambda *a: self.show(self["rows"]))
        app._tool(top, "Refresh", self.refresh).pack(side=tk.RIGHT)
        self._build_buttons()
        win.protocol("WM_DELETE_WINDOW", self.close)  # (Escape too: it closes as the close button does)
        self.build_tree()
        self.update(refresh=self.refresh, open=self.open_selected, export=self.export_csv, lbl=self.lbl_total,
                    close=self.close, filter=self.v_filter, sort_by=self.sort_by, selected=self.selected, show=self.show)
        self.refresh()

    def _build_buttons(self):
        app, project = self.app, self.project
        again = lambda: self.refresh(background=False)
        bar = tk.Frame(self.win, bg=THEME["bg_panel"])
        bar.pack(fill=tk.X, pady=(8, 0))
        for i, (text, cmd) in enumerate((
                ("Open", self.open_selected),
                ("Set attribute…", self.set_attr),
                ("Attributes…", lambda: app._attributes_dialog(project, on_saved=again)),
                ("Names & pseudonyms…", lambda: app._names_dialog(project, [r["path"] for r in (self.selected() or self["shown"])],
                                                                  on_saved=again)),
                ("Project speakers…", lambda: app._project_speakers_dialog(project, on_saved=self.refresh)),
                ("Save as CSV", self.export_csv),
                ("Settings…", lambda: app._project_settings_dialog(on_saved=self.refresh)))):
            app._tool(bar, text, cmd, primary=i == 0).pack(side=tk.LEFT, padx=(6 if i else 0, 0))
        app._tool(bar, "Close", self.close).pack(side=tk.RIGHT)

    def _definitions(self):
        return attrlib.definitions(proj.load_project(self.project / proj.PROJECT_FILE))

    def columns(self) -> List[Tuple[str, str, int]]:
        settings = proj.project_settings(self.project)
        cols = [("name", "Transcript", 220)]
        cols += [(f"a:{lv}", lv, 120) for lv in settings["levels"]]
        cols += [("a:Type", "Type", 80), ("a:Date", "Date", 90), ("length", "Length", 70), ("checked", "Checked", 70),
                 ("codings", "Codings", 70), ("speakers", "Speakers", 180)]
        cols += [(f"a:{d['name']}", d["name"], 110) for d in self._definitions()]
        return cols

    def build_tree(self):
        body = self.body
        for w in body.winfo_children():
            w.destroy()
        cols = self["cols"] = self.columns()
        tree = ttk.Treeview(body, columns=[c for c, _, _ in cols[1:]], show="tree headings", height=18,
                            style="Queue.Treeview", selectmode="extended")
        tree.heading("#0", text=cols[0][1], command=lambda: self.sort_by("name"))
        tree.column("#0", width=cols[0][2], stretch=True)
        for c, title, w in cols[1:]:
            tree.heading(c, text=title, command=lambda c=c: self.sort_by(c))
            tree.column(c, width=w, anchor="w" if c.startswith("a:") or c == "speakers" else "center",
                        stretch=c == "speakers")
        sb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.bind("<Double-Button-1>", self.open_selected)
        tree.bind("<Return>", lambda e: (self.open_selected(e), "break")[-1])
        self["tree"] = tree
        return tree

    def sort_by(self, col: str):
        cur, desc = self["sort"]
        self["sort"] = (col, not desc if cur == col else False)
        self.show(self["rows"])

    def show(self, rows):
        self["rows"] = rows
        tree = self.get("tree") or self.build_tree()
        for item in tree.get_children():
            tree.delete(item)
        cols = self["cols"]
        blank = [""] * (len(cols) - 1)
        words = self.v_filter.get().lower().split()
        ok_rows = [r for r in rows if "error" not in r]
        col, desc = self["sort"]
        shown = sorted((r for r in ok_rows if overview_matches(r, words, [c for c, _, _ in cols])),
                       key=lambda r: overview_sort_key(r, col), reverse=desc)
        self["shown"] = shown
        iids = self["iids"] = {}
        for i, r in enumerate(shown):
            iid = f"r{i}"
            iids[iid] = r
            tree.insert("", tk.END, iid=iid, text=r["name"], values=[overview_cell(r, c) for c, _, _ in cols[1:]])
            for j, ep in enumerate(r.get("episodes") or []):
                eid = f"{iid}:{j}"
                iids[eid] = dict(r, episode=ep)
                tree.insert(iid, tk.END, iid=eid, text=f"▸ {ep['type']} {ep.get('label') or ''}", values=blank)
        for r in rows:
            if "error" in r:
                tree.insert("", tk.END, text=f"⚠ {r['name']} (could not read)", values=blank)
        if not rows:
            self.lbl_total.config(text="No transcripts in this folder yet. Set a task's output to this folder "
                                       "(Task Details ▸ Output), or move finished session folders into it.")
            return
        total_len = sum(r["length_s"] for r in shown)
        done = sum(r["length_s"] * r["checked_pct"] / 100 for r in shown)
        speakers = proj.load_project(self.project / proj.PROJECT_FILE)["speakers"]
        count = f"{len(shown)} of {len(ok_rows)} transcript(s)" if words else f"{len(ok_rows)} transcript(s)"
        self.lbl_total.config(text=f"{count}  ·  {short_ts(total_len)[:-2]} recorded  ·  "
                                   f"{(done * 100 / total_len) if total_len else 0:.0f}% checked  ·  "
                                   f"{sum(r.get('codings', 0) for r in shown)} codings  ·  "
                                   f"speakers: {', '.join(speakers) or 'none yet (Project speakers…)'}")

    def refresh(self, background: bool = True):
        self["stop"].set()
        stop = self["stop"] = threading.Event()
        self["tree"] = None
        app, project = self.app, self.project
        if not background:
            rows = app._overview_rows(project, stop=stop)
            self.show(rows)
            return rows
        self.lbl_total.config(text="Looking for transcripts…")
        results: "_queue.Queue" = _queue.Queue()
        app._background(lambda: app._overview_rows(project, stop=stop), results.put,
                        failed=lambda exc: (results.put([]), app._append_log(f"The overview: {exc}", "ERROR")),
                        what="The study overview")

        def poll():
            if stop.is_set() or not self.win.winfo_exists():
                return
            try:
                rows = results.get_nowait()
            except _queue.Empty:
                later(self.win, 120, poll)
                return
            self.show(rows)
        later(self.win, 120, poll)
        return None

    def selected(self) -> List[Dict]:
        tree = self.get("tree")
        out = []
        for iid in (tree.selection() if tree is not None else ()):
            r = self["iids"].get(iid.split(":")[0])
            if r is not None and r not in out:
                out.append(r)
        return out

    def open_selected(self, event=None):
        tree = self.get("tree")
        sel = tree.selection() if tree is not None else ()
        if not sel or sel[0] not in self["iids"]:
            return
        r = self["iids"][sel[0]]
        app = self.app
        app.editor.open_at(r["path"])
        if r.get("episode") and app.active_doc is not None:
            idx = app.active_doc.episode_segments(r["episode"])
            if idx:
                app.editor.open_at(r["path"], idx[0])

    def export_csv(self):
        if not self["rows"]:
            return
        target = self.project / "condense-overview.csv"
        proj.write_overview_csv(self["shown"] or self["rows"], target, extra=[d["name"] for d in self._definitions()])
        self.app._append_log(f"Project overview saved: {target}", "SUCCESS")
        self.lbl_total.config(text=self.lbl_total.cget("text") + f"  ·  saved {target.name}")

    def set_attr(self):
        rows = self.selected() or self["shown"]
        if rows:
            self.app._set_attribute_dialog(self.project, [r["path"] for r in rows],
                                           on_done=lambda: self.refresh(background=False))

    def close(self):
        self["stop"].set()
        self.win.destroy()


class NamesWindow(dict):
    """Names & pseudonyms: everyone in the study, their pseudonyms, rename throughout, export with pseudonyms. A dict
    with what the tests use: "state" ({"entries", "paths"}), "tree", "pseudonym", "set", "suggest", "rename", …"""

    def __init__(self, app, project: Path, paths: Optional[List[Path]] = None, on_saved=None):
        super().__init__()
        self.app, self.project, self.on_saved = app, project, on_saved
        T = THEME
        bg = T["bg_panel"]
        rows = app._overview_rows(project)
        data = proj.load_project(project / proj.PROJECT_FILE)
        st = self.st = {"entries": nameslib.merge_people(nameslib.name_list(data), app._project_people(project, rows)),
                        "paths": [Path(p) for p in (paths or [r["path"] for r in rows if "error" not in r])]}
        win = self.win = app._dialog("Names & pseudonyms")
        app._label(win, "Everyone in the study, from the speaker lists and transcripts. Rename throughout changes a name "
                        "in every transcript (speakers and where it is said); pseudonyms change nothing here and are "
                        "used by exports with pseudonyms.", font="small", fg=T["fg_secondary"], bg=bg,
                   wraplength=560, justify=tk.LEFT).pack(anchor="w")
        tree = self.tree = ttk.Treeview(win, columns=("pseudonym",), show="tree headings", height=12,
                                        style="Queue.Treeview", selectmode="browse")
        tree.heading("#0", text="Name")
        tree.heading("pseudonym", text="Pseudonym")
        tree.column("#0", width=240)
        tree.column("pseudonym", width=200)
        tree.pack(fill=tk.BOTH, expand=True, pady=(8, 4))
        form = tk.Frame(win, bg=bg)
        form.pack(fill=tk.X)
        self.v_ps, self.v_prefix = tk.StringVar(value=""), tk.StringVar(value="P")
        app._label(form, "Pseudonym", font="small", fg=T["fg_secondary"], bg=bg).pack(side=tk.LEFT)
        ent = app._entry(form, self.v_ps, font="small", width=22)
        ent.pack(side=tk.LEFT, padx=6)
        self.lbl = app._label(win, "", font="small", fg=T["fg_secondary"], bg=bg, wraplength=560, justify=tk.LEFT)
        tree.bind("<<TreeviewSelect>>", self.pick)
        ent.bind("<Return>", lambda e: (self.set_pseudonym(e), "break")[-1])
        app._tool(form, "Set", self.set_pseudonym).pack(side=tk.LEFT)
        app._tool(form, "Give the rest pseudonyms", self.suggest).pack(side=tk.LEFT, padx=(12, 4))
        app._entry(form, self.v_prefix, font="small", width=5).pack(side=tk.LEFT)
        self.lbl.pack(anchor="w", pady=(6, 0))
        bar = tk.Frame(win, bg=bg)
        bar.pack(fill=tk.X, pady=(10, 0))
        app._tool(bar, "Add name…", lambda: self.add()).pack(side=tk.LEFT)
        app._tool(bar, "Rename throughout…", lambda: self.rename()).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, f"Export {len(st['paths'])} with pseudonyms…", lambda: self.export(),
                  primary=True).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Close", win.destroy).pack(side=tk.RIGHT)
        self.fill()
        if st["entries"] != nameslib.name_list(data):
            self.save_list()  # people found in the speaker lists and transcripts join the list
        self.update(state=st, tree=tree, pseudonym=self.v_ps, set=self.set_pseudonym, suggest=self.suggest,
                    rename=self.rename, export=self.export, prefix=self.v_prefix, add=self.add)

    def _say(self, text: str, fg: str = "fg_secondary"):
        self.lbl.config(text=text, fg=THEME[fg])

    def fill(self):
        tree = self.tree
        sel = tree.selection()
        for i in tree.get_children():
            tree.delete(i)
        for k, e in enumerate(self.st["entries"]):
            tree.insert("", tk.END, iid=str(k), text=e["name"], values=(e.get("pseudonym") or "",))
        if sel and sel[0] in tree.get_children():
            tree.selection_set(sel[0])

    def current(self) -> Optional[Dict]:
        sel = self.tree.selection()
        return self.st["entries"][int(sel[0])] if sel else None

    def save_list(self):
        proj.update_project(self.project, names=[e for e in self.st["entries"] if e["name"]])
        if self.on_saved:
            self.on_saved()

    def pick(self, _e=None):
        self.v_ps.set((self.current() or {}).get("pseudonym") or "")

    def set_pseudonym(self, _e=None):
        e = self.current()
        if e is None:
            return None
        ps = nameslib.clean(self.v_ps.get())
        clash = next((o["name"] for o in self.st["entries"]
                      if o is not e and ps and (o.get("pseudonym") == ps or o["name"] == ps)), None)
        if clash:
            self._say(f"{ps} is already used for {clash}: pseudonyms must tell people apart.", "warn")
            return None
        e["pseudonym"] = ps
        self.save_list()
        self.fill()
        self._say(f"{e['name']} → {ps or '(none)'}")
        return True

    def suggest(self):
        self.st["entries"] = nameslib.suggest(self.st["entries"], prefix=self.v_prefix.get().strip() or "P")
        self.save_list()
        self.fill()
        self._say("Pseudonyms given to everyone without one.")

    def add(self, name: Optional[str] = None):
        if name is None:
            name = simpledialog.askstring("Add name", "A person who is named in the transcripts (e.g. a full name, "
                                                      "a teacher who is talked about):", parent=self.win)
        name = nameslib.clean(name)
        if not name or any(e["name"] == name for e in self.st["entries"]):
            return None
        self.st["entries"].append({"name": name, "pseudonym": ""})
        self.save_list()
        self.fill()
        self._say(f"Added {name}.")
        return True

    def rename(self, new: Optional[str] = None):
        app, project, e = self.app, self.project, self.current()
        if e is None:
            return None
        old = e["name"]
        if new is None:
            new = simpledialog.askstring("Rename throughout", f"New name for {old} — in every transcript of the study:",
                                         initialvalue=old, parent=self.win)
        new = nameslib.clean(new)
        if not new or new == old:
            return None
        all_paths = [r["path"] for r in app._overview_rows(project) if "error" not in r]
        protect = nameslib.protect_for(old, self.st["entries"])
        preview = nameslib.rename_preview(all_paths, old, protect)
        n_spk = sum(v["speaker"] for v in preview.values())
        n_txt = sum(v["text"] for v in preview.values())
        kept = f"\n\nLeft alone where it is part of: {', '.join(protect)}." if protect else (
            "\n\nIf someone else has this name as part of theirs (e.g. a full name said in the text), add that "
            "person with Add name… first, so it is left alone.")
        if not app._confirm("Rename throughout", f"Rename {old} to {new} in {len(preview)} transcript(s): "
                                                 f"{n_spk} speaker label(s) and {n_txt} time(s) said in the text, and in "
                                                 f"the project's speaker lists.{kept}\n\nEach transcript keeps a backup.",
                            parent=self.win, danger=True):
            return None
        changed = app._rename_throughout(project, list(preview), old, new, protect)
        nameslib.rename_in_project_file(project, old, new)
        self.st["entries"] = nameslib.merge_people(nameslib.name_list(proj.load_project(project / proj.PROJECT_FILE)),
                                                   app._project_people(project))
        self.fill()
        self._say(f"Renamed {old} to {new} in {changed} transcript(s).", "ok")
        if self.on_saved:
            self.on_saved()
        return changed

    def export(self, target: Optional[Path] = None):
        app, entries = self.app, self.st["entries"]
        repl = nameslib.mapping(entries)
        missing = [e["name"] for e in entries if not e.get("pseudonym")]
        if missing and target is None and not app._confirm(
                "Export with pseudonyms", f"{len(missing)} name(s) have no pseudonym and stay as they are: "
                f"{', '.join(missing[:6])}{' …' if len(missing) > 6 else ''}.\n\nExport anyway?", parent=self.win):
            return None
        if target is None:
            default = self.project / f"Pseudonymised {date.today().isoformat()}"
            d = app._ask_directory("Export copies with pseudonyms into", str(default.parent))
            if not d:
                return None
            target = Path(d) / default.name if Path(d) == self.project else Path(d)
        done = app._export_pseudonymised(self.st["paths"], repl, Path(target))
        self._say(f"{done} transcript(s) exported with pseudonyms into {target}.", "ok")
        return done

