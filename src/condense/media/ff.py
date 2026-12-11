"""One place that builds and runs ffmpeg and ffprobe.

Every command gets the same flags (no banner, never reads the keyboard, only errors on stderr unless asked), every run
the same handling: no exception escapes for a missing tool, a timeout or a crash — the result says what went wrong,
with ffmpeg's last error line. The few things done in many places live here once:

- ``frame()``: one video frame as JPEG, PNG or PPM bytes — fitted into a box, letterboxed, or a fixed height;
- ``probe()`` / ``duration()``: ffprobe's answer as a dict;
- ``has_filter()`` / ``has_encoder()``: what this ffmpeg was built with (asked once per run of the app);
- ``run_progress()``: a long run (a trimmed copy, subtitles, a MAXQDA copy) that reports how far it is and stops
  when asked. Its stderr goes to a temporary file, never a pipe nobody reads: a pipe that fills up stops ffmpeg.

The pipeline's own encodes (pipeline/encode.py) read ffmpeg's and HandBrake's statistics lines instead.
"""
import json
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

PathLike = Union[str, Path]


def available(tool: str = "ffmpeg") -> bool:
    """Is ffmpeg (or ffprobe, ffplay) on the PATH? (Not cached: the PATH can change, e.g. after installing it.)"""
    return shutil.which(tool) is not None


def ffmpeg(*args, overwrite: bool = False, quiet: bool = True) -> List[str]:
    """An ffmpeg command: ffmpeg -hide_banner -nostdin [-loglevel error] [-y] args… (each arg made a string)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostdin"]
    if quiet:
        cmd += ["-loglevel", "error"]
    if overwrite:
        cmd.append("-y")
    return cmd + [str(a) for a in args]


def ffprobe(*args) -> List[str]:
    return ["ffprobe", "-v", "error"] + [str(a) for a in args]


@dataclass
class Result:
    ok: bool
    out: Union[bytes, str] = b""
    err: str = ""
    code: Optional[int] = None

    @property
    def error(self) -> str:
        """The last line ffmpeg wrote to stderr (what went wrong), or why it didn't run."""
        return last_line(self.err)


def last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def run(cmd: Sequence[str], timeout: Optional[float] = None, text: bool = False) -> Result:
    """Run it to the end, stdout and stderr captured (no pipe can fill and block). Never raises."""
    try:
        res = subprocess.run(list(cmd), capture_output=True, timeout=timeout, text=text,
                             **({"encoding": "utf-8", "errors": "replace"} if text else {}))
    except FileNotFoundError:
        return Result(False, "" if text else b"", f"{cmd[0]} not found")
    except subprocess.TimeoutExpired:
        return Result(False, "" if text else b"", f"{cmd[0]} took longer than {timeout:.0f} s")
    except OSError as exc:
        return Result(False, "" if text else b"", f"{cmd[0]} could not start: {exc}")
    err = res.stderr if text else (res.stderr or b"").decode("utf-8", "replace")
    return Result(res.returncode == 0, res.stdout, err, res.returncode)


PROGRESS = ["-progress", "pipe:1", "-nostats"]  # (put before the output file)


def run_progress(cmd: Sequence[str], total: float, on_progress: Optional[Callable[[float], None]] = None,
                 stop: Optional[threading.Event] = None, base: float = 0.0, span: float = 1.0,
                 cwd: Optional[str] = None) -> None:
    """Run an ffmpeg command that has PROGRESS in it, calling on_progress(0…1) as it goes (base + span × the share of
    total seconds done). Raises InterruptedError when stop is set, RuntimeError with ffmpeg's last lines when it fails."""
    with tempfile.TemporaryFile() as errf:
        try:
            proc = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL, text=True,
                                    errors="replace", cwd=cwd)
        except OSError as exc:
            raise RuntimeError(f"{cmd[0]} could not start: {exc}") from exc
        try:
            for line in proc.stdout:
                if stop is not None and stop.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise InterruptedError("Cancelled.")
                m = re.match(r"out_time_(?:ms|us)=(\d+)", line.strip())
                if m and on_progress and total > 0:
                    on_progress(min(1.0, base + span * (int(m.group(1)) / 1e6) / total))
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if proc.returncode != 0:
            errf.seek(0)
            lines = [ln.strip() for ln in errf.read().decode("utf-8", "replace").splitlines() if ln.strip()]
            raise RuntimeError(f"{Path(str(cmd[0])).name} failed:\n" + "\n".join(lines[-8:]))


# ----- frames -----
def fit(w: int, h: int) -> str:
    """Scale down to fit in w×h, keeping the shape (even sizes, as encoders need)."""
    return f"scale=w={w}:h={h}:force_original_aspect_ratio=decrease:force_divisible_by=2"


def fit_pad(w: int, h: int) -> str:
    """Exactly w×h: fitted in, the rest black (letterboxed)."""
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"


def height(h: int) -> str:
    return f"scale=-2:{h}"


CODECS = {"jpeg": "mjpeg", "png": "png", "ppm": "ppm"}


def frame_cmd(media: PathLike, t: float, vf: Optional[str] = None, fmt: str = "jpeg",
              quality: Optional[int] = None) -> List[str]:
    """The command for the frame at t seconds (fast seek: -ss before -i), as one image on stdout."""
    args: List = ["-ss", f"{max(0.0, float(t)):.3f}", "-i", media, "-an", "-sn", "-frames:v", "1"]
    if vf:
        args += ["-vf", vf]
    if fmt == "jpeg" and quality is not None:
        args += ["-q:v", quality]
    return ffmpeg(*args, "-f", "image2pipe", "-vcodec", CODECS[fmt], "-")


def frame(media: PathLike, t: float, vf: Optional[str] = None, fmt: str = "jpeg", quality: Optional[int] = None,
          timeout: float = 30) -> Optional[bytes]:
    """The frame at t seconds as image bytes, or None (no ffmpeg, no such file, past the end, too slow)."""
    if not available():
        return None
    res = run(frame_cmd(media, t, vf, fmt, quality), timeout=timeout)
    return res.out or None


# ----- probing -----
def probe(path: PathLike, entries: str, select: Optional[str] = None, timeout: float = 30,
          extra: Sequence[str] = ()) -> Dict:
    """ffprobe -show_entries entries (e.g. "format=duration:stream=width,height") as a dict: {"format": {...},
    "streams": [...], "packets": [...]}; {} when it can't be read."""
    if not available("ffprobe"):
        return {}
    args: List = (["-select_streams", select] if select else []) + list(extra)
    res = run(ffprobe(*args, "-show_entries", entries, "-of", "json", path), timeout=timeout, text=True)
    if not res.ok:
        return {}
    try:
        return json.loads(res.out or "{}")
    except ValueError:
        return {}


def number(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def duration(path: PathLike, timeout: float = 30) -> Optional[float]:
    return number(probe(path, "format=duration", timeout=timeout).get("format", {}).get("duration"))


def video_size(path: PathLike, timeout: float = 30) -> Optional[Tuple[int, int]]:
    streams = probe(path, "stream=width,height", select="v:0", timeout=timeout).get("streams") or []
    if not streams or not streams[0].get("width"):
        return None
    return int(streams[0]["width"]), int(streams[0]["height"])


# ----- what this ffmpeg can do -----
_LISTS: Dict[Tuple[str, str], str] = {}


def _list(kind: str) -> str:
    """ffmpeg -filters / -encoders, once per run (per ffmpeg found)."""
    key = (kind, shutil.which("ffmpeg") or "")
    if key not in _LISTS:
        res = run(["ffmpeg", "-hide_banner", f"-{kind}"], timeout=15, text=True) if key[1] else Result(False, "")
        if not res.ok:
            return ""  # (not kept: it may work next time)
        _LISTS[key] = res.out or ""
    return _LISTS[key]


def _listed(kind: str, name: str) -> bool:
    return any(len(parts) > 1 and parts[1] == name for parts in (ln.split() for ln in _list(kind).splitlines()))


def has_filter(name: str) -> bool:
    return _listed("filters", name)


def has_encoder(name: str) -> bool:
    return _listed("encoders", name)
