"""Where start-up goes, part by part (informational; run on every CI platform).

1. Imports: `python -X importtime`, the modules that took longest themselves (and the large libraries loaded).
2. The window: every method of the GUI's classes is timed while the app is made (inclusive time, by caller), and
   printed as a tree under CondenseApp.__init__ — two levels down, the parts over 5 ms.
3. The first draw: update_idletasks() and update() after it, and how long until the window is on screen.

Each in a fresh Python. Run: PYTHONPATH=src:tests/realtk python tests/realtk/startup_parts.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="condense_startup_"))
WORK.mkdir(parents=True, exist_ok=True)
HOME = WORK / "home"
HOME.mkdir(exist_ok=True)

PARTS = r"""
import sys, time, json, collections, functools, importlib, inspect
t0 = time.perf_counter()
from tkinter import messagebox
from condense import updates
import condense.gui.app as appmod
t_import = time.perf_counter() - t0
updates.due = lambda settings: False
how = sys.argv[1] if len(sys.argv) > 1 else "now"
if how == "hidden":  # tried in 0.62.2 and left out: hidden while it is built, shown at once after
    appmod.CondenseApp._real_init = appmod.CondenseApp.__init__
    def _init(self):
        self.withdraw()
        appmod.CondenseApp._real_init(self)
        self.deiconify()
    appmod.CondenseApp.__init__ = _init
if how == "0.62.1":  # and the scroll frame as it was: every change at once, hidden or not
    from condense.gui import widgets as _w
    _w.ScrollFrame._canvas_changed = lambda self, e=None: e is not None and self.canvas.itemconfigure(self._win, width=e.width)
    _w.ScrollFrame._inner_changed = lambda self, e=None: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
    _w.ScrollFrame._shown = lambda self, e=None: None

incl = collections.defaultdict(float)     # (caller, callee) -> inclusive seconds
count = collections.Counter()
stack = ["<start>"]

def timed(name, fn):
    @functools.wraps(fn)
    def wrapper(*a, **k):
        parent = stack[-1]
        stack.append(name)
        t = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            incl[(parent, name)] += time.perf_counter() - t
            count[(parent, name)] += 1
            stack.pop()
    return wrapper

# every function defined in a class of the GUI's modules (methods, static methods; properties are left alone)
for modname, mod in list(sys.modules.items()):
    if not (modname.startswith("condense.gui") and mod):
        continue
    for cname, cls in list(vars(mod).items()):
        if not (inspect.isclass(cls) and cls.__module__ == modname):
            continue
        for k, v in list(vars(cls).items()):
            if k.startswith("__") and k != "__init__":
                continue
            name = f"{cname}.{k}"
            if isinstance(v, staticmethod):
                setattr(cls, k, staticmethod(timed(name, v.__func__)))
            elif inspect.isfunction(v):
                setattr(cls, k, timed(name, v))

t1 = time.perf_counter()
app = appmod.CondenseApp()
t_made = time.perf_counter() - t1
app.geometry("1440x900+0+0")
stack[:] = ["<layout>"]
t2 = time.perf_counter(); app.update_idletasks(); t_idle = time.perf_counter() - t2
stack[:] = ["<draw>"]
t3 = time.perf_counter(); app.update(); t_update = time.perf_counter() - t3
t_total = time.perf_counter() - t0

def widgets(w):
    out = collections.Counter([w.winfo_class()])
    for c in w.winfo_children():
        out.update(widgets(c))
    return out
kinds = widgets(app)

edges = [{"parent": p, "name": n, "ms": round(s * 1000, 1), "calls": count[(p, n)]} for (p, n), s in incl.items()]
print(json.dumps({"import": t_import, "made": t_made, "idle": t_idle, "update": t_update, "total": t_total,
                  "edges": edges, "widgets": sum(kinds.values()), "kinds": kinds.most_common(12)}))
app.destroy()
"""


def run_parts(how: str = "now") -> dict:
    env = dict(os.environ, HOME=str(HOME), PYTHONUTF8="1")
    out = subprocess.run([sys.executable, "-c", PARTS, how], capture_output=True, text=True, env=env, timeout=300)
    line = next((ln for ln in reversed(out.stdout.splitlines()) if ln.startswith("{")), None)
    if line is None:
        raise SystemExit(f"start-up failed:\n{out.stdout[-3000:]}\n{out.stderr[-3000:]}")
    return json.loads(line)


def run_imports(top: int = 18):
    """The modules that took longest to import themselves (`-X importtime`: self and cumulative µs)."""
    env = dict(os.environ, HOME=str(HOME), PYTHONUTF8="1")
    out = subprocess.run([sys.executable, "-X", "importtime", "-c", "import condense.gui.app"],
                         capture_output=True, text=True, env=env, timeout=300)
    rows = []
    for ln in out.stderr.splitlines():
        m = re.match(r"import time:\s+(\d+)\s+\|\s+(\d+)\s+\|(\s*)(\S+)", ln)
        if m:
            rows.append((int(m.group(1)), int(m.group(2)), len(m.group(3)) // 2, m.group(4)))
    total = max((r[1] for r in rows if r[2] == 0 and r[3] == "condense.gui.app"), default=0)
    by_self = sorted(rows, key=lambda r: -r[0])[:top]
    tops = sorted((r for r in rows if r[2] <= 1), key=lambda r: -r[1])[:top]
    return total, by_self, tops


def tree(edges, root: str, depth: int = 3, min_ms: float = 5.0, indent: int = 0):
    kids = sorted((e for e in edges if e["parent"] == root and e["ms"] >= min_ms), key=lambda e: -e["ms"])
    for e in kids:
        calls = f" ×{e['calls']}" if e["calls"] > 1 else ""
        print(f"    {'  ' * indent}{e['ms']:8.1f} ms  {e['name']}{calls}")
        if depth > 1:
            tree(edges, e["name"], depth - 1, min_ms, indent + 1)


def main():
    import platform
    import tkinter
    print(f"Start-up, part by part — {platform.system()} {platform.machine()}, Python {platform.python_version()}, "
          f"Tk {tkinter.TkVersion}", flush=True)
    total, by_self, tops = run_imports()
    print(f"\n[1] imports: condense.gui.app and everything under it took {total / 1000:.0f} ms (-X importtime)")
    print("    the slowest by themselves:")
    for s, c, d, name in by_self:
        print(f"    {s / 1000:8.1f} ms self  {c / 1000:8.1f} ms with what it imports  {name}")
    print("    the largest at the top two levels (with what they import):")
    for s, c, d, name in tops:
        print(f"    {c / 1000:8.1f} ms  {'  ' * d}{name}")
    runs = {"now": [], "hidden": [], "0.62.1": []}
    for _ in range(3):  # alternating, in the same run: the runners vary too much from run to run
        for how in runs:
            runs[how].append(run_parts(how))
    bests = {how: min(rs, key=lambda r: r["total"]) for how, rs in runs.items()}
    best = bests["now"]
    print(f"\n[0] now, against hidden while built (tried, left out) and 0.62.1 (the scroll frame as before); best of 3 each:")
    for name, r in bests.items():
        print(f"    {name:7} making the window {r['made'] * 1000:5.0f} ms · first layout {r['idle'] * 1000:5.0f} ms · "
              f"first draw {r['update'] * 1000:5.0f} ms · on screen after {r['total'] * 1000:5.0f} ms")
    print(f"\n[2] the window (the fastest of 3 runs; timing every method adds a little):")
    print(f"    import {best['import'] * 1000:.0f} ms · making the window {best['made'] * 1000:.0f} ms · "
          f"first layout {best['idle'] * 1000:.0f} ms · first draw {best['update'] * 1000:.0f} ms · "
          f"on screen after {best['total'] * 1000:.0f} ms")
    print("    inside CondenseApp() — inclusive times, parts over 5 ms, three levels:")
    tree(best["edges"], "CondenseApp.__init__")
    print("    our callbacks during the first layout (update_idletasks), over 1 ms:")
    tree(best["edges"], "<layout>", depth=2, min_ms=1.0)
    print("    … and during the first draw (update), over 1 ms:")
    tree(best["edges"], "<draw>", depth=2, min_ms=1.0)
    print(f"    widgets: {best['widgets']} — " + ", ".join(f"{k} {n}" for k, n in best["kinds"]))
    out = os.environ.get("STARTUP_JSON")
    if out:
        Path(out).write_text(json.dumps(best), encoding="utf-8")
    print("\nSTARTUP PARTS DONE")


if __name__ == "__main__":
    main()
