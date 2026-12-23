"""A Whisper that stays loaded between re-runs (re-transcribe, translate, speaker detection on a stretch).

Each re-run used to start a new Python that loaded the model — large-v3 (~3 GB) for every translation — and quit. The
worker is one Python that runs WHISPER_RUNNER once per job and keeps what it loaded: mlx-whisper keeps its last model
by itself, and openai-whisper's load_model is cached here (the last model only). So only the first re-run waits for the
model; the following ones start at once.

Protocol: one JSON line per job on stdin, {"argv": [...], "env": {...}}; the runner's output comes back on stdout as it
runs, then a line "@@CONDENSE_JOB_END <exit code>". The worker ends when stdin closes. Condense stops it after a while
without a job (it holds the model's memory), before the task queue runs and when it quits; if it dies or hangs, the
re-run falls back to a Python of its own.
"""
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

END = "@@CONDENSE_JOB_END"
JOB_ENV_PREFIXES = ("PIPELINE_",)

_WORKER_TEMPLATE = r'''
import json, os, sys, traceback
RUNNER = __RUNNER__
CODE = compile(RUNNER, "<condense-whisper>", "exec")
_models = {}

def _cache_torch_models():
    """openai-whisper: keep the last model loaded (load_model is called by every job)."""
    w = sys.modules.get("whisper")
    if w is None or getattr(w, "_condense_cached", False):
        return
    original = w.load_model
    def load_model(name, device=None, **kw):
        key = ("whisper", name, str(device))
        if key not in _models:
            _models.clear()  # one model at a time
            _models[key] = original(name, device=device, **kw)
        return _models[key]
    w.load_model = load_model
    w._condense_cached = True

def _cache_faster_whisper_models():
    """faster-whisper: keep the last WhisperModel loaded across re-runs."""
    fw = sys.modules.get("faster_whisper")
    if fw is None or getattr(fw, "_condense_cached", False):
        return
    original = fw.WhisperModel
    def WhisperModel(model_size_or_path, device="auto", compute_type="default", **kw):
        key = ("faster_whisper", str(model_size_or_path), str(device), str(compute_type))
        if key not in _models:
            _models.clear()  # one model at a time
            _models[key] = original(model_size_or_path, device=device, compute_type=compute_type, **kw)
        return _models[key]
    fw.WhisperModel = WhisperModel
    fw._condense_cached = True

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    rc = 0
    try:
        job = json.loads(line)
        for k in [k for k in os.environ if k.startswith("PIPELINE_")]:
            del os.environ[k]
        os.environ.update({str(k): str(v) for k, v in (job.get("env") or {}).items()})
        sys.argv = ["condense-whisper"] + [str(a) for a in job.get("argv") or []]
        backend_arg = str(job.get("argv", [""] * 8)[7]) if len(job.get("argv") or []) > 7 else ""
        if backend_arg.startswith("faster-whisper"):
            try:
                import faster_whisper  # noqa: F401  (so WhisperModel can be cached before the job calls it)
            except Exception:
                try:
                    import whisper  # noqa: F401  (fallback to openai-whisper)
                except Exception:
                    pass
        elif not backend_arg.startswith("MLX"):
            try:
                import whisper  # noqa: F401  (so its load_model can be cached before the job calls it)
            except Exception:
                pass
        _cache_torch_models()
        _cache_faster_whisper_models()
        exec(CODE, {"__name__": "__main__"})
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:
        traceback.print_exc()
        rc = 1
    sys.stderr.flush()
    print(f"@@CONDENSE_JOB_END {rc}", flush=True)
'''


def worker_script() -> str:
    from condense.asr.runner import WHISPER_RUNNER
    return _WORKER_TEMPLATE.replace("__RUNNER__", repr(WHISPER_RUNNER), 1)


class WorkerGone(RuntimeError):
    """The worker died or stopped answering: run the job without it."""


class WhisperWorker:
    """One worker Python (start on demand, stop when idle). run() is called from a background thread."""

    def __init__(self, python: str, idle_s: float = 600.0, on_change: Optional[Callable[[], None]] = None):
        self.python = python
        self.idle_s = float(idle_s)
        self.on_change = on_change
        self.proc: Optional[subprocess.Popen] = None
        self.model: str = ""          # what the last job loaded
        self.jobs = 0
        self.starts = 0
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None
        self._dir: Optional[Path] = None
        self.busy = False
        self._close_after = False

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _start(self) -> None:
        self._dir = Path(tempfile.mkdtemp(prefix="condense_worker_"))
        script = self._dir / "condense_whisper_worker.py"
        script.write_text(worker_script(), encoding="utf-8")
        env = os.environ.copy()
        env.update(PYTORCH_ENABLE_MPS_FALLBACK="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen([self.python, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env,
                                     bufsize=1, **kw)
        self.starts += 1
        self.model = ""

    def run(self, argv: List[str], env: Dict[str, str], on_line: Callable[[str], None]) -> int:
        """Run one job; on_line gets each line of output. Returns the runner's exit code. Raises WorkerGone if the worker
        could not take it (then nothing was done, or it died midway: run it elsewhere)."""
        with self._lock:
            self._cancel_timer()
            self.busy = True
            try:
                if not self.alive:
                    self._start()
                job = {"argv": [str(a) for a in argv],
                       "env": {k: str(v) for k, v in env.items() if k.startswith(JOB_ENV_PREFIXES)}}
                try:
                    self.proc.stdin.write(json.dumps(job) + "\n")
                    self.proc.stdin.flush()
                except (OSError, ValueError) as exc:
                    self._kill()
                    raise WorkerGone(f"the Whisper worker could not take the job ({exc})") from exc
                if self.on_change:
                    self.on_change()
                for line in self.proc.stdout:
                    line = line.rstrip("\r\n")
                    if line.startswith(END):
                        try:
                            rc = int(line.split()[1])
                        except (IndexError, ValueError):
                            rc = 1
                        self.jobs += 1
                        if len(argv) > 2:
                            self.model = str(argv[2])
                        return rc
                    on_line(line)
                self._kill()
                raise WorkerGone("the Whisper worker stopped")
            finally:
                self.busy = False
                if self._close_after:
                    self._close_after = False
                    self.stop()
                else:
                    self._arm_timer()
                if self.on_change:
                    self.on_change()

    # ----- stopping -----
    def _arm_timer(self) -> None:
        if self.alive and self.idle_s > 0:
            self._timer = threading.Timer(self.idle_s, self._idle)
            self._timer.daemon = True
            self._timer.start()

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _idle(self) -> None:
        if not self.busy:
            self.stop()

    def _kill(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        self.model = ""

    def stop(self, now: bool = False) -> None:
        """Let the worker go (it frees the model's memory). A job that is running finishes first, unless now."""
        self._cancel_timer()
        if self.busy and not now:
            self._close_after = True
            return
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.stdin.close()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:  # noqa: BLE001
                    pass
        self.model = ""
        if self._dir is not None:
            import shutil
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
        if self.on_change:
            self.on_change()

    def describe(self) -> str:
        """'Whisper large-v3 loaded' while the worker holds a model, else ''."""
        return f"Whisper {self.model} loaded" if self.alive and self.model else ""
