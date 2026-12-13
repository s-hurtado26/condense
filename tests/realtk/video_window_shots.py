"""The video window in the real app, for looking at it: the demo session with an iPad's and a phone's video and a
picture on its timeline, subtitles on, the latest picture as the reference — beside the transcript and in its own
window, in each layout. Screenshots (Linux, ImageMagick's import) go to VIDEO_SHOTS; CI keeps them as an artifact.
Fails on any exception Tk reports, and when a video shows no picture. All content is invented demo data.

    CONDENSE_WORK=/tmp/w VIDEO_SHOTS=/tmp/shots xvfb-run -a -s "-screen 0 1600x1000x24" python tests/realtk/video_window_shots.py
"""
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import demo_data  # noqa: E402

from condense import updates  # noqa: E402
from condense.core import pictures as piclib  # noqa: E402
from condense.core.transcript import TranscriptDocument as TD  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

WORK = Path(os.environ.get("CONDENSE_WORK") or "/tmp/condense_video_shots")
SHOTS = Path(os.environ["VIDEO_SHOTS"]) if os.environ.get("VIDEO_SHOTS") else None
errors = []
updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while True:
        app.update()
        if time.time() >= end:
            break
        time.sleep(0.02)
    if errors:
        print("".join(errors[0]), file=sys.stderr)
        raise SystemExit(f"Tk reported {len(errors)} exception(s) in callbacks")


def shot(app, name, win=None):
    if SHOTS is None or not sys.platform.startswith("linux"):
        return
    win = win or app
    pump(app, 0.5)
    win.lift()
    pump(app, 0.3)
    SHOTS.mkdir(parents=True, exist_ok=True)
    subprocess.run(["import", "-window", win.wm_frame(), str(SHOTS / f"{name}.png")], check=True, timeout=30)
    print(f"    (screenshot {name}.png)", flush=True)


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True, timeout=120)


def settle(app, scr, seconds=6.0):
    """Until the big picture and every small video show a frame."""
    end = time.time() + seconds
    while time.time() < end:
        pump(app, 0.1)
        if app.video.img is not None and all(t.image is not None for t in scr.tiles.values()):
            return True
    return False


def main():
    study, video, docs = demo_data.build(WORK)
    folder = Path(docs[0].path).parent
    ipad = folder.parent.parent / "iPad Screen Recordings" / "iPad screen.mov"
    ipad.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=100", "-c:v", "libx264", "-pix_fmt", "yuv420p", ipad)
    phone = folder.parent.parent / "Phone" / "Phone interview.mp4"
    phone.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "lavfi", "-i", "smptebars=size=640x360:rate=25:duration=60", "-c:v", "libx264", "-pix_fmt", "yuv420p", phone)
    app = CondenseApp()
    app.report_callback_exception = lambda exc, val, tb: errors.append(traceback.format_exception(exc, val, tb))
    app.geometry("1560x960+0+0")
    pump(app, 1.0)
    app.editor.render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    pump(app, 0.5)
    doc = app.active_doc
    v_ipad = doc.add_video(str(ipad), "iPad screen", {"pieces": [[10.0, 0.0, 100.0]], "method": "by hand"})
    doc.add_video(str(phone), "Phone (Robin)", {"pieces": [[30.0, 2.0, 55.0]], "method": "matched by sound", "score": 0.93})
    piclib.add_frame(doc, 20.0, title="Raft, first try")
    app._commit("(demo) videos and a picture")
    app.video.set_subtitles(True)
    app.video.set_reference({"follow": True})
    seg = next(i for i, s in enumerate(doc.segments) if float(s["start"]) > 35.0)
    t = float(doc.segments[seg]["start"]) + 0.6
    app.play_pos = t
    app.video.still(t)
    scr = app.video.screens["tx"]
    for layout in ("big", "grid"):
        app.video.set_video_layout(layout)
        app.video.refresh()
        assert settle(app, scr), f"{layout}: a video shows no picture ({[(k, x.img.cget('text')) for k, x in scr.tiles.items()]})"
        app.video.subtitles_update(t)
        assert scr.sub_shown, "no subtitles on the big picture"
        shot(app, f"column-{layout}")
        print(f"  ✓ beside the transcript, {layout}: {1 + len(scr.tiles)} videos with pictures; subtitles; the reference", flush=True)
    app.video.select_video(v_ipad)
    app.video.set_video_layout("big")
    pop = app.video.pop_out()
    pop.win.geometry("1280x800+40+40")
    pump(app, 1.0)
    for layout in ("big", "side", "grid"):
        app.video.set_video_layout(layout)
        app.video.refresh()
        assert settle(app, pop), f"window, {layout}: a video shows no picture"
        app.video.subtitles_update(t)
        shot(app, f"window-{layout}", pop.win)
        print(f"  ✓ its own window, {layout}", flush=True)
    app.video.pop_in()
    pump(app, 0.3)
    # sync by hand: both pictures
    v_new = doc.add_video(str(phone), "Phone, not synced", {"pieces": [], "method": "not synced yet"})
    app._commit("(demo) a video to sync by hand")
    hs = app.video.sync_by_hand_dialog(v_new)
    hs["set_to"](8.0)
    end = time.time() + 15
    while time.time() < end and (hs["img"] is None or hs["img_left"] is None):
        pump(app, 0.1)
    assert hs["img"] is not None and hs["img_left"] is not None, "sync by hand: no pictures"
    shot(app, "sync-by-hand", hs["win"])
    hs["done"]()
    print("  ✓ sync by hand: both pictures", flush=True)
    assert "pop" not in app.video.screens
    app.destroy()
    print("VIDEO WINDOW SHOTS DONE", flush=True)


if __name__ == "__main__":
    main()
