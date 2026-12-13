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
variant = sys.argv[1]
fixes = variant[len("fix: "):].split(" + ") if variant.startswith("fix: ") else []
import tkinter as tk
if "wrap from 300 px" in fixes:
    orig_wl = appmod.CondenseApp._wrapping_label
    def wl(self, parent, text, **kw):
        lbl = orig_wl(self, parent, text, **kw)
        lbl.configure(wraplength=300)
        return lbl
    appmod.CondenseApp._wrapping_label = wl
if "rewrap once per idle" in fixes:
    def wl2(self, parent, text, **kw):
        kw.setdefault("justify", tk.LEFT); kw.setdefault("anchor", "w")
        lbl = self._label(parent, text, **kw)
        job = []
        def apply():
            job.clear()
            want = max(120, lbl.winfo_width() - 4)
            if abs(want - int(lbl.cget("wraplength") or 0)) >= 6:
                lbl.configure(wraplength=want)
        def rewrap(e):
            if not job:
                job.append(self.after_idle(apply))
        lbl.bind("<Configure>", rewrap)
        return lbl
    appmod.CondenseApp._wrapping_label = wl2
if "cards once per idle" in fixes:
    from condense.gui import settings_tab as st
    orig_lc = st.SettingsTabMixin._layout_cards
    def lc(self, event=None):
        if self.__dict__.get("_lc_job"):
            return
        def run():
            self._lc_job = None
            orig_lc(self)
        self._lc_job = self.after_idle(run)
    st.SettingsTabMixin._layout_cards = lc
app = appmod.CondenseApp()
app.geometry("1440x900+0+0")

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
elif variant == "transcript tab first":
    app.notebook.select(app.tab_preview)
elif variant == "hidden until laid out":
    app.withdraw()
elif variant.startswith("settings: "):
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    what = variant[len("settings: "):]
    inside = list(walk(app.tab_settings))
    if what == "no rewrapping":
        for w in inside:
            if w.winfo_class() == "Label":
                w.unbind("<Configure>")
    elif what == "no scroll region updates":
        app.settings_scroll.inner.unbind("<Configure>")
        app.settings_scroll.canvas.unbind("<Configure>")
    elif what == "no column switching":
        app.cards_frame.unbind("<Configure>")
    else:  # "no <class>": that kind of widget removed
        kind = {"no comboboxes": "TCombobox", "no checkboxes": "TCheckbutton", "no buttons": "TButton",
                "no labels": "Label", "no entries": "Entry"}[what]
        for w in inside:
            if w.winfo_exists() and w.winfo_class() == kind:
                w.destroy()
configures = []
if variant == "as it is" or fixes:  # how often the Settings tab's labels are told their size during the first layout and draw
    def walk2(w):
        yield w
        for c in w.winfo_children():
            yield from walk2(c)
    for w in walk2(app.tab_settings):
        if w.winfo_class() == "Label":
            w.bind("<Configure>", lambda e: configures.append(1), add="+")
removed = before - count(app)
sizes = {}
if variant == "as it is":  # who is resized during the first layout, and to what
    watch = {"window": app, "notebook": app.notebook, "left panel": app.left_tabs,
             "settings canvas": app.settings_scroll.canvas, "settings cards": app.cards_frame}
    for name, w in watch.items():
        sizes[name] = []
        w.bind("<Configure>", lambda e, n=name, w=w: sizes[n].append((e.width, e.height)) if e.widget is w else None,
               add="+")
t = time.perf_counter(); app.update_idletasks(); idle = time.perf_counter() - t
if variant == "hidden until laid out":
    app.deiconify()
t = time.perf_counter(); app.update(); draw = time.perf_counter() - t
show = None
if variant == "as it is":  # then the Settings tab, opened for the first time
    t = time.perf_counter(); app.notebook.select(app.tab_settings); app.update_idletasks(); app.update()
    show = time.perf_counter() - t
print(json.dumps({"idle": idle, "draw": draw, "removed": removed, "widgets": before, "configures": len(configures), "show": show, "sizes": sizes}))
app.destroy()
"""

VARIANTS = ["as it is", "settings tab", "tasks tab", "project tab", "console tab", "code mode", "video", "timeline",
            "edit toolbar", "menu bar", "settings: no rewrapping", "settings: no scroll region updates",
            "settings: no column switching", "settings: no comboboxes", "settings: no checkboxes", "settings: no buttons",
            "settings: no labels", "settings: no entries",
            "fix: wrap from 300 px", "fix: rewrap once per idle", "fix: cards once per idle",
            "fix: wrap from 300 px + rewrap once per idle + cards once per idle",
            "fix: rewrap once per idle + cards once per idle", "transcript tab first", "hidden until laid out"]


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
            for name, seq in (r.get("sizes") or {}).items():
                print(f"      {name}: resized {len(seq)} times: " + " ".join(f"{w}x{h}" for w, h in seq[:24])
                      + (" …" if len(seq) > 24 else ""), flush=True)
            print(f"    {v:14} layout {r['idle'] * 1000:6.0f} ms   draw {r['draw'] * 1000:6.0f} ms   "
                  f"({r['widgets']} widgets; the Settings tab's labels told their size {r.get('configures', 0)} times; "
                  f"opening the Settings tab then took {(r.get('show') or 0) * 1000:.0f} ms)", flush=True)
            continue
        saved = (base["idle"] + base["draw"]) - (r["idle"] + r["draw"])
        label = v if v.startswith("fix: ") or v in ("transcript tab first", "hidden until laid out") else "without " + v
        extra = f"; labels told their size {r.get('configures')} times" if v.startswith("fix: ") else ""
        print(f"    {label:24} layout {r['idle'] * 1000:6.0f} ms   draw {r['draw'] * 1000:6.0f} ms   "
              f"saves {saved * 1000:6.0f} ms   ({r['removed']} widgets removed{extra})", flush=True)
    print("STARTUP LAYOUT DONE")


if __name__ == "__main__":
    main()
