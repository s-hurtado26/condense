"""Writing the Word reports of Export ▾ ▸ Report… (core/comment_report.py) in the background — and, if chosen, the
same entries as a spreadsheet and the pictures full size in a folder — with the status line and the bar saying how
far; the choices the Report dialog (report_ui.py) shows for screenshots and passages; the project's pseudonyms.
"""
import queue
import threading

from condense.core import comment_report as crep
from condense.core import names as nameslib
from condense.core import project as proj
from condense.gui._common import *  # noqa: F401,F403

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

    def _report_picture_files(self, sessions, folder: Path, msgs=None) -> List[Path]:
        from condense.core import pictures as piclib
        written: List[Path] = []
        for k, sess in enumerate(sessions):
            doc = sess.get("doc") or TranscriptDocument.load(Path(sess["path"]))
            if msgs is not None:
                msgs.put(("progress", f"Pictures full size {k + 1} of {len(sessions)}"))
            written += piclib.save_images(doc, folder if len(sessions) == 1 else folder / doc.base_name)["images"]
        return written

    def _comment_report_export(self, sessions, target: Path, include, frames: int, passage: str, repl, order, sheet,
                               attrs, title: str = "", label=None, wait: bool = False, open_after: bool = True,
                               images_dir: Optional[Path] = None, **more):
        """Write it in the background (each frame takes ffmpeg a moment); the status line and the bar say how far. With
        images_dir, the sessions' pictures full size in that folder too (a folder per transcript when there are several)."""
        msgs: "queue.Queue" = queue.Queue()
        cb = self._cd_codebook()
        out: Dict = {}

        def work():
            try:
                out["res"] = crep.export(sessions, target, cb, include, frames, passage, repl, order, sheet, attrs, title,
                                         progress=lambda m: msgs.put(("progress", m)), project=self._cd_project(), **more)
                if images_dir is not None:
                    out["res"]["images"] = self._report_picture_files(sessions, Path(images_dir), msgs)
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
                     + (f" and {Path(sheet).name}" if sheet else "")
                     + (f"; {len(res['images'])} picture(s) full size in {Path(images_dir).name}" if images_dir else ""))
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
