"""One video's frames, for the big picture and for each small video beside it or in the grid: a stream while playing
(paced by a small queue) and single frames while paused (one at a time; only the newest request waits). Frames are
PPM (w, h, bytes), read on threads; poll() hands the one due on the Tk thread. The big picture's decoder is sharper
(lanczos) and keeps a few more frames ahead; the small ones play at a lower rate and size.
"""
import io
import queue
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import List, Optional, Tuple

from condense.core.util import end_process, last_error_line, read_ppm_frame
from condense.gui.widgets import IS_MAC
from condense.media import ff

Frame = Tuple[int, int, bytes]


def ffmpeg_cmd(media: Path, vpos: float, size: Tuple[int, int], fps: Optional[int], duration: Optional[float] = None,
               sharp: bool = False) -> List[str]:
    """fps None: one frame. sharp: lanczos (the big picture); else bilinear (small tiles: cheaper)."""
    cmd = ff.ffmpeg(*(["-hwaccel", "videotoolbox"] if IS_MAC else []))
    cmd += ["-ss", f"{max(0.0, vpos):.3f}", "-i", str(media), "-an", "-sn"]
    if duration is not None and fps is not None:
        cmd += ["-t", f"{max(0.05, duration):.3f}"]
    w, h = size
    scale = f"scale=w={w}:h={h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags={'lanczos' if sharp else 'bilinear'}"
    vf = scale if fps is None else f"fps={fps},{scale}"
    return cmd + ["-vf", vf] + (["-frames:v", "1"] if fps is None else []) + ["-f", "image2pipe", "-vcodec", "ppm", "-"]


class Decoder:
    def __init__(self, fps: int = 8, qsize: int = 4, sharp: bool = False):
        self.fps = fps
        self.qsize = qsize
        self.sharp = sharp
        self.gen = 0
        self.proc: Optional[subprocess.Popen] = None
        self.q: "queue.Queue" = queue.Queue(maxsize=qsize)
        self.next = None
        self.seg_end: Optional[float] = None  # transcript time where the video's piece ends: start again there
        self.still_q: "queue.Queue" = queue.Queue()
        self.still_req = 0
        self.still_busy = False
        self.still_pending = None
        self.error = ""        # the stream gave no picture at all: why
        self.still_error = ""  # a single frame couldn't be had: why

    # ----- playing -----
    def start(self, media: Path, vpos: float, pos: float, size: Tuple[int, int], duration: Optional[float] = None):
        self.stop()
        self.gen += 1
        gen = self.gen
        self.q = q = queue.Queue(maxsize=self.qsize)
        errf = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(ffmpeg_cmd(media, vpos, size, self.fps, duration, self.sharp), stdout=subprocess.PIPE,
                                    stderr=errf)
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            errf.close()
            return
        self.proc = proc
        fps = self.fps

        def reader():
            i = frames = 0
            try:
                while self.gen == gen:
                    frame = read_ppm_frame(proc.stdout)
                    if frame is None:
                        break
                    item = (gen, pos + i / fps, frame)
                    i += 1
                    frames += 1
                    while self.gen == gen:
                        try:
                            q.put(item, timeout=0.2)
                            break
                        except queue.Full:
                            continue
            except (OSError, ValueError):
                pass
            finally:
                end_process(proc)
                if not frames and self.gen == gen and proc.returncode not in (0, None, -9, -15):
                    self.error = last_error_line(errf, f"ffmpeg ended with code {proc.returncode}")
                errf.close()

        threading.Thread(target=reader, daemon=True).start()

    def stop(self):
        self.gen += 1
        if self.proc is not None:
            end_process(self.proc)
        self.proc = None
        self.next = None
        self.seg_end = None

    # ----- paused: one frame -----
    def still(self, media: Path, vpos: float, pos: float, size: Tuple[int, int]):
        self.still_req += 1
        cmd = ffmpeg_cmd(media, vpos, size, None, sharp=self.sharp)
        job = (self.still_req, pos, cmd)
        if self.still_busy:
            self.still_pending = job
            return
        self._grab(*job)

    def _grab(self, req: int, pos: float, cmd: List[str]):
        self.still_busy = True

        def grab():
            err = ""
            frame = None
            try:
                res = subprocess.run(cmd, capture_output=True, timeout=20)
                frame = read_ppm_frame(io.BytesIO(res.stdout))
                if frame is None:
                    lines = [ln for ln in res.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
                    err = lines[-1].strip() if lines else f"ffmpeg ended with code {res.returncode}"
            except Exception as exc:  # noqa: BLE001
                err = str(exc) or type(exc).__name__
            self.still_q.put((req, pos, frame, err))

        threading.Thread(target=grab, daemon=True).start()

    def cancel_still(self):
        self.still_req += 1
        self.still_pending = None

    # ----- on the Tk thread -----
    def poll(self, now: float, playing: bool) -> Optional[Tuple[float, Frame]]:
        """The frame to show now (the latest one due while playing; a still that came), or None."""
        shown = None
        if self.proc is not None and playing:
            while True:
                item = self.next
                self.next = None
                if item is None:
                    try:
                        item = self.q.get_nowait()
                    except queue.Empty:
                        break
                if item[0] != self.gen:
                    continue
                if item[1] <= now + 0.05:
                    shown = (item[1], item[2])
                else:
                    self.next = item
                    break
        while True:
            try:
                req, pos, frame, err = self.still_q.get_nowait()
            except queue.Empty:
                break
            self.still_busy = False
            if frame is not None and req == self.still_req and not (playing and self.proc is not None):
                shown = (pos, frame)
            elif frame is None and err and req == self.still_req:
                self.still_error = err
        if self.still_pending is not None and not self.still_busy:
            job, self.still_pending = self.still_pending, None
            if job[0] == self.still_req:
                self._grab(*job)
        return shown
