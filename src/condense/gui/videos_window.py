"""Videos & clips: everything with a picture or a sound of its own that belongs to the open transcript, in one window —
its own video (how it is linked), the session's other videos (an iPad, a phone, a second camera: how each is synced,
what part of the session it shows, its clock's drift), and the interview clips cut out of it (where each sits, whether
it is in step). Each row has what can be done with it: show it, sync it again (by sound or by hand), nudge it, find a
moved file, rename, remove.
"""
from condense.core import cliplink as cl
from condense.core import videolink
from condense.gui._common import *  # noqa: F401,F403
from condense.gui.widgets import ScrollFrame
from condense.media import trim as trimlib


class VideosWindowMixin:
    def _videos_window(self):
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        old = self.__dict__.get("_videos_win")
        if old is not None:
            try:
                old["win"].destroy()
            except Exception:  # noqa: BLE001
                pass
        T = THEME
        bg = T["bg_panel"]
        win = tk.Toplevel(self)
        self._tie(win)
        win.title(f"Videos & clips — {doc.base_name}")
        win.configure(bg=bg, padx=14, pady=12)
        st: Dict = {"win": win, "doc": doc, "rows": {}}
        self._label(win, "Everything with a picture that belongs to this transcript: its own video, the session's other "
                         "videos (each lined up on its timeline) and the interview clips cut out of it. Nothing here "
                         "changes or copies a video file.", font="small", fg=T["fg_secondary"], bg=bg, wraplength=640,
                    justify=tk.LEFT, anchor="w").pack(fill=tk.X)
        sf = ScrollFrame(win, bg=bg, height=360)
        sf.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        body = sf.inner
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(fill=tk.X, pady=(10, 0))
        self._tool(bottom, "+ Add a video from another device…", lambda: (self._add_video_dialog(), refresh())).pack(side=tk.LEFT)
        self._tool(bottom, "Find interview clips in the recording…", lambda: self._link_clips_dialog()).pack(side=tk.LEFT, padx=6)
        self._tool(bottom, "Close", win.destroy, primary=True).pack(side=tk.RIGHT)

        def heading(text: str):
            self._label(body, text, font="small", fg=T["fg_dim"], bg=bg, anchor="w").pack(fill=tk.X, pady=(10, 2))

        def row(key: str, title: str, info: str, actions: List[Tuple[str, Callable]], warn: bool = False):
            fr = tk.Frame(body, bg=T["bg_card"], padx=10, pady=6)
            fr.pack(fill=tk.X, pady=2)
            top = tk.Frame(fr, bg=T["bg_card"])
            top.pack(fill=tk.X)
            self._label(top, title, font="body", bg=T["bg_card"], anchor="w").pack(side=tk.LEFT)
            for label, cmd in reversed(actions):
                self._tool(top, label, cmd).pack(side=tk.RIGHT, padx=(3, 0))
            self._label(fr, info, font="small", fg=T["warn"] if warn else T["fg_secondary"], bg=T["bg_card"], anchor="w",
                        wraplength=600, justify=tk.LEFT).pack(fill=tk.X)
            st["rows"][key] = {"title": title, "info": info, "actions": [a for a, _ in actions], "warn": warn}

        def span_text(spans: List[Tuple[float, float]]) -> str:
            if not spans:
                return "no part of the transcript"
            return ", ".join(f"{short_ts(a)[:-2]}–{short_ts(b)[:-2]}" for a, b in spans[:4]) + (" …" if len(spans) > 4 else "")

        def refresh():
            if not win.winfo_exists():
                return
            for c in body.winfo_children():
                c.destroy()
            st["rows"] = {}
            if self.active_doc is not doc:
                self._label(body, "Another transcript is open now: close this window and open it again there.",
                            font="small", bg=bg).pack(anchor="w")
                return
            dur = self._duration()
            sel = self._selected_video()
            # the transcript's own video
            heading("THIS TRANSCRIPT'S VIDEO")
            main = doc.find_video()
            if main is None:
                row("main", "No video", "Link the recording with the picture (it is lined up by its sound).",
                    [("Link a video…", lambda: (self._link_video_dialog(), refresh()))])
            else:
                link = doc.data.get("video_link") or {}
                how = self._describe_video_link(link) if link else "the video the transcript was made from"
                gone = not Path(main).exists()
                row("main", f"{'▶ ' if sel is None else ''}{self._main_video_label()}  ({Path(main).name})",
                    ("The file was moved or deleted. " if gone else "") + how,
                    [("Show", lambda: (self._select_video(None), refresh())),
                     ("♪ Sound", lambda: (self._set_sound_choice(""), refresh())),
                     ("Link another…", lambda: (self._link_video_dialog(), refresh())),
                     ("Rename…", lambda: (self._rename_video(None), refresh()))]
                    + ([("Unlink", lambda: (self._unlink_video(), refresh()))] if link else []), warn=gone)
            # the session's other videos
            heading("OTHER VIDEOS OF THE SESSION")
            extras = doc.videos()
            if not extras:
                self._label(body, "None yet: an iPad's screen recording, a phone, a second camera — + Add below, or right-click "
                                  "the recording in the project panel ▸ Add to the Session's Timeline.", font="small",
                            fg=T["fg_dim"], bg=bg, wraplength=600, justify=tk.LEFT, anchor="w").pack(fill=tk.X)
            for v in extras:
                f = doc.video_file(v)
                gone = f is None or not f.exists()
                spans = videolink.covered(v["pieces"], dur) if v.get("pieces") else []
                drift = ""
                if len(v.get("pieces") or []) > 1:
                    p0, p1 = v["pieces"][0], v["pieces"][-1]
                    drift = f" · its clock drifts {abs((p1[1] - p1[0]) - (p0[1] - p0[0])):.1f} s over that"
                method = v.get("method") or "not synced yet"
                info = (("The file was moved or deleted: Locate… it. " if gone else "")
                        + (f"{method}{f' ({v['score']:.0%})' if v.get('score') else ''} · shows {span_text(spans)}{drift}"
                           if v.get("pieces") else "Not lined up with the transcript yet: sync it by its sound or by hand."))
                vid = v["id"]
                acts = [("Show", lambda vid=vid: (self._select_video(vid), refresh())),
                        ("♪ Sound", lambda vid=vid: (self._set_sound_choice(vid), refresh()))] if not gone and v.get("pieces") else \
                    ([("Show", lambda vid=vid: (self._select_video(vid), refresh()))] if not gone else [])
                if self._sound_choice() == vid:
                    info = "♪ Its sound plays (the transcript's audio where it has none). " + info
                ep = self._episode_of_video(vid)
                if ep is not None:
                    info += f" · the episode {ep['type']} {ep.get('label') or ''}, with its own transcript"
                    acts.append(("Open its transcript", lambda e=ep: self._open_episode_transcript(e["id"])))
                elif v.get("pieces") and not gone:
                    acts.append(("Make it an episode…", lambda vid=vid: self._video_episode_dialog(vid)))
                if gone:
                    acts.append(("Locate…", lambda vid=vid: (self._locate_video(vid), refresh())))
                else:
                    acts += [("◂", lambda vid=vid: (self._select_video(vid), self._nudge_video(-0.1))),
                             ("▸", lambda vid=vid: (self._select_video(vid), self._nudge_video(+0.1))),
                             ("By sound", lambda vid=vid: (self._resync_video(vid), refresh())),
                             ("By hand…", lambda vid=vid: self._sync_by_hand_dialog(vid))]
                acts += [("Rename…", lambda vid=vid: (self._rename_video(vid), refresh())),
                         ("Remove", lambda vid=vid: (self._remove_video(vid), refresh()))]
                row(f"video:{vid}", f"{'▶ ' if sel is not None and sel['id'] == vid else ''}{v['label']}  "
                                    f"({f.name if f else '?'})", info, acts, warn=gone or not v.get("pieces"))
            # episodes with a video and a transcript of their own
            heading("EPISODES WITH A VIDEO AND A TRANSCRIPT OF THEIR OWN")
            own = [e for e in doc.episodes if (e.get("source") or {}).get("clip") or (e.get("source") or {}).get("video")]
            if not own:
                self._label(body, "None yet: make an episode of a video above (a phone filming an interview), export an "
                                  "episode as a clip, or Find interview clips… cut out before. Each gets its own transcript, "
                                  "kept in step with this one.", font="small", fg=T["fg_dim"], bg=bg, wraplength=600,
                            justify=tk.LEFT, anchor="w").pack(fill=tk.X)
            for e in own:
                src = e.get("source") or {}
                vv = cl.video_of(doc, e)
                what = (vv["label"] if vv else "?") if src.get("video") else Path(src["clip"]).name
                state = cl.clip_state(e) if src.get("transcript") else "no transcript of its own yet"
                acts = [("Go there", lambda e=e: self._cdt_jump(e["start"]))]
                if src.get("transcript") and state != "missing":
                    acts.append(("Open its transcript", lambda e=e: self._open_episode_transcript(e["id"])))
                if state == "clip changed":
                    acts.append(("Write this transcript into it", lambda e=e: (self._push_episode(e["id"]), refresh())))
                if src.get("video"):
                    acts.append(("Not its video", lambda e=e: (self._unlink_episode_video(e["id"]), refresh())))
                row(f"clip:{e['id']}", f"{e['type']} {e.get('label') or ''}  ({what})",
                    f"at {short_ts(e['start'])[:-2]}–{short_ts(e['end'])[:-2]} · "
                    + {"in step": "its transcript is in step with this one", "clip changed":
                       "its transcript was changed on its own, so corrections here don't go into it",
                       "missing": "its transcript was moved or deleted"}.get(state, state)
                    + (f" ({Path(src['transcript']).name})" if src.get("transcript") else ""), acts,
                    warn=state in ("missing", "clip changed"))

        st["refresh"] = refresh
        refresh()
        self._videos_win = st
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
            messagebox.showerror("Locate the video", f"{p.name} has no picture, or could not be read.", parent=self)
            return False
        from condense.core.util import is_within
        doc.update_video(vid, file=os.path.relpath(p, doc.out_dir) if is_within(p, doc.out_dir) else str(p.resolve()))
        if self._commit(f"Found the video {v['label']} at {p}.") is None:
            return False
        self._update_source_bars(force=True)
        self._video_refresh()
        return True
