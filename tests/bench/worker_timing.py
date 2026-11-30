"""How long a translation takes with and without the kept Whisper (asr/worker.py), on real Whisper.

    python tests/bench/worker_timing.py <16 kHz wav> [model] [backend]

Runs the same translation twice, each in a Python of its own (as before), then twice through one worker; prints the
four times. Needs the Whisper Python (mlx-whisper on a Mac). Downloads the model on first use.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from condense.asr.runner import runner_command  # noqa: E402
from condense.asr.worker import WhisperWorker  # noqa: E402

wav = sys.argv[1]
model = sys.argv[2] if len(sys.argv) > 2 else "large-v3"
backend = sys.argv[3] if len(sys.argv) > 3 else "MLX (Apple Silicon GPU)"
tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, PIPELINE_TASK="translate", PIPELINE_MODE="full", PYTHONUNBUFFERED="1")


def argv(n):
    return [wav, wav, model, "de", str(tmp / f"out{n}.json"), "Disabled", "0", backend]


def text(n):
    return " ".join(s["text"].strip() for s in json.loads((tmp / f"out{n}.json").read_text())["segments"])


times = []
for n in (1, 2):
    t = time.monotonic()
    subprocess.run([*runner_command(sys.executable, tmp), *argv(n)], env=env, check=True, capture_output=True)
    times.append(("own Python", n, time.monotonic() - t))
    print(f"own Python, run {n}: {times[-1][2]:.1f} s — {text(n)[:80]}", flush=True)
w = WhisperWorker(sys.executable, idle_s=0)
for n in (3, 4):
    t = time.monotonic()
    rc = w.run(argv(n), env, lambda line: None)
    assert rc == 0, rc
    times.append(("kept loaded", n, time.monotonic() - t))
    print(f"kept loaded, run {n - 2}: {times[-1][2]:.1f} s — {text(n)[:80]}", flush=True)
w.stop(now=True)
print(f"\nTranslating {Path(wav).name} with {model}:")
print(f"  before (each re-run loads the model): {times[0][2]:.1f} s, then {times[1][2]:.1f} s")
print(f"  kept loaded:                          {times[2][2]:.1f} s (loads it), then {times[3][2]:.1f} s")
print(f"  a following translation is {times[1][2] / max(0.01, times[3][2]):.1f}× as fast")
