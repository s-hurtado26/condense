"""Which areas the first layout spends its time on (informational; run on every CI platform).

The app is made as usual; then, before the first layout, one area's widgets are removed, and the first layout
(update_idletasks) and draw (update) are timed. What an area's removal saves is what it costs. Each variant in a
fresh Python, the best of 3. On the Mac with Tk 9.1 the first layout took ~1 s, against ~70 ms with Tk 8.6.

Run: PYTHONPATH=src:tests/realtk python tests/realtk/startup_layout.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="condense_layout_"))
(WORK / "home").mkdir(parents=True, exist_ok=True)

ONE = r"""
import sys, time, json
from condense import updates
import condense.gui.app as appmod
updates.due = lambda settings: False
appmod.CondenseApp._probe_system = lambda self: None   # (its thread would compete with the layout)
app = appmod.CondenseApp()
app.geometry("1440x900+0+0")
variant = sys.argv[1]

def count(w):
    return 1 + sum(count(c) for c in w.winfo_children())

def clear(w):
    for c in list(w.winfo_children()):
        c.destroy()

names = {"settings tab": "tab_settings", "tasks tab": "tab_tasks", "project tab": "tab_project",
         "console tab": "tab_console"}
before = count(app)
if variant in names and hasattr(app, names[variant]):
    clear(getattr(app, names[variant]))
elif variant == "code mode":
    clear(app.code_mode.split)
elif variant == "video":
    clear(app.video.frame)
elif variant == "timeline":
    clear(app.timeline.canvas.master)
elif variant == "edit toolbar":
    clear(app.editor.tx_bar)
elif variant == "menu bar":
    app.config(menu="")
removed = before - count(app)
t = time.perf_counter(); app.update_idletasks(); idle = time.perf_counter() - t
t = time.perf_counter(); app.update(); draw = time.perf_counter() - t
print(json.dumps({"idle": idle, "draw": draw, "removed": removed, "widgets": before}))
app.destroy()
"""

VARIANTS = ["as it is", "settings tab", "tasks tab", "project tab", "console tab", "code mode", "video", "timeline",
            "edit toolbar", "menu bar"]


def run(variant: str) -> dict:
    env = dict(os.environ, HOME=str(WORK / "home"), PYTHONUTF8="1")
    best = None
    for _ in range(3):
        out = subprocess.run([sys.executable, "-c", ONE, variant], capture_output=True, text=True, env=env, timeout=300)
        line = next((ln for ln in reversed(out.stdout.splitlines()) if ln.startswith("{")), None)
        if line is None:
            return {"error": (out.stderr.strip().splitlines() or ["?"])[-1]}
        r = json.loads(line)
        if best is None or r["idle"] + r["draw"] < best["idle"] + best["draw"]:
            best = r
    return best


def main():
    import platform
    import tkinter
    print(f"The first layout, area by area — {platform.system()} {platform.machine()}, Tk {tkinter.TkVersion}", flush=True)
    base = None
    for v in VARIANTS:
        r = run(v)
        if "error" in r:
            print(f"    {v:14} failed: {r['error']}", flush=True)
            continue
        if base is None:
            base = r
            print(f"    {v:14} layout {r['idle'] * 1000:6.0f} ms   draw {r['draw'] * 1000:6.0f} ms   "
                  f"({r['widgets']} widgets)", flush=True)
            continue
        saved = (base["idle"] + base["draw"]) - (r["idle"] + r["draw"])
        print(f"    {'without ' + v:24} layout {r['idle'] * 1000:6.0f} ms   draw {r['draw'] * 1000:6.0f} ms   "
              f"saves {saved * 1000:6.0f} ms   ({r['removed']} widgets removed)", flush=True)
    print("STARTUP LAYOUT DONE")


if __name__ == "__main__":
    main()
