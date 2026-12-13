"""How the window keeps up with resizing, folding and menus in a big study (on the real Tk): a study with 5 days × 6
groups, each with a session and 6 interviews (210 recordings, a third transcribed), and a long session open. Prints a
table of times (until the window has drawn everything) and how late a 20 ms timer fires while the window is dragged
wider and narrower — what feels like lag. All data is invented.

Run: PYTHONPATH=src:tests/realtk python tests/realtk/perf_ui.py   (Linux: under xvfb-run)
"""
import faulthandler
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tkinter as tk
from tkinter import messagebox

WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="perf_ui_"))
os.environ.setdefault("HOME", str(WORK / "home"))
Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)

from condense import updates  # noqa: E402
from condense.core import project as proj  # noqa: E402
from condense.core.transcript import TranscriptDocument as TD  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from perf_long import make_session  # noqa: E402

updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True
results = []


def pump(app, seconds=0.0):
    end = time.perf_counter() + seconds
    app.update()
    while time.perf_counter() < end:
        app.update()
        time.sleep(0.005)


def timed(app, label, fn, repeat=1):
    times = []
    for k in range(repeat):
        t0 = time.perf_counter()
        fn(k)
        app.update_idletasks()
        app.update()
        times.append(time.perf_counter() - t0)
    v = statistics.median(times)
    results.append((label, v))
    print(f"  {label:<60} {v * 1000:8.1f} ms" + (f"  (worst {max(times) * 1000:.0f})" if repeat > 1 else ""), flush=True)


def profile(app, label, fn, repeat=3, top=18):
    """Where the time goes (Python side; Tk's own work shows under the tkinter call that started it)."""
    import cProfile
    import io
    import pstats
    pr = cProfile.Profile()
    pr.enable()
    for k in range(repeat):
        fn(k)
        app.update_idletasks()
        app.update()
    pr.disable()
    out = io.StringIO()
    pstats.Stats(pr, stream=out).sort_stats("cumulative").print_stats(top)
    print(f"--- profile: {label}", flush=True)
    for line in out.getvalue().splitlines():
        if "condense" in line or "tkinter" in line or "ncalls" in line:
            print("   " + line.strip()[:150], flush=True)


def lag_while(app, label, step, seconds=3.0):
    """step(k) runs every 15 ms (a drag); a 20 ms timer measures how late the window answers."""
    lags, st = [], {"t": None, "k": 0, "stop": False}

    def tick():
        now = time.perf_counter()
        if st["t"] is not None:
            lags.append(now - st["t"] - 0.02)
        st["t"] = now
        if not st["stop"]:
            app.after(20, tick)

    end = time.perf_counter() + seconds

    def drag():
        if st["stop"] or time.perf_counter() > end:  # (a slow window must not keep the drag going for ever)
            st["stop"] = True
            return
        step(st["k"])
        st["k"] += 1
        app.after(15, drag)

    app.after(20, tick)
    app.after(15, drag)
    while not st["stop"] and time.perf_counter() < end + 5:
        app.update()
        time.sleep(0.005)
    st["stop"] = True
    pump(app, 0.2)
    lags.sort()
    p95 = lags[int(len(lags) * 0.95)] if lags else 0.0
    results.append((label + " — lag p95", p95))
    print(f"  {label:<60} lag p95 {p95 * 1000:6.0f} ms · worst {lags[-1] * 1000 if lags else 0:6.0f} ms · {st['k']} steps", flush=True)


def make_study(study: Path):
    clip = WORK / "clip.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=3",
                    "-f", "lavfi", "-i", "sine=f=300:d=3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest",
                    str(clip)], check=True)
    n = 0
    for d in range(1, 6):
        for g in range(1, 7):
            base = study / f"Day {d} 2026-03-{10 + d:02d}" / f"Group {g}"
            for sub, names in (("Session Recordings", [f"G{g}D{d}_session.mp4"]),
                               ("Interviews", [f"G{g}D{d}_I{i}.mp4" for i in range(1, 7)])):
                folder = base / sub
                folder.mkdir(parents=True, exist_ok=True)
                for name in names:
                    target = folder / name
                    try:
                        os.link(clip, target)
                    except OSError:
                        shutil.copy(clip, target)
                    if n % 3 == 0:  # a third transcribed (a small transcript next to it)
                        out = folder / target.stem
                        out.mkdir(exist_ok=True)
                        segs = [{"start": 0.0, "end": 2.0, "text": " hello there", "speaker": "Robin",
                                 "words": [{"word": " hello", "start": 0.0, "end": 0.8, "probability": 0.9},
                                           {"word": " there", "start": 1.0, "end": 1.8, "probability": 0.9}]}]
                        TD.create(out, target.stem, {"segments": segs}, "large-v3-turbo", {}, {}, {"playback": str(target)},
                                  {"inputs": [str(target)]}).save()
                    n += 1
    return n


def step_note(text):
    print(f"  · {text}", flush=True)


def main():
    faulthandler.dump_traceback_later(180, repeat=True)  # where it is, if something hangs (printed every 3 min)
    study = WORK / "Study"
    study.mkdir(parents=True)
    proj.create_project(study)
    t0 = time.perf_counter()
    n = make_study(study)
    sess_dir = study / "Day 1 2026-03-11" / "Group 1" / "Session Recordings" / "long"
    sess_dir.mkdir(parents=True)
    doc = make_session(sess_dir, hours=2.0)
    print(f"study: {n} recordings, a 2-hour session open (made in {time.perf_counter() - t0:.1f} s)", flush=True)

    step_note("starting the app")
    app = CondenseApp()
    app.geometry("1500x950+20+20")
    pump(app, 1.0)
    step_note("opening the session")
    app.editor.render_doc(TD.load(doc.path))
    pump(app, 1.0)
    step_note("opening the project")
    app._set_project(study, announce=False)
    app.left_tabs.select(app.tab_project)
    pump(app, 0.5)
    step_note("timing")
    timed(app, "project panel: build all cards", lambda k: app.project_panel.refresh(background=False))
    rows = len(app.project_panel.__dict__.get("items", {}))
    print(f"  ({rows} rows in the project panel)", flush=True)
    pump(app, 2.0)  # lengths measured in the background

    widths = (1300, 1500)
    timed(app, "window: resize (wider / narrower)", lambda k: app.geometry(f"{widths[k % 2]}x950"), repeat=8)
    timed(app, "side panel: move the divider", lambda k: app.paned.sash_place(0, 420 + (k % 2) * 120, 0), repeat=8)
    heads = [k for k in app.project_panel.__dict__.get("bodies", {})][:1]
    if heads:
        timed(app, "project: fold / unfold a day", lambda k: app.project_panel.toggle_fold(heads[0]), repeat=8)
    timed(app, "project: switch by group / by day", lambda k: app.project_panel.set_arrange((k + 1) % 2), repeat=4)
    if str(app.tk.call("tk", "windowingsystem")) != "aqua":
        btn = next((w for w in app.editor.tx_bar._items if getattr(w, "menu", None) is not None), None)
        if btn is not None:
            def menu(k):
                btn.menu.tk_popup(400, 300)
                app.update()
                btn.menu.unpost()
            timed(app, "a pop-up menu: open and close", menu, repeat=6)
    timed(app, "transcript: Code mode / Edit mode", lambda k: app._set_tx_mode("code" if k % 2 == 0 else "edit"), repeat=4)
    app._set_tx_mode("edit")
    pump(app, 0.3)
    profile(app, "window resize", lambda k: app.geometry(f"{widths[k % 2]}x950"), repeat=4, top=40)
    profile(app, "Code mode / Edit mode", lambda k: app._set_tx_mode("code" if k % 2 == 0 else "edit"), repeat=2, top=40)
    app._set_tx_mode("edit")
    pump(app, 0.3)
    lag_while(app, "dragging the window wider and narrower", lambda k: app.geometry(f"{1200 + (k % 20) * 15}x950"))
    lag_while(app, "dragging the side panel's divider", lambda k: app.paned.sash_place(0, 380 + (k % 20) * 10, 0))
    app.left_tabs.select(app.tab_tasks)
    pump(app, 0.3)
    lag_while(app, "dragging the window (Tasks shown)", lambda k: app.geometry(f"{1200 + (k % 20) * 15}x950"))
    app.notebook.select(app.tab_settings)  # the transcript out of view: what the rest of the window costs
    pump(app, 0.3)
    lag_while(app, "dragging the window (Settings shown, no transcript)", lambda k: app.geometry(f"{1200 + (k % 20) * 15}x950"))
    app._on_close()
    print("PERF UI DONE")


if __name__ == "__main__":
    main()
