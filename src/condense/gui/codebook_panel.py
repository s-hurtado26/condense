"""Codebook panel in the side bar: tree, search, adding/editing/merging/deleting codes (part of CodeMode)."""
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import simpledialog, ttk

from condense.core import coding as cod
from condense.core import project as proj
from condense.core.transcript import TranscriptDocument
from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME


class CodebookPanelPart:
    """Codebook tree UI and code management dialogs for CodeMode."""

    # ================================================================== codebook panel
    def selected_code(self) -> Optional[str]:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _exact_counts(self, project: Path) -> Dict[str, int]:
        """The counts now (not the ones being counted in the background): before merging or deleting a code."""
        try:
            return cod.counts(project, cache=proj.RowCache(self.app._overview_cache(project).path))
        except Exception:
            return cod.counts(project)

    def _recount(self, project: Path, wait: bool = False):
        """Count the codings of every transcript in the background (from the overview's cache: only changed
        transcripts are read); the codebook shows at once and gets its numbers when they are ready."""
        if self.__dict__.get("_counting") == str(project):
            return None
        self._counting = str(project)
        if self.__dict__.get("_counts") is None:
            self._counts = {}
        own = cod.counts(project, paths=[self.app.active_doc.path]) if self.app.active_doc is not None else {}
        cache_path = self.app._overview_cache(project).path

        def done(counts):
            self._counting = None
            if counts is not None and self.project() == project:
                self._counts = counts
                self.fill_codebook()
            return counts

        def failed(exc):
            self._counting = None  # (the codebook keeps the numbers it has; the next change counts again)
            self.app._append_log(f"Could not count the codings of the project: {exc}", "WARN")
            return None

        if own:  # this transcript's numbers right away, the project's when counted
            for code, n in own.items():
                self._counts[code] = max(self._counts.get(code, 0), n)
        return self.app._background(lambda: cod.counts(project, cache=proj.RowCache(cache_path)), done, failed,
                                "Counting the codings", wait=wait)

    def fill_codebook(self, recount: bool = False):
        cb = self.codebook()
        tree = self.tree
        keep = self.selected_code()
        for iid in tree.get_children():
            tree.delete(iid)
        if cb is None:
            return
        if recount or self.__dict__.get("_counts") is None:
            self._recount(cb.path.parent)
        counts = self.__dict__.get("_counts") or {}
        q = self._var_search.get().strip().lower()
        shown_on_tl = set(self.app.timeline.shown_codes()) if self.app.timeline.__dict__.get("state") is not None else set()
        shown = set()
        if q:  # a match and the codes above it
            for c in cb.codes:
                if q in c["name"].lower():
                    cur = c
                    while cur is not None:
                        shown.add(cur["id"])
                        cur = cb.get(cur["parent"]) if cur.get("parent") else None
        for depth, c in cb.ordered():
            if q and c["id"] not in shown:
                continue
            tag = f"col{c['color']}"
            tree.tag_configure(tag, foreground=c["color"])
            parent = c.get("parent") or ""
            if parent and not tree.exists(parent):
                parent = ""
            n = counts.get(c["id"], 0)
            lane = "  ◉" if c["id"] in shown_on_tl else ""
            tree.insert(parent, tk.END, iid=c["id"], text=f"■ {c['name']}{lane}", values=(n or "",), open=True, tags=(tag,))
        if keep and tree.exists(keep):
            tree.selection_set(keep)
        if not cb.codes:
            self._lbl_info.config(text="No codes yet. Select some words and press N (or + Code) to start the codebook.")

    def _show_code_info(self):
        cb, cid = self.codebook(), self.selected_code()
        c = cb.get(cid) if cb and cid else None
        if c is None:
            self._lbl_info.config(text="")
            return
        parts = [cb.path_name(cid)]
        for k, label in (("definition", "Definition"), ("use_when", "Use when"), ("not_when", "Not when"), ("example", "Example"), ("memo", "Memo")):
            if c.get(k):
                parts.append(f"{label}: {c[k]}")
        self._lbl_info.config(text="\n".join(parts))

    def _code_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
        m = PopupMenu(self.app)
        if iid:
            m.add_command(label="Code the selection (or the marked range) with it", command=lambda: self.apply(iid))
            on = iid in self.app.timeline.shown_codes()
            m.add_command(label="Hide from the timeline" if on else "Show on the timeline", command=lambda: self.app.timeline.set_shown(iid, not on))
            m.add_command(label="New subcode…", command=lambda: self.new_code(parent=iid))
            m.add_command(label="Edit…", command=lambda: self.edit_code(iid))
            m.add_command(label="Its passages across the project…", command=lambda: self.app._retrieval_window([iid]))
            m.add_command(label="Merge into another code…", command=lambda: self.merge_dialog(iid))
            m.add_command(label="Delete…", command=lambda: self.delete_code(iid))
            m.add_separator()
        m.add_command(label="New code…", command=lambda: self.new_code(parent=None))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return m

    def code_choices(self) -> List[Tuple[str, str]]:
        cb = self.codebook()
        return [(c["id"], ("   " * d) + c["name"]) for d, c in cb.ordered()] if cb else []

    def new_code(self, parent: Optional[str] = None, apply: bool = False, name: Optional[str] = None):
        cb = self.codebook()
        if cb is None:
            return None
        if apply and not self.selection_words() and self.app.timeline.mark() is None:
            self._lbl_doc.config(text="Select the words to code first, or mark a range on the timeline.")
            return None
        where = f" under “{cb.get(parent)['name']}”" if parent and cb.get(parent) else ""
        if name is None:
            name = simpledialog.askstring("New code", f"Name of the new code{where}:", parent=self.app)
        if not name:
            return None
        try:
            cid = cb.add(name, parent=parent)
        except ValueError as exc:
            self.app._report_error("New code", str(exc), parent=self.app)
            return None
        cb.save()
        self.fill_codebook()
        self.tree.selection_set(cid)
        if apply:
            self.apply(cid)
        return cid

    def edit_code(self, cid: Optional[str]):
        cb = self.codebook()
        c = cb.get(cid) if cb and cid else None
        if c is None:
            return None
        T = THEME
        win = self.app._dialog(f"Code — {c['name']}")
        v_name = tk.StringVar(value=c["name"])
        others = [(i, n) for i, n in self.code_choices() if i != cid and i not in cb.descendants(cid)]
        TOP = "(top level)"
        v_parent = tk.StringVar(value=next((n.strip() for i, n in others if i == c.get("parent")), TOP))
        v_color = tk.StringVar(value=c["color"])
        r = 0
        for label, widget in (("Name", self.app._entry(win, v_name, font="small", width=44)),
                              ("Under", ttk.Combobox(win, textvariable=v_parent, values=[TOP] + [n.strip() for _, n in others], state="readonly",
                                                     width=42, font=self.app.f["small"]))):
            self.app._label(win, label, font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
            widget.grid(row=r, column=1, sticky="we", pady=3)
            r += 1
        crow = tk.Frame(win, bg=T["bg_panel"])
        self.app._label(win, "Colour", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
        crow.grid(row=r, column=1, sticky="w", pady=3)
        swatches = []
        for col in cod.COLORS:
            sw = tk.Label(crow, text="  ", bg=col, cursor="hand2", relief=tk.FLAT, highlightthickness=2,
                          highlightbackground=T["fg_primary"] if col == v_color.get() else T["bg_panel"])
            sw.pack(side=tk.LEFT, padx=1)
            sw.bind("<Button-1>", lambda e, col=col: (v_color.set(col), [s.config(highlightbackground=T["fg_primary"] if s.cget("bg") == col else T["bg_panel"]) for s in swatches]))
            swatches.append(sw)
        r += 1
        texts = {}
        for key, label in (("definition", "Definition"), ("use_when", "Use when"), ("not_when", "Not when"), ("example", "Example"), ("memo", "Memo")):
            self.app._label(win, label, font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="nw", padx=(0, 8), pady=3)
            box = tk.Text(win, height=4 if key == "memo" else 2, width=52, wrap=tk.WORD, font=self.app.f["small"], bg=T["bg_input"],
                          fg=T["fg_primary"], insertbackground=T["fg_primary"], relief=tk.FLAT, highlightthickness=1,
                          highlightbackground=T["border"])
            box.insert("1.0", c.get(key, ""))
            box.grid(row=r, column=1, sticky="we", pady=3)
            texts[key] = box
            r += 1
        lbl_err = self.app._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        lbl_err.grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1

        def save():
            parent = next((i for i, n in others if n.strip() == v_parent.get()), None)
            fields = {k: " ".join(t.get("1.0", "end-1c").split()) if k != "memo" else t.get("1.0", "end-1c").strip() for k, t in texts.items()}
            try:
                if parent != c.get("parent"):
                    cb.move(cid, parent)
                cb.update(cid, name=v_name.get(), color=v_color.get(), **fields)
            except ValueError as exc:
                lbl_err.config(text=str(exc))
                return False
            cb.save()
            win.destroy()
            self.fill_codebook()
            self._show_code_info()
            if self.app.active_doc is not None and self.visible():
                self.render(self.app.active_doc)
            return True

        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.grid(row=r, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self.app._tool(bar, "Cancel", win.destroy).pack(side=tk.LEFT, padx=(0, 6))
        self.app._tool(bar, "Save", save, primary=True).pack(side=tk.LEFT)
        return win, {"name": v_name, "parent": v_parent, "color": v_color, "texts": texts, "save": save, "error": lbl_err}

    def _save_other(self, doc, message: str):
        """Save a transcript changed outside the editor (merging or deleting codes): backup and an undo step."""
        previous = doc.path.read_text(encoding="utf-8") if doc.path.exists() else None
        doc.save(backup=True)
        if previous is not None:
            self.app._push_undo(doc.path, message, previous)

    def merge_dialog(self, cid: Optional[str], target: Optional[str] = None):
        cb = self.codebook()
        c = cb.get(cid) if cb and cid else None
        if c is None:
            return None
        choices = [(i, n) for i, n in self.code_choices() if i != cid and i not in cb.descendants(cid)]
        if target is None:
            T = THEME
            win = self.app._dialog("Merge code")
            self.app._label(win, f"All codings of “{c['name']}” (and its subcodes, which move along) go to:", font="small",
                        bg=T["bg_panel"]).pack(anchor="w")
            v = tk.StringVar(value="")
            ttk.Combobox(win, textvariable=v, values=[n.strip() for _, n in choices], state="readonly", width=40, font=self.app.f["small"]).pack(anchor="w", pady=8)
            bar = tk.Frame(win, bg=T["bg_panel"])
            bar.pack(fill=tk.X)
            go = lambda: (win.destroy(), self.merge_dialog(cid, next((i for i, n in choices if n.strip() == v.get()), None)))
            self.app._tool(bar, "Cancel", win.destroy).pack(side=tk.RIGHT)
            self.app._tool(bar, "Merge", go, primary=True).pack(side=tk.RIGHT, padx=(0, 6))
            return win, {"var": v, "go": go}
        if cb.get(target) is None:
            return None
        n = self._exact_counts(cb.path.parent).get(cid, 0)
        if not self.app._confirm("Merge code", f"Merge “{c['name']}” into “{cb.get(target)['name']}”?\n\n{n} coding(s) change code. Its "
                                   "subcodes move under the new code. Each changed transcript keeps a backup and can be undone "
                                   "when open; the codebook change is recorded in its log.", parent=self.app, danger=True):
            return None
        self._flush_active()
        moved = cod.recode_everywhere(cb.path.parent, {cid: target}, save_doc=self._save_other)
        for child in cb.children(cid):
            cb.move(child["id"], target)
        memo = c.get("memo")
        cb.remove(cid)
        if memo:
            t = cb.get(target)
            cb.update(target, memo=((t.get("memo") or "") + f"\n[merged from {c['name']}] {memo}").strip())
        cb._log("merge", code=cid, into=target, codings=moved)
        cb.save()
        self._after_project_change(f"Merged “{c['name']}” into “{cb.get(target)['name']}” ({moved} coding(s)).")
        return moved

    def delete_code(self, cid: Optional[str]):
        cb = self.codebook()
        c = cb.get(cid) if cb and cid else None
        if c is None:
            return None
        ids = [cid] + cb.descendants(cid)
        counts = self._exact_counts(cb.path.parent)
        n = sum(counts.get(i, 0) for i in ids)
        sub = f" and its {len(ids) - 1} subcode(s)" if len(ids) > 1 else ""
        if not self.app._confirm("Delete code", f"Delete “{c['name']}”{sub}?" + (f"\n\nIts {n} coding(s) are removed from the transcripts "
                                   "(each keeps a backup and can be undone when open)." if n else ""), parent=self.app, danger=True):
            return None
        self._flush_active()
        if True:  # every transcript is checked, whatever the (cached) count said
            from condense.core.transcript import TranscriptDocument as TD
            for p in cod.project_transcripts(cb.path.parent):
                try:
                    doc = TD.load(p)
                except Exception:
                    continue
                before = len(cod.codings(doc))
                doc.data["codings"] = [k for k in cod.codings(doc) if k["code"] not in ids]
                if len(cod.codings(doc)) < before:
                    doc.log_edit("uncode_code", codes=ids, codings=before - len(cod.codings(doc)))
                    self._save_other(doc, f"Code “{c['name']}” deleted")
        cb.remove(cid)
        cb.save()
        self._after_project_change(f"Deleted “{c['name']}”{sub}.")
        return ids

    def _flush_active(self):
        """Pending text edits in the editor are saved before codes are changed in the files."""
        if self.app.active_doc is not None:
            self.app.editor.autosave_edit(rerender=False)

    def _after_project_change(self, message: str):
        self._counts = None
        if self.app.active_doc is not None:
            self.app.active_doc = TranscriptDocument.load(self.app.active_doc.path)  # the file was changed on disk
            self.app.editor.rerender()
        self.refresh()
        self.app._append_log(message, "INFO")

