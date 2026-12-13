"""Videos & clips: everything with a picture or a sound of its own that belongs to the open transcript, in one window —
its own video (how it is linked), the session's other videos (an iPad, a phone, a second camera: how each is synced,
what part of the session it shows, its clock's drift), and the interview clips cut out of it (where each sits, whether
it is in step). Each row has what can be done with it: show it, sync it again (by sound or by hand), nudge it, find a
moved file, rename, remove.
"""
from condense.core import cliplink as cl
from condense.core import videolink
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
import tkinter as tk
from condense.core.util import short_ts
from condense.gui.theme import MEDIA_FILETYPES, THEME
from condense.gui.widgets import ScrollFrame
from condense.media import trim as trimlib


class VideosWindowMixin:
    def _videos_window(self):
        if self.active_doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        old = self.__dict__.get("_videos_win")
        if old is not None:
            try:
                old["win"].destroy()
            except tk.TclError:
                pass
        st = self._videos_win = VideosWindow(self, self.active_doc)
        return st

    def _locate_video(self, vid: str, path: Optional[str] = None) -> bool:
        """A moved video of the session: point to where it is now (its sync is kept)."""
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return False
        if path is None:
            path = self._ask_open_file(f"Where is {v['label']} now?", str(doc.out_dir), MEDIA_FILETYPES)
            if not path:
                return False
        p = Path(path)
        try:
            ok = trimlib.probe(p)["video"]
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            self._report_error("Locate the video", f"{p.name} has no picture, or could not be read.", parent=self)
            return False
        from condense.core.util import is_within
        doc.update_video(vid, file=os.path.relpath(p, doc.out_dir) if is_within(p, doc.out_dir) else str(p.resolve()))
        if self._commit(f"Found the video {v['label']} at {p}.") is None:
            return False
        self.video.update_source_bars(force=True)
        self.video.refresh()
        return True


def span_text(spans: List[Tuple[float, float]]) -> str:
    """What part of the transcript a video shows: "0:05:00–0:40:00, 1:10:00–1:55:00" (the first four)."""
    if not spans:
        return "no part of the transcript"
    return ", ".join(f"{short_ts(a)[:-2]}–{short_ts(b)[:-2]}" for a, b in spans[:4]) + (" …" if len(spans) > 4 else "")


class VideosWindow(dict):
    """Videos & clips: a row for the transcript's own video, each other video of the session, and each episode with a
    video and transcript of its own — what it is, how it is linked, and what can be done with it. The window's state as a
    dict (what the tests read: "rows", "refresh", …); a row's buttons redraw the window after they act."""

    def __init__(self, app, doc):
        super().__init__(doc=doc, rows={})
        self.app, self.doc = app, doc
        T = THEME
        bg = self.bg = T["bg_panel"]
        win = self.win = self["win"] = app._dialog(f"Videos & clips — {doc.base_name}", bg=bg, pad=(14, 12))
        app._label(win, "Everything with a picture that belongs to this transcript: its own video, the session's other "
                        "videos (each lined up on its timeline) and the interview clips cut out of it. Nothing here "
                        "changes or copies a video file.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=640,
                   justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        sf = ScrollFrame(win, bg=bg, height=360)
        sf.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.body = sf.inner
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(fill=tk.X, pady=(10, 0))
        app._tool(bottom, "+ Add a video from another device…", self._then(app.video.add_video_dialog)).pack(side=tk.LEFT)
        app._tool(bottom, "Find interview clips in the recording…", lambda: app._link_clips_dialog()).pack(side=tk.LEFT, padx=6)
        app._tool(bottom, "Close", win.destroy, primary=True).pack(side=tk.RIGHT)
        self["refresh"] = self.refresh
        self.refresh()

    def _then(self, fn, *args):
        """A button that does fn, then shows the window again (its rows may have changed)."""
        return lambda: (fn(*args), self.refresh())

    # ----- rows -----
    def heading(self, text: str):
        self.app._label(self.body, text, font="small", fg=THEME["fg_dim"], bg=self.bg, anchor="w").pack(fill=tk.X, pady=(10, 2))

    def note(self, text: str):
        self.app._label(self.body, text, font="small", fg=THEME["fg_dim"], bg=self.bg, wraplength=600, justify=tk.LEFT,
                        anchor="w").pack(fill=tk.X)

    def row(self, key: str, title: str, info: str, actions: List[Tuple[str, Callable]], warn: bool = False):
        app, T = self.app, THEME
        fr = tk.Frame(self.body, bg=T["bg_card"], padx=10, pady=6)
        fr.pack(fill=tk.X, pady=2)
        top = tk.Frame(fr, bg=T["bg_card"])
        top.pack(fill=tk.X)
        app._label(top, title, font="body", bg=T["bg_card"], anchor="w").pack(side=tk.LEFT)
        for label, cmd in reversed(actions):
            app._tool(top, label, cmd).pack(side=tk.RIGHT, padx=(3, 0))
        app._label(fr, info, font="small", fg=T["warn"] if warn else T["fg_secondary"], bg=T["bg_card"], anchor="w",
                   wraplength=600, justify=tk.LEFT).pack(fill=tk.X)
        self["rows"][key] = {"title": title, "info": info, "actions": [a for a, _ in actions], "warn": warn}

    def refresh(self):
        if not self.win.winfo_exists():
            return
        for c in self.body.winfo_children():
            c.destroy()
        self["rows"] = {}
        if self.app.active_doc is not self.doc:
            self.app._label(self.body, "Another transcript is open now: close this window and open it again there.",
                            font="small", bg=self.bg).pack(anchor="w")
            return
        sel = self.app.video.selected_video()
        self._main_section(sel)
        self._videos_section(sel)
        self._episodes_section()

    # ----- the three sections -----
    def _main_section(self, sel):
        app, doc, then = self.app, self.doc, self._then
        self.heading("THIS TRANSCRIPT'S VIDEO")
        main = doc.find_video()
        if main is None:
            self.row("main", "No video", "Link the recording with the picture (it is lined up by its sound).",
                     [("Link a video…", then(app.video.link_video_dialog))])
            return
        link = doc.data.get("video_link") or {}
        how = app.video.describe_video_link(link) if link else "the video the transcript was made from"
        gone = not Path(main).exists()
        self.row("main", f"{'▶ ' if sel is None else ''}{app.video.main_video_label()}  ({Path(main).name})",
                 ("The file was moved or deleted. " if gone else "") + how,
                 [("Show it big", then(app.video.select_video, None)),
                  ("Play its sound", then(app.video.set_sound_choice, "")),
                  ("Link another…", then(app.video.link_video_dialog)),
                  ("Rename…", then(app.video.rename_video, None))]
                 + ([("Unlink", then(app.video.unlink_video))] if link else []), warn=gone)

    def _videos_section(self, sel):
        app, doc = self.app, self.doc
        self.heading("OTHER VIDEOS OF THE SESSION")
        extras = doc.videos()
        if not extras:
            self.note("None yet: an iPad's screen recording, a phone, a second camera — + Add below, or right-click the "
                      "recording in the project panel ▸ Add to the Session's Timeline.")
        dur = app._duration()
        for v in extras:
            f = doc.video_file(v)
            gone = f is None or not f.exists()
            vid = v["id"]
            spans = videolink.covered(v["pieces"], dur) if v.get("pieces") else []
            drift = ""
            if len(v.get("pieces") or []) > 1:
                p0, p1 = v["pieces"][0], v["pieces"][-1]
                drift = f" · its clock drifts {abs((p1[1] - p1[0]) - (p0[1] - p0[0])):.1f} s over that"
            method = v.get("method") or "not synced yet"
            info = (("The file was moved or deleted: Locate… it. " if gone else "")
                    + (f"{method}{f' ({v['score']:.0%})' if v.get('score') else ''} · shows {span_text(spans)}{drift}"
                       if v.get("pieces") else "Not lined up with the transcript yet: sync it by its sound or by hand."))
            if app.video.sound_choice() == vid:
                info = "♪ Its sound plays (the transcript's audio where it has none). " + info
            ep = app._episode_of_video(vid)
            if ep is not None:
                info += f" · the episode {ep['type']} {ep.get('label') or ''}, with its own transcript"
            self.row(f"video:{vid}", f"{'▶ ' if sel is not None and sel['id'] == vid else ''}{v['label']}  "
                                     f"({f.name if f else '?'})", info, self._video_actions(v, gone, ep),
                     warn=gone or not v.get("pieces"))

    def _video_actions(self, v: Dict, gone: bool, ep: Optional[Dict]) -> List[Tuple[str, Callable]]:
        app, then, vid, synced = self.app, self._then, v["id"], bool(v.get("pieces"))
        acts = []
        if not gone:
            acts.append(("Show it big", then(app.video.select_video, vid)))
            if synced:
                acts.append(("Play its sound", then(app.video.set_sound_choice, vid)))
        if ep is not None:
            acts.append(("Open its transcript", lambda: app._open_episode_transcript(ep["id"])))
        elif synced and not gone:
            acts.append(("Make it an episode…", lambda: app._video_episode_dialog(vid)))
        if gone:
            acts.append(("Locate…", then(app._locate_video, vid)))
        else:
            acts += [("◂", lambda: (app.video.select_video(vid), app.video.nudge_video(-0.1))),
                     ("▸", lambda: (app.video.select_video(vid), app.video.nudge_video(+0.1))),
                     ("Sync by its sound", then(app.video.resync_video, vid)),
                     ("Sync by hand…", lambda: app.video.sync_by_hand_dialog(vid))]
        return acts + [("Rename…", then(app.video.rename_video, vid)), ("Remove", then(app.video.remove_video, vid))]

    def _episodes_section(self):
        app, doc, then = self.app, self.doc, self._then
        self.heading("EPISODES WITH A VIDEO AND A TRANSCRIPT OF THEIR OWN")
        own = [e for e in doc.episodes if (e.get("source") or {}).get("clip") or (e.get("source") or {}).get("video")]
        if not own:
            self.note("None yet: make an episode of a video above (a phone filming an interview), export an episode as a "
                      "clip, or Find interview clips… cut out before. Each gets its own transcript, kept in step with "
                      "this one.")
        for e in own:
            src = e.get("source") or {}
            vv = cl.video_of(doc, e)
            what = (vv["label"] if vv else "?") if src.get("video") else Path(src["clip"]).name
            state = cl.clip_state(e) if src.get("transcript") else "no transcript of its own yet"
            acts = [("Go there", lambda e=e: app.timeline.jump(e["start"]))]
            if src.get("transcript") and state != "missing":
                acts.append(("Open its transcript", lambda e=e: app._open_episode_transcript(e["id"])))
            if state == "clip changed":
                acts.append(("Write this transcript into it", then(app._push_episode, e["id"])))
            if src.get("video"):
                acts.append(("Not its video", then(app._unlink_episode_video, e["id"])))
            self.row(f"clip:{e['id']}", f"{e['type']} {e.get('label') or ''}  ({what})",
                     f"at {short_ts(e['start'])[:-2]}–{short_ts(e['end'])[:-2]} · "
                     + {"in step": "its transcript is in step with this one", "clip changed":
                        "its transcript was changed on its own, so corrections here don't go into it",
                        "missing": "its transcript was moved or deleted"}.get(state, state)
                     + (f" ({Path(src['transcript']).name})" if src.get("transcript") else ""), acts,
                     warn=state in ("missing", "clip changed"))

