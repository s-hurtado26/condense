"""More videos of one session: another camera, an iPad's screen recording, a phone's interview — shown with the
transcript, each lined up on its timeline.

The transcript's own video (find_video, video_link) stays "the main video": exports, trimming and subtitles use it.
Other videos are kept in the transcript (doc.videos()), each with pieces like a linked video's. The preview shows the
one chosen in the bar above the picture; the coding timeline shows a lane per video where it has a picture.

Lining up: by sound (core/videolink.find_extra_link — a single offset, then checked again every 10 minutes for the
devices' clocks drifting apart), or by hand when there is no sound to compare (an iPad recording without its
microphone): pick the moment in the other video that matches where the transcript is, then nudge in 0.1 s steps.
"""
import bisect
from types import SimpleNamespace

from condense.core import cliplink as cl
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

        def side(col, title, to, on_move, steps, fine):
            box = tk.Frame(cols, bg=bg)
            box.grid(row=0, column=col, padx=(0, 16) if col == 0 else 0, sticky="n")
            self._label(box, title, font="body_bold", bg=bg).pack(anchor="w")
            holder = tk.Frame(box, bg="#000000", width=480, height=270)  # (pixels: a Label's width is in characters
            holder.pack_propagate(False)                                 #  until it has a picture)
            holder.pack(pady=(4, 0))
            pic = tk.Label(holder, bg="#000000", text="…", fg=T["fg_dim"], wraplength=440)
            pic.pack(fill=tk.BOTH, expand=True)
            trow = tk.Frame(box, bg=bg)
            trow.pack(pady=(4, 2))
            time_lbl = self._label(trow, "", font="mono_small", bg=bg)
            time_lbl.pack(side=tk.LEFT)
            tvar = tk.StringVar(value="")
            tent = self._entry(trow, tvar, width=11)
            tent.pack(side=tk.LEFT, padx=(8, 0))
            tent.bind("<Return>", lambda e: on_move(parse_time(tvar.get()), False) if parse_time(tvar.get()) is not None else None)
            self._tip(tent, "Type a time (1:23.45, or 83.45) and press Return to go exactly there")
            box.tvar = tvar
            var = tk.DoubleVar(value=0.0)
            scale = ttk.Scale(box, from_=0.0, to=max(1.0, to), orient=tk.HORIZONTAL, variable=var, length=480,
                              command=lambda x: on_move(float(x), True))
            scale.pack()
            row = tk.Frame(box, bg=bg)
            row.pack(pady=(6, 0))
            for d, txt in steps:
                self._tool(row, txt, lambda d=d: on_move(None, False, d)).pack(side=tk.LEFT, padx=1)
            row2 = tk.Frame(box, bg=bg)
            row2.pack(pady=(3, 0))
            for d, txt in fine:
                self._tool(row2, txt, lambda d=d: on_move(None, False, d)).pack(side=tk.LEFT, padx=1)
            listen = self._tool(row2, "▶ Listen", lambda c=col: self._hand_sync_listen(st, "left" if c == 0 else "right"),
                                tip="Its sound from here, 4 s")
            listen.pack(side=tk.LEFT, padx=(8, 0))
            box.listen = listen
            box.note = self._label(box, "", font="small", fg=T["warn"], bg=bg, wraplength=470, justify=tk.LEFT)
            box.note.pack(anchor="w", pady=(4, 0))
            return box, pic, time_lbl, var

        steps = ((-10, "−10 s"), (-1, "−1 s"), (-0.5, "−0.5 s"), (0.5, "+0.5 s"), (1, "+1 s"), (10, "+10 s"))
        main_info = trimlib.probe(main_media) if main_media is not None and main_media.exists() else {}
        frame_l = 1.0 / float(main_info.get("fps") or 25.0)
        frame_r = 1.0 / float(info.get("fps") or 30.0)
        st["frame_l"], st["frame_r"] = frame_l, frame_r

        def precise(t: float) -> str:
            t = max(0.0, t)
            h, rem = divmod(t, 3600)
            m, sec = divmod(rem, 60)
            return f"{int(h)}:{int(m):02d}:{sec:05.2f}"

        def fine(frame):
            return ((-0.1, "−0.1 s"), (-frame, "−1 frame"), (frame, "+1 frame"), (0.1, "+0.1 s"))

        def parse_time(text: str) -> Optional[float]:
            """1:23.45 · 0:01:23.45 · 83.45 → seconds."""
            try:
                parts = [float(x) for x in str(text).strip().replace(",", ".").split(":")]
            except ValueError:
                return None
            if not parts or len(parts) > 3 or any(x < 0 for x in parts):
                return None
            secs = 0.0
            for x in parts:
                secs = secs * 60 + x
            return secs

        def move_left(x, from_scale=False, d=0.0):
            st["t"] = max(0.0, min(tdur, (st["t"] + d) if x is None else x))
            if not from_scale:
                st["var_l"].set(st["t"])
            cap = caplib.caption_at(doc, st["t"], hold=1.5)
            st["time_l"].configure(text="the transcript at")
            st["tvar_l"].set(precise(st["t"]))
            st["words"].configure(text=(f"{cap['speaker']}: " if cap and cap["speaker"] else "")
                                  + (" ".join(cap["words"]) if cap else "(nobody speaks here)"))
            words_refresh("left")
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
            st["time_r"].configure(text=f"{v['label']} at")
            st["tvar_r"].set(precise(st["vt"]))
            st["dec_r"].still(path, st["vt"], st["vt"], (480, 270))
            words_refresh("right")
            status()

        # ----- the words said around each moment: a few lines of each side's transcript (the other video's own, if
        # it has one), the one now chosen; click a line to go there; or find words — match the same sentence by hand
        def words_panel(box, which):
            holder = tk.Frame(box, bg=bg)
            holder.pack(fill=tk.X, pady=(6, 0))
            row = tk.Frame(holder, bg=bg)
            row.pack(fill=tk.X)
            var = tk.StringVar(value="")
            ent = self._entry(row, var, width=28)
            ent.pack(side=tk.LEFT)
            ent.bind("<Return>", lambda e: words_find(which))
            self._tool(row, "Find", lambda: words_find(which), tip="Words you hear: the next line that has them").pack(side=tk.LEFT, padx=4)
            lb = tk.Listbox(holder, height=7, width=70, activestyle="none", exportselection=False, bg=T["bg_input"],
                            fg=T["fg_primary"], selectbackground=T["accent"], selectforeground="#ffffff",
                            font=self.f["small"], relief=tk.FLAT, highlightthickness=0)
            lb.pack(fill=tk.X, pady=(4, 0))
            lb.bind("<<ListboxSelect>>", lambda e: words_pick(which))
            st[f"find_{which}"], st[f"list_{which}"], st[f"words_box_{which}"] = var, lb, holder
            st[f"rows_{which}"] = []

        def words_doc(which):
            return doc if which == "left" else st.get("tdoc_r")

        def words_refresh(which):
            d = words_doc(which)
            lb = st.get(f"list_{which}")
            if lb is None or d is None or not d.segments:
                return
            starts = st.setdefault(f"starts_{which}", [float(x.get("start", 0.0)) for x in d.segments])
            at = st["t"] if which == "left" else st["vt"]
            i = max(0, bisect.bisect_right(starts, at + 0.05) - 1)
            lo = max(0, min(i - 3, len(starts) - 7))
            rows = list(range(lo, min(len(starts), lo + 7)))
            if rows != st[f"rows_{which}"]:
                st[f"rows_{which}"] = rows
                lb.delete(0, tk.END)
                for j in rows:
                    sg = d.segments[j]
                    lb.insert(tk.END, f"{short_ts(float(sg['start']))[:-2]}  " + (f"{sg.get('speaker')}: " if sg.get("speaker") else "")
                              + str(sg.get("text", "")).strip())
            lb.selection_clear(0, tk.END)
            if i in rows:
                lb.selection_set(rows.index(i))
                lb.see(rows.index(i))

        def words_go(which, j):
            t = float(words_doc(which).segments[j]["start"])
            (move_left if which == "left" else move_right)(t)
            return t

        def words_pick(which):
            sel = st[f"list_{which}"].curselection()
            if not sel or int(sel[0]) >= len(st[f"rows_{which}"]):
                return None
            return words_go(which, st[f"rows_{which}"][int(sel[0])])

        def words_find(which):
            d = words_doc(which)
            q = st[f"find_{which}"].get().strip().lower()
            if d is None or not q:
                return None
            starts = st.setdefault(f"starts_{which}", [float(x.get("start", 0.0)) for x in d.segments])
            at = st["t"] if which == "left" else st["vt"]
            i = bisect.bisect_right(starts, at + 0.05)
            n = len(d.segments)
            for k in range(n):
                j = (i + k) % n
                if q in str(d.segments[j].get("text", "")).lower():
                    return words_go(which, j)
            (st["note_l"] if which == "left" else st["note_r"]).configure(text=f"“{q}” isn't in its transcript.", fg=T["warn"])
            return None

        def words_load_right():
            """The other video's own transcript (transcribed in Condense), if it has one: its words, on its clock."""
            tp = cl.clip_transcript_for(path)
            if tp is None or Path(tp).resolve() == Path(doc.path).resolve():
                return False
            try:
                st["tdoc_r"] = TranscriptDocument.load(Path(tp))
            except Exception:  # noqa: BLE001
                return False
            st.pop("starts_right", None)
            st["rows_right"] = []
            for c in st["words_none_r"].winfo_children():
                c.destroy()
            st["words_none_r"].pack_forget()
            st["words_box_right"].pack(fill=tk.X, pady=(6, 0))
            words_refresh("right")
            return True

        def transcribe_right():
            self._enqueue_video_paths([str(path)])
            st["words_wait"] = True
            for c in st["words_none_r"].winfo_children():
                c.destroy()
            self._label(st["words_none_r"], f"{v['label']} is in the queue: its words show here once it is transcribed "
                                            "(this window can stay open).", font="small", fg=T["fg_secondary"], bg=bg,
                        wraplength=470, justify=tk.LEFT).pack(anchor="w")
            return True

        left_box, st["pic_l"], st["time_l"], st["var_l"] = side(0, f"{main_name} (the transcript's)", tdur, move_left, steps,
                                                                fine(frame_l))
        st["words"] = self._label(left_box, "", font="small", fg=T["fg_secondary"], bg=bg, wraplength=470, justify=tk.LEFT)
        st["words"].pack(anchor="w", pady=(6, 0))
        if main_media is None:
            st["pic_l"].configure(text="The transcript has no video: find the moment by its words below.")
        words_panel(left_box, "left")
        right_box, st["pic_r"], st["time_r"], st["var_r"] = side(1, v["label"], vdur, move_right, steps, fine(frame_r))
        st["tvar_l"], st["tvar_r"] = left_box.tvar, right_box.tvar
        st["note_l"], st["note_r"] = left_box.note, right_box.note
        words_panel(right_box, "right")
        st["words_box_right"].pack_forget()
        st["words_none_r"] = tk.Frame(right_box, bg=bg)
        st["words_none_r"].pack(fill=tk.X, pady=(6, 0))
        st["tdoc_r"] = None
        if not words_load_right():
            if st["has_audio"]:
                self._label(st["words_none_r"], f"{v['label']} has no transcript yet. With one, its words show here too: "
                                                "find the same sentence on both sides.", font="small", fg=T["fg_secondary"],
                            bg=bg, wraplength=470, justify=tk.LEFT).pack(anchor="w")
                self._tool(st["words_none_r"], "Transcribe it, to match by its words", transcribe_right).pack(anchor="w", pady=(4, 0))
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
            st["result"].configure(text=f"Matched like this, {v['label']} at {short_ts(st['vt'])[:-2]} shows what happens at "
                                        f"{short_ts(st['t'])[:-2]} of the transcript: it started {precise(abs(off))} "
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
            for wav in st.get("wavs") or []:
                try:
                    wav.unlink()
                except OSError:
                    pass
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
            if st.get("words_wait") and time.monotonic() - st.get("words_checked", 0.0) > 2.0:
                st["words_checked"] = time.monotonic()
                if words_load_right():
                    st["words_wait"] = False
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

        def key_step(e, d):
            if e.widget.winfo_class() in ("Entry", "TEntry", "Listbox"):  # (typing a time or words: the arrows are theirs)
                return None
            move_right(None, False, d)
            return "break"
        win.bind("<Left>", lambda e: key_step(e, -frame_r))
        win.bind("<Right>", lambda e: key_step(e, frame_r))
        win.bind("<Shift-Left>", lambda e: key_step(e, -0.1))
        win.bind("<Shift-Right>", lambda e: key_step(e, 0.1))
        st.update(set_to=lambda x: move_right(x), set_t=lambda x: move_left(x), use=use, done=close, pump=pump, vid=vid,
                  find=words_find, pick=words_pick, go=words_go, transcribe=transcribe_right, load_right=words_load_right,
                  parse=parse_time)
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

    @staticmethod
    def _snippet_extract_cmd(jobs: List[Tuple[Path, float]], seconds: float, out: Path) -> List[str]:
        """ffmpeg cutting exactly `seconds` of sound from each (file, moment) — -ss before -i decodes up to the
        moment, to the sample (a player's own seek jumps to the nearest keyframe, seconds off) — mixed into one file
        when there are two: they then start at the same instant."""
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
        for media, t in jobs:
            cmd += ["-ss", f"{max(0.0, float(t)):.3f}", "-t", f"{seconds:.3f}", "-i", str(media)]
        if len(jobs) == 1:
            return cmd + ["-map", "0:a:0", "-vn", "-ac", "2", "-ar", "48000", str(out)]
        n = len(jobs)
        graph = "".join(f"[{k}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{k}];" for k in range(n))
        graph += "".join(f"[a{k}]" for k in range(n)) + f"amix=inputs={n}:duration=longest:dropout_transition=0[mix]"
        return cmd + ["-filter_complex", graph, "-map", "[mix]", "-ac", "2", "-ar", "48000", str(out)]

    @staticmethod
    def _snippet_player(wav: Path) -> Optional[List[str]]:
        if shutil.which("afplay"):
            return ["afplay", str(wav)]
        if shutil.which("ffplay"):
            return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(wav)]
        return None

    def _hand_sync_listen(self, st: Dict, which: str, seconds: float = 4.0):
        """Sync by hand: listen to one side from its moment, or to both at once (in step: one sound; not: an echo).
        The sound is cut first, to the sample, so a step of 0.1 s is heard as 0.1 s."""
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
        if not jobs:
            return []
        fd, name = tempfile.mkstemp(prefix="condense_listen_", suffix=".wav")
        os.close(fd)
        wav = Path(name)
        st.setdefault("wavs", []).append(wav)
        try:
            res = subprocess.run(self._snippet_extract_cmd(jobs, seconds, wav), capture_output=True, timeout=60)
        except Exception as exc:  # noqa: BLE001
            self.lbl_status.config(text=f"Could not cut the sound: {exc}")
            return []
        if res.returncode != 0 or not wav.exists() or wav.stat().st_size < 1000:
            err = (res.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            self.lbl_status.config(text=f"Could not cut the sound: {err[-1] if err else 'ffmpeg failed'}")
            return []
        player = self._snippet_player(wav)
        if player is None:
            self.lbl_status.config(text="Listening needs afplay (on a Mac) or ffplay (with ffmpeg).")
            return []
        try:
            st["procs"].append(subprocess.Popen(player, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except Exception as exc:  # noqa: BLE001
            self.lbl_status.config(text=f"Could not play the sound: {exc}")
            return []
        st["listened"] = [(str(m), round(t, 2)) for m, t in jobs]
        st["wav"] = wav
        return [player]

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
