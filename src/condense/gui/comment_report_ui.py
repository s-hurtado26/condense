"""The comment report dialog: which transcripts (this one, or the project's — narrowed by Day, Group, Type), what goes
in (comments, coding memos, segment notes), how many video frames, how much of the passage, pseudonyms, grouping;
writes the Word report (core/comment_report.py) in the background and, if chosen, the same entries as a spreadsheet.
"""
import queue
import threading

from condense.core import comment_report as crep
from condense.core import commentary as cm
from condense.core import names as nameslib
from condense.core import project as proj
from condense.gui._common import *  # noqa: F401,F403
from condense.gui.widgets import FlowFrame

FRAME_CHOICES = ((0, "none"), (1, "1 (middle)"), (2, "2 (start, end)"), (3, "3 (start, middle, end)"))
PASSAGE_CHOICES = (("none", "none"), ("short", f"the first {crep.SHORT_TURNS} turns"), ("full", "all of it"))


class CommentReportMixin:
    def _comment_report_pseudonyms(self, project) -> Dict[str, str]:
        if project is None:
            return {}
        try:
            return nameslib.mapping(nameslib.name_list(proj.load_project(Path(project) / proj.PROJECT_FILE)))
        except Exception:  # noqa: BLE001
            return {}

    def _comment_report_dialog(self):
        doc = self.active_doc
        project = self._cd_project()
        if doc is None and project is None:
            self.lbl_status.config(text="Open a transcript (or a project) first.")
            return None
        T = THEME
        bg = T["bg_panel"]
        win = tk.Toplevel(self)
        win.title("Comment report (Word)")
        win.configure(bg=bg, padx=16, pady=14)
        self._label(win, "Each comment as an entry of a Word document: its time range, video frames, what you wrote, the "
                         "codes in that stretch and the passage — for any length of comment. Optionally the same entries as "
                         "a spreadsheet to sort and filter.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=560,
                    justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        s = self.settings
        st: Dict = {"win": win}
        st.update(self._transcript_picker(win, bg, order_key="comment_report_order"))
        sessions, levels, attrs = st["sessions"], st["levels"], st["attributes"]
        # what goes in
        inc = s.get("comment_report_include") or ["comment"]
        st["include"] = {}
        line = tk.Frame(win, bg=bg)
        line.pack(fill=tk.X, pady=(10, 0))
        self._label(line, "With", font="small", bg=bg).pack(side=tk.LEFT)
        for key, label in (("comment", "comments"), ("memo", "coding memos"), ("note", "segment notes")):
            v = tk.BooleanVar(value=key in inc)
            st["include"][key] = v
            self._check(line, label, v, bg=bg, font="small").pack(side=tk.LEFT, padx=(8, 0))
        st["frames"] = tk.IntVar(value=int(s.get("comment_report_frames", 2)))
        frow = tk.Frame(win, bg=bg)
        frow.pack(fill=tk.X, pady=(6, 0))
        self._label(frow, "Video frames", font="small", bg=bg).pack(side=tk.LEFT)
        for n, label in FRAME_CHOICES:
            self._radio(frow, label, st["frames"], n).pack(side=tk.LEFT, padx=(8, 0))
        self._label(win, "A comment shorter than 20 s gets one frame, from its middle.", font="small", fg=T["fg_dim"],
                    bg=bg).pack(anchor="w")
        st["passage"] = tk.StringVar(value=s.get("comment_report_passage") or "short")
        prow = tk.Frame(win, bg=bg)
        prow.pack(fill=tk.X, pady=(6, 0))
        self._label(prow, "Transcript of the stretch", font="small", bg=bg).pack(side=tk.LEFT)
        for key, label in PASSAGE_CHOICES:
            self._radio(prow, label, st["passage"], key).pack(side=tk.LEFT, padx=(8, 0))
        repl = self._comment_report_pseudonyms(project)
        st["repl"] = repl
        st["pseudo"] = tk.BooleanVar(value=bool(repl) and bool(s.get("comment_report_pseudonyms", True)))
        cb_pseudo = self._check(win, f"With pseudonyms ({len(repl)} set in Project ▸ Names)" if repl
                                else "With pseudonyms (none set yet: Project ▸ Names)", st["pseudo"], bg=bg, font="small")
        cb_pseudo.pack(anchor="w", pady=(8, 0))
        if not repl:
            cb_pseudo.configure(state=tk.DISABLED)
        st["sheet"] = tk.BooleanVar(value=bool(s.get("comment_report_sheet", True)))
        self._check(win, "Also a spreadsheet with the same entries (.xlsx beside the Word file)" if cm.can_write_xlsx()
                    else "Also a spreadsheet with the same entries (.csv beside the Word file)", st["sheet"], bg=bg,
                    font="small").pack(anchor="w")
        st["progress"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["progress"].pack(anchor="w", pady=(8, 0))
        brow = tk.Frame(win, bg=bg)
        brow.pack(fill=tk.X, pady=(10, 0))

        def chosen_sessions(scope: str) -> List[Dict]:
            st["scope"].set(scope)
            return st["chosen"]()

        def go(target: Optional[Path] = None, wait: bool = False, open_after: bool = True):
            scope = st["scope"].get()
            include = [k for k, v in st["include"].items() if v.get()]
            if not include:
                st["progress"].config(text="Choose what to include.")
                return None
            chosen = chosen_sessions(scope)
            if not chosen:
                st["progress"].config(text="No transcript is ticked.")
                return None
            if target is None:
                base = doc.base_name if scope == "doc" and doc is not None else (project.name if project else "comments")
                folder = (Path(doc.path).parent if scope == "doc" and doc is not None else project) or Path.home()
                name = filedialog.asksaveasfilename(parent=win, title="Save the comment report", initialdir=str(folder),
                                                    initialfile=f"{base}_comments.docx", defaultextension=".docx",
                                                    filetypes=[("Word", "*.docx")])
                if not name:
                    return None
                target = Path(name)
            target = Path(target)
            sheet = None
            if st["sheet"].get():
                sheet = target.with_suffix(".xlsx" if cm.can_write_xlsx() else ".csv")
            order = list(levels) if st["order"].get() == "project" else list(reversed(levels))
            frames, passage = int(st["frames"].get()), st["passage"].get()
            pseudo = bool(st["pseudo"].get()) and bool(repl)
            self.settings.update(comment_report_include=include, comment_report_frames=frames, comment_report_passage=passage,
                                 comment_report_order=st["order"].get(), comment_report_sheet=bool(st["sheet"].get()),
                                 comment_report_pseudonyms=bool(st["pseudo"].get()) if repl else
                                 self.settings.get("comment_report_pseudonyms", True))
            what = (doc.base_name if scope == "doc" and doc is not None else project.name if project else "")
            return self._comment_report_export(chosen, target, include, frames, passage, repl if pseudo else {}, order,
                                               sheet, attrs, title=f"Comments — {what}" if what else "Comments",
                                               label=st["progress"], wait=wait, open_after=open_after)

        btn = self._tool(brow, "Export…", lambda: go(), primary=True)
        btn.pack(side=tk.RIGHT)
        self._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        st["go"] = go
        st["sessions"] = chosen_sessions
        win.bind("<Escape>", lambda e: win.destroy())
        return win, st

    def _comment_report_export(self, sessions, target: Path, include, frames: int, passage: str, repl, order, sheet,
                               attrs, title: str = "", label=None, wait: bool = False, open_after: bool = True):
        """Write it in the background (each frame takes ffmpeg a moment); the status line and the bar say how far."""
        msgs: "queue.Queue" = queue.Queue()
        cb = self._cd_codebook()
        out: Dict = {}

        def work():
            try:
                out["res"] = crep.export(sessions, target, cb, include, frames, passage, repl, order, sheet, attrs, title,
                                         progress=lambda m: msgs.put(("progress", m)), project=self._cd_project())
            except Exception as exc:  # noqa: BLE001  (e.g. the file is open in Word: Windows locks it)
                out["error"] = str(exc)
            msgs.put(("done", None))

        def show(text):
            self.lbl_status.config(text=text)
            if label is not None:
                try:
                    label.config(text=text)
                except Exception:  # noqa: BLE001
                    pass

        def finish():
            self._progress(None)
            if "error" in out:
                show(f"Could not write the comment report: {out['error']}")
            else:
                res = out["res"]
                show(f"Comment report: {res['entries']} entries from {res['sessions']} transcript(s)"
                     + (f", {res['frames']} frames" if res.get("frames") else "") + f" → {Path(target).name}"
                     + (f" and {Path(sheet).name}" if sheet else ""))
                if open_after:
                    self._open_externally(Path(target))
            return out.get("res")

        def progress(m: str):
            show(m)
            mm = re.search(r"(\d+) of (\d+)$", m)
            if mm:
                self._progress(int(mm.group(1)) / max(1, int(mm.group(2))))

        def poll():
            try:
                while True:
                    kind, m = msgs.get_nowait()
                    if kind == "progress":
                        progress(m)
                    else:
                        finish()
                        return
            except queue.Empty:
                pass
            self.after(150, poll)

        if wait:
            work()
            while True:
                kind, m = msgs.get()
                if kind == "done":
                    return finish()
        show("Writing the comment report…")
        threading.Thread(target=work, daemon=True).start()
        self.after(150, poll)
        return None
