"""Re-transcribe a passage / re-run speaker detection."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.asr.runner import is_harmless_output, runner_command
from condense.core.transcript import TranscriptDocument
from condense.core.util import drop_empty_segments, parse_time, short_ts
from condense.gui.theme import THEME, WHISPER_LANGUAGES
from condense.gui.widgets import kbd
from condense.platform import DEFAULT_BACKEND, GPU_DIARIZATION, WHISPER_BACKENDS, MacAppInstaller
from condense.asr.worker import WhisperWorker, WorkerGone
from condense.media import ff


class RerunMixin:
    # ----- re-run Whisper on a passage / speakers on a transcript -----
    LANG_NAMES = {w.split()[0]: w.split("(", 1)[1].rstrip(")") for w in WHISPER_LANGUAGES if "(" in w}

    def _rerun_busy(self) -> bool:
        if self.queue.worker is not None and self.queue.worker.is_alive():
            self._inform("Busy", "The task queue is running. Re-runs use the same GPU, so wait until it has finished.", parent=self)
            return True
        if self.__dict__.get("_rerun_thread") is not None and self._rerun_thread.is_alive():
            self._inform("Busy", "Another re-run is still in progress.", parent=self)
            return True
        return False

    def _doc_setting(self, key: str, default: str) -> str:
        w = ((self.active_doc.data.get("provenance") or {}).get("whisper") or {}) if self.active_doc else {}
        return str(w.get(key) or default)

    def _rerun_backend(self) -> str:
        """The Whisper backend for re-running a passage: the transcript's own if this computer has it, else this
        computer's (a transcript made on Linux/Windows with "PyTorch GPU" would otherwise run on a Mac's CPU)."""
        mine = self.var_whisper_backend.get() if self.var_whisper_backend.get() in WHISPER_BACKENDS else DEFAULT_BACKEND
        theirs = self._doc_setting("backend_setting", "")
        return theirs if theirs in WHISPER_BACKENDS else mine

    def _start_rerun(self, kind: str, params: Dict, clip: Optional[Tuple[float, float]], segments_json: Optional[List[Dict]] = None):
        """Run WHISPER_RUNNER in the background on (a clip of) the transcript's playback audio."""
        doc = self.active_doc
        media = self._media()
        if doc is None or media is None:
            self._report_error("No audio", "The playback media of this transcript was not found, so nothing can be re-run.", parent=self)
            return
        best_py = MacAppInstaller.find_best_python()
        token = self.var_hf_token.get().strip()
        params = dict(params, doc_path=str(doc.path))
        msgq = self.msg_queue

        def job():
            tmp = Path(tempfile.mkdtemp(prefix="condense_rerun_"))
            try:
                wav = tmp / "clip.wav"
                cmd = ff.ffmpeg(*(["-ss", f"{clip[0]:.3f}", "-t", f"{clip[1] - clip[0]:.3f}"] if clip else []), "-i", media,
                                "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", wav, overwrite=True)
                res = ff.run(cmd, timeout=1800)
                if not res.ok:
                    raise RuntimeError("Could not cut the audio: " + res.err.strip()[-300:])
                out = tmp / "out.json"
                env = os.environ.copy()
                env.update(PYTORCH_ENABLE_MPS_FALLBACK="1", PYTHONUNBUFFERED="1", PIPELINE_HF_TOKEN=token,
                           PIPELINE_TASK=params.get("task", "transcribe"), PIPELINE_PROMPT=params.get("prompt", ""),
                           PIPELINE_MODE="diarize_only" if segments_json is not None else "full")
                if segments_json is not None:
                    seg_file = tmp / "segments.json"
                    seg_file.write_text(json.dumps(segments_json), encoding="utf-8")
                    env["PIPELINE_SEGMENTS_JSON"] = str(seg_file)
                env["PYTHONIOENCODING"] = "utf-8"
                argv = [str(wav), str(wav), params.get("model", "large-v3"), params.get("language", "auto"), str(out),
                        params.get("diarize_mode", "Disabled"), str(params.get("num_speakers", 0)),
                        params.get("backend", DEFAULT_BACKEND)]
                tail: List[str] = []

                def on_line(line: str):
                    nonlocal tail
                    line = line.strip()
                    if line and not is_harmless_output(line):
                        tail = (tail + [line])[-6:]
                        msgq.put({"type": "rerun_progress", "kind": kind, "text": line})

                rc = None
                worker = self._whisper_worker(best_py)
                if worker is not None:  # the Whisper kept loaded: no wait for the model after the first re-run
                    try:
                        rc = worker.run(argv, env, on_line)
                    except WorkerGone as exc:
                        msgq.put({"type": "rerun_progress", "kind": kind, "text": f"{exc}: running Whisper on its own."})
                        rc = None
                if rc is None:
                    proc = subprocess.Popen([*runner_command(best_py, tmp), *argv], stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
                    self._rerun_proc = proc
                    for line in proc.stdout:
                        on_line(line)
                    rc = proc.wait()
                if rc != 0 or not out.exists():
                    raise RuntimeError("Whisper failed:\n" + "\n".join(tail))
                msgq.put({"type": "rerun_done", "kind": kind, "params": params, "result": json.loads(out.read_text(encoding="utf-8"))})
            except Exception as exc:
                msgq.put({"type": "rerun_failed", "kind": kind, "error": str(exc)})
            finally:
                self._rerun_proc = None
                shutil.rmtree(tmp, ignore_errors=True)

        self._rerun_thread = self._background(job, what="Re-running part of the transcript")

    def _handle_rerun_message(self, msg: Dict):
        kind = msg.get("kind")
        label = "Re-transcribing" if kind == "retranscribe" else "Detecting speakers"
        if msg["type"] == "rerun_progress":
            text = msg["text"]
            m = re.search(r"(\d+)%\|", text)
            self.lbl_status.config(text=f"{label}… {m.group(1)}%" if m else f"{label}… {text[:120]}")
            if m:
                self._progress(int(m.group(1)) / 100.0)
            if not m:
                self._append_log(f"[{label}] {text}", "INFO")
            return
        self._progress(None)  # done or failed
        if msg["type"] == "rerun_failed":
            self.lbl_status.config(text=f"{label} failed — see the console.")
            self._append_log(f"{label} failed: {msg['error']}", "ERROR")
            if self.__dict__.get("_gap_queue"):
                self._gap_finished(None)  # untranscribed stretches: note it and go on with the next
            else:
                self._report_error(f"{label} failed", msg["error"][-800:], parent=self)
            return
        p = msg["params"]
        doc = self.active_doc
        if doc is None or str(doc.path) != p["doc_path"]:
            if not p.get("quiet"):
                self._inform("Transcript changed", "You switched to another transcript while this was running; the result was not applied.", parent=self)
            if self.__dict__.get("_gap_queue"):
                self._gap_finished(None)
            return
        self.editor.autosave_edit(rerender=False)
        if kind == "retranscribe":
            self._apply_retranscription(doc, msg["result"], p)
        else:
            self._apply_rediarization(doc, msg["result"], p)

    # --- re-transcribe a passage
    def _retranscribe_dialog(self, rng: Optional[Tuple[float, float]] = None):
        """rng: the times to suggest (what is highlighted in the transcript); else the open segment."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return
        if self._rerun_busy():
            return
        self.editor.autosave_edit()
        if self.playing:
            self._player_pause()
        T = THEME
        if rng is not None:
            start, end = float(rng[0]), float(rng[1])
        elif self.editor.edit_seg_idx is not None and self.editor.edit_seg_idx < len(doc.segments):
            seg = doc.segments[self.editor.edit_seg_idx]
            start, end = float(seg["start"]), float(seg["end"])
        else:
            start = self._current_pos()
            end = start + 10.0
        win = self._dialog("Re-transcribe passage")
        self._label(win, "Run Whisper again on part of this recording", font="body_bold", bg=T["bg_panel"]).grid(row=0, column=0, columnspan=3, sticky="w")
        self._label(win, kbd("The segments in this time range are replaced by the new result. Your other edits stay untouched, and ⌘Z undoes it. "
                             "Useful for mumbled speech (bigger model), a language switch (force the language) or an English version (translate)."),
                    font="small", fg=T["fg_dim"], bg=T["bg_panel"], wraplength=460, justify=tk.LEFT).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        v_start, v_end = tk.StringVar(value=short_ts(start)), tk.StringVar(value=short_ts(end))
        r = 2
        for label, var in (("From", v_start), ("To", v_end)):
            self._label(win, label, font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", pady=3)
            self._entry(win, var, width=12, font="mono_small").grid(row=r, column=1, sticky="w", padx=(10, 6), pady=3)
            self._tool(win, f"{label} = now", lambda v=var: v.set(short_ts(self._current_pos()))).grid(row=r, column=2, sticky="w")
            r += 1

        def extend(direction: int):
            a, b = parse_time(v_start.get()), parse_time(v_end.get())
            if a is None or b is None:
                return
            if direction < 0:
                prev = [sg for sg in doc.segments if float(sg["end"]) <= a + 0.05]
                if prev:
                    v_start.set(short_ts(float(prev[-1]["start"])))
            else:
                nxt = [sg for sg in doc.segments if float(sg["start"]) >= b - 0.05]
                if nxt:
                    v_end.set(short_ts(float(nxt[0]["end"])))

        ext = tk.Frame(win, bg=T["bg_panel"])
        ext.grid(row=r, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=(0, 6))
        self._tool(ext, "+ previous segment", lambda: extend(-1)).pack(side=tk.LEFT, padx=(0, 6))
        self._tool(ext, "+ next segment", lambda: extend(+1)).pack(side=tk.LEFT)
        r += 1
        v_model = tk.StringVar(value=self._retranscribe_model())  # the model chosen in Settings (it always said large-v3)
        lang_default = self._doc_setting("language_setting", "auto")
        v_lang = tk.StringVar(value=next((w for w in WHISPER_LANGUAGES if w.split()[0] == lang_default), WHISPER_LANGUAGES[0]))
        v_task = tk.StringVar(value="Transcribe (keep the spoken language)")
        v_spk = tk.StringVar(value="(keep the speakers of the replaced segments)")
        v_prompt = tk.StringVar(value=self.var_whisper_prompt.get())
        combos = {}
        for label, var, values in (
            ("Model", v_model, self.RETRANSCRIBE_MODELS),
            ("Language", v_lang, WHISPER_LANGUAGES),
            ("Output", v_task, ["Transcribe (keep the spoken language)", "Translate to English"]),
            ("Speaker", v_spk, ["(keep the speakers of the replaced segments)"] + self._roster()),
        ):
            self._label(win, label, font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", pady=3)
            combos[label] = ttk.Combobox(win, textvariable=var, values=values, state="readonly", width=36, font=self.f["small"])
            combos[label].grid(row=r, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=3)
            r += 1
        self._label(win, "Vocabulary", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", pady=3)
        self._entry(win, v_prompt, width=40, font="small").grid(row=r, column=1, columnspan=2, sticky="ew", padx=(10, 0), pady=3)
        r += 1
        hint = self._label(win, "", font="small", fg=T["fg_dim"], bg=T["bg_panel"], wraplength=460, justify=tk.LEFT)
        hint.grid(row=r, column=0, columnspan=3, sticky="w", pady=(6, 0))

        def task_changed(*_a):
            """Translating: only the models that can (turbo answers in the spoken language), the last one used."""
            if v_task.get().startswith("Translate"):
                combos["Model"].configure(values=self.TRANSLATE_MODELS)
                if v_model.get() not in self.TRANSLATE_MODELS:
                    v_model.set(self._translate_model())
                hint.configure(text="Translating: large-v3 is the best and slowest; medium about twice as fast; small the "
                                    "fastest and roughest. The model stays loaded for the next one (Settings ▸ Keep loaded).")
            else:
                combos["Model"].configure(values=self.RETRANSCRIBE_MODELS)
                if v_model.get() not in self.RETRANSCRIBE_MODELS:
                    v_model.set(self._retranscribe_model())
                hint.configure(text="The model is the one chosen in Settings. large-v3 is the most accurate (first use "
                                    "downloads ~3 GB). The model stays loaded for the next run (Settings ▸ Keep loaded).")
        v_task.trace_add("write", task_changed)
        task_changed()
        self._rerun_dialog_vars = {"task": v_task, "model": v_model, "task_changed": task_changed}
        msg = self._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        msg.grid(row=r + 1, column=0, columnspan=3, sticky="w")
        btns = tk.Frame(win, bg=T["bg_panel"])
        btns.grid(row=r + 2, column=0, columnspan=3, sticky="e", pady=(10, 0))

        def run():
            err = self._launch_retranscription(v_start.get(), v_end.get(), v_model.get(), v_lang.get(), v_task.get(), v_spk.get(), v_prompt.get())
            if err:
                msg.configure(text=err)
            else:
                win.destroy()

        self._tool(btns, "Cancel", win.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        self._tool(btns, "Re-transcribe", run, primary=True).pack(side=tk.RIGHT)

    RETRANSCRIBE_MODELS = ["large-v3-turbo", "large-v3", "medium", "small"]
    TRANSLATE_MODELS = ["large-v3", "medium", "small"]  # turbo can't translate (it answers in the spoken language)
    KEEP_WHISPER_CHOICES = (("Off", 0), ("5 minutes", 5), ("10 minutes", 10), ("30 minutes", 30), ("1 hour", 60))

    def _translate_model(self) -> str:
        """The model translations use: the one picked last time, else large-v3."""
        m = str(self.settings.get("translate_model") or "")
        return m if m in self.TRANSLATE_MODELS else "large-v3"

    def _whisper_worker(self, python: str):
        """The Whisper kept loaded between re-runs (asr/worker.py), or None when switched off in Settings."""
        var = self.__dict__.get("var_keep_whisper")
        minutes = float(dict(self.KEEP_WHISPER_CHOICES).get(var.get() if var is not None else "", 10))
        if minutes <= 0:
            self._stop_whisper_worker(now=False)
            return None
        w = self.__dict__.get("_worker")
        if w is not None and w.python != python:
            w.stop(now=False)
            w = None
        if w is None:
            w = WhisperWorker(python, idle_s=minutes * 60)
            self._worker = w
        w.idle_s = minutes * 60
        return w

    def _stop_whisper_worker(self, now: bool = False):
        """Free the kept Whisper's memory (before the task queue runs, when Condense quits, or when switched off)."""
        w = self.__dict__.get("_worker")
        if w is not None:
            w.stop(now=now)

    def _whisper_worker_text(self) -> str:
        w = self.__dict__.get("_worker")
        return w.describe() if w is not None else ""

    def _retranscribe_model(self) -> str:
        """The Whisper model a re-transcription uses unless picked otherwise: the one chosen in Settings."""
        model = str(self.var_whisper_model.get() or "").strip()
        return model if model in self.RETRANSCRIBE_MODELS + ["tiny", "base"] else "large-v3-turbo"

    def _launch_retranscription(self, start_text, end_text, model, lang_label, task_label, speaker_label, prompt,
                                quiet: bool = False) -> Optional[str]:
        start, end = parse_time(start_text), parse_time(end_text)
        if start is None or end is None or end <= start:
            return "Check the times: From must be before To (e.g. 1:23.4)."
        if end - start > 30 * 60:
            return "Please pick at most 30 minutes at a time."
        translate = task_label.startswith("Translate")
        if translate:
            if model not in self.TRANSLATE_MODELS:
                model = self._translate_model()  # turbo was not trained for translation
            self.settings["translate_model"] = model
        lang = lang_label.split()[0]
        pad = 0.3
        params = {
            "start": start, "end": end, "clip_start": max(0.0, start - pad), "model": model, "language": lang,
            "task": "translate" if translate else "transcribe", "prompt": prompt.strip(),
            "speaker": "" if speaker_label.startswith("(") else speaker_label,
            "backend": self._rerun_backend(), "diarize_mode": "Disabled",
            "quiet": quiet,
        }
        self._start_rerun("retranscribe", params, clip=(params["clip_start"], end + pad))
        what = "Translating" if translate else "Re-transcribing"
        self.lbl_status.config(text=f"{what} {short_ts(start)[:-2]}–{short_ts(end)[:-2]} with Whisper {model}…")
        self._append_log(f"{what} {short_ts(start)}–{short_ts(end)} with Whisper {model} (language {lang}).", "STAGE")
        return None

    def _apply_retranscription(self, doc: TranscriptDocument, result: Dict, p: Dict):
        off, start, end = float(p["clip_start"]), float(p["start"]), float(p["end"])
        new: List[Dict] = []
        for sg in result.get("segments") or []:
            words = []
            for w in sg.get("words") or []:
                w = dict(w, start=round(float(w.get("start", 0)) + off, 3), end=round(float(w.get("end", 0)) + off, 3))
                if start - 0.15 <= (w["start"] + w["end"]) / 2 <= end + 0.15:  # drop words from the padding
                    words.append(w)
            if not words:
                continue
            seg = {"start": words[0]["start"], "end": words[-1]["end"], "words": words, "text": "".join(str(w.get("word", "")) for w in words)}
            for k in ("avg_logprob", "no_speech_prob"):
                if k in sg:
                    seg[k] = sg[k]
            new.append(seg)
        new, _ = drop_empty_segments(new)
        if not new:
            if not p.get("quiet"):
                self._inform("Nothing recognised", "Whisper found no speech in that range, so the transcript was left unchanged.", parent=self)
            self.lbl_status.config(text="Re-transcription found no speech; nothing changed.")
            if self.__dict__.get("_gap_queue"):
                self._gap_finished(0)
            return
        if p.get("task") == "translate" and p.get("language") != "en":
            src = self.LANG_NAMES.get(p.get("language"), "another language") if p.get("language") != "auto" else "another language"
            note = f"[translated from {src}]"
            for seg in new:  # keep translations identifiable in every export
                seg["words"].insert(0, {"word": " " + note, "start": seg["start"], "end": seg["start"], "probability": 1.0, "edited": True})
                seg["text"] = "".join(str(w.get("word", "")) for w in seg["words"])
        n_old, n_new = doc.replace_range(start, end, new, p)
        if self._commit(f"Re-transcribed {short_ts(start)[:-2]}–{short_ts(end)[:-2]}: {n_old} segment(s) → {n_new}.") is None:
            if self.__dict__.get("_gap_queue"):
                self._gap_finished(None)
            return
        self.editor.edit_original = ("", "")
        self.editor.rerender()
        first = next((i for i, sg in enumerate(doc.segments) if sg is new[0]), None)
        if first is not None:
            self.editor.load_segment_into_editor(first)  # always reload: the editor may still show the old text of this segment
            idx = self.editor.span_lookup.get((first, 0))
            if idx is not None:
                self.editor.select_span(idx, load_editor=False)
        self._append_log(kbd(f"Re-transcribed {short_ts(start)}–{short_ts(end)} with {p['model']} ({p['task']}): {n_old} → {n_new} segment(s). ⌘Z undoes it."), "SUCCESS")
        if self.__dict__.get("_gap_queue"):
            self._gap_finished(n_new)

    # --- re-run speaker detection
    def _segments_in(self, rng: Tuple[float, float]) -> Optional[Tuple[int, int]]:
        """(first, last) segment index of the segments that overlap a time range, or None."""
        doc = self.active_doc
        if doc is None:
            return None
        a, b = rng
        idx = [i for i, sg in enumerate(doc.segments) if float(sg.get("end", 0)) > a + 0.05 and float(sg.get("start", 0)) < b - 0.05]
        return (idx[0], idx[-1]) if idx else None

    def _rediarize_dialog(self, seg_range: Optional[Tuple[int, int]] = None):
        """Detect speakers again — for the whole transcript, or (seg_range) only for the segments from first to last."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return
        if self._rerun_busy():
            return
        self.editor.autosave_edit()
        T = THEME
        win = self._dialog("Re-run speaker detection")
        part = doc.segments if seg_range is None else doc.segments[seg_range[0]:seg_range[1] + 1]
        manual = sum(1 for sg in part if sg.get("speaker_manual"))
        if seg_range is None:
            title = "Detect speakers again for this transcript"
        else:
            title = (f"Detect speakers in the selection: {len(part)} segments, {short_ts(float(part[0]['start']))[:-2]} – "
                     f"{short_ts(float(part[-1]['end']))[:-2]}")
        win.title("Detect speakers" if seg_range is not None else "Re-run speaker detection")
        self._label(win, title, font="body_bold", bg=T["bg_panel"]).grid(row=0, column=0, columnspan=2, sticky="w")
        self._label(win, kbd("Your text stays as it is; only speaker labels change. New labels are matched to the names you already use "
                             "wherever they overlap most. ⌘Z undoes the whole re-run."), font="small", fg=T["fg_dim"], bg=T["bg_panel"],
                    wraplength=440, justify=tk.LEFT).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        v_method = tk.StringVar(value=self.var_diarize_mode.get() if not self.var_diarize_mode.get().startswith("Disabled")
                                else GPU_DIARIZATION)
        in_part = {sg.get("speaker") for sg in part if sg.get("speaker")}
        v_n = tk.IntVar(value=max(2, len(in_part) if seg_range is not None else len(doc.roster())))
        v_keep = tk.BooleanVar(value=True)
        self._label(win, "Method", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=2, column=0, sticky="w", pady=3)
        ttk.Combobox(win, textvariable=v_method, values=[GPU_DIARIZATION, "Pyannote.audio 3.1 Neural (Requires HF Token)"],
                     state="readonly", width=40, font=self.f["small"]).grid(row=2, column=1, sticky="w", padx=(10, 0), pady=3)
        self._label(win, "Number of speakers", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=3, column=0, sticky="w", pady=3)
        tk.Spinbox(win, from_=0, to=12, textvariable=v_n, width=4, bg=T["bg_input"], fg=T["fg_primary"], buttonbackground=T["bg_card"], relief=tk.FLAT,
                   highlightthickness=1, highlightbackground=T["border"], font=self.f["body"]).grid(row=3, column=1, sticky="w", padx=(10, 0), pady=3)
        self._label(win, "Counting everyone who speaks, including you (0 = guess).", font="small", fg=T["fg_dim"], bg=T["bg_panel"]).grid(row=4, column=1, sticky="w", padx=(10, 0))
        self._check(win, f"Keep speakers I assigned by hand ({manual} segment{'s' if manual != 1 else ''})", v_keep, bg=T["bg_panel"], font="small").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))
        btns = tk.Frame(win, bg=T["bg_panel"])
        btns.grid(row=6, column=0, columnspan=2, sticky="e", pady=(12, 0))

        def run():
            try:
                n = int(v_n.get())
            except (tk.TclError, ValueError):
                n = 0
            win.destroy()
            return self._launch_rediarization(v_method.get(), n, bool(v_keep.get()), seg_range)

        self._tool(btns, "Cancel", win.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        self._tool(btns, "Detect speakers", run, primary=True).pack(side=tk.RIGHT)
        return win, {"run": run, "n": v_n, "method": v_method, "keep": v_keep}

    def _launch_rediarization(self, method: str, num_speakers: int, keep_manual: bool, seg_range: Optional[Tuple[int, int]] = None):
        doc = self.active_doc
        if doc is None:
            return None
        if method.startswith("Pyannote") and not self.var_hf_token.get().strip():
            self._inform("Token needed", "pyannote needs your Hugging Face token (Settings ▸ Speakers & Exports). "
                                                "Without it, the offline spectral method is used.", parent=self)
        lo, hi = seg_range if seg_range is not None else (0, len(doc.segments) - 1)
        part = doc.segments[lo:hi + 1]
        clip = None
        t0 = 0.0
        if seg_range is not None:  # only this stretch of the audio, with its segments' times counted from its start
            t0 = max(0.0, float(part[0].get("start", 0)) - 0.2)
            clip = (t0, float(part[-1].get("end", 0)) + 0.2)
        segs = [{"start": round(float(sg.get("start", 0)) - t0, 3), "end": round(float(sg.get("end", 0)) - t0, 3), "text": sg.get("text", "")}
                for sg in part]
        params = {"method": method, "diarize_mode": method, "num_speakers": num_speakers, "keep_manual": keep_manual,
                  "n_segments": len(segs), "range": [lo, hi] if seg_range is not None else None,
                  "fingerprint": [(round(float(sg.get("start", 0)), 2), round(float(sg.get("end", 0)), 2)) for sg in part]}
        self._start_rerun("rediarize", params, clip=clip, segments_json=segs)
        where = (f"{len(part)} segments, {short_ts(float(part[0]['start']))[:-2]} – {short_ts(float(part[-1]['end']))[:-2]}"
                 if seg_range is not None else "the whole recording")
        self.lbl_status.config(text=f"Detecting speakers in {where} ({'pyannote' if method.startswith('Pyannote') else 'spectral'}, "
                                    f"{num_speakers or 'auto'} speakers)…")
        self._append_log(f"Re-running speaker detection on {where}.", "STAGE")
        return params

    def _apply_rediarization(self, doc: TranscriptDocument, result: Dict, p: Dict):
        segs = result.get("segments") or []
        lo, hi = p.get("range") or (0, len(doc.segments) - 1)
        part = doc.segments[lo:hi + 1]
        current = [(round(float(sg.get("start", 0)), 2), round(float(sg.get("end", 0)), 2)) for sg in part]
        if len(segs) != len(part) or current != [tuple(x) for x in p["fingerprint"]]:
            self._inform("Transcript changed", "Segments were edited while speakers were being detected, so the result "
                                                      "was not applied. Please run it again.", parent=self)
            return
        labels: List[Optional[str]] = [None] * len(doc.segments)  # outside the selection: nothing changes
        labels[lo:hi + 1] = [sg.get("speaker") for sg in segs]
        if not any(labels):
            self._inform("No speakers found", f"Speaker detection returned no labels ({result.get('diarization_method')}).", parent=self)
            return
        stats = doc.apply_speaker_labels(labels, p["keep_manual"], p)
        if self._commit(f"Speakers re-detected: {stats['changed']} segment(s) changed, {stats['kept']} kept.") is None:
            return
        self.editor.edit_original = ("", "")
        self.editor.rerender()
        if self.editor.edit_seg_idx is not None:
            self.editor.load_segment_into_editor(min(self.editor.edit_seg_idx, len(doc.segments) - 1))
        self._append_log(kbd(f"Speaker detection ({result.get('diarization_method')}): {stats['changed']} segment(s) relabelled, "
                             f"{stats['kept']} hand-assigned kept, {stats['speakers']} speaker(s). Rename new ones under Speakers…; ⌘Z undoes it."), "SUCCESS")
