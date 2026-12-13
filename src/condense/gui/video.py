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
from condense.gui.video_stage import StagePart
from condense.gui.video_sources import SourcesPart


class VideoArea(StagePart, SourcesPart):
    """The video beside the transcript: the preview synced to the player, the video window (one big, the others small; beside the transcript or in a window of its own) and a session's other videos with their sound and syncing. A part of the main window of its own: the app holds it as app.video, and it reaches the rest of the app through self.app. Made of three parts, each in its own module: this one (the preview, linking a video), StagePart (the video window and its layouts) and SourcesPart (more videos of one session)."""

    def __init__(self, app):
        self.app = app
    # ----- video preview -----
    VIDEO_FPS = 15
    _stream_fps = 15  # (the big picture's rate of the stream now: VIDEO_FPS, or fewer when the window can't keep up)

    def _make_video_screen(self, name: str, parent, controls: bool = False, link: bool = True) -> SimpleNamespace:
        """A place the video is shown: the big picture with the stage around it (gui/video_stage.py) — the other videos,
        the reference picture, subtitles, and in its own window a player bar — and the Link-a-video button."""
        T = THEME
        frame = tk.Frame(parent, bg=T["bg_panel"])
        label = tk.Label(frame, bg="#07080b", fg=T["fg_dim"], font=self.app.f["small"], text="No video", justify=tk.CENTER,
                         wraplength=260, bd=0, highlightthickness=0, padx=0, pady=0)
        scr = SimpleNamespace(name=name, frame=frame, label=label, link=None, link_shown=False, play_btn=None)
        self._build_stage(scr)
        if link:
            scr.link = self.app._tool(frame, "Link a video…", self.link_video_dialog)
        label.bind("<Configure>", lambda e, scr=scr: self.resized(scr), add="+")
        self.__dict__.setdefault("screens", {})[name] = scr
        self.stage_update(force=True)
        return scr

    def build_video_panel(self):
        tx = self._make_video_screen("tx", self.app.tx_paned)
        self.frame, self.label, self.lbl_video_caption = tx.frame, tx.label, tx.caption
        self._btn_link_video = tx.link
        self.linking = False
        self.img = None
        self.panel_shown = False
        self.popout_window = None
        self._cur_screen = None
        self.app.after(40, self.pump)
        self.app.after_idle(self.toggle_video_panel)

    def toggle_video_panel(self):
        # while the video plays in a window of its own there is no column for it in the Transcript tab: the empty
        # dark box took room from the transcript
        want = bool(self.app.var_show_video.get()) and self.__dict__.get("popout_window") is None
        if want and not self.panel_shown:
            width = int(self.__dict__.get("_col_width") or max(480, self.app.winfo_width() * 2 // 5))
            self.app.tx_paned.add(self.frame, minsize=200, width=width, stretch="never")
            self.panel_shown = True
        elif not want and self.panel_shown:
            self.stop()
            try:
                self._col_width = int(self.frame.winfo_width()) if self.frame.winfo_width() > 50 else None
            except tk.TclError:
                self._col_width = None
            self.app.tx_paned.forget(self.frame)
            self.panel_shown = False
        self.retarget(force=True)

    def screen(self) -> Optional[SimpleNamespace]:
        """The screen in view: the pop-out window, else the Transcript tab's column (None if the video is hidden)."""
        pop = self.__dict__.get("popout_window")
        if pop is not None:
            return pop
        screens = self.__dict__.get("screens", {})
        return screens.get("tx") if self.__dict__.get("panel_shown") else None

    def retarget(self, force: bool = False):
        """The screen in view changed (tab switched, pop-out opened or closed): show the video there."""
        scr = self.screen()
        if scr is self.__dict__.get("_cur_screen") and not force:
            return
        self._cur_screen = scr
        self.refresh()

    def refresh(self):
        """Show the current moment again (another screen, another size, another source)."""
        self.stop()
        if self.screen() is None:
            return
        if self.app.__dict__.get("playing", False):
            self.start(self.app._current_pos())
        else:
            self.still(self.app.__dict__.get("play_pos", 0.0))

    def resized(self, scr):
        """A screen changed size: fit the picture again once it rests (not for every pixel of a drag)."""
        if scr is not self.screen():
            return
        job = self.__dict__.get("_resize_job")
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass

        def settle():
            self._resize_job = None
            size = self.size()
            last = self.__dict__.get("_last_size") or (0, 0)
            if abs(size[0] - last[0]) > 8 or abs(size[1] - last[1]) > 8:
                self.refresh()

        self._resize_job = self.app.after(250, settle)

    # ----- the pop-out window -----
    def pop_out(self):
        """⤢: the video in a window of its own — as large as you like, or full screen (F, double-click)."""
        pop = self.__dict__.get("popout_window")
        if pop is not None:
            try:
                pop.win.lift()
            except tk.TclError:
                pass
            return pop
        win = self.app._dialog("Video — " + (self.app.active_doc.base_name if self.app.active_doc is not None else "Condense"),
                           pad=(0, 0), free=True, place=False)  # a window of its own: it can go to another screen
        win.geometry(self.app.settings.get("video_popout_geometry"))
        scr = self._make_video_screen("pop", win, controls=True, link=False)
        scr.frame.pack(fill=tk.BOTH, expand=True)
        scr.win = win
        win.protocol("WM_DELETE_WINDOW", self.pop_in)
        for seq in ("<Key-f>", "<Key-F>"):
            win.bind(seq, lambda e: self._fullscreen())
        scr.label.bind("<Double-Button-1>", lambda e: self._fullscreen())
        win.bind("<space>", lambda e: (self.app._toggle_play(), "break")[-1])
        self.popout_window = scr
        self.toggle_video_panel()  # (the column in the Transcript tab goes; it comes back with "Back into the window")
        self.retarget()
        return scr

    def _fullscreen(self):
        pop = self.__dict__.get("popout_window")
        if pop is None:
            return
        try:
            pop.win.attributes("-fullscreen", not bool(pop.win.attributes("-fullscreen")))
        except tk.TclError:
            pass

    def pop_in(self):
        pop = self.__dict__.get("popout_window")
        if pop is None:
            return
        try:
            if not bool(pop.win.attributes("-fullscreen")):
                self.app.settings["video_popout_geometry"] = pop.win.geometry()
        except tk.TclError:
            pass
        self.popout_window = None
        self.__dict__.get("screens", {}).pop("pop", None)
        try:
            pop.win.destroy()
        except tk.TclError:
            pass
        self.toggle_video_panel()  # the column again, as wide as it was
        self.retarget()

    def preview_media(self) -> Optional[Path]:
        """What the preview decodes: the transcript's video, or with Playback ▸ Sharper preview the original recording
        when it is on the same timeline (not trimmed, not merged, not a linked video)."""
        if self.selected_video() is not None:  # another device's video, chosen above the picture
            return self._selected_video_file()
        media = self.media()
        doc = self.app.active_doc
        if media is None or doc is None or not self.app.var_preview_original.get() or self.pieces():
            return media
        orig = doc.original_recording()
        return orig if orig is not None else media

    def media(self) -> Optional[Path]:
        """A video for the open transcript (see TranscriptDocument.find_video)."""
        doc = self.app.active_doc
        return doc.find_video() if doc is not None else None

    def pieces(self) -> Optional[List[List[float]]]:
        doc = self.app.active_doc
        return doc.video_pieces() if doc is not None and doc.media_path("video") else None

    def on_timeline(self) -> Optional[Path]:
        """The video only if its time is the transcript's time (what a trimmed export may cut)."""
        media = self.media()
        return media if media is not None and videolink.is_same_timeline(self.pieces()) else None

    def map(self, pos: float) -> Tuple[Optional[float], Optional[float]]:
        """(position in the shown video for transcript time pos or None, transcript time where that changes or None)."""
        pieces = self._preview_pieces()
        if pieces == []:  # another video, not synced yet (or not overlapping the transcript)
            return None, None
        return videolink.to_video_time(pieces, pos)

    def size(self) -> Tuple[int, int]:
        """The picture's room on the screen in view (even numbers, as video scaling needs)."""
        scr = self.screen()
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
    def big(self):
        """The big picture's frames: the same decoder as the small videos', sharper (lanczos) and a few frames ahead."""
        dec = self.__dict__.get("_big_decoder")
        if dec is None:
            from condense.gui.video_decoder import Decoder
            dec = self.__dict__["_big_decoder"] = Decoder(self.VIDEO_FPS, qsize=6, sharp=True)
        return dec

    @property
    def proc(self):
        """The big picture's stream, while it plays (None paused)."""
        return self.big.proc

    @property
    def seg_end(self) -> Optional[float]:
        """Transcript time where the linked video's current piece ends: the stream starts again there."""
        return self.big.seg_end

    def start(self, pos: float):
        self.stop()
        self.update_source_bars()
        self.tiles_start(pos)
        media = self.preview_media()
        self._caption_media = media  # for the caption: not looked up again for every frame (disk checks)
        if media is None or self.screen() is None or not shutil.which("ffmpeg"):
            return
        vpos, change_at = self.map(pos)
        if vpos is None:
            self._show_no_picture_here()
            return
        self._stream_fps = self.big.fps = self.fps()
        size = self._last_size = self.size()  # fitted to the screen, enlarged too
        self.big.start(media, vpos, pos, size, (change_at - pos) if change_at is not None else None)
        self.big.seg_end = change_at  # the pump starts the stream again here (next piece of a linked video)

    def stop(self):
        self.tiles_stop()
        self.big.stop()

    def still(self, pos: float):
        if self.screen() is None:
            return
        self.update_source_bars()
        self.tiles_still(pos)
        media = self.preview_media()
        self._caption_media = media
        if media is None:
            self._show_no_video()
            return
        vpos, _ = self.map(pos)
        if vpos is None:
            self.big.cancel_still()  # (a frame still being grabbed for an earlier moment isn't shown)
            self._show_no_picture_here()
            return
        size = self._last_size = self.size()
        self.big.still(media, vpos, pos, size)

    def _set_link_button(self, shown: bool):
        scr = self.screen() or self.__dict__.get("screens", {}).get("tx")
        for other in self.__dict__.get("screens", {}).values():
            want = shown and other is scr and other.link is not None
            if want and not other.link_shown:
                other.link.place(in_=other.label, relx=0.5, rely=0.78, anchor="n")
                other.link.lift()
            elif not want and other.link_shown:
                other.link.place_forget()
            other.link_shown = want
        self.link_btn_shown = shown and scr is not None and scr.link is not None

    def target(self) -> SimpleNamespace:
        return self.screen() or self.__dict__["screens"]["tx"]

    def _show_no_video(self):
        self.img = None
        doc = self.app.active_doc
        extra = self.selected_video()
        if extra is not None:
            scr = self.target()
            scr.label.configure(image="", text=f"The video {extra['label']} was moved or deleted.\n\n⋯ ▸ Remove it, or add it "
                                               "again from where it is now.")
            self._set_link_button(False)
            return
        recorded = doc.media_path("video") if doc is not None else None
        if recorded is not None and not recorded.exists():
            why = f"The video {recorded.name} was moved or deleted."
        else:
            why = "No video on this transcript's timeline (audio only, or trimmed without the Compress step)."
        scr = self.target()
        scr.label.configure(image="", text=f"{why}\n\nLink the recording's video to watch it with the transcript — "
                                           "nothing is re-encoded; Condense lines it up by its sound.")
        self._set_link_button(doc is not None)

    def _show_no_picture_here(self):
        """A linked video that has no picture for this moment (cut out before transcribing, or outside the video)."""
        self.img = None
        scr = self.target()
        extra = self.selected_video()
        if extra is not None and not extra.get("pieces"):
            text = f"{extra['label']} isn't lined up with the transcript yet.\n\n⋯ ▸ Sync by its sound again, or by hand."
        elif extra is not None:
            text = f"{extra['label']} has no picture for this moment (it was recording only part of the session)."
        else:
            text = "The linked video has no picture for this moment."
        scr.label.configure(image="", text=text)
        self._set_link_button(False)

    def _show_no_picture_why(self, err: str):
        media = self.__dict__.get("_caption_media")
        scr = self.target()
        scr.label.configure(image="", text=f"ffmpeg could not show a picture from {media.name if media else 'the video'}:"
                                           f"\n{err[:300]}")

    def show_frame(self, pos: float, frame: Tuple[int, int, bytes]):
        w, h, data = frame
        try:
            img = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w, h) + data, format="ppm")
        except tk.TclError:
            return
        self.img = img  # keep a reference, or Tk drops the image
        scr = self.target()
        scr.label.configure(image=img, text="")
        self._set_link_button(False)

    def pump(self):
        frame_tick = False
        try:
            playing = bool(self.app.__dict__.get("playing", False))
            self.load_check(playing)
            for scr in self.__dict__.get("screens", {}).values():
                if scr.play_btn is not None and getattr(scr, "shows_playing", None) != playing:
                    scr.play_btn.configure(text="⏸" if playing else "▶")
                    scr.shows_playing = playing
            big = self.big
            if self.app.playing and big.seg_end is not None and self.app._current_pos() >= big.seg_end - 0.02:
                self.start(self.app._current_pos())  # next piece of a linked video (or a gap without picture)
            got = big.poll(self.app._current_pos(), bool(self.app.playing))
            if got is not None:
                self.show_frame(*got)
                frame_tick = bool(self.app.playing and big.proc is not None)  # (a frame of the stream, not a still)
            if big.error:  # the stream gave no picture at all: say why (it stayed black without a word)
                self._show_no_picture_why(big.error)
                big.error = ""
            if big.still_error:
                if self.img is None:
                    self._show_no_picture_why(big.still_error)
                big.still_error = ""
            try:
                # while the big picture plays, the small videos and the subtitles change with its frames: one redraw
                # of the window a frame (on the Mac Tk draws the whole window again for any change in it)
                self._stage_pump(frame_tick or not (playing and self.proc is not None))
            except Exception as exc:  # noqa: BLE001 — the small videos must never stop the big one
                self.__dict__["_stage_error"] = str(exc)
        finally:
            self.app.after(40, self.pump)

    FPS_STEPS = (15, 10, 7)  # the big picture's frames a second: lower when the window can't keep up

    def fps(self) -> int:
        scr = self.screen()
        return int((self.__dict__.get("fps_by_screen") or {}).get(scr.name if scr is not None else "", self.VIDEO_FPS))

    def load_check(self, playing: bool):
        """While playing, how late the video's ticks come (each is asked for 40 ms after the last): when the window is
        so busy drawing that they come 65 ms apart and more for two seconds (the Mac, beside a long transcript), the
        big picture plays at fewer frames a second (15 → 10 → 7) instead of making everything wait; when they come on
        time again for 20 s, back up a step."""
        now = time.monotonic()
        last = self.__dict__.get("pump_last")
        self.pump_last = now
        if not playing or last is None or self.proc is None:
            self._pump_avg, self._pump_since = 0.04, now
            return
        dt = min(1.0, now - last)
        avg = self._pump_avg = 0.9 * self.__dict__.get("_pump_avg", 0.04) + 0.1 * dt
        since = self.__dict__.get("_pump_since", now)
        scr = self.screen()
        if scr is None:
            return
        fps_now = self.fps()
        steps = list(self.FPS_STEPS)
        k = steps.index(fps_now) if fps_now in steps else 0
        new = None
        if avg > 0.065 and now - since > 2.0 and k < len(steps) - 1:
            new = steps[k + 1]
        elif avg < 0.046 and now - since > 20.0 and k > 0:
            new = steps[k - 1]
        if new is None:
            return
        self.__dict__.setdefault("fps_by_screen", {})[scr.name] = new
        self._pump_since = now
        self._pump_avg = 0.04
        self.__dict__["_fps_changes"] = self.__dict__.get("_fps_changes", 0) + 1
        self.start(self.app._current_pos())

    def open_externally(self, path) -> bool:
        """Open a file or folder with the desktop's default app (Finder / Files / the video player)."""
        try:
            subprocess.Popen(open_command(path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError as exc:
            self.app._append_log(f"Could not open {path}: {exc}", "ERROR")
            return False

    def open_in_quicktime(self):
        """macOS: open the video in QuickTime at the current position. Linux: open it in the default video player."""
        media = self.preview_media() if self.selected_video() is not None else self.media()
        pos = self.app._current_pos()
        if media is not None:
            vpos, _ = self.map(pos)
            if vpos is None:  # no picture for this moment: open the transcript's own audio instead
                media = self.app._media()
            else:
                pos = vpos
        else:
            media = self.app._media() if self.app.active_doc else None
        if media is None:
            self.app.lbl_status.config(text="No video for this transcript.")
            return
        self.app._player_pause()
        if not IS_MAC_PLATFORM:
            if self.open_externally(media):
                self.app.lbl_status.config(text=f"Opened in your video player — jump to {short_ts(pos)[:-2]} there.")
            return
        path = str(media).replace("\\", "\\\\").replace('"', '\\"')
        script = (f'tell application "QuickTime Player"\nactivate\nset d to open (POSIX file "{path}")\n'
                  f"set current time of d to {pos:.2f}\nend tell")
        try:
            subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.app._append_log(f"Could not open QuickTime: {exc}", "ERROR")

    # ----- linking a video afterwards -----
    def _link_video_start_dir(self) -> str:
        doc = self.app.active_doc
        recorded = doc.media_path("video")
        if recorded is not None and recorded.parent.is_dir():
            return str(recorded.parent)
        for inp in (doc.data.get("provenance") or {}).get("inputs") or []:
            parent = Path(inp.get("path", "")).parent
            if parent.is_dir():
                return str(parent)
        return str(doc.out_dir)

    def link_video_dialog(self, path: Optional[str] = None, wait: bool = False):
        """Pick a video and line it up with the transcript by its sound: the original recording of a LosslessCut-trimmed
        transcript, a moved or renamed video, or a separate camera's. Nothing is re-encoded."""
        doc = self.app.active_doc
        if doc is None:
            self.app.lbl_status.config(text="Open a transcript first.")
            return
        if self._busy():  # (one line-up at a time: says it's still running, offers to stop it)
            return
        if path is None:
            path = self.app._ask_open_file("Video for this transcript", self._link_video_start_dir(), MEDIA_FILETYPES)
            if not path:
                return
        video = Path(path)
        try:
            info = trimlib.probe(video)
        except Exception:
            info = {"video": False, "duration": 0.0}
        if not info["video"]:
            self.app._report_error("Link a video", f"{video.name} has no picture, or could not be read.", parent=self.app)
            return
        audio = self.app._media()
        if audio is None:
            if self.app._confirm("Link a video", "The transcript's own audio was not found, so Condense cannot check by the "
                                   "sound where this video belongs.\n\nLink it anyway, starting together with the transcript?",
                                   parent=self.app):
                self._apply_video_link(video, None)
            return
        try:
            transcript_dur = trimlib.probe(audio)["duration"] or self.app._duration()
        except Exception:
            transcript_dur = self.app._duration()
        def job(stop, on_progress):
            return videolink.find_link(audio, video, transcript_dur, info["duration"], doc.data.get("provenance"),
                                       stop=stop, cache_dir=APP_SUPPORT_DIR / "cache" / "audio", on_progress=on_progress)

        def done(result):
            if "stopped" in result:
                return
            if self.app.active_doc is not doc:
                self.app.lbl_status.config(text="Linking stopped: another transcript was opened. Link the video again there.")
                return
            if "error" in result:
                self.app._report_error("Link a video", f"Could not compare {video.name} with the transcript:\n\n{result['error']}", parent=self.app)
                self.app.lbl_status.config(text="")
                return
            link = result["link"]
            if link["confident"]:
                self._apply_video_link(video, link)
                return
            if self.app._confirm("Link a video", f"Condense could not find this transcript's sound in {video.name} "
                                   f"(best match {max(0.0, link['score']):.0%}).\n\nIs it the right recording? Link it anyway, "
                                   "starting together with the transcript?", parent=self.app):
                self._apply_video_link(video, None)
            else:
                self.app.lbl_status.config(text="No video linked.")

        self._lineup(video, job, done, wait=wait)

    @staticmethod
    def describe_video_link(link: Optional[Dict]) -> str:
        pieces = (link or {}).get("pieces")
        if videolink.is_same_timeline(pieces):
            return "on the transcript's timeline"
        if len(pieces) > 1:
            return f"in {len(pieces)} pieces (the parts kept in LosslessCut)"
        ts, vs, _ = pieces[0]
        shift = vs - ts
        return (f"the video starts {short_ts(abs(shift))[:-2]} {'before' if shift > 0 else 'after'} the transcript")

    def _apply_video_link(self, video: Path, link: Optional[Dict]):
        doc = self.app.active_doc
        doc.link_video(str(video), link)
        how = self.describe_video_link(link)
        if self.app._commit(f"Linked the video {video.name} ({how}).") is None:
            return
        self.app._append_log(f"Linked {video} to {doc.path.name}: {how}" + (f"; {link['method']}, match {link['score']:.0%}" if link else "")
                         + ". The video was not changed.", "SUCCESS")
        self._refresh_video()

    def unlink_video(self):
        doc = self.app.active_doc
        if doc is None or doc.media_path("video") is None:
            self.app.lbl_status.config(text="No video is linked to this transcript.")
            return
        name = doc.media_path("video").name
        doc.link_video(None)
        if self.app._commit(f"Unlinked the video {name} (the file is not deleted).") is not None:
            self._refresh_video()

    def _refresh_video(self):
        self.stop()
        if self.app.__dict__.get("playing", False):
            self.start(self.app._current_pos())
        else:
            self.still(self.app.__dict__.get("play_pos", 0.0))
