"""Export ▾ ▸ Video…: one place for every video Condense makes from a transcript — which transcripts (the shared
picker), then what kind: a copy for MAXQDA and any player (H.264), with subtitles (a track or burned in), without the
cut parts (a trimmed video with a transcript timed to it), or the interviews and phases as clips. Each kind then has
its own options, as before.
"""
from pathlib import Path
from typing import Dict
import tkinter as tk
from condense.gui.theme import THEME

KINDS = (("maxqda", "A copy for MAXQDA and any player (H.264 MP4, 720p or 1080p)", True),
         ("subtitles", "With subtitles — a subtitle track, or burned into the picture", True),
         ("trimmed", "Without the cut parts — a trimmed video, and a transcript timed to it", False),
         ("episodes", "The interviews and phases as clips, each with its own transcript (Episodes)", False))
# the same kinds by their short names, where a menu elsewhere mirrors this window (the project panel's Export Video)
SHORT = {"maxqda": "A copy for MAXQDA (H.264)", "subtitles": "With subtitles"}


class VideoExportMixin:
    def _video_export_dialog(self):
        doc = self.active_doc
        project = self.code_mode.project()
        if doc is None and project is None:
            self.lbl_status.config(text="Open a transcript (or a project) first.")
            return None
        T = THEME
        bg = T["bg_panel"]
        win = self._dialog("Video", bg=bg)
        st: Dict = {"win": win}
        self._label(win, "Videos made from your transcripts. The originals are not changed.", font="small",
                    fg=T["fg_secondary"], bg=bg, anchor="w").pack(fill=tk.X)
        st.update(self._transcript_picker(win, bg))
        st["kind"] = tk.StringVar(value=self.settings.get("video_export_kind") or "maxqda")
        self._label(win, "What", font="small", bg=bg).pack(anchor="w", pady=(10, 0))
        for key, label, many in KINDS:
            self._radio(win, label + ("" if many else "  (the open transcript)"), st["kind"], key).pack(anchor="w")
        st["msg"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["msg"].pack(anchor="w", pady=(8, 0))
        brow = tk.Frame(win, bg=bg)
        brow.pack(fill=tk.X, pady=(8, 0))

        def go():
            kind = st["kind"].get()
            self.settings["video_export_kind"] = kind
            many = next(m for k, _l, m in KINDS if k == kind)
            if not many:
                if self.active_doc is None:
                    st["msg"].config(text="Open the transcript first (this one works on the open transcript).")
                    return None
                win.destroy()
                return self._export_trimmed_dialog() if kind == "trimmed" else self._episodes_dialog()
            sessions = st["chosen"]()
            paths = [Path(s.get("path") or s["doc"].path) for s in sessions if s.get("path") or s.get("doc") is not None]
            if not paths:
                st["msg"].config(text="No transcript is ticked.")
                return None
            win.destroy()
            return self._maxqda_copy_dialog(paths) if kind == "maxqda" else self._subtitles_dialog(paths)

        self._tool(brow, "Next…", go, primary=True).pack(side=tk.RIGHT)
        self._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT, padx=6)
        st["go"] = go
        self._video_export_win = st
        return st
