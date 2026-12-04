"""More videos of one session: another camera, an iPad's screen recording, a phone's interview — shown with the
transcript, each lined up on its timeline.

The transcript's own video (find_video, video_link) stays "the main video": exports, trimming and subtitles use it.
Other videos are kept in the transcript (doc.videos()), each with pieces like a linked video's. The preview shows the
one chosen in the bar above the picture; the coding timeline shows a lane per video where it has a picture.

Lining up: by sound (core/videolink.find_extra_link — a single offset, then checked again every 10 minutes for the
devices' clocks drifting apart), or by hand when there is no sound to compare (an iPad recording without its
microphone): pick the moment in the other video that matches where the transcript is, then nudge in 0.1 s steps.
"""
from types import SimpleNamespace

from condense.core import videolink
from condense.core.util import read_ppm_frame
from condense.gui._common import *  # noqa: F401,F403
from condense.media import trim as trimlib

NUDGE_S = 0.1
NUDGE_SAVE_MS = 900
HAND_SYNC_APART_S = 120.0  # two moments set by hand at least this far apart: together they correct the drift  # nudges in a row are saved (and undone) as one change


class VideoSourcesMixin:
    # ----- which video the preview shows -----
    def _main_video_label(self) -> str:
        doc = self.active_doc
        main = doc.find_video() if doc is not None else None
        return (doc.data.get("video_label") if doc is not None else None) or (main.stem if main else "Main video")

    def _selected_video(self) -> Optional[Dict]:
        """The other video the preview shows, or None for the transcript's own."""
        sel = self.__dict__.get("_video_sel")
        doc = self.active_doc
        if not sel or doc is None or sel[0] is not doc:
            return None
        return next((v for v in doc.videos() if v["id"] == sel[1]), None)

    def _select_video(self, vid: Optional[str]):
        """Show another video (vid) or the transcript's own (None)."""
        self._video_sel = (self.active_doc, vid) if vid else None
        self._update_source_bars(force=True)
        self._video_refresh()
        v = self._selected_video()
        if v is not None and not v.get("pieces"):
            self.lbl_status.config(text=f"{v['label']} isn't lined up with the transcript yet: click “not synced” under it, or its "
                                        "⋯ ▸ Sync by hand.")

    def _preview_pieces(self) -> Optional[List[List[float]]]:
        """How the shown video's time relates to the transcript's ([] = it has no picture for any of it)."""
        v = self._selected_video()
        return (v.get("pieces") or []) if v is not None else self._video_pieces()

    def _selected_video_file(self) -> Optional[Path]:
        v = self._selected_video()
        if v is None:
            return None
        p = self.active_doc.video_file(v)
        return p if p is not None and p.exists() else None

    # ----- the sound: the transcript's audio, or a video's (an iPad's or a phone's is sometimes clearer) -----
    def _sound_choice(self) -> str:
        """"" the transcript's own audio · "shown" the video shown · a video's id (kept with the transcript)."""
        doc = self.active_doc
        return str((doc.data.get("sound_from") if doc is not None else "") or "")

    def _set_sound_choice(self, choice: str):
        doc = self.active_doc
        if doc is None or choice == self._sound_choice():
            return
        if choice:
            doc.data["sound_from"] = choice
        else:
            doc.data.pop("sound_from", None)
        what = self._sound_label(choice)
        self._commit(f"Sound from {what}.")
        self.lbl_status.config(text=f"Sound from {what} — where it has no sound for the moment, the transcript's audio plays.")
        if self.playing:
            self._player_start(self._current_pos())
        self._update_source_bars(force=True)

    def _sound_label(self, choice: str) -> str:
        doc = self.active_doc
        if not choice:
            return "the transcript's audio"
        if choice == "shown":
            return "the video shown"
        v = next((x for x in (doc.videos() if doc else []) if x["id"] == choice), None)
        return v["label"] if v else "a removed video"

    def _sound_source(self, pos: float) -> Tuple[Optional[Path], float, Optional[float]]:
        """(file to play, where in it, transcript time where the source changes or None) for transcript time pos."""
        own = self._media()
        doc = self.active_doc
        choice = self._sound_choice()
        if doc is None or not choice:
            return own, pos, None
        v = self._selected_video() if choice == "shown" else next((x for x in doc.videos() if x["id"] == choice), None)
        if v is None or not v.get("pieces"):
            return own, pos, None
        f = doc.video_file(v)
        if f is None or not f.exists():
            return own, pos, None
        vt, change_at = videolink.to_video_time(v["pieces"], pos)
        if vt is None:  # outside its stretch: the transcript's audio until the video's next stretch begins
            nxt = min((float(p[0]) for p in v["pieces"] if float(p[0]) > pos), default=None)
            return own, pos, nxt
        return f, vt, change_at

    def _sound_menu_items(self) -> List[Tuple]:
        doc = self.active_doc
        cur = self._sound_choice()
        mark = lambda c: "● " if c == cur else "    "
        items = [(mark("") + "The transcript's audio", lambda: self._set_sound_choice(""))]
        if doc is not None and doc.videos():
            items.append((mark("shown") + "The video shown big (it follows)", lambda: self._set_sound_choice("shown")))
            items += [(mark(v["id"]) + v["label"], lambda vid=v["id"]: self._set_sound_choice(vid))
                      for v in doc.videos() if v.get("pieces")]
        return items

    def _sound_menu_popup(self):
        menu = self._make_menu(self._sound_menu_items())
        try:
            x, y = self.winfo_pointerxy()
            menu.tk_popup(x, y)
        except Exception:  # noqa: BLE001
            pass
        return menu

    def _video_source_menu(self, btn=None, vid: Optional[str] = "big", at=None):
        """A video's own menu (its name on the big picture, ⋯ on a small one): show it big, its sound, its episode,
        sync, rename, remove. vid: "" / None the transcript's own video, an id, or "big" (the one shown big)."""
        doc = self.active_doc
        if vid == "big":
            v = self._selected_video()
        else:
            v = next((x for x in (doc.videos() if doc else []) if x["id"] == vid), None) if vid else None
        key = v["id"] if v is not None else ""
        items: List[Tuple] = []
        if self._stage_big() != key:
            items.append(("Show it big", lambda: self._select_video(key or None)))
        if self._video_layout() == "side" and self._video_beside_now() == key:
            items.append(("Back to small (one big)", lambda: self._set_video_layout("big")))
        elif len(self._stage_sources()) > 1:
            items.append((f"Show it big beside {self._source_label(self._stage_big())}" if self._stage_big() != key
                          else "Show another video big beside it", lambda: self._show_beside(key)))
        items.append(("Its sound plays ✓ (click: the transcript's audio)" if key and self._sound_is(key) else
                      ("Play its sound" if key else "The transcript's audio"), lambda: self._toggle_sound_of(key)))
        if v is not None:
            ep = self._episode_of_video(v["id"])
            items += [("-",),
                      (f"Open its episode's transcript ({ep['type']} {ep.get('label') or ''})", lambda: self._open_episode_transcript(ep["id"]))
                      if ep is not None else (f"Make {v['label']} an episode…", lambda: self._video_episode_dialog(v["id"])),
                      (f"Sync {v['label']} by its sound again", lambda: self._resync_video(v["id"])),
                      (f"Sync {v['label']} by hand…", lambda: self._sync_by_hand_dialog(v["id"])),
                      (f"Rename {v['label']}…", lambda: self._rename_video(v["id"])),
                      (f"Remove {v['label']} from this transcript", lambda: self._remove_video(v["id"]))]
        else:
            items += [("-",), ("Rename the main video…", lambda: self._rename_video(None))]
        menu = self._make_menu(items)
        anchor = at or btn
        if anchor is not None:
            try:
                menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())
            except Exception:  # noqa: BLE001
                pass
        return menu

    # ----- adding one, lining it up by sound -----
    def _video_busy(self) -> bool:
        """A line-up is running: say so, and offer to stop it (True = still busy, do nothing)."""
        if not self._video_linking:
            return False
        run = self.__dict__.get("_video_link_run") or {}
        done = run.get("progress")
        name = run.get("video").name if run.get("video") else "a video"
        if not messagebox.askyesno("Add a video", f"Still lining up {name} with the transcript by its sound"
                                   f"{f' ({done:.0%} read)' if done else ''}.\n\nStop it?", parent=self):
            return True
        if run.get("stop") is not None:
            run["stop"].set()
        self._video_linking = False
        self.lbl_status.config(text="Lining up stopped.")
        return False

    def _add_session_videos(self, paths: List[str], wait: bool = False, then=None):
        """Several videos, lined up one after another (each by its sound, or by hand when it asks)."""
        rest = list(paths)

        def next_one():
            if not rest:
                if then is not None:
                    then()
                return
            self._add_video_dialog(rest.pop(0), wait=wait, then=next_one)
        next_one()

    def _add_video_dialog(self, path: Optional[str] = None, wait: bool = False, label: Optional[str] = None, then=None):
        """Another video of this session (an iPad's screen recording, a phone, a second camera): lined up by its sound,
        or by hand when there is none to compare. The file is not changed or copied."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return
        if self._video_busy():
            return
        if path is None:
            path = self._ask_open_file("Another video of this session", self._link_video_start_dir(), MEDIA_FILETYPES)
            if not path:
                return
        video = Path(path)
        if any(doc.video_file(v) is not None and doc.video_file(v).resolve() == video.resolve() for v in doc.videos()):
            self.lbl_status.config(text=f"{video.name} is already one of this transcript's videos.")
            return
        info = self._probe_video(video)
        if info is None:
            return
        vid = doc.add_video(str(video), label or video.stem, {"pieces": [], "method": "not synced yet"})
        self._line_up_by_sound(vid, video, info["duration"], wait=wait, added=True, then=then)

    def _probe_video(self, video: Path) -> Optional[Dict]:
        try:
            info = trimlib.probe(video)
        except Exception:
            info = {"video": False, "duration": 0.0}
        if not info["video"]:
            messagebox.showerror("Add a video", f"{video.name} has no picture, or could not be read.", parent=self)
            return None
        return info

    def _resync_video(self, vid: str, wait: bool = False):
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None or self._video_busy():
            return
        path = doc.video_file(v)
        if path is None or not path.exists():
            messagebox.showerror("Sync by sound", f"{v['label']}: the file was moved or deleted.", parent=self)
            return
        info = self._probe_video(path)
        if info is not None:
            self._line_up_by_sound(vid, path, info["duration"], wait=wait, added=False)

    def _line_up_by_sound(self, vid: str, video: Path, video_dur: float, wait: bool, added: bool, then=None):
        doc = self.active_doc
        audio = self._media()
        transcript_dur = self._duration()
        try:
            if audio is not None:
                transcript_dur = trimlib.probe(audio)["duration"] or transcript_dur
        except Exception:
            pass
        def job(stop, on_progress):
            if audio is None:
                raise RuntimeError("the transcript's own audio was not found")
            return videolink.find_extra_link(audio, video, transcript_dur, video_dur, stop=stop,
                                             cache_dir=APP_SUPPORT_DIR / "cache" / "audio", on_progress=on_progress)

        def done(result):
            if self.active_doc is not doc:
                return
            name = next((v["label"] for v in doc.videos() if v["id"] == vid), video.stem)
            link = result.get("link")
            if link is not None and link["confident"] and link["pieces"]:
                doc.update_video(vid, pieces=link["pieces"], method="matched by sound", score=round(link["score"], 3),
                                 linked_at=now_iso(), drift_checks=link.get("drift_checks") or [], anchors=[])
                how = self._describe_extra(doc, vid)
                if self._commit(f"{'Added' if added else 'Synced'} the video {name} ({how}).") is None:
                    return
                self._append_log(f"{video} lined up with {doc.path.name} by sound ({how}; match {link['score']:.0%}). "
                                 "The video was not changed.", "SUCCESS")
                self._video_sel = (doc, vid)
                self._update_source_bars(force=True)
                self._video_refresh()
                return
            if "stopped" in result and not added:
                return
            why = (f"the sound could not be compared ({result['error']})" if "error" in result else
                   "lining up was stopped" if "stopped" in result else
                   f"its sound doesn't match the transcript's (best {max(0.0, link['score']):.0%}) — no microphone, or "
                   "recorded somewhere else")
            if added:
                self._commit(f"Added the video {name} (not synced yet).")
            self._video_sel = (doc, vid)
            self._update_source_bars(force=True)
            self._video_refresh()
            if messagebox.askyesno("Sync by hand", f"{name}: {why}.\n\nSync it by hand? You pick the moment in it that "
                                   "matches where the transcript is now (a clap, a tap on the screen, someone speaking).",
                                   parent=self):
                self._sync_by_hand_dialog(vid)

        self._lineup(video, job, done, wait=wait, then=then)

    def _lineup(self, video: Path, job, done, wait: bool = False, then=None):
        """Lining a video up by its sound, in the background (or now, with wait): job(stop, on_progress) → the link;
        done(result) on the main thread, result {"link"} or {"error"} or {"stopped"}; then() after it. One at a time:
        _video_busy says so and offers to stop it. The status line shows how far it has got."""
        result: Dict = {}
        run = self._video_link_run = {"video": video, "stop": threading.Event(), "progress": None}

        def work():
            try:
                result["link"] = job(run["stop"], lambda f: run.__setitem__("progress", f))
            except InterruptedError:
                result["stopped"] = True
            except Exception as exc:  # noqa: BLE001
                result["error"] = str(exc) or type(exc).__name__

        def finish():
            if self.__dict__.get("_video_link_run") is not run:
                return  # stopped (another video is being lined up now)
            self._video_linking = False
            try:
                done(result)
            finally:
                if then is not None:
                    then() if wait else self.after(10, then)

        self._video_linking = True
        self.lbl_status.config(text=f"Lining up {video.name} with the transcript by its sound — long videos take a minute or more…")
        if wait:
            work()
            finish()
            return

        def poll():
            if result:
                finish()
                return
            if self.__dict__.get("_video_link_run") is not run:
                return
            f = run.get("progress")
            if f:
                self.lbl_status.config(text=f"Lining up {video.name} with the transcript by its sound… {f:.0%}")
            self.after(200, poll)

        threading.Thread(target=work, daemon=True).start()
        self.after(200, poll)

    def _describe_extra(self, doc, vid: str) -> str:
        v = next((x for x in doc.videos() if x["id"] == vid), None)
        pieces = (v or {}).get("pieces") or []
        if not pieces:
            return "not synced yet"
        first, last = pieces[0], pieces[-1]
        off = first[1] - first[0]
        span = f"{short_ts(first[0])[:-2]}–{short_ts(last[0] + last[2])[:-2]} of the transcript"
        when = "together with the transcript" if abs(off) < 0.05 else \
            f"{short_ts(abs(off))[:-2]} {'before' if off > 0 else 'after'} the transcript"
        drift = abs((last[1] - last[0]) - off)
        return f"started {when}; shows {span}" + (f"; its clock drifts {drift:.1f} s over that" if drift >= 0.08 else "")

    # ----- by hand -----
    def _apply_hand_sync(self, vid: str, video_time: float, transcript_time: float, video_dur: Optional[float] = None,
                         only: bool = False) -> bool:
        """video_time in the video shows what happens at transcript_time. A second moment set later, more than two
        minutes from the first, corrects the drift between them (only: forget the earlier one)."""
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return False
        if video_dur is None:
            try:
                video_dur = trimlib.probe(doc.video_file(v))["duration"]
            except Exception:
                video_dur = 0.0
        # with an earlier moment set by hand far from this one, the two together correct the clock's drift
        apart = float(self.__dict__.get("HAND_SYNC_APART_S", HAND_SYNC_APART_S))
        anchors = [] if only else [a for a in (v.get("anchors") or []) if abs(a[0] - transcript_time) > apart]
        anchors = (anchors[:1] + [[round(transcript_time, 3), round(video_time, 3)]])
        anchors.sort()
        if len(anchors) == 2:
            (t1, v1), (t2, v2) = anchors
            pieces = videolink.two_point_pieces(t1, v1, t2, v2, self._duration(), video_dur or 0.0)
        else:
            pieces = videolink.offset_pieces(video_time - transcript_time, self._duration(), video_dur or 0.0)
        if not pieces:
            messagebox.showerror("Sync by hand", f"With that moment, {v['label']} would not overlap the transcript at all.",
                                 parent=self)
            return False
        doc.update_video(vid, pieces=pieces, method="synced by hand" + (" at two moments" if len(anchors) == 2 else ""),
                         linked_at=now_iso(), anchors=anchors)
        doc.update_video(vid, score=None) if "score" in v else None
        if self._commit(f"Synced the video {v['label']} by hand ({self._describe_extra(doc, vid)}).") is None:
            return False
        self._video_sel = (doc, vid)
        self._update_source_bars(force=True)
        self._video_refresh()
        return True

    def _sync_by_hand_dialog(self, vid: str):
        """Sync a video by hand: the transcript's video on the left, this one on the right, each with its own slider
        and steps; move both to the same moment (a tap on the screen, a hand, a clap), then Match. Then, for a long
        recording, a second moment near its end corrects how its clock drifts."""
        from condense.core import captions as caplib
        from condense.gui.video_decoder import Decoder
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return None
        path = doc.video_file(v)
        info = self._probe_video(path) if path is not None and path.exists() else None
        if info is None:
            return None
        self._player_pause()
        T = THEME
        bg = T["bg_panel"]
        t_now = float(self.__dict__.get("play_pos", 0.0))
        vdur = float(info["duration"] or 0.0)
        tdur = max(1.0, self._duration())
        if v.get("pieces"):
            mapped, _ = videolink.to_video_time(v.get("pieces"), t_now)
        else:  # not synced: its start (the transcript's time may be past its end)
            mapped = t_now if t_now < vdur - 1.0 else 0.0
        main_media = self._video_media()
        main_pieces = self._video_pieces()
        win = tk.Toplevel(self)
        self._tie(win)
        win.title(f"Sync {v['label']} by hand")
        win.configure(bg=bg, padx=14, pady=10)
        st = {"win": win, "t": t_now, "vt": max(0.0, min(max(0.0, vdur - 0.2), mapped if mapped is not None else 0.0)),
              "img": None, "img_left": None, "vdur": vdur, "matched": 0, "dec_l": Decoder(), "dec_r": Decoder(),
              "procs": [], "has_audio": bool(info.get("audio", True))}
        apart = float(self.__dict__.get("HAND_SYNC_APART_S", HAND_SYNC_APART_S))
        first = next((a for a in (v.get("anchors") or []) if abs(a[0] - t_now) > apart), None)
        st["steps"] = self._label(win, "", font="small", wraplength=980, justify=tk.LEFT, bg=bg)
        st["steps"].pack(fill=tk.X, pady=(0, 8))
        cols = tk.Frame(win, bg=bg)
        cols.pack()
        main_name = self._main_video_label() if main_media is not None else "The transcript"

        def side(col, title, to, on_move, steps):
            box = tk.Frame(cols, bg=bg)
            box.grid(row=0, column=col, padx=(0, 16) if col == 0 else 0, sticky="n")
            self._label(box, title, font="body_bold", bg=bg).pack(anchor="w")
            holder = tk.Frame(box, bg="#000000", width=480, height=270)  # (pixels: a Label's width is in characters
            holder.pack_propagate(False)                                 #  until it has a picture)
            holder.pack(pady=(4, 0))
            pic = tk.Label(holder, bg="#000000", text="…", fg=T["fg_dim"], wraplength=440)
            pic.pack(fill=tk.BOTH, expand=True)
            time_lbl = self._label(box, "", font="mono_small", bg=bg)
            time_lbl.pack(pady=(4, 2))
            var = tk.DoubleVar(value=0.0)
            scale = ttk.Scale(box, from_=0.0, to=max(1.0, to), orient=tk.HORIZONTAL, variable=var, length=480,
                              command=lambda x: on_move(float(x), True))
            scale.pack()
            row = tk.Frame(box, bg=bg)
            row.pack(pady=(6, 0))
            for d, txt in steps:
                self._tool(row, txt, lambda d=d: on_move(None, False, d)).pack(side=tk.LEFT, padx=1)
            listen = self._tool(row, "▶ Listen", lambda c=col: self._hand_sync_listen(st, "left" if c == 0 else "right"),
                                tip="Its sound from here, 4 s")
            listen.pack(side=tk.LEFT, padx=(8, 0))
            box.listen = listen
            box.note = self._label(box, "", font="small", fg=T["warn"], bg=bg, wraplength=470, justify=tk.LEFT)
            box.note.pack(anchor="w", pady=(4, 0))
            return box, pic, time_lbl, var

        steps = ((-10, "−10 s"), (-1, "−1 s"), (-1 / 25, "−1 frame"), (1 / 25, "+1 frame"), (1, "+1 s"), (10, "+10 s"))

        def move_left(x, from_scale=False, d=0.0):
            st["t"] = max(0.0, min(tdur, (st["t"] + d) if x is None else x))
            if not from_scale:
                st["var_l"].set(st["t"])
            cap = caplib.caption_at(doc, st["t"], hold=1.5)
            st["time_l"].configure(text=f"the transcript at {short_ts(st['t'])[:-1]}")
            st["words"].configure(text=(f"{cap['speaker']}: " if cap and cap["speaker"] else "")
                                  + (" ".join(cap["words"]) if cap else "(nobody speaks here)"))
            if main_media is not None:
                mt = videolink.to_video_time(main_pieces, st["t"])[0] if main_pieces else st["t"]
                if mt is None:
                    st["pic_l"].configure(image="", text="No picture of the transcript's video at this moment")
                else:
                    st["dec_l"].still(main_media, mt, st["t"], (480, 270))
            status()

        def move_right(x, from_scale=False, d=0.0):
            st["vt"] = max(0.0, min(vdur, (st["vt"] + d) if x is None else x))
            if not from_scale:
                st["var_r"].set(st["vt"])
            st["time_r"].configure(text=f"{v['label']} at {short_ts(st['vt'])[:-1]}")
            st["dec_r"].still(path, st["vt"], st["vt"], (480, 270))
            status()

        left_box, st["pic_l"], st["time_l"], st["var_l"] = side(0, f"{main_name} (the transcript's)", tdur, move_left, steps)
        st["words"] = self._label(left_box, "", font="small", fg=T["fg_secondary"], bg=bg, wraplength=470, justify=tk.LEFT)
        st["words"].pack(anchor="w", pady=(6, 0))
        if main_media is None:
            st["pic_l"].configure(text="The transcript has no video: find the moment by its words below.")
        right_box, st["pic_r"], st["time_r"], st["var_r"] = side(1, v["label"], vdur, move_right, steps)
        st["note_l"], st["note_r"] = left_box.note, right_box.note
        if not st["has_audio"]:
            right_box.listen.state(["disabled"])
            st["note_r"].configure(text=f"{v['label']} has no sound: match it by what you see.", fg=T["fg_secondary"])
        st["result"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg)
        st["result"].pack(fill=tk.X, pady=(10, 4))
        btns = tk.Frame(win, bg=bg)
        btns.pack(fill=tk.X)
        st["btns"] = btns

        def status():
            off = st["vt"] - st["t"]
            st["result"].configure(text=f"Matched like this, {v['label']} at {short_ts(st['vt'])[:-1]} shows what happens at "
                                        f"{short_ts(st['t'])[:-1]} of the transcript: it started {short_ts(abs(off))[:-1]} "
                                        f"{'before' if off >= 0 else 'after'} it.")

        def set_steps():
            if st["matched"] == 0 and not first:
                text = ("1. Find a moment you can see in both: a tap on the screen, a hand reaching for it, a new screen, a "
                        "clap.   2. Move the left picture to it (its slider and steps), then the right one to the same "
                        "moment.   3. Match.")
            elif st["matched"] == 0:
                text = (f"A moment at {short_ts(first[0])[:-2]} is matched already. Match a second one far from it (near the "
                        "end is best): together they correct how the recording's clock drifts.")
            else:
                text = (f"✓ Matched. {v['label']} plays in step now. For a long recording, match a second moment near its "
                        "end: Condense then corrects how its clock drifts against the transcript's. Both pictures are "
                        "there now, as it is synced: adjust the right one, then Match again — or Done.")
            st["steps"].configure(text=text)
            for c in btns.winfo_children():
                c.destroy()
            self._tool(btns, "Match these two moments", lambda: use(), primary=True).pack(side=tk.RIGHT)
            both = self._tool(btns, "▶ Both together (4 s)", lambda: self._hand_sync_listen(st, "both"),
                              tip="The two sounds at once, from the two moments: one sound when they are in step, an echo "
                                  "when not")
            both.pack(side=tk.LEFT)
            if not st["has_audio"]:
                both.state(["disabled"])
            if first and st["matched"] == 0:
                self._tool(btns, "Match only this one (forget the other)", lambda: use(True)).pack(side=tk.RIGHT, padx=4)
            self._tool(btns, "Done" if st["matched"] else "Cancel", lambda: close()).pack(side=tk.RIGHT, padx=4)

        def close():
            st["dec_l"].cancel_still()
            st["dec_r"].cancel_still()
            self._hand_sync_quiet(st)
            if win.winfo_exists():
                win.destroy()

        def use(only: bool = False):
            if not self._apply_hand_sync(vid, st["vt"], st["t"], vdur, only=only):
                return False
            st["matched"] += 1
            nv = next((x for x in self.active_doc.videos() if x["id"] == vid), None)
            if nv is None or len(nv.get("anchors") or []) >= 2 or st["matched"] >= 2:
                close()
                return True
            spans = videolink.covered(nv.get("pieces"), tdur)
            end = spans[-1][1] if spans else tdur
            t2 = max(0.0, end - 60.0)
            if abs(t2 - st["t"]) <= apart:  # (a short recording: nothing to correct)
                close()
                return True
            v2 = videolink.to_video_time(nv.get("pieces"), t2)[0]
            set_steps()
            move_left(t2)
            if v2 is not None:
                move_right(v2)
            return True

        def pump():
            if not win.winfo_exists():
                return
            for key, dec, pic in (("img_left", st["dec_l"], st["pic_l"]), ("img", st["dec_r"], st["pic_r"])):
                got = dec.poll(0.0, False)
                if got is not None:
                    w, h, data = got[1]
                    st[key] = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w, h) + data, format="ppm")
                    pic.configure(image=st[key], text="")
                elif dec.error:
                    note = st["note_l"] if key == "img_left" else st["note_r"]
                    note.configure(text=f"No picture here (ffmpeg: {dec.error[:160]})", fg=T["warn"])
                    pic.configure(image="", text="No picture at this moment")
                    st[key] = None
                    dec.error = ""
            win.after(60, pump)

        win.bind("<Left>", lambda e: move_right(None, False, -1 / 25))
        win.bind("<Right>", lambda e: move_right(None, False, 1 / 25))
        st.update(set_to=lambda x: move_right(x), set_t=lambda x: move_left(x), use=use, done=close, pump=pump, vid=vid)
        win.protocol("WM_DELETE_WINDOW", close)
        set_steps()
        move_left(t_now)
        move_right(st["vt"])
        win.after(60, pump)
        self._hand_sync = st
        return st

    def _hand_sync_quiet(self, st: Dict):
        for proc in st.get("procs") or []:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        st["procs"] = []

    def _snippet_cmd(self, media: Path, seek: float, seconds: float) -> Optional[List[str]]:
        if shutil.which("ffplay"):
            return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", f"{max(0.0, seek):.2f}",
                    "-t", f"{seconds:.2f}", str(media)]
        if shutil.which("ffmpeg") and shutil.which("afplay"):
            chunk = Path(tempfile.gettempdir()) / f"condense_listen_{abs(hash((str(media), round(seek, 2)))) % 10**8}.wav"
            try:
                subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, seek):.2f}",
                                "-t", f"{seconds:.2f}", "-i", str(media), "-vn", str(chunk)], capture_output=True, timeout=60,
                               check=True)
            except Exception:  # noqa: BLE001
                return None
            return ["afplay", str(chunk)]
        return None

    def _hand_sync_listen(self, st: Dict, which: str, seconds: float = 4.0):
        """Sync by hand: listen to one side from its moment, or to both at once (in step: one sound; not: an echo)."""
        self._player_pause()
        self._hand_sync_quiet(st)
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == st.get("vid")), None) if doc is not None else None
        jobs = []
        if which in ("left", "both"):
            own = self._media()
            if own is not None:
                jobs.append((own, st["t"]))
        if which in ("right", "both") and v is not None and st.get("has_audio"):
            f = doc.video_file(v)
            if f is not None:
                jobs.append((f, st["vt"]))
        cmds = [self._snippet_cmd(m, t, seconds) for m, t in jobs]
        if not cmds or any(c is None for c in cmds):
            self.lbl_status.config(text="Listening needs ffplay (install ffmpeg with ffplay).")
            return []
        for cmd in cmds:  # (started together: their sounds begin within a few milliseconds of each other)
            try:
                st["procs"].append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            except Exception as exc:  # noqa: BLE001
                self.lbl_status.config(text=f"Could not play the sound: {exc}")
        st["listened"] = [(str(m), round(t, 2)) for m, t in jobs]
        return cmds

    def _nudge_video(self, delta: float):
        """The shown video's picture delta seconds later (+) or earlier (−) against the sound; saved once you stop."""
        v = self._selected_video()
        doc = self.active_doc
        if v is None or not v.get("pieces"):
            return
        doc.update_video(v["id"], pieces=videolink.shift_pieces(v["pieces"], delta),
                         anchors=[[a[0], round(a[1] - delta, 3)] for a in v.get("anchors") or []])
        tot = self.__dict__.get("_nudge_total", 0.0) + delta
        self._nudge_total = tot
        self.lbl_status.config(text=f"{v['label']}: picture {abs(tot):.1f} s {'later' if tot > 0 else 'earlier'} than before.")
        self._video_refresh()
        job = self.__dict__.get("_nudge_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

        def save():
            self._nudge_job = None
            total, self._nudge_total = self.__dict__.get("_nudge_total", 0.0), 0.0
            if abs(total) >= 1e-6 and self.active_doc is doc:
                self._commit(f"Nudged the video {v['label']}: picture {abs(total):.1f} s {'later' if total > 0 else 'earlier'}.")
        self._nudge_job = self.after(NUDGE_SAVE_MS, save)
        return save

    def _rename_video(self, vid: Optional[str]):
        doc = self.active_doc
        if doc is None:
            return
        old = self._main_video_label() if vid is None else next((v["label"] for v in doc.videos() if v["id"] == vid), "")
        new = simpledialog.askstring("Rename the video", "A short name (iPad screen, Phone, Room camera…):",
                                     initialvalue=old, parent=self)
        if not new or not new.strip() or new.strip() == old:
            return
        if vid is None:
            doc.data["video_label"] = new.strip()
        else:
            doc.update_video(vid, label=new.strip())
        if self._commit(f"Renamed the video {old} to {new.strip()}.") is not None:
            self._update_source_bars(force=True)
            self._cdt_draw_soon()

    def _remove_video(self, vid: str):
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return
        doc.remove_video(vid)
        if self._commit(f"Removed the video {v['label']} from the transcript (the file is not deleted).") is not None:
            self._video_sel = None
            self._update_source_bars(force=True)
            self._video_refresh()

    def _cdt_draw_soon(self):
        try:
            self._timeline_redraw()
        except Exception:  # noqa: BLE001
            pass
