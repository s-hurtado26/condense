"""Settings tab and console."""
from datetime import datetime
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import ttk
from condense.gui.theme import THEME, WHISPER_LANGUAGES
from condense.gui.widgets import IS_MAC, WIDGET_ERRORS, ScrollFrame
from condense.media.compress import GOALS as COMPRESS_GOALS, TARGETS as COMPRESS_TARGETS, goal_kind as compress_goal_kind
from condense.platform import (DEFAULT_BACKEND, DEFAULT_ENCODER, GPU_DIARIZATION, HW_QUALITY_NAME, IS_MAC_PLATFORM,
                               PLATFORM, VIDEO_ENCODERS, WHISPER_BACKENDS, SecretStore, SystemProbe, default_output_dir)


class SettingsTabMixin:
    # ------------------------------------------------------------------ settings
    def _card(self, parent, title: str):
        card = tk.Frame(parent, bg=THEME["bg_card"], padx=12, pady=10)
        self._heading(card, title).pack(anchor="w", pady=(0, 6))
        form = tk.Frame(card, bg=THEME["bg_card"])
        form.pack(fill=tk.X)
        form.columnconfigure(1, weight=1)
        card.form = form
        card.row = 0
        return card

    def _form_label(self, card, text: str):
        self._label(card.form, text, font="small", fg=THEME["fg_secondary"]).grid(row=card.row, column=0, sticky="w", padx=(0, 10), pady=3)

    def _row_widget(self, card, label: str, widget):
        self._form_label(card, label)
        widget.grid(row=card.row, column=1, sticky="ew", pady=3)
        card.row += 1
        return widget

    CHUNKING_CHOICES = ("Split at pauses if over 1 hour", "Always split at pauses", "In one go (Whisper's default)")

    def _row_combo(self, card, label: str, var, values: List[str], key: str):
        cb = ttk.Combobox(card.form, textvariable=var, values=values, state="readonly", font=self.f["body"], width=18)
        self._persist[key] = var
        self._combo_values[key] = list(values)
        return self._row_widget(card, label, cb)

    def _row_full(self, card, widget, pady=(3, 3)):
        widget.grid(row=card.row, column=0, columnspan=2, sticky="ew", pady=pady)
        card.row += 1
        return widget

    @staticmethod
    def _quality_text(v) -> str:
        rf = int(float(v))
        hw = SystemProbe.rf_to_videotoolbox_q(rf) if IS_MAC_PLATFORM else rf
        return f"RF {rf}  ·  {HW_QUALITY_NAME} {'q' if IS_MAC_PLATFORM else ''}{hw}"

    def _subform(self, card):
        """A collapsible sub-form placed on a full row of `card`, reusing _row_widget/_row_combo/_row_full."""
        box = tk.Frame(card.form, bg=THEME["bg_card"])
        box.columnconfigure(1, weight=1)
        box.form = box
        box.row = 0
        self._row_full(card, box, pady=(0, 0))
        return box

    def _build_settings_tab(self):
        """The Settings tab: four cards (new tasks, video, audio & Whisper, speakers & exports), laid out in as many
        columns as fit."""
        self.settings_scroll = ScrollFrame(self.tab_settings, bg=THEME["bg_panel"])
        self.settings_scroll.pack(fill=tk.BOTH, expand=True)
        self.cards_frame = tk.Frame(self.settings_scroll.inner, bg=THEME["bg_panel"], padx=10, pady=10)
        self.cards_frame.pack(fill=tk.BOTH, expand=True)
        self._audio_adv_open = False
        self._settings_visible: Dict[str, bool] = {}
        self._cards = [self._settings_card_tasks(), self._settings_card_video(), self._settings_card_audio(),
                       self._settings_card_speakers()]
        for var in (self.var_auto_subfolder, self.var_hb_goal, self.var_diarize_mode):
            var.trace_add("write", lambda *a: self._sync_settings_visibility())
        self._sync_settings_visibility()
        self._card_cols = None
        self.cards_frame.bind("<Configure>", self._layout_cards)
        self._layout_cards()

    def _toggle_audio_advanced(self):
        self._audio_adv_open = not self._audio_adv_open
        self._sync_settings_visibility()

    @staticmethod
    def _set_box_visible(box, show: bool):
        if show:
            box.grid()
        else:
            box.grid_remove()

    def _sync_settings_visibility(self):
        """Show only the settings that apply to the current choices (keeps the landing screen calm)."""
        show_output = not bool(self.var_auto_subfolder.get())
        is_custom = compress_goal_kind(str(self.var_hb_goal.get() or "")) == "custom"
        diar = str(self.var_diarize_mode.get() or "")
        show_speakers = not diar.startswith("Disabled")
        show_hf = diar.startswith("Pyannote")
        show_adv = bool(self._audio_adv_open)

        self._set_box_visible(self._settings_output_box, show_output)
        self._set_box_visible(self._settings_target_box, not is_custom)
        self._set_box_visible(self._settings_video_custom_box, is_custom)
        self._set_box_visible(self._settings_audio_adv_box, show_adv)
        self._set_box_visible(self._settings_speakers_box, show_speakers)
        self._set_box_visible(self._settings_hf_box, show_hf)
        self.btn_audio_adv.config(text=("▾ Advanced audio & model options" if show_adv else "▸ Advanced audio & model options"))
        self._settings_visible = {
            "output_dir": show_output,
            "video_target": not is_custom,
            "video_custom": is_custom,
            "audio_advanced": show_adv,
            "num_speakers": show_speakers,
            "hf_token": show_hf,
        }

    def _settings_card_tasks(self):
        """New tasks · defaults: the steps a new task runs, and where its results go."""
        T = THEME
        out = self._card(self.cards_frame, "New tasks  ·  defaults")
        self.var_stage_compress = tk.BooleanVar(value=True)
        self.var_stage_audio = tk.BooleanVar(value=True)
        self.var_stage_whisper = tk.BooleanVar(value=True)
        self._persist.update(stage_compress=self.var_stage_compress, stage_audio=self.var_stage_audio, stage_whisper=self.var_stage_whisper)
        dsteps = self._flow(out.form, padx=12, bg=T["bg_card"])
        for label, var in (("Compress", self.var_stage_compress), ("Extract audio", self.var_stage_audio), ("Transcribe", self.var_stage_whisper)):
            dsteps.add(self._check(dsteps, label, var))
        self._row_widget(out, "Steps", dsteps)
        self._row_full(out, self._wrapping_label(out.form, "New tasks start with these steps and a copy of all Settings below. Change a single task "
                                                           "under Task Details; 'Use current Settings' updates a pending task.", font="small", fg=T["fg_dim"]), pady=(0, 6))
        self.var_respect_llc = tk.BooleanVar(value=True)
        self.var_auto_subfolder = tk.BooleanVar(value=True)
        self._persist.update(respect_llc=self.var_respect_llc, auto_subfolder=self.var_auto_subfolder)
        self._row_full(out, self._check(out.form, "Save results in a subfolder next to the (first) video", self.var_auto_subfolder))
        self._row_full(out, self._wrapping_label(out.form, "Interviews/P01.mp4 → Interviews/P01/P01.srt, P01.transcript.json …", font="small", fg=T["fg_dim"]), pady=(0, 4))
        self._row_full(out, self._check(out.form, "Apply LosslessCut (.llc) trims if present", self.var_respect_llc))
        self._settings_output_box = self._subform(out)
        folder = tk.Frame(self._settings_output_box.form, bg=T["bg_card"])
        folder.columnconfigure(0, weight=1)
        self.var_output_dir = tk.StringVar(value=str(default_output_dir()))
        self._persist["output_dir"] = self.var_output_dir
        self._entry(folder, self.var_output_dir).grid(row=0, column=0, sticky="ew", ipady=2)
        self._tool(folder, "Browse…", self._browse_output).grid(row=0, column=1, padx=(6, 0))
        self._row_widget(self._settings_output_box, "Output folder", folder)
        self._row_full(self._settings_output_box, self._wrapping_label(
            self._settings_output_box.form, "Used when subfolders are off (merge tasks get their own subfolder inside it).",
            font="small", fg=T["fg_dim"]), pady=(0, 0))
        return out

    def _settings_card_video(self):
        """Video · stages 1–2: compression (HandBrake) and its quality."""
        T = THEME
        hb = self._card(self.cards_frame, "Video  ·  stages 1–2")
        self.var_hb_goal = tk.StringVar(value=COMPRESS_GOALS[0])
        self._row_combo(hb, "Goal", self.var_hb_goal, list(COMPRESS_GOALS), "hb_goal")
        self._settings_target_box = self._subform(hb)
        self.var_hb_target = tk.StringVar(value=COMPRESS_TARGETS[0])
        self._row_combo(self._settings_target_box, "Quality", self.var_hb_target, list(COMPRESS_TARGETS), "hb_target")
        self._row_full(hb, self._wrapping_label(
            hb.form, "Small: AV1 at most 1080p — about a quarter of a camera file, picture as before (GPU on AMD RX 7000 / "
                     "Intel Arc / recent NVIDIA, else the CPU). A few short samples are checked first (with VMAF when ffmpeg "
                     "has it), and a copy that would not be clearly smaller is not made: the original is used. Compatible: "
                     "H.264 MP4 that MAXQDA and every player open. For MAXQDA you can also make an H.264 copy later "
                     "(Transcript ▾ ▸ Copy for MAXQDA…).",
            font="small", fg=T["fg_dim"]), pady=(0, 6))
        self._settings_video_custom_box = self._subform(hb)
        vc = self._settings_video_custom_box
        self.var_hb_encoder = tk.StringVar(value=DEFAULT_ENCODER)
        self._row_combo(vc, "Encoder", self.var_hb_encoder, list(VIDEO_ENCODERS), "hb_encoder")
        self.var_hb_quality = tk.IntVar(value=22)
        self._persist["hb_quality"] = self.var_hb_quality
        qf = tk.Frame(vc.form, bg=T["bg_card"])
        qf.columnconfigure(0, weight=1)
        self.lbl_hb_q = self._label(qf, self._quality_text(22), font="mono_small", fg=T["fg_secondary"])
        tk.Scale(qf, from_=14, to=32, orient=tk.HORIZONTAL, variable=self.var_hb_quality, showvalue=False, bg=T["bg_card"], fg=T["fg_primary"],
                 highlightthickness=0, troughcolor=T["bg_input"], sliderlength=16, width=10, bd=0,
                 command=lambda v: self.lbl_hb_q.config(text=self._quality_text(v))).grid(row=0, column=0, sticky="ew")
        self.lbl_hb_q.grid(row=0, column=1, padx=(8, 0))
        self._row_widget(vc, "Quality", qf)
        self.var_hb_res = tk.StringVar(value="Original")
        self._row_combo(vc, "Max resolution", self.var_hb_res, ["Original", "2160p (4K)", "1440p (2K)", "1080p (FHD)", "720p (HD)"], "hb_res")
        self.var_hb_fps = tk.StringVar(value="Same as source")
        self._row_combo(vc, "Frame rate", self.var_hb_fps, ["Same as source", "60 fps", "30 fps", "24 fps"], "hb_fps")
        self.var_hb_container = tk.StringVar(value="MKV")
        self._row_combo(vc, "Container", self.var_hb_container, ["MKV", "MP4"], "hb_container")
        self.var_hb_abitrate = tk.StringVar(value="192")
        self._row_combo(vc, "Audio kbps", self.var_hb_abitrate, ["128", "160", "192", "256", "320"], "hb_abitrate")
        return hb

    def _settings_card_audio(self):
        """Audio & Whisper · stages 3–4."""
        T = THEME
        aw = self._card(self.cards_frame, "Audio & Whisper  ·  stages 3–4")
        self.var_whisper_model = tk.StringVar(value="large-v3-turbo")
        self._row_combo(aw, "Model", self.var_whisper_model, ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"], "whisper_model")
        self.var_whisper_lang = tk.StringVar(value="auto (Auto-Detect)")
        self._row_combo(aw, "Language", self.var_whisper_lang, WHISPER_LANGUAGES, "whisper_lang")
        self._row_full(aw, self._wrapping_label(aw.form, "Set the language for single-language interviews; auto-detect only listens to the first 30 s.",
                                                font="small", fg=T["fg_dim"]), pady=(0, 4))
        self.var_whisper_prompt = tk.StringVar(value="")
        self._persist["whisper_prompt"] = self.var_whisper_prompt
        self._row_widget(aw, "Vocabulary", self._entry(aw.form, self.var_whisper_prompt, font="small"))
        self._row_full(aw, self._wrapping_label(aw.form, "Names, places, activity words Whisper should expect, comma-separated "
                                                          "(e.g. Robin, Sam, Riverside Club, tablet). Keep it short; it is saved per task.",
                                                font="small", fg=T["fg_dim"]), pady=(0, 4))
        self.var_audio_cleanup = tk.StringVar(value="Off")
        self._row_combo(aw, "Clean up for Whisper", self.var_audio_cleanup, ["Off", "Level quiet voices", "Reduce noise + level voices"],
                        "audio_cleanup")
        self.var_whisper_chunking = tk.StringVar(value=self.CHUNKING_CHOICES[0])
        self._row_combo(aw, "Long recordings", self.var_whisper_chunking, list(self.CHUNKING_CHOICES), "whisper_chunking")
        self._row_full(aw, self._wrapping_label(aw.form, "Split at pauses: Whisper transcribes pieces of a few minutes, each started "
                                                          "fresh, so it cannot lose track for long stretches; long silences are left out.",
                                                font="small", fg=T["fg_dim"]), pady=(0, 6))

        adv_row = tk.Frame(aw.form, bg=T["bg_card"])
        self.btn_audio_adv = self._tool(adv_row, "▸ Advanced audio & model options", self._toggle_audio_advanced)
        self.btn_audio_adv.pack(anchor="w")
        self._row_full(aw, adv_row, pady=(2, 4))

        self._settings_audio_adv_box = self._subform(aw)
        adv = self._settings_audio_adv_box
        self.var_whisper_backend = tk.StringVar(value=DEFAULT_BACKEND)
        self._row_combo(adv, "Backend", self.var_whisper_backend, list(WHISPER_BACKENDS), "whisper_backend")
        self.var_audio_format = tk.StringVar(value="WAV (16kHz Mono - Optimal for Whisper)")
        self._row_combo(adv, "Audio format", self.var_audio_format, ["WAV (16kHz Mono - Optimal for Whisper)", "WAV (48kHz Stereo)", "MP3 (192kbps)", "FLAC", "M4A"], "audio_format")
        self.var_speech_filter = tk.BooleanVar(value=False)
        self._persist["speech_filter"] = self.var_speech_filter
        self._row_full(adv, self._check(adv.form, "Voice bandpass filter (80 Hz – 8 kHz)", self.var_speech_filter))
        self.var_keep_whisper = tk.StringVar(value="10 minutes")
        self._row_combo(adv, "Keep loaded", self.var_keep_whisper, [k for k, _m in self.KEEP_WHISPER_CHOICES], "keep_whisper")
        self._row_full(adv, self._wrapping_label(adv.form, "After a re-transcription or translation, the model stays loaded this "
                                                           "long, so the next one starts at once (large-v3 holds about 3–4 GB). "
                                                           "Running tasks or quitting frees it.",
                                                 font="small", fg=T["fg_dim"]), pady=(0, 2))
        return aw

    def _settings_card_speakers(self):
        """Speakers & exports: speaker detection, its token, and the export formats."""
        T = THEME
        se = self._card(self.cards_frame, "Speakers & exports")
        self.var_diarize_mode = tk.StringVar(value=GPU_DIARIZATION)
        self._row_combo(se, "Diarization", self.var_diarize_mode, [
            GPU_DIARIZATION,
            "Pyannote.audio 3.1 Neural (Requires HF Token)",
            "Disabled (No Speaker Labels)",
        ], "diarize_mode")
        self._settings_speakers_box = self._subform(se)
        self.var_num_speakers = tk.IntVar(value=0)
        self._persist["num_speakers"] = self.var_num_speakers
        sp = tk.Frame(self._settings_speakers_box.form, bg=T["bg_card"])
        tk.Spinbox(sp, from_=0, to=12, increment=1, textvariable=self.var_num_speakers, width=4, bg=T["bg_input"], fg=T["fg_primary"],
                   buttonbackground=T["bg_card"], relief=tk.FLAT, highlightthickness=1, highlightbackground=T["border"], font=self.f["body"]).pack(side=tk.LEFT)
        self._label(sp, "0 = detect automatically", font="small", fg=T["fg_dim"]).pack(side=tk.LEFT, padx=(8, 0))
        self._row_widget(self._settings_speakers_box, "Speakers", sp)

        self._settings_hf_box = self._subform(se)
        self.var_hf_token = tk.StringVar(value="")
        self.var_remember_token = tk.BooleanVar(value=True)
        self._persist["remember_token"] = self.var_remember_token
        self._stored_token = ""
        tok = tk.Frame(self._settings_hf_box.form, bg=T["bg_card"])
        tok.columnconfigure(0, weight=1)
        self._entry(tok, self.var_hf_token, show="•").grid(row=0, column=0, sticky="ew", ipady=2)
        self._check(tok, "Remember in keyring" if PLATFORM == "linux" else "Remember", self.var_remember_token, font="small").grid(row=0, column=1, padx=(8, 0))
        self.var_remember_token.trace_add("write", lambda *a: self.after_idle(self._sync_token))
        self._row_widget(self._settings_hf_box, "HF token", tok)
        if SecretStore.available():
            note = f"Stored in your {SecretStore.LABEL}, never in the settings file."
        elif IS_MAC_PLATFORM:
            note = "The Keychain is not available here, so it is not saved."
        else:
            note = "Not saved: install libsecret-tools (secret-tool) to keep it in your keyring."
        self._row_full(self._settings_hf_box, self._wrapping_label(self._settings_hf_box.form, note, font="small", fg=T["fg_dim"]), pady=(0, 6))
        fmt = self._flow(se.form, padx=12, bg=T["bg_card"])
        self.var_fmt_srt = tk.BooleanVar(value=True)
        self.var_fmt_vtt = tk.BooleanVar(value=False)
        self.var_fmt_txt = tk.BooleanVar(value=True)
        self.var_fmt_rtf = tk.BooleanVar(value=True)
        self.var_fmt_para_rtf = tk.BooleanVar(value=True)
        self.var_fmt_para_txt = tk.BooleanVar(value=False)
        self._persist.update(fmt_srt=self.var_fmt_srt, fmt_vtt=self.var_fmt_vtt, fmt_txt=self.var_fmt_txt, fmt_rtf=self.var_fmt_rtf,
                             fmt_para_rtf=self.var_fmt_para_rtf, fmt_para_txt=self.var_fmt_para_txt)
        for t, var in [("Paragraphs RTF (Word / MAXQDA)", self.var_fmt_para_rtf), ("Paragraphs TXT", self.var_fmt_para_txt),
                       ("SRT subtitles", self.var_fmt_srt), ("VTT subtitles", self.var_fmt_vtt), ("Segments TXT", self.var_fmt_txt),
                       ("RTF + confidence colours", self.var_fmt_rtf)]:
            fmt.add(self._check(fmt, t, var))
        self._row_widget(se, "Exports", fmt)
        self._row_full(se, self._wrapping_label(se.form, "Paragraphs = one block per speaker turn, for reading and coding. Subtitles (SRT/VTT) keep the "
                                                          "short timed segments for video. A <name>.transcript.json master copy is always saved; "
                                                          "all exports are regenerated from it after every edit.", font="small", fg=T["fg_dim"]), pady=(4, 0))
        return se

    def _layout_cards(self, event=None):
        width = event.width if event else self.cards_frame.winfo_width()
        cols = 2 if width >= 760 else 1
        if cols == self._card_cols:
            return
        self._card_cols = cols
        for c in self._cards:
            c.grid_forget()
        for i in range(2):
            self.cards_frame.columnconfigure(i, weight=1 if i < cols else 0, uniform="cards" if i < cols else "")
        for i, card in enumerate(self._cards):
            r, c = (i // 2, i % 2) if cols == 2 else (i, 0)
            padx = ((0, 5) if c == 0 else (5, 0)) if cols == 2 else (0, 0)
            card.grid(row=r, column=c, sticky="nsew", padx=padx, pady=(0, 10))

    def _on_touchpad(self, event):
        """Two fingers on the Mac's trackpad: Tk 9 reports them as <TouchpadScroll> in pixels (dx and dy packed in
        one number), not as the wheel — so the cards did not move. Text widgets scroll themselves; ours go here."""
        try:
            _dx, dy = (int(v) for v in self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", event.delta)))
        except (tk.TclError, ValueError):  # noqa: BLE001
            return None
        return self._on_mousewheel(event, pixels=-dy)

    def _wheel_units(self, event, units_override: int = 0) -> int:
        if units_override:
            return units_override
        d = getattr(event, "delta", 0) or 0
        return (-d if abs(d) < 120 else -int(d / 120)) if IS_MAC else (-int(d / 120) if d else 0)

    def _on_mousewheel(self, event, units_override: int = 0, pixels: Optional[int] = None):
        """Mouse wheel (and the trackpad, in pixels): scroll the card lists — the Settings cards, the project's, the
        tasks' — and never change a combobox value by scrolling over it. X11 (Linux) reports the wheel as
        Button-4/5 instead of <MouseWheel>; app.py passes those as ±3."""
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
        except WIDGET_ERRORS:
            widget = None
        tasks = self.queue.__dict__.get("queue_tree") if self.__dict__.get("queue") is not None else None
        extra = []  # scrolling lists in dialogs (Workshop sections …), while their windows are open
        for f in list(self.__dict__.get("_extra_scrolls") or []):
            try:
                if f.winfo_exists():
                    extra.append(f)
                else:
                    self._extra_scrolls.remove(f)
            except tk.TclError:  # noqa: BLE001
                pass
        frames = (self.__dict__.get("settings_scroll"), self.project_panel.__dict__.get("scroll"), getattr(tasks, "scroller", None), *extra)
        for frame in frames:
            if frame is None or widget is None or not frame.contains(widget):
                continue
            if pixels is not None:
                if pixels:
                    frame.scroll_pixels(pixels)
            else:
                units = self._wheel_units(event, units_override)
                if units:
                    frame.scroll(units)
            return "break"
        # the wheel over a scrollbar scrolls what it belongs to (it did nothing: you had to drag it), and over the
        # transcript's margin or Code mode's stripes it scrolls the text beside them
        if widget is not None:
            units = self._wheel_units(event, units_override) if pixels is None else 0
            amount, what = (pixels, "pixels") if pixels is not None else (units, "units")
            target = {str(self.editor.__dict__.get("check_bar")): self.editor.__dict__.get("preview_text"),
                      str(self.code_mode.__dict__.get("stripes")): self.code_mode.__dict__.get("text")}.get(str(widget))
            try:
                if target is not None:
                    if amount:
                        target.yview_scroll(amount, what)
                    return "break"
                if widget.winfo_class() == "TScrollbar":
                    cmd = str(widget.cget("command"))
                    if amount and cmd:
                        self.tk.eval(f"{cmd} scroll {amount} {what}")
                    return "break"
            except WIDGET_ERRORS:  # noqa: BLE001
                pass
        if "combobox" in str(event.widget) and "popdown" not in str(event.widget):
            return "break"
        return None

    # ------------------------------------------------------------------ console
    def _build_console_tab(self):
        frame = tk.Frame(self.tab_console, bg=THEME["bg_panel"])
        frame.pack(fill=tk.BOTH, expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.console_text = tk.Text(frame, bg=THEME["bg_console"], fg=THEME["fg_primary"], font=self.f["mono_small"], relief=tk.FLAT, padx=10, pady=8,
                                    wrap=tk.WORD, highlightthickness=0, spacing1=1)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.console_text.yview)
        self.console_text.configure(yscrollcommand=sb.set)
        self.console_text.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.console_text.tag_config("INFO", foreground="#c9ced8")
        self.console_text.tag_config("STAGE", foreground="#38bdf8", font=self.f["mono_small_bold"])
        self.console_text.tag_config("CMD", foreground="#8b80c9")
        self.console_text.tag_config("SUCCESS", foreground=THEME["ok"], font=self.f["mono_small_bold"])
        self.console_text.tag_config("WARN", foreground=THEME["warn"])
        self.console_text.tag_config("ERROR", foreground=THEME["err"], font=self.f["mono_small_bold"])

    def _append_log(self, msg: str, level: str = "INFO"):
        ts = datetime.now().strftime("%H:%M:%S")
        at_bottom = self.console_text.yview()[1] >= 0.999
        self.console_text.insert(tk.END, f"{ts}  {msg}\n", level)
        lines = int(self.console_text.index("end-1c").split(".")[0])
        if lines > 8000:
            self.console_text.delete("1.0", f"{lines - 6000}.0")
        if at_bottom:
            self.console_text.see(tk.END)

    def _settings_snapshot(self) -> Dict:
        try:
            num_speakers = int(self.var_num_speakers.get())
        except (tk.TclError, ValueError):
            num_speakers = 0
        return {
            "respect_llc": self.var_respect_llc.get(),
            "hb_goal": self.var_hb_goal.get(), "hb_target": self.var_hb_target.get(),
            "hb_encoder": self.var_hb_encoder.get(), "hb_quality": self.var_hb_quality.get(), "hb_resolution": self.var_hb_res.get(),
            "hb_fps": self.var_hb_fps.get(), "hb_container": self.var_hb_container.get(), "hb_audio_bitrate": self.var_hb_abitrate.get(),
            "audio_format": self.var_audio_format.get(), "speech_filter": self.var_speech_filter.get(),
            "audio_cleanup": self.var_audio_cleanup.get(),
            "whisper_backend": self.var_whisper_backend.get(), "whisper_model": self.var_whisper_model.get(),
            "whisper_lang": self.var_whisper_lang.get(), "diarize_mode": self.var_diarize_mode.get(), "num_speakers": num_speakers,
            "whisper_prompt": self.var_whisper_prompt.get().strip(),
            "whisper_chunking": self.var_whisper_chunking.get(),
            **{f"fmt_{k}": v for k, v in self._export_formats().items()},
        }

    def _default_steps(self) -> Dict[str, bool]:
        return {"compress": bool(self.var_stage_compress.get()), "audio": bool(self.var_stage_audio.get()),
                "whisper": bool(self.var_stage_whisper.get())}

    def _browse_output(self):
        f = self._ask_directory("Default output folder", self.var_output_dir.get())
        if f:
            self.var_output_dir.set(f)

    def _export_formats(self) -> Dict[str, bool]:
        return {"srt": bool(self.var_fmt_srt.get()), "vtt": bool(self.var_fmt_vtt.get()), "txt": bool(self.var_fmt_txt.get()),
                "rtf": bool(self.var_fmt_rtf.get()), "para_rtf": bool(self.var_fmt_para_rtf.get()), "para_txt": bool(self.var_fmt_para_txt.get())}

    def _sync_token(self):
        """Keep the keyring (macOS Keychain / Secret Service) in step with the token field and the 'Remember' checkbox."""
        if not SecretStore.available():
            return
        token = self.var_hf_token.get().strip()
        if self.var_remember_token.get():
            if token and token != self._stored_token:
                if SecretStore.save(token):
                    self._stored_token = token
                    self._append_log(f"Hugging Face token saved in the {SecretStore.LABEL}.", "SUCCESS")
                else:
                    self._append_log(f"Could not save the token in the {SecretStore.LABEL} (unexpected characters, or the keyring is locked?).", "WARN")
        elif self._stored_token:
            SecretStore.delete()
            self._stored_token = ""
            self._append_log(f"Hugging Face token removed from the {SecretStore.LABEL}.", "INFO")
