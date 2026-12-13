"""The audio player: playing and pausing, speed, skipping, going to a time, and following along in the transcript."""
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import simpledialog, ttk
from condense.core.util import last_error_line, parse_time, short_ts
from condense.gui import rounded
from condense.gui.theme import THEME
from condense.gui.widgets import IS_MAC
from condense.media import ff


class PlayerMixin:
    def _init_player_state(self):
        """Stopped, at the start, at normal speed (with the Transcript tab, before a transcript is open)."""
        self.playing = False
        self.play_pos = 0.0
        self._play_from = 0.0
        self._play_t0 = 0.0
        self._play_until: Optional[float] = None
        self._play_speed = 1.0
        self._tick_job = None

    # ----- going to a time -----
    def _goto_time_dialog(self, text: Optional[str] = None):
        """⌘J / Ctrl+J: jump to a time typed as 2:15:30, 135:30 or 8130 (seconds)."""
        if self.active_doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return
        if text is None:
            text = simpledialog.askstring("Go to time", "Time (h:mm:ss, m:ss or seconds):",
                                          initialvalue=short_ts(self._current_pos())[:-2], parent=self)
            if text is None:
                return
        pos = parse_time(text)
        if pos is None:
            self.lbl_status.config(text=f"“{text}” is not a time — type e.g. 2:15:30.")
            return
        pos = min(pos, self._duration())
        self.timeline.seek(pos)
        self.lbl_status.config(text=f"Went to {short_ts(pos)[:-2]}.")

    # ----- player -----
    def _media(self) -> Optional[Path]:
        doc = self.active_doc
        media = doc.media_path("playback") if doc else None
        return media if media and media.exists() else None

    # ----- playback speed -----
    SPEED_STEPS = [0.5, 0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.4, 1.5, 1.75, 2.0]  # ⌘⇧. / ⌘⇧, step through these
    SPEED_MIN, SPEED_MAX, SPEED_SLIDER_MAX = 0.5, 3.0, 2.5

    @staticmethod
    def _fmt_speed(v: float) -> str:
        return f"{v:.2f}".rstrip("0").rstrip(".") + "×"

    @classmethod
    def _parse_speed(cls, text: str) -> Optional[float]:
        """'1.3', '1.3×', '1,3x' or '130%' -> 1.3 (kept between 0.5× and 3×); None if it is not a number."""
        t = str(text or "").strip().lower().replace(",", ".").rstrip("×x ").strip()
        pct = t.endswith("%")
        try:
            v = float(t.rstrip("% ")) / (100.0 if pct else 1.0)
        except ValueError:
            return None
        if v <= 0:
            return None
        return round(max(cls.SPEED_MIN, min(cls.SPEED_MAX, v)), 2)

    def _speed(self) -> float:
        v = self._parse_speed(self.var_speed.get())
        return v if v is not None else 1.0

    def _speed_sync_slider(self):
        """The typed or stepped speed moves the slider (not while the slider itself is being dragged)."""
        if self.__dict__.get("_speed_sliding"):
            return
        v = self._parse_speed(self.var_speed.get())
        if v is not None and self.__dict__.get("var_speed_num") is not None:
            self.var_speed_num.set(min(v, self.SPEED_SLIDER_MAX))

    def _on_speed_slide(self, value):
        """Dragging: the value follows at once; playback picks it up when the slider rests or is released."""
        v = round(round(float(value) / 0.05) * 0.05, 2)
        self._speed_sliding = True
        try:
            self.var_speed.set(self._fmt_speed(v))
        finally:
            self._speed_sliding = False
        job = self.__dict__.get("_speed_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._speed_job = self.after(350, self._speed_apply_now)

    def _speed_apply_now(self):
        self._speed_job = None
        if not self.playing or abs(self._speed() - float(self.__dict__.get("_play_speed", 1.0))) > 1e-3:
            self._on_speed_change()

    def _speed_typed(self):
        v = self._parse_speed(self.var_speed.get())
        if v is None:
            v = float(self.__dict__.get("_play_speed", 0) or 0) if self.playing else 0.0
            v = v or 1.0
            self.lbl_status.config(text="Speed: type a number such as 1.3 (0.5–3).")
        self.var_speed.set(self._fmt_speed(v))
        self._speed_sync_slider()
        self._speed_apply_now()

    def _duration(self) -> float:
        """Where the transcript ends. Segments are in order of time, so the last ones end last (looking at all of them
        on every call was what made long sessions slow: the timelines ask for every shape they draw)."""
        segs = self.active_doc.segments if self.active_doc else []
        return max((float(s.get("end", 0.0)) for s in segs[-30:]), default=0.0)

    def _kill_player(self):
        if self._play_proc is not None and self._play_proc.poll() is None:
            self._play_proc.terminate()
        self._play_proc = None

    def _player_start(self, pos: float, duration: Optional[float] = None):
        pos = max(0.0, pos)
        media, seek, switch_at = self.video.sound_source(pos)  # the transcript's audio, or a video's sound (Sound from ▸)
        if media is None:
            self.lbl_status.config(text="⚠ Playback media not found (moved or deleted?) — see 'media' in the .transcript.json")
            return
        self._kill_player()
        self._sound_switch_at = switch_at  # (where another source takes over: the edge of a video's stretch)
        speed = self._speed()
        tempo = ["-af", f"atempo={speed}"] if abs(speed - 1.0) > 1e-3 else []
        if shutil.which("ffplay"):
            cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", f"{seek:.2f}"]
            if duration:
                cmd += ["-t", f"{duration:.2f}"]
            cmd += tempo + [str(media)]
        elif shutil.which("ffmpeg"):
            chunk = Path(tempfile.gettempdir()) / "condense_play.wav"
            length = duration or 600.0  # afplay can't seek: play up to 10 min, Pause/Play continues from there
            res = ff.run(ff.ffmpeg("-ss", f"{seek:.2f}", "-t", f"{length:.2f}", "-i", media, *tempo, chunk, overwrite=True),
                         timeout=60)
            if not res.ok:
                self._append_log(f"Could not prepare audio for playback: {res.error}", "ERROR")
                return
            cmd = ["afplay", str(chunk)]
        else:
            self._append_log("ffmpeg/ffplay not found (brew install ffmpeg).", "ERROR")
            return
        self._play_err = tempfile.TemporaryFile()  # (ffplay's messages: shown when the sound can't be played)
        self._play_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=self._play_err)
        self._play_media = media
        self.playing = True
        self._play_from = pos
        self._play_speed = speed
        self._play_t0 = time.monotonic() + self.PLAYER_LATENCY_S
        self._play_until = pos + duration if duration else None
        self.btn_play.configure(text="❚❚")
        self.video.start(pos)
        self._schedule_tick()

    def _current_pos(self) -> float:
        if self.playing:
            return self._play_from + max(0.0, time.monotonic() - self._play_t0) * self._play_speed
        return self.play_pos

    def _player_pause(self):
        if self.playing:
            self.play_pos = self._current_pos()
            if self._play_until is not None:
                self.play_pos = min(self.play_pos, self._play_until)
        was_streaming = self.video.proc is not None
        self.playing = False
        self._kill_player()
        self.video.stop()
        if was_streaming:
            self.video.still(self.play_pos)
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except tk.TclError:
                pass
            self._tick_job = None
        self.btn_play.configure(text="▶")
        self._update_time_label()

    def _toggle_play(self, event=None):
        if event is not None and "popdown" in str(getattr(event, "widget", "")):
            return None
        if self.active_doc is None:
            return "break"
        if self.playing:
            self._player_pause()
        else:
            self._player_start(self.play_pos)
        return "break"

    SKIP_STEPS = (5, 10, 15, 30)

    def _skip_step(self) -> int:
        try:
            s = int(self.settings.get("skip_step"))
        except (TypeError, ValueError):
            s = 10
        return s if s in self.SKIP_STEPS else 10

    def _set_skip_step(self, seconds: int):
        """The step of ⟲ / ⟳ and ⌘[ ⌘] (⇧: three steps), kept for next time."""
        if seconds not in self.SKIP_STEPS:
            return None
        self.settings["skip_step"] = seconds
        for name, text in (("btn_back", f"⟲ {seconds} s"), ("btn_fwd", f"{seconds} s ⟳"), ("btn_step", f"Step {seconds} s ▾")):
            btn = self.__dict__.get(name)
            if btn is not None:
                btn.configure(text=text)
        var = self.__dict__.get("var_skip_step")
        if var is not None:
            var.set(seconds)
        self.lbl_status.config(text=f"Jumps of {seconds} s ({'⌘' if IS_MAC else 'Ctrl+'}[ / ], with ⇧ {3 * seconds} s).")
        return seconds

    def _skip(self, direction: int, big: bool = False):
        return self._seek_rel(direction * self._skip_step() * (3 if big else 1))

    def _seek_rel(self, delta: float):
        pos = max(0.0, min(self._duration(), self._current_pos() + delta))
        if self.playing:
            self._player_start(pos)
        else:
            self.play_pos = pos
            self._follow(pos)
            self._update_time_label()
            self.video.still(pos)

    def _play_from_current_word(self):
        if self.editor.current_span is None:
            return
        self._player_start(max(0.0, self.editor.word_spans[self.editor.current_span]["start"] - 1.0))

    def _on_speed_change(self):
        if self.playing:
            self._player_start(self._current_pos())
        self._update_time_label()

    def _speed_step(self, direction: int):
        """⌘⇧. faster / ⌘⇧, slower — through the usual steps (from a typed speed: the next step that way)."""
        values = self.SPEED_STEPS
        cur = self._speed()
        if direction > 0:
            nxt = next((v for v in values if v > cur + 1e-6), None)
        else:
            nxt = next((v for v in reversed(values) if v < cur - 1e-6), None)
        if nxt is not None:
            self.var_speed.set(self._fmt_speed(nxt))
            self._speed_sync_slider()
            self._on_speed_change()
            self.lbl_status.config(text=f"Playback speed {self._fmt_speed(nxt)}")

    def _schedule_tick(self):
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except tk.TclError:
                pass
        self._tick_job = self.after(150, self._player_tick)

    def _player_tick(self):
        self._tick_job = None
        if not self.playing:
            return
        pos = self._current_pos()
        jump = self._cut_skip_target(self.__dict__.get("_last_tick_pos", pos), pos)
        if jump is not None:
            self._last_tick_pos = jump
            self._player_start(jump)
            return
        self._last_tick_pos = pos
        sw = self.__dict__.get("_sound_switch_at")
        if sw is not None and pos >= sw and (self._play_until is None or pos < self._play_until):
            self._player_start(pos, (self._play_until - pos) if self._play_until is not None else None)
            return  # the chosen video's stretch began or ended here: the sound comes from the other source now
        ended = self._play_proc is None or self._play_proc.poll() is not None
        if ended and self._play_proc is not None and self._play_proc.returncode not in (0, None):
            why = last_error_line(self.__dict__.get("_play_err"), f"the player ended with code {self._play_proc.returncode}")
            media = self.__dict__.get("_play_media")
            self.lbl_status.config(text=f"⚠ The sound could not be played{f' from {Path(media).name}' if media else ''}: {why}")
            self._append_log(f"Playback failed ({media}): {why}", "ERROR")
        if ended or (self._play_until is not None and pos >= self._play_until):
            self._player_pause()
            return
        self._follow(pos)
        self._update_time_label()
        self._schedule_tick()

    def _follow(self, pos: float):
        import bisect

        if not self.editor.word_spans:
            return
        i = max(0, bisect.bisect_right(self.editor.span_starts, pos) - 1)
        sp = self.editor.word_spans[i]
        self.editor.preview_text.tag_remove("PLAYING", "1.0", tk.END)
        self.editor.preview_text.tag_add("PLAYING", f"{sp['line']}.{sp['c0']}", f"{sp['line']}.{sp['c1']}")
        if self.var_follow.get():
            self.editor.preview_text.see(f"{sp['line']}.{sp['c0']}")
        self.code_mode.follow(pos)

    def _update_time_label(self):
        if self.timeline.__dict__.get("scrub_target") is not None:
            return
        # (the speed is in its own box beside the slider: not repeated here)
        self.lbl_time.configure(text=f"{short_ts(self._current_pos())[:-2]} / {short_ts(self._duration())[:-2]}")
        self.timeline.playhead_moved()
        self.timeline.tick(self._current_pos())

    PLAYER_LATENCY_S = 0.25  # ffplay start-up delay; keeps the follow-along highlight in sync

    def _build_player_row(self, tab):
        T = THEME
        # ---- player: the controls; its options in one menu ----
        player = self._flow(tab, padx=5, pady=5, bg=T["bg_card"])
        player.pack(fill=tk.X, pady=(4, 0), ipady=3)
        # back · play · forward, by a step chosen once (5–30 s); ⌘[ ⌘] jump one step, with ⇧ three
        step = self._skip_step()
        transport = tk.Frame(player, bg=T["bg_card"])
        self.btn_back = self._tool(transport, f"⟲ {step} s", lambda: self._skip(-1), tip="Back one step  ⌘[   (three: ⇧⌘[)")
        self.btn_play = ttk.Button(transport, text="▶", style=rounded.style_for(transport, "Play"), command=self._toggle_play)
        self._tip(self.btn_play, "Play / pause  Space")
        self._no_focus(self.btn_play)
        self.btn_fwd = self._tool(transport, f"{step} s ⟳", lambda: self._skip(+1), tip="Forward one step  ⌘]   (three: ⇧⌘])")
        for b in (self.btn_back, self.btn_play, self.btn_fwd):
            b.pack(side=tk.LEFT, padx=(0, 2))
        player.add(transport)
        self.btn_step = self._dropdown(player, f"Step {step} s ▾", [(f"{s} seconds", lambda s=s: self._set_skip_step(s))
                                                                   for s in self.SKIP_STEPS])
        player.add(self.btn_step)
        # speed: a slider, and the value can be typed (1.3, 1.3×, 130%)
        self.var_speed = tk.StringVar(value="1×")
        self._persist["speed"] = self.var_speed
        self.var_speed_num = tk.DoubleVar(value=1.0)
        speed = tk.Frame(player, bg=T["bg_card"])
        self.speed_scale = ttk.Scale(speed, from_=self.SPEED_MIN, to=self.SPEED_SLIDER_MAX, orient=tk.HORIZONTAL, length=110,
                                     variable=self.var_speed_num, command=self._on_speed_slide)
        self.speed_scale.pack(side=tk.LEFT, padx=(2, 4))
        self._no_focus(self.speed_scale)
        self.speed_scale.bind("<ButtonRelease-1>", lambda e: self._speed_apply_now())
        self.speed_entry = self._entry(speed, self.var_speed, width=6, font="small")
        self.speed_entry.configure(justify=tk.CENTER)
        self.speed_entry.pack(side=tk.LEFT)
        for seq in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            self.speed_entry.bind(seq, lambda e: self._speed_typed())
        for seq in ("<Return>", "<KP_Enter>"):  # done typing: back to the transcript (Esc does that for every box)
            self.speed_entry.bind(seq, self._back_to_transcript, add="+")
        self.var_speed.trace_add("write", lambda *a: self._speed_sync_slider())
        player.add(speed)
        self.lbl_time = self._label(player, "0:00:00 / 0:00:00", font="mono_small", fg=T["fg_secondary"])
        player.add(self.lbl_time)
        self.var_follow = tk.BooleanVar(value=True)
        self._persist["follow"] = self.var_follow
        self.var_skip_cuts = tk.BooleanVar(value=True)
        self._persist["skip_cuts"] = self.var_skip_cuts
        self._persist["show_video"] = self.var_show_video
        self.var_preview_original = tk.BooleanVar(value=False)  # the preview decodes the original recording (sharper)
        self._persist["preview_original"] = self.var_preview_original
        self.var_preview_original.trace_add("write", lambda *a: self.after_idle(self.video.refresh))
        self.var_show_video.trace_add("write", lambda *a: self.after_idle(self.video.toggle_video_panel))
        self.var_subtitles = tk.BooleanVar(value=bool(self.settings.get("video_subtitles")))
        self.var_subtitles.trace_add("write", lambda *a: self.video.set_subtitles(bool(self.var_subtitles.get())))
        # playing only: the video's own things (add, link, pictures, the reference …) are in the video's ⋯
        player.add(self._dropdown(player, "Playback ▾", [
            ("check", "Follow the text while playing", self.var_follow),
            ("check", "Play a snippet when jumping to a segment", self.editor.var_autoplay),
            ("check", "Skip cut parts", self.var_skip_cuts),
            ("Go to time…", self._goto_time_dialog),
            ("-",),
            ("check", "Show the video", self.var_show_video),
            ("Video in its own window (⤢)", self.video.pop_out),
            ("Sound from…  (the transcript's audio, or a video's)", self.video.sound_menu_popup),
            ("check", "Subtitles on the video", self.var_subtitles),
            ("-",),
            ("Keyboard shortcuts…", self.editor.show_shortcuts),
        ]))
        # the clicked word — “word”  time · p 92 % — at the end of the player's row, where there is room for it
        self.lbl_word = self._label(player, "", font="small", fg=T["fg_dim"], anchor="w")
        player.add(self.lbl_word)
