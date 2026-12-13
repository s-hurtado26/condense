"""The refactor's baseline: the few numbers each refactor PR is measured against, on the real Tk, in one table.

Measured here:
- start-up: importing the app, and from launch to the first drawn window (each in a fresh Python, the median of 3);
  which large libraries are loaded at start-up (they could wait until they are first needed);
- the main window's redraw: a word in the status line changed, and the window one pixel wider (the median of 20).
  On the Mac each costs far more than on Linux — that is the "Mac redraw" the plan looks into.

Collected from the other timing scripts when they ran first (their JSON files, if found):
- perf_long.py (a 5-hour session): opening it, Edit ↔ Code, a speaker change, scrolling, playing while coding;
- playback_timing.py: playing in the column, with and without subtitles.

Prints a Markdown table (also appended to $GITHUB_STEP_SUMMARY in CI) and writes baseline.json.

    PERF_JSON=/tmp/a/perf.json PLAYBACK_JSON=/tmp/b/playback.json python tests/realtk/baseline.py  (Linux: xvfb-run)
"""
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="baseline_"))
WORK.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HOME", str(WORK / "home"))
Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)

LARGE = ("openpyxl", "PIL", "numpy", "torch", "mlx", "faster_whisper", "pyannote", "lxml", "docx", "matplotlib")

STARTUP = r"""
import sys, time, json
t0 = time.perf_counter()
from tkinter import messagebox
from condense import updates
import condense.gui.app as appmod
t_import = time.perf_counter() - t0
updates.due = lambda settings: False
app = appmod.CondenseApp()
app.geometry("1440x900+0+0")
app.update_idletasks(); app.update()
t_window = time.perf_counter() - t0
large = sorted({m.split(".")[0] for m in sys.modules} & set(%r))
print(json.dumps({"import": t_import, "window": t_window, "modules": len(sys.modules), "large": large}))
app.destroy()
""" % (LARGE,)


def startup(runs: int = 3) -> dict:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(HERE.parent.parent / "src"), os.environ.get("PYTHONPATH", "")]))
    got = []
    for _ in range(runs):
        out = subprocess.run([sys.executable, "-c", STARTUP], capture_output=True, text=True, env=env, timeout=180)
        line = next((ln for ln in reversed(out.stdout.splitlines()) if ln.startswith("{")), None)
        if line is None:
            raise SystemExit(f"start-up failed:\n{out.stdout}\n{out.stderr}")
        got.append(json.loads(line))
    return {"import": statistics.median(g["import"] for g in got), "window": statistics.median(g["window"] for g in got),
            "modules": got[-1]["modules"], "large": got[-1]["large"]}


def redraws(n: int = 20) -> dict:
    sys.path.insert(0, str(HERE))
    from tkinter import messagebox

    import demo_data
    from condense import updates
    from condense.core.transcript import TranscriptDocument as TD
    from condense.gui.app import CondenseApp

    updates.due = lambda settings: False
    for name in ("showinfo", "showwarning", "showerror"):
        setattr(messagebox, name, lambda *a, **k: None)
    _study, _video, docs = demo_data.build(WORK / "demo")
    app = CondenseApp()
    app.geometry("1440x900+0+0")
    settle(app, 1.0)
    app.editor.render_doc(TD.load(docs[0].path))
    settle(app, 0.8)

    def median_of(change) -> float:
        times = []
        for k in range(n):
            change(k)
            t = time.perf_counter()
            app.update_idletasks()
            app.update()
            times.append(time.perf_counter() - t)
            settle(app, 0.05)
        return statistics.median(times)

    out = {"status": median_of(lambda k: app.lbl_status.config(text=f"Baseline {k}")),
           "resize": median_of(lambda k: app.geometry(f"{1440 + (k % 2)}x900")),
           "tk": f"{app.tk.call('info', 'patchlevel')} {app.tk.call('tk', 'windowingsystem')}"}
    app.destroy()
    return out


def settle(app, seconds: float):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        app.update()
        time.sleep(0.01)


def read_json(var: str) -> dict:
    path = os.environ.get(var)
    if not path or not Path(path).exists():
        return {}
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# (label in the table, the key in perf_long.py's perf.json)
PERF_ROWS = (("Open a 5-hour session", "open the session (Transcript tab)"),
             ("Switch to Code mode (first time)", "switch to Code mode (first time)"),
             ("Code → Edit", "Code → Edit (⌘E)"),
             ("Edit → Code again", "Edit → Code again"),
             ("A speaker for the open segment", "a speaker for the open segment (⌃2)"),
             ("Scroll the transcript (wheel ×40)", "scroll the transcript (wheel ×40)"),
             ("Code selected words", "code selected words (↩)"),
             ("Undo", "undo (⌘Z)"),
             ("Playing beside the transcript: lag p95", "playing, video in the tab — lag p95"))
PLAYBACK_ROWS = (("Playing in the column: frames in 4 s", "column: one video", "frames"),
                 ("  busy drawing", "column: one video", "busy_pct"),
                 ("  with subtitles: frames", "column: one video, subtitles", "frames"),
                 ("  with the iPad small below: frames", "column: + the iPad small below", "frames"))


def main():
    rows = []
    st = startup()
    rows += [("Start-up: import", st["import"] * 1000, "ms"), ("Start-up: to the first drawn window", st["window"] * 1000, "ms"),
             ("Start-up: modules loaded", st["modules"], ""),
             ("Start-up: large libraries loaded", ", ".join(st["large"]) or "none", "")]
    rd = redraws()
    rows += [("Redraw: a word in the status line", rd["status"] * 1000, "ms"),
             ("Redraw: the window 1 px wider", rd["resize"] * 1000, "ms")]
    perf = read_json("PERF_JSON")
    for label, key in PERF_ROWS:
        if key in perf:
            rows.append((label, perf[key] * 1000, "ms"))
    play = read_json("PLAYBACK_JSON")
    for label, variant, key in PLAYBACK_ROWS:
        if key in play.get(variant, {}):
            rows.append((label, play[variant][key], "%" if key == "busy_pct" else ""))
    head = f"### Baseline — {platform.system()} {platform.machine()}, Python {platform.python_version()}, Tk {rd['tk']}"
    lines = [head, "", "| | |", "|---|---:|"]
    for label, value, unit in rows:
        if isinstance(value, (int, float)):
            shown = f"{value:.1f} {unit}".strip() if unit == "ms" and value < 10 else f"{value:.0f} {unit}".strip()
        else:
            shown = str(value)
        lines.append(f"| {label} | {shown} |")
    table = "\n".join(lines)
    print(table, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(table + "\n\n")
    (WORK / "baseline.json").write_text(json.dumps({label: value for label, value, _u in rows}, indent=1, ensure_ascii=False),
                                        encoding="utf-8")
    print(f"BASELINE DONE ({WORK / 'baseline.json'})", flush=True)


if __name__ == "__main__":
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("CONDENSE_PERF_TIMEOUT", "300")), exit=True)
    main()
