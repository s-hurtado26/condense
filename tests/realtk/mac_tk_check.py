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
shot = os.environ.get("CONDENSE_SHOT")
if shot and sys.platform == "darwin":
    app.lift()
    app.attributes("-topmost", True)
    pump(app, 1.0)
    subprocess.run(["screencapture", "-x", shot], check=False)
    print("screenshot:", shot, Path(shot).exists())
app._on_close() if hasattr(app, "_on_close") else app.destroy()
print("MAC TK CHECK DONE")
