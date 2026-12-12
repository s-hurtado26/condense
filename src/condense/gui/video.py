"""Video preview synced to the player, and linking a video to a transcript afterwards (without re-encoding).

The preview has two screens: a column in the Transcript tab (in Code and Edit mode) and a window of its own (pop-out,
resizable, full screen). One player feeds the screen in view: the pop-out when it is open, else the tab's column. The
picture is fitted to the screen (enlarged too), and fitted again when the screen changes size.
"""
from types import SimpleNamespace

from condense.core import videolink
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from condense.core.util import short_ts
from condense.gui.theme import MEDIA_FILETYPES, THEME
from condense.platform import APP_SUPPORT_DIR, IS_MAC_PLATFORM, open_command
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
        self._video_linking = False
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
            except tk.TclError:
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
            except tk.TclError:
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
            except tk.TclError:
                pass
            return pop
        win = self._dialog("Video — " + (self.active_doc.base_name if self.active_doc is not None else "Condense"),
                           pad=(0, 0), free=True, place=False)  # a window of its own: it can go to another screen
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
        except tk.TclError:
            pass

    def _video_pop_in(self):
        pop = self.__dict__.get("_video_popout")
        if pop is None:
            return
        try:
            if not bool(pop.win.attributes("-fullscreen")):
                self.settings["video_popout_geometry"] = pop.win.geometry()
        except tk.TclError:
            pass
        self._video_popout = None
        self.__dict__.get("_video_screens", {}).pop("pop", None)
        try:
            pop.win.destroy()
        except tk.TclError:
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
            except tk.TclError:
                w = h = 0
        if w <= 40 or h <= 40:
            w, h = 480, 270
        return max(160, min(3840, w)) // 2 * 2, max(90, min(2160, h)) // 2 * 2

    @property
    def _big(self):
        """The big picture's frames: the same decoder as the small videos', sharper (lanczos) and a few frames ahead."""
        dec = self.__dict__.get("_big_decoder")
        if dec is None:
            from condense.gui.video_decoder import Decoder
            dec = self.__dict__["_big_decoder"] = Decoder(self.VIDEO_FPS, qsize=6, sharp=True)
        return dec

    @property
    def _video_proc(self):
        """The big picture's stream, while it plays (None paused)."""
        return self._big.proc

    @property
    def _video_seg_end(self) -> Optional[float]:
        """Transcript time where the linked video's current piece ends: the stream starts again there."""
        return self._big.seg_end

    def _video_start(self, pos: float):
        self._video_stop()
        self._update_source_bars()
        self._tiles_start(pos)
        media = self._preview_media()
        self._video_caption_media = media  # for the caption: not looked up again for every frame (disk checks)
        if media is None or self._video_screen() is None or not shutil.which("ffmpeg"):
            return
        vpos, change_at = self._video_map(pos)
        if vpos is None:
            self._show_no_picture_here()
            return
        self._stream_fps = self._big.fps = self._video_fps()
        size = self._video_last_size = self._video_size()  # fitted to the screen, enlarged too
        self._big.start(media, vpos, pos, size, (change_at - pos) if change_at is not None else None)
        self._big.seg_end = change_at  # the pump starts the stream again here (next piece of a linked video)

    def _video_stop(self):
        self._tiles_stop()
        self._big.stop()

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
        if vpos is None:
            self._big.cancel_still()  # (a frame still being grabbed for an earlier moment isn't shown)
            self._show_no_picture_here()
            return
        size = self._video_last_size = self._video_size()
        self._big.still(media, vpos, pos, size)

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
        except tk.TclError:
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
            big = self._big
            if self.playing and big.seg_end is not None and self._current_pos() >= big.seg_end - 0.02:
                self._video_start(self._current_pos())  # next piece of a linked video (or a gap without picture)
            got = big.poll(self._current_pos(), bool(self.playing))
            if got is not None:
                self._show_frame(*got)
                frame_tick = bool(self.playing and big.proc is not None)  # (a frame of the stream, not a still)
            if big.error:  # the stream gave no picture at all: say why (it stayed black without a word)
                self._show_no_picture_why(big.error)
                big.error = ""
            if big.still_error:
                if self._video_img is None:
                    self._show_no_picture_why(big.still_error)
                big.still_error = ""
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
        except OSError as exc:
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
        except OSError as exc:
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
            self._report_error("Link a video", f"{video.name} has no picture, or could not be read.", parent=self)
            return
        audio = self._media()
        if audio is None:
            if self._confirm("Link a video", "The transcript's own audio was not found, so Condense cannot check by the "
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
                self._report_error("Link a video", f"Could not compare {video.name} with the transcript:\n\n{result['error']}", parent=self)
                self.lbl_status.config(text="")
                return
            link = result["link"]
            if link["confident"]:
                self._apply_video_link(video, link)
                return
            if self._confirm("Link a video", f"Condense could not find this transcript's sound in {video.name} "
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
