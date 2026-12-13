"""What the window looks like with the Tk that install-mac.sh brings (Homebrew's python-tk: Tk 9), not only with the
python.org Tk the other Mac test uses: the scrollbars (they stayed thick on a real Mac), the buttons, the sliders.
Prints what Tk made of the styles and leaves a screenshot in $CONDENSE_SHOT (if set)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("HOME", tempfile.mkdtemp(prefix="mac_tk_"))
import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

from condense import updates  # noqa: E402
from condense.gui import rounded  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)


def pump(app, s=0.5):
    end = time.time() + s
    while time.time() < end:
        app.update()
        time.sleep(0.02)


app = CondenseApp()
app.geometry("1300x850+20+40")
pump(app, 1.5)
print("Tk", app.tk.call("info", "patchlevel"), app.tk.call("tk", "windowingsystem"), "theme", app.style.theme_use(),
      "scaling", app.tk.call("tk", "scaling"), flush=True)
print("scrollbar images:", bool(getattr(app, "_scrollbar_images", None)), "| rounded style:", rounded._style is not None,
      "| buttons:", bool(getattr(app, "_round_images", None)), "| sliders:", bool(getattr(app, "_scale_images", None)))
try:
    print("layout Vertical.TScrollbar:", app.style.layout("Vertical.TScrollbar"))
except tk.TclError as exc:
    print("layout Vertical.TScrollbar: error", exc)
app.notebook.select(app.tab_settings)
pump(app, 0.8)
found = []


def walk(w):
    for c in w.winfo_children():
        if c.winfo_class() in ("TScrollbar", "Scrollbar"):
            found.append(c)
        walk(c)


walk(app)
for sb in found[:6]:
    try:
        style = sb.cget("style")
    except tk.TclError:
        style = "(no style: a classic scrollbar)"
    print(f"  {sb.winfo_class():<11} {str(sb):<70} style={style!s:<40} width={sb.winfo_width()} mapped={sb.winfo_ismapped()}")
try:  # what the scrollbar command itself is on this Tk
    print("ttk::scrollbar is:", app.tk.call("info", "commands", "::ttk::scrollbar"),
          "| alias:", app.tk.call("interp", "alias", "", "::ttk::scrollbar"))
except tk.TclError as exc:
    print("alias check:", exc)


def scrolls(canvas, **event):
    """Does the canvas move down for a wheel or trackpad event over it (sent where the pointer would be)?"""
    canvas.yview_moveto(0)
    pump(app, 0.2)
    before = canvas.yview()[0]
    x, y = max(10, canvas.winfo_width() // 2), 40
    name = event.pop("name")
    canvas.event_generate(name, x=x, y=y, rootx=canvas.winfo_rootx() + x, rooty=canvas.winfo_rooty() + y, **event)
    pump(app, 0.4)
    return canvas.yview()[0] > before, (before, canvas.yview()[0])


DOWN_WHEEL = dict(name="<MouseWheel>", delta=-120)
DOWN_PAD = dict(name="<TouchpadScroll>", delta=(-40) & 0xFFFF)  # dx 0, dy −40 px (packed as Tk 9 does)
results = {}
sc = app.settings_scroll.canvas
results["settings, wheel"] = scrolls(sc, **DOWN_WHEEL)
app.btn_side_tasks.invoke()
app.queue.add_tasks([app.queue.new_task([f"/tmp/clip{i:02d}.mp4"], name=f"clip {i:02d}") for i in range(30)])
pump(app, 1.0)
cv = app.queue.queue_tree.cv
results["task cards, wheel"] = scrolls(cv, **DOWN_WHEEL)
has_pad = app.tk.call("info", "patchlevel").startswith("9")
if has_pad:
    results["settings, trackpad"] = scrolls(sc, **DOWN_PAD)
    results["task cards, trackpad"] = scrolls(cv, **DOWN_PAD)
for k, (moved, ys) in results.items():
    print(f"  scroll {k:<22} {'moved' if moved else 'DID NOT MOVE'} {ys}", flush=True)
failed = [k for k, (moved, _ys) in results.items() if not moved]
# the coding timeline zooms with the wheel and with two fingers on the trackpad (Tk 9: <TouchpadScroll>), sideways pans
zooms, pans = [], []
app.timeline.zoom_at = lambda t, f: zooms.append(round(f, 3))
app.timeline.set_view = lambda a, b, zoom=None: pans.append((round(a, 3), round(b, 3)))
# (the timeline isn't on screen without a transcript, and Tk gives pointer events only to what is shown: a canvas on
# screen with the timeline's own handlers stands in for it, after checking the timeline listens to both)
assert app.timeline.canvas.bind("<MouseWheel>"), "the timeline doesn't listen to the wheel"
if has_pad:
    assert app.timeline.canvas.bind("<TouchpadScroll>"), "the timeline doesn't listen to the trackpad (Tk 9)"
top = tk.Toplevel(app)
top.geometry("600x120")
tl = tk.Canvas(top, width=600, height=120)
tl.pack(fill="both", expand=True)
tl.bind("<MouseWheel>", app.timeline.mousewheel)
if has_pad:
    tl.bind("<TouchpadScroll>", app.timeline.touchpad)
top.update()
pump(app, 0.3)
for ev in ([DOWN_WHEEL] + ([DOWN_PAD, dict(name="<TouchpadScroll>", delta=(30 << 16))] if has_pad else [])):
    ev = dict(ev)
    name = ev.pop("name")
    tl.event_generate(name, x=200, y=30, rootx=tl.winfo_rootx() + 200, rooty=tl.winfo_rooty() + 30, **ev)
    pump(app, 0.2)
print(f"  timeline: zoom steps {zooms}, moves {pans}", flush=True)
if not zooms or (has_pad and (len(zooms) < 2 or not pans)):
    failed.append("the coding timeline didn't zoom (or move) with the wheel or the trackpad")
del app.timeline.zoom_at, app.timeline.set_view
top.destroy()
# on the Mac no window is tied to the main one (a tied window can't go to another screen); the Window menu lists them
before = set(str(w) for w in app.winfo_children())
app._memory_dialog()
pump(app, 0.6)
new = [w for w in app.winfo_children() if str(w) not in before and w.winfo_class() == "Toplevel"]
assert new, "no dialog opened"
tied = str(new[0].wm_transient())
print(f"  a dialog tied to: {tied or '(nothing: free to go to any screen)'}", flush=True)
if tied:
    failed.append("a dialog is tied to the main window (transient)")
menubar = app.nametowidget(app.cget("menu"))
has_window_menu = any(str(c).endswith(".window") for c in menubar.winfo_children())
print(f"  Window menu: {'yes' if has_window_menu else 'NO'}", flush=True)
if not has_window_menu:
    failed.append("no Window menu")
new[0].destroy()
shot = os.environ.get("CONDENSE_SHOT")
if shot and sys.platform == "darwin":
    app.lift()
    app.attributes("-topmost", True)
    pump(app, 1.0)
    subprocess.run(["screencapture", "-x", shot], check=False)
    print("screenshot:", shot, Path(shot).exists())
app._on_close() if hasattr(app, "_on_close") else app.destroy()
print("MAC TK CHECK DONE")
if failed:
    sys.exit(f"the wheel or trackpad did not scroll: {failed}")
