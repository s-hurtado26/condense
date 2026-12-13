"""Trim before transcribing: mark parts of a video to leave out (setup, breaks …) on a filmstrip + waveform.

The cuts are saved as a LosslessCut project next to the video (<video>-proj.llc): Condense applies it before
transcribing (Settings: "Apply LosslessCut (.llc) trims"), and LosslessCut opens the same cuts.
"""
from condense.core import cuts as cutlib
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple
import tkinter as tk
from condense.core.util import last_error_line, short_ts
from condense.gui.theme import THEME
from condense.gui.widgets import later
from condense.media import ff
from condense.core.log import log
from condense.media import trim as trimlib
from condense.media.losslesscut import LosslessCutHelper

STRIP_W, STRIP_H, WAVE_H = 900, 56, 64


def llc_cuts(video: Path, duration: float) -> List[Tuple[float, float]]:
    """Cuts described by an existing LosslessCut project (which lists the parts to keep)."""
    llc = LosslessCutHelper.find_llc_for_video(video)
    if not llc:
        return []
    keep = LosslessCutHelper.parse_llc_segments(llc)
    return cutlib.keep_intervals(keep, duration) if keep else []


def describe_trim(video: Path) -> str:
    llc = LosslessCutHelper.find_llc_for_video(video)
    if not llc:
        return "none"
    keep = LosslessCutHelper.parse_llc_segments(llc)
    if not keep:
        return f"{llc.name} (no segments)"
    kept = sum(b - a for a, b in keep)
    return f"{len(keep)} part(s) kept, {short_ts(kept)[:-2]} in total ({llc.name})"


class TrimDialogMixin:
    def _trim_task_video(self):
        task = self.queue.editable_task()
        if task is None:
            return
        sel = self.queue.lst_inputs.curselection()
        idx = sel[0] if sel else 0
        self._trim_dialog(Path(task["inputs"][idx]), on_saved=lambda: self.queue.show_task_details(task))

    def _trim_dialog(self, video: Path, on_saved=None):
        info = trimlib.probe(video)
        if info["duration"] <= 0:
            self._report_error("Trim", f"Could not read {video.name}.", parent=self)
            return None
        st = TrimWindow(self, video, info, on_saved)
        return st.win, st


class TrimWindow(dict):
    """Trim before transcribing: the filmstrip and waveform with the cuts on them, the picture at the playhead, the
    list of cuts, and the keys to mark them. The window's state as a dict (what the tests read: "cuts", "pos",
    "imgs", "set_pos", …), its parts as methods."""

    def __init__(self, app, video: Path, info: Dict, on_saved=None):
        super().__init__(cuts=llc_cuts(video, info["duration"]), pos=0.0, start=None, imgs={}, proc=None)
        self.app, self.video, self.info, self.on_saved = app, video, info, on_saved
        self.dur = info["duration"]
        T = THEME
        bg = T["bg_panel"]
        win = self.win = app._dialog(f"Trim before transcribing — {video.name}", pad=(14, 12))
        app._label(win, "Mark the parts to leave out (setup, breaks …). They are skipped before transcribing.",
                   font="small", fg=T["fg_secondary"], bg=bg).pack(anchor="w")
        respect = app.__dict__.get("var_respect_llc")
        if respect is not None and not respect.get():
            app._label(win, "⚠ 'Apply LosslessCut (.llc) trims' is off in Settings — turn it on, or these cuts are "
                            "ignored.", font="small", fg=T["warn"], bg=bg).pack(anchor="w")
        canvas = self.canvas = tk.Canvas(win, width=STRIP_W, height=STRIP_H + WAVE_H + 18, bg=T["bg_input"],
                                         highlightthickness=0, cursor="hand2")
        canvas.pack(pady=(8, 6))
        mid = tk.Frame(win, bg=bg)
        mid.pack(fill=tk.X)
        self.still = tk.Label(mid, bg="#000000", width=320, height=180)
        self.still.pack(side=tk.LEFT)
        right = tk.Frame(mid, bg=bg, padx=12)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.lbl_pos = app._label(right, "", font="mono", bg=bg)
        self.lbl_pos.pack(anchor="w")
        self.lst = tk.Listbox(right, height=6, bg=T["bg_input"], fg=T["fg_primary"], font=app.f["mono_small"],
                              relief=tk.FLAT, highlightthickness=1, highlightbackground=T["border"], exportselection=False)
        self.lst.pack(fill=tk.BOTH, expand=True, pady=(6, 4))
        app._label(right, "Click the strip · ←/→ 1 s (⇧ 10 s) · Space plays 5 s · I = cut starts · O = cut ends",
                   font="small", fg=T["fg_dim"], bg=bg).pack(anchor="w")
        btns = tk.Frame(win, bg=bg)
        btns.pack(fill=tk.X, pady=(10, 0))
        for text, cmd in (("▶ Play 5 s", self.play5), ("Cut starts here (I)", self.mark_start),
                          ("Cut ends here (O)", self.mark_end), ("Remove selected cut", self.remove_selected)):
            app._tool(btns, text, cmd).pack(side=tk.LEFT, padx=(0, 6))
        app._tool(btns, "Save", self.save, primary=True).pack(side=tk.RIGHT)
        app._tool(btns, "Cancel", self.close).pack(side=tk.RIGHT, padx=(0, 6))
        self["win"], self["canvas"], self["still"], self["lst"], self["lbl_pos"] = win, canvas, self.still, self.lst, self.lbl_pos
        self._bind_keys()
        app._background(self._make_images, self._images_ready, what="The trim window's waveform and frames")
        self.update(redraw=self.redraw, set_pos=self.set_pos, mark_start=self.mark_start, mark_end=self.mark_end,
                    remove=self.remove_selected, save=self.save, close=self.close, play5=self.play5)
        self.set_pos(0.0)

    def _bind_keys(self):
        win, canvas = self.win, self.canvas
        canvas.bind("<Button-1>", self.click)
        canvas.bind("<B1-Motion>", self.click)
        for seq, d in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -10), ("<Shift-Right>", 10)):
            win.bind(seq, lambda e, d=d: self.set_pos(self["pos"] + d))
        win.bind("<space>", lambda e: (self.play5(), "break")[-1])
        for k in ("i", "I"):
            win.bind(f"<Key-{k}>", lambda e: self.mark_start())
        for k in ("o", "O"):
            win.bind(f"<Key-{k}>", lambda e: self.mark_end())
        win.protocol("WM_DELETE_WINDOW", self.close)  # (Escape too: it closes as the close button does)

    # ----- drawing -----
    def x_of(self, t: float) -> float:
        return t / self.dur * STRIP_W

    def redraw(self):
        canvas, x_of, dur, T = self.canvas, self.x_of, self.dur, THEME
        bottom = STRIP_H + WAVE_H + 18
        canvas.delete("all")
        if "strip" in self["imgs"]:
            canvas.create_image(0, 0, image=self["imgs"]["strip"], anchor="nw")
        if "wave" in self["imgs"]:
            canvas.create_image(0, STRIP_H + 2, image=self["imgs"]["wave"], anchor="nw")
        for a, b in self["cuts"]:
            canvas.create_rectangle(x_of(a), 0, max(x_of(a) + 2, x_of(b)), STRIP_H + WAVE_H + 2, fill="#000000",
                                    stipple="gray50", outline="#f59e0b")
        if self["start"] is not None:
            canvas.create_line(x_of(self["start"]), 0, x_of(self["start"]), bottom, fill="#f59e0b", width=2, dash=(4, 2))
        canvas.create_line(x_of(self["pos"]), 0, x_of(self["pos"]), bottom, fill="#ffffff", width=2)
        for i in range(0, 11):
            t = dur * i / 10
            canvas.create_text(min(STRIP_W - 24, max(20, x_of(t))), STRIP_H + WAVE_H + 10, text=short_ts(t)[:-2],
                               fill=T["fg_dim"], font=self.app.f["small"])
        self.lst.delete(0, tk.END)
        for a, b in self["cuts"]:
            self.lst.insert(tk.END, f"✂ {short_ts(a)[:-2]} – {short_ts(b)[:-2]}  ({b - a:.0f} s)")
        kept = sum(b - a for a, b in cutlib.keep_intervals(self["cuts"], dur))
        self.lbl_pos.config(text=f"{short_ts(self['pos'])[:-2]}  /  {short_ts(dur)[:-2]}    kept: {short_ts(kept)[:-2]}"
                                 + (f"    cut starts at {short_ts(self['start'])[:-2]} …" if self["start"] is not None else ""))

    def _make_images(self) -> Dict:
        """The waveform and a filmstrip of 12 frames, made by ffmpeg (on a thread): their files."""
        video, dur, tmp = self.video, self.dur, Path(tempfile.mkdtemp(prefix="condense_trim_"))
        out = {"tmp": tmp}
        try:
            wave = tmp / "wave.png"
            if self.info["audio"]:
                ff.run(ff.ffmpeg("-i", video, "-filter_complex",
                                 f"aformat=channel_layouts=mono,showwavespic=s={STRIP_W}x{WAVE_H}:colors=0x5b8def",
                                 "-frames:v", "1", wave), timeout=300)
            strip = tmp / "strip.png"
            if self.info["video"]:
                n = 12
                ff.run(ff.ffmpeg("-i", video, "-vf", f"fps={n}/{max(dur, 1):.3f},{ff.fit_pad(STRIP_W // n, STRIP_H)},"
                                 f"tile={n}x1", "-frames:v", "1", strip), timeout=300)
            out.update(wave=wave if wave.exists() else None, strip=strip if strip.exists() else None)
        except Exception as exc:  # noqa: BLE001  (the window works without them)
            log.warning("The trim window's waveform and frames: %s", exc, exc_info=True)
        return out

    def _images_ready(self, out: Dict):
        try:
            if self.win.winfo_exists():
                for key in ("strip", "wave"):
                    if out.get(key):
                        self["imgs"][key] = tk.PhotoImage(file=str(out[key]))
                self.redraw()
        except tk.TclError:  # (closed meanwhile, or an image Tk can't read: the window works without it)
            pass
        finally:
            shutil.rmtree(out["tmp"], ignore_errors=True)

    def show_still(self):
        if not self.info["video"]:
            return
        video, pos = self.video, self["pos"]

        def ready(data):
            try:
                if data and self.win.winfo_exists():
                    self["imgs"]["still"] = tk.PhotoImage(data=data, format="ppm")
                    self.still.configure(image=self["imgs"]["still"])
            except tk.TclError:
                pass
        self.app._background(lambda: ff.frame(video, pos, ff.fit_pad(320, 180), "ppm", timeout=20), ready,
                             what="The trim window's picture")

    # ----- moving, playing, marking -----
    def set_pos(self, t: float):
        self["pos"] = max(0.0, min(self.dur, t))
        self.redraw()
        self.show_still()

    def click(self, event):
        self.set_pos(event.x / STRIP_W * self.dur)

    def play5(self):
        self.stop_play()
        cmd = ["ffplay", "-hide_banner", "-loglevel", "error", "-autoexit", "-ss", f"{self['pos']:.2f}", "-t", "5"]
        cmd += (["-x", "480", "-y", "270", "-window_title", "Condense preview"] if self.info["video"] else ["-nodisp"])
        try:
            errf = tempfile.TemporaryFile()
            proc = self["proc"] = subprocess.Popen(cmd + [str(self.video)], stdout=subprocess.DEVNULL, stderr=errf)
        except OSError:
            self.app.lbl_status.config(text="ffplay not found: install ffmpeg (with ffplay) to listen here.")
            return

        def check():
            if proc.poll() is None:
                later(self.win, 500, check)
            elif proc.returncode not in (0, -9, -15):
                self.app.lbl_status.config(text=f"⚠ The preview could not be played: "
                                                f"{last_error_line(errf, f'ffplay ended with code {proc.returncode}')}")
        later(self.win, 500, check)

    def stop_play(self):
        if self["proc"] is not None and self["proc"].poll() is None:
            self["proc"].terminate()
        self["proc"] = None

    def mark_start(self):
        self["start"] = self["pos"]
        self.redraw()

    def mark_end(self):
        if self["start"] is None:
            self.app.lbl_status.config(text="Set where the cut starts first (I).")
            return
        a, b = sorted((self["start"], self["pos"]))
        if b - a >= 0.2:
            self["cuts"] = cutlib.normalize(self["cuts"] + [(a, b)])
        self["start"] = None
        self.redraw()

    def remove_selected(self):
        sel = self.lst.curselection()
        if sel:
            cuts = list(self["cuts"])
            del cuts[sel[0]]
            self["cuts"] = cuts
            self.redraw()

    # ----- saving -----
    def _finish(self):
        self.win.destroy()
        if self.on_saved:
            self.on_saved()

    def save(self):
        app, video, win = self.app, self.video, self.win
        self.stop_play()
        target = video.parent / f"{video.stem}-proj.llc"
        existing = LosslessCutHelper.find_llc_for_video(video)
        ours = existing is not None and existing.read_text(encoding="utf-8", errors="ignore").startswith(cutlib.LLC_MARKER)
        if not self["cuts"]:
            if existing is not None and ours:
                existing.unlink()
                app._append_log(f"Removed the trim of {video.name}.", "INFO")
            elif existing is not None:
                app._inform("Trim", f"{existing.name} was made in LosslessCut; Condense leaves it as it is. "
                                    "Delete it yourself to transcribe the whole video.", parent=win)
                return
            self._finish()
            return
        if existing is not None and not ours and not app._confirm(
                "Trim", f"{existing.name} (made in LosslessCut) will be replaced by these cuts. Continue?", parent=win,
                danger=True):
            return
        if existing is not None and existing != target:
            existing.unlink()
        target.write_text(cutlib.llc_text(video.name, cutlib.keep_intervals(self["cuts"], self.dur)), encoding="utf-8")
        app._append_log(f"Trim saved for {video.name}: {cutlib.describe(self['cuts'])} left out before transcribing "
                        f"({target.name}).", "INFO")
        self._finish()

    def close(self):
        self.stop_play()
        self.win.destroy()
