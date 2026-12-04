"""Video preview synced to the player, and linking a video to a transcript afterwards (without re-encoding).

The preview has two screens: a column in the Transcript tab (in Code and Edit mode) and a window of its own (pop-out,
resizable, full screen). One player feeds the screen in view: the pop-out when it is open, else the tab's column. The
picture is fitted to the screen (enlarged too), and fitted again when the screen changes size.
"""
from types import SimpleNamespace

from condense.core import videolink
from condense.gui._common import *  # noqa: F401,F403
from condense.media import trim as trimlib


class VideoMixin:
    # ----- video preview -----
    VIDEO_FPS = 15
    _stream_fps = 15  # (the big picture's rate of the stream now: VIDEO_FPS, or fewer when the window can't keep up)

    def _make_video_screen(self, name: str, parent, controls: bool = False, link: bool = True) -> SimpleNamespace:
        """A place the video is shown: the big picture with the stage around it (gui/video_stage.py) — the other videos,
        the reference picture, subtitles, and in its own window a player bar — and the Link-a-video button."""
        T = THEME
        frame = tk.Frame(parent, bg=T["bg_panel"])
        label = tk.Label(frame, bg="#07080b", fg=T["fg_dim"], font=self.f["small"], text="No video", justify=tk.CENTER,
                         wraplength=260, bd=0, highlightthickness=0, padx=0, pady=0)
        scr = SimpleNamespace(name=name, frame=frame, label=label, link=None, link_shown=False, play_btn=None)
        self._build_stage(scr)
        if link:
            scr.link = self._tool(frame, "Link a video…", self._link_video_dialog)
        label.bind("<Configure>", lambda e, scr=scr: self._video_resized(scr), add="+")
        self.__dict__.setdefault("_video_screens", {})[name] = scr
        self._stage_update(force=True)
        return scr

    def _build_video_panel(self):
        tx = self._make_video_screen("tx", self.tx_paned)
        self.video_frame, self.video_label, self.lbl_video_caption = tx.frame, tx.label, tx.caption
        self.btn_link_video = tx.link
        self._video_seg_end: Optional[float] = None  # transcript time where the linked video's current piece ends
        self._video_linking = False
        self._video_proc: Optional[subprocess.Popen] = None
        self._video_gen = 0
        self._video_q: "queue.Queue" = queue.Queue(maxsize=6)
        self._video_next = None
        self._still_q: "queue.Queue" = queue.Queue()
        self._still_req = 0
        self._still_busy = False      # one frame grab at a time …
        self._still_pending = None    # … and only the newest request waits (holding ↓ or scrolling fast)
        self._video_img = None
        self._video_panel_shown = False
        self._video_popout = None
        self._video_cur_screen = None
        self.after(40, self._video_pump)
        self.after_idle(self._toggle_video_panel)

    def _toggle_video_panel(self):
        # while the video plays in a window of its own there is no column for it in the Transcript tab: the empty
        # dark box took room from the transcript
        want = bool(self.var_show_video.get()) and self.__dict__.get("_video_popout") is None
        if want and not self._video_panel_shown:
            width = int(self.__dict__.get("_video_col_width") or max(480, self.winfo_width() * 2 // 5))
            self.tx_paned.add(self.video_frame, minsize=200, width=width, stretch="never")
            self._video_panel_shown = True
        elif not want and self._video_panel_shown:
            self._video_stop()
            try:
                self._video_col_width = int(self.video_frame.winfo_width()) if self.video_frame.winfo_width() > 50 else None
            except Exception:
                self._video_col_width = None
            self.tx_paned.forget(self.video_frame)
            self._video_panel_shown = False
        self._video_retarget(force=True)

    def _video_screen(self) -> Optional[SimpleNamespace]:
        """The screen in view: the pop-out window, else the Transcript tab's column (None if the video is hidden)."""
        pop = self.__dict__.get("_video_popout")
        if pop is not None:
            return pop
        screens = self.__dict__.get("_video_screens", {})
        return screens.get("tx") if self.__dict__.get("_video_panel_shown") else None

    def _video_retarget(self, force: bool = False):
        """The screen in view changed (tab switched, pop-out opened or closed): show the video there."""
        scr = self._video_screen()
        if scr is self.__dict__.get("_video_cur_screen") and not force:
            return
        self._video_cur_screen = scr
        self._video_refresh()

    def _video_refresh(self):
        """Show the current moment again (another screen, another size, another source)."""
        self._video_stop()
        if self._video_screen() is None:
            return
        if self.__dict__.get("playing", False):
            self._video_start(self._current_pos())
        else:
            self._video_still(self.__dict__.get("play_pos", 0.0))

    def _video_resized(self, scr):
        """A screen changed size: fit the picture again once it rests (not for every pixel of a drag)."""
        if scr is not self._video_screen():
            return
        job = self.__dict__.get("_video_resize_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

        def settle():
            self._video_resize_job = None
            size = self._video_size()
            last = self.__dict__.get("_video_last_size") or (0, 0)
            if abs(size[0] - last[0]) > 8 or abs(size[1] - last[1]) > 8:
                self._video_refresh()

        self._video_resize_job = self.after(250, settle)

    # ----- the pop-out window -----
    def _video_pop_out(self):
        """⤢: the video in a window of its own — as large as you like, or full screen (F, double-click)."""
        pop = self.__dict__.get("_video_popout")
        if pop is not None:
            try:
                pop.win.lift()
            except Exception:
                pass
            return pop
        win = tk.Toplevel(self)
        win.condense_free = True  # a window of its own: it can go to another screen (see raise_new in app.py)
        win.title("Video — " + (self.active_doc.base_name if self.active_doc is not None else "Condense"))
        win.configure(bg=THEME["bg_panel"])
        win.geometry(self.settings.get("video_popout_geometry", "1280x800"))
        scr = self._make_video_screen("pop", win, controls=True, link=False)
        scr.frame.pack(fill=tk.BOTH, expand=True)
        scr.win = win
        win.protocol("WM_DELETE_WINDOW", self._video_pop_in)
        for seq in ("<Key-f>", "<Key-F>"):
            win.bind(seq, lambda e: self._video_fullscreen())
        scr.label.bind("<Double-Button-1>", lambda e: self._video_fullscreen())
        win.bind("<space>", lambda e: (self._toggle_play(), "break")[-1])
        self._video_popout = scr
        self._toggle_video_panel()  # (the column in the Transcript tab goes; it comes back with "Back into the window")
        self._video_retarget()
        return scr

    def _video_fullscreen(self):
        pop = self.__dict__.get("_video_popout")
        if pop is None:
            return
        try:
            pop.win.attributes("-fullscreen", not bool(pop.win.attributes("-fullscreen")))
        except Exception:
            pass

    def _video_pop_in(self):
        pop = self.__dict__.get("_video_popout")
        if pop is None:
            return
        try:
            if not bool(pop.win.attributes("-fullscreen")):
                self.settings["video_popout_geometry"] = pop.win.geometry()
        except Exception:
            pass
        self._video_popout = None
        self.__dict__.get("_video_screens", {}).pop("pop", None)
        try:
            pop.win.destroy()
        except Exception:
            pass
        self._toggle_video_panel()  # the column again, as wide as it was
        self._video_retarget()

    def _preview_media(self) -> Optional[Path]:
        """What the preview decodes: the transcript's video, or with Playback ▸ Sharper preview the original recording
        when it is on the same timeline (not trimmed, not merged, not a linked video)."""
        if self._selected_video() is not None:  # another device's video, chosen above the picture
            return self._selected_video_file()
        media = self._video_media()
        doc = self.active_doc
        if media is None or doc is None or not self.var_preview_original.get() or self._video_pieces():
            return media
        orig = doc.original_recording()
        return orig if orig is not None else media

    def _video_media(self) -> Optional[Path]:
        """A video for the open transcript (see TranscriptDocument.find_video)."""
        doc = self.active_doc
        return doc.find_video() if doc is not None else None

    def _video_pieces(self) -> Optional[List[List[float]]]:
        doc = self.active_doc
        return doc.video_pieces() if doc is not None and doc.media_path("video") else None

    def _video_on_timeline(self) -> Optional[Path]:
        """The video only if its time is the transcript's time (what a trimmed export may cut)."""
        media = self._video_media()
        return media if media is not None and videolink.is_same_timeline(self._video_pieces()) else None

    def _video_map(self, pos: float) -> Tuple[Optional[float], Optional[float]]:
        """(position in the shown video for transcript time pos or None, transcript time where that changes or None)."""
        pieces = self._preview_pieces()
        if pieces == []:  # another video, not synced yet (or not overlapping the transcript)
            return None, None
        return videolink.to_video_time(pieces, pos)

    def _video_size(self) -> Tuple[int, int]:
        """The picture's room on the screen in view (even numbers, as video scaling needs)."""
        scr = self._video_screen()
        w = h = 0
        if scr is not None:
            try:
                w, h = int(scr.label.winfo_width()), int(scr.label.winfo_height())
            except Exception:
                w = h = 0
        if w <= 40 or h <= 40:
            w, h = 480, 270
        return max(160, min(3840, w)) // 2 * 2, max(90, min(2160, h)) // 2 * 2

    def _video_width(self) -> int:
        return self._video_size()[0]

    def _video_ffmpeg(self, media: Path, pos: float, single: bool, duration: Optional[float] = None) -> List[str]:
        """pos: position in the video file (already mapped from transcript time). duration: stop after that long."""
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
        if IS_MAC:
            cmd += ["-hwaccel", "videotoolbox"]
        cmd += ["-ss", f"{max(0.0, pos):.3f}", "-i", str(media), "-an", "-sn"]
        if duration is not None and not single:
            cmd += ["-t", f"{max(0.05, duration):.3f}"]
        w, h = self._video_size()
        self._video_last_size = (w, h)
        # fitted to the screen, enlarged too; lanczos keeps text and faces sharp when making the picture smaller
        scale = f"scale=w={w}:h={h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
        vf = scale if single else f"fps={self._stream_fps},{scale}"
        cmd += ["-vf", vf] + (["-frames:v", "1"] if single else []) + ["-f", "image2pipe", "-vcodec", "ppm", "-"]
        return cmd

    def _video_start(self, pos: float):
        self._video_stop()
        self._update_source_bars()
        self._tiles_start(pos)
        media = self._preview_media()
        self._video_caption_media = media  # for the caption: not looked up again for every frame (disk checks)
        if media is None or self._video_screen() is None or not shutil.which("ffmpeg"):
            return
        vpos, change_at = self._video_map(pos)
        self._video_seg_end = change_at  # the pump restarts the stream here (next piece of a linked video)
        if vpos is None:
            self._show_no_picture_here()
            return
        self._video_gen += 1
        gen = self._video_gen
        self._stream_fps = fps = self._video_fps()
        self._video_q = queue.Queue(maxsize=6)
        q = self._video_q
        duration = (change_at - pos) if change_at is not None else None
        errf = tempfile.TemporaryFile()  # (ffmpeg's messages: shown when it gives no picture at all)
        try:
            proc = subprocess.Popen(self._video_ffmpeg(media, vpos, single=False, duration=duration),
                                    stdout=subprocess.PIPE, stderr=errf)
        except Exception:
            return
        self._video_proc = proc

        def reader():
            i = 0
            frames = 0
            try:
                while self._video_gen == gen:
                    frame = read_ppm_frame(proc.stdout)
                    if frame is None:
                        break
                    item = (gen, pos + i / fps, frame)
                    i += 1
                    frames += 1
                    while self._video_gen == gen:  # bounded queue = ffmpeg is paced by playback
                        try:
                            q.put(item, timeout=0.2)
                            break
                        except queue.Full:
                            continue
            except (OSError, ValueError):  # the pipe was closed under us: the stream was stopped
                pass
            finally:
                end_process(proc)  # also when ffmpeg is still writing: it must not stay behind
                if not frames and self._video_gen == gen and proc.returncode not in (0, None, -9, -15):
                    why = last_error_line(errf, f"ffmpeg ended with code {proc.returncode}")
                    self.after(0, lambda: self._show_no_picture_why(why))  # (it stayed black without a word)
                errf.close()

        threading.Thread(target=reader, daemon=True).start()

    def _video_stop(self):
        self._tiles_stop()
        self._video_gen = self.__dict__.get("_video_gen", 0) + 1
        proc = self.__dict__.get("_video_proc")
        if proc is not None:
            end_process(proc)
        self._video_proc = None
        self._video_next = None
        self._video_seg_end = None

    def _video_still(self, pos: float):
        if self._video_screen() is None:
            return
        self._update_source_bars()
        self._tiles_still(pos)
        media = self._preview_media()
        self._video_caption_media = media
        if media is None:
            self._show_no_video()
            return
        vpos, _ = self._video_map(pos)
        self._still_req += 1
        req = self._still_req
        if vpos is None:
            self._show_no_picture_here()
            return
        cmd = self._video_ffmpeg(media, vpos, single=True)
        if self.__dict__.get("_still_busy"):
            self._still_pending = (req, pos, cmd)  # replaces any older waiting request
            return
        self._still_grab(req, pos, cmd)

    def _still_grab(self, req: int, pos: float, cmd: List[str]):
        self._still_busy = True

        def grab():
            err = ""
            try:
                res = subprocess.run(cmd, capture_output=True, timeout=20)
                import io
                frame = read_ppm_frame(io.BytesIO(res.stdout))
                if frame is None:
                    lines = [ln for ln in res.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
                    err = lines[-1].strip() if lines else f"ffmpeg ended with code {res.returncode}"
            except Exception as exc:  # noqa: BLE001
                frame, err = None, str(exc) or type(exc).__name__
            self._still_q.put((req, pos, frame, err))  # also when it failed: the pump starts the next one

        threading.Thread(target=grab, daemon=True).start()

    def _set_link_button(self, shown: bool):
        scr = self._video_screen() or self.__dict__.get("_video_screens", {}).get("tx")
        for other in self.__dict__.get("_video_screens", {}).values():
            want = shown and other is scr and other.link is not None
            if want and not other.link_shown:
                other.link.place(in_=other.label, relx=0.5, rely=0.78, anchor="n")
                other.link.lift()
            elif not want and other.link_shown:
                other.link.place_forget()
            other.link_shown = want
        self._link_btn_shown = shown and scr is not None and scr.link is not None

    def _video_target(self) -> SimpleNamespace:
        return self._video_screen() or self.__dict__["_video_screens"]["tx"]

    def _show_no_video(self):
        self._video_img = None
        doc = self.active_doc
        extra = self._selected_video()
        if extra is not None:
            scr = self._video_target()
            scr.label.configure(image="", text=f"The video {extra['label']} was moved or deleted.\n\n⋯ ▸ Remove it, or add it "
                                               "again from where it is now.")
            self._set_link_button(False)
            return
        recorded = doc.media_path("video") if doc is not None else None
        if recorded is not None and not recorded.exists():
            why = f"The video {recorded.name} was moved or deleted."
        else:
            why = "No video on this transcript's timeline (audio only, or trimmed without the Compress step)."
        scr = self._video_target()
        scr.label.configure(image="", text=f"{why}\n\nLink the recording's video to watch it with the transcript — "
                                           "nothing is re-encoded; Condense lines it up by its sound.")
        self._set_link_button(doc is not None)

    def _show_no_picture_here(self):
        """A linked video that has no picture for this moment (cut out before transcribing, or outside the video)."""
        self._video_img = None
        scr = self._video_target()
        extra = self._selected_video()
        if extra is not None and not extra.get("pieces"):
            text = f"{extra['label']} isn't lined up with the transcript yet.\n\n⋯ ▸ Sync by its sound again, or by hand."
        elif extra is not None:
            text = f"{extra['label']} has no picture for this moment (it was recording only part of the session)."
        else:
            text = "The linked video has no picture for this moment."
        scr.label.configure(image="", text=text)
        self._set_link_button(False)

    def _show_no_picture_why(self, err: str):
        media = self.__dict__.get("_video_caption_media")
        scr = self._video_target()
        scr.label.configure(image="", text=f"ffmpeg could not show a picture from {media.name if media else 'the video'}:"
                                           f"\n{err[:300]}")

    def _show_frame(self, pos: float, frame: Tuple[int, int, bytes]):
        w, h, data = frame
        try:
            img = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w, h) + data, format="ppm")
        except Exception:
            return
        self._video_img = img  # keep a reference, or Tk drops the image
        scr = self._video_target()
        scr.label.configure(image=img, text="")
        self._set_link_button(False)

    def _video_pump(self):
        frame_tick = False
        try:
            playing = bool(self.__dict__.get("playing", False))
            self._video_load_check(playing)
            for scr in self.__dict__.get("_video_screens", {}).values():
                if scr.play_btn is not None and getattr(scr, "shows_playing", None) != playing:
                    scr.play_btn.configure(text="⏸" if playing else "▶")
                    scr.shows_playing = playing
            if self.playing and self._video_seg_end is not None and self._current_pos() >= self._video_seg_end - 0.02:
                self._video_start(self._current_pos())  # next piece of a linked video (or a gap without picture)
            if self._video_proc is not None and self.playing:
                now = self._current_pos()
                latest = None
                while True:
                    item = self._video_next
                    self._video_next = None
                    if item is None:
                        try:
                            item = self._video_q.get_nowait()
                        except queue.Empty:
                            break
                    if item[0] != self._video_gen:
                        continue
                    if item[1] <= now + 0.05:
                        latest = item
                    else:
                        self._video_next = item  # not due yet
                        break
                if latest is not None:
                    self._show_frame(latest[1], latest[2])
                    frame_tick = True
            while True:
                try:
                    req, pos, frame, err = self._still_q.get_nowait()
                except queue.Empty:
                    break
                self._still_busy = False
                if frame is not None and req == self._still_req and not (self.playing and self._video_proc is not None):
                    self._show_frame(pos, frame)
                elif frame is None and err and req == self._still_req and self._video_img is None:
                    self._show_no_picture_why(err)  # (it stayed black without a word)
            pending = self.__dict__.get("_still_pending")
            if pending is not None and not self._still_busy:
                self._still_pending = None
                if pending[0] == self._still_req:
                    self._still_grab(*pending)
            try:
                # while the big picture plays, the small videos and the subtitles change with its frames: one redraw
                # of the window a frame (on the Mac Tk draws the whole window again for any change in it)
                self._stage_pump(frame_tick or not (playing and self._video_proc is not None))
            except Exception as exc:  # noqa: BLE001 — the small videos must never stop the big one
                self.__dict__["_stage_error"] = str(exc)
        finally:
            self.after(40, self._video_pump)

    FPS_STEPS = (15, 10, 7)  # the big picture's frames a second: lower when the window can't keep up

    def _video_fps(self) -> int:
        scr = self._video_screen()
        return int((self.__dict__.get("_fps_by_screen") or {}).get(scr.name if scr is not None else "", self.VIDEO_FPS))

    def _video_load_check(self, playing: bool):
        """While playing, how late the video's ticks come (each is asked for 40 ms after the last): when the window is
        so busy drawing that they come 65 ms apart and more for two seconds (the Mac, beside a long transcript), the
        big picture plays at fewer frames a second (15 → 10 → 7) instead of making everything wait; when they come on
        time again for 20 s, back up a step."""
        now = time.monotonic()
        last = self.__dict__.get("_pump_last")
        self._pump_last = now
        if not playing or last is None or self._video_proc is None:
            self._pump_avg, self._pump_since = 0.04, now
            return
        dt = min(1.0, now - last)
        avg = self._pump_avg = 0.9 * self.__dict__.get("_pump_avg", 0.04) + 0.1 * dt
        since = self.__dict__.get("_pump_since", now)
        scr = self._video_screen()
        if scr is None:
            return
        fps_now = self._video_fps()
        steps = list(self.FPS_STEPS)
        k = steps.index(fps_now) if fps_now in steps else 0
        new = None
        if avg > 0.065 and now - since > 2.0 and k < len(steps) - 1:
            new = steps[k + 1]
        elif avg < 0.046 and now - since > 20.0 and k > 0:
            new = steps[k - 1]
        if new is None:
            return
        self.__dict__.setdefault("_fps_by_screen", {})[scr.name] = new
        self._pump_since = now
        self._pump_avg = 0.04
        self.__dict__["_fps_changes"] = self.__dict__.get("_fps_changes", 0) + 1
        self._video_start(self._current_pos())

    def _open_externally(self, path) -> bool:
        """Open a file or folder with the desktop's default app (Finder / Files / the video player)."""
        try:
            subprocess.Popen(open_command(path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception as exc:
            self._append_log(f"Could not open {path}: {exc}", "ERROR")
            return False

    def _open_in_quicktime(self):
        """macOS: open the video in QuickTime at the current position. Linux: open it in the default video player."""
        media = self._preview_media() if self._selected_video() is not None else self._video_media()
        pos = self._current_pos()
        if media is not None:
            vpos, _ = self._video_map(pos)
            if vpos is None:  # no picture for this moment: open the transcript's own audio instead
                media = self._media()
            else:
                pos = vpos
        else:
            media = self._media() if self.active_doc else None
        if media is None:
            self.lbl_status.config(text="No video for this transcript.")
            return
        self._player_pause()
        if not IS_MAC_PLATFORM:
            if self._open_externally(media):
                self.lbl_status.config(text=f"Opened in your video player — jump to {short_ts(pos)[:-2]} there.")
            return
        path = str(media).replace("\\", "\\\\").replace('"', '\\"')
        script = (f'tell application "QuickTime Player"\nactivate\nset d to open (POSIX file "{path}")\n'
                  f"set current time of d to {pos:.2f}\nend tell")
        try:
            subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            self._append_log(f"Could not open QuickTime: {exc}", "ERROR")

    # ----- linking a video afterwards -----
    def _link_video_start_dir(self) -> str:
        doc = self.active_doc
        recorded = doc.media_path("video")
        if recorded is not None and recorded.parent.is_dir():
            return str(recorded.parent)
        for inp in (doc.data.get("provenance") or {}).get("inputs") or []:
            parent = Path(inp.get("path", "")).parent
            if parent.is_dir():
                return str(parent)
        return str(doc.out_dir)

    def _link_video_dialog(self, path: Optional[str] = None, wait: bool = False):
        """Pick a video and line it up with the transcript by its sound: the original recording of a LosslessCut-trimmed
        transcript, a moved or renamed video, or a separate camera's. Nothing is re-encoded."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return
        if self._video_busy():  # (one line-up at a time: says it's still running, offers to stop it)
            return
        if path is None:
            path = self._ask_open_file("Video for this transcript", self._link_video_start_dir(), MEDIA_FILETYPES)
            if not path:
                return
        video = Path(path)
        try:
            info = trimlib.probe(video)
        except Exception:
            info = {"video": False, "duration": 0.0}
        if not info["video"]:
            messagebox.showerror("Link a video", f"{video.name} has no picture, or could not be read.", parent=self)
            return
        audio = self._media()
        if audio is None:
            if messagebox.askyesno("Link a video", "The transcript's own audio was not found, so Condense cannot check by the "
                                   "sound where this video belongs.\n\nLink it anyway, starting together with the transcript?",
                                   parent=self):
                self._apply_video_link(video, None)
            return
        try:
            transcript_dur = trimlib.probe(audio)["duration"] or self._duration()
        except Exception:
            transcript_dur = self._duration()
        def job(stop, on_progress):
            return videolink.find_link(audio, video, transcript_dur, info["duration"], doc.data.get("provenance"),
                                       stop=stop, cache_dir=APP_SUPPORT_DIR / "cache" / "audio", on_progress=on_progress)

        def done(result):
            if "stopped" in result:
                return
            if self.active_doc is not doc:
                self.lbl_status.config(text="Linking stopped: another transcript was opened. Link the video again there.")
                return
            if "error" in result:
                messagebox.showerror("Link a video", f"Could not compare {video.name} with the transcript:\n\n{result['error']}", parent=self)
                self.lbl_status.config(text="")
                return
            link = result["link"]
            if link["confident"]:
                self._apply_video_link(video, link)
                return
            if messagebox.askyesno("Link a video", f"Condense could not find this transcript's sound in {video.name} "
                                   f"(best match {max(0.0, link['score']):.0%}).\n\nIs it the right recording? Link it anyway, "
                                   "starting together with the transcript?", parent=self):
                self._apply_video_link(video, None)
            else:
                self.lbl_status.config(text="No video linked.")

        self._lineup(video, job, done, wait=wait)

    @staticmethod
    def _describe_video_link(link: Optional[Dict]) -> str:
        pieces = (link or {}).get("pieces")
        if videolink.is_same_timeline(pieces):
            return "on the transcript's timeline"
        if len(pieces) > 1:
            return f"in {len(pieces)} pieces (the parts kept in LosslessCut)"
        ts, vs, _ = pieces[0]
        shift = vs - ts
        return (f"the video starts {short_ts(abs(shift))[:-2]} {'before' if shift > 0 else 'after'} the transcript")

    def _apply_video_link(self, video: Path, link: Optional[Dict]):
        doc = self.active_doc
        doc.link_video(str(video), link)
        how = self._describe_video_link(link)
        if self._commit(f"Linked the video {video.name} ({how}).") is None:
            return
        self._append_log(f"Linked {video} to {doc.path.name}: {how}" + (f"; {link['method']}, match {link['score']:.0%}" if link else "")
                         + ". The video was not changed.", "SUCCESS")
        self._refresh_video()

    def _unlink_video(self):
        doc = self.active_doc
        if doc is None or doc.media_path("video") is None:
            self.lbl_status.config(text="No video is linked to this transcript.")
            return
        name = doc.media_path("video").name
        doc.link_video(None)
        if self._commit(f"Unlinked the video {name} (the file is not deleted).") is not None:
            self._refresh_video()

    def _refresh_video(self):
        self._video_stop()
        if self.__dict__.get("playing", False):
            self._video_start(self._current_pos())
        else:
            self._video_still(self.__dict__.get("play_pos", 0.0))

    def _apply_speaker_mapping(self, mapping: Dict[str, str]):
        doc = self.active_doc
        if doc is None:
            return
        count = doc.rename_speakers(mapping)
        if not count:
            return
        pairs = ", ".join(f"{o} → {n}" for o, n in mapping.items())
        if self._commit(f"Renamed {pairs}.") is not None:
            self._rerender()
            if self.edit_seg_idx is not None:
                self._load_segment_into_editor(self.edit_seg_idx)
            self._append_log(f"Renamed {pairs} ({count} segments); transcript and exports updated.", "SUCCESS")
