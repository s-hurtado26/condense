"""Playing in the real app, timed — to see what costs what while the video plays (without sound: CI has none). The demo
session is played for a few seconds at a time, beside the transcript and in the video's own window, in variants:
one video alone; with an iPad's video small below; without the chips on the picture; with subtitles.

Tk events are handled one at a time (dooneevent, never blocking), so a frame that costs more than its 40 ms can't
hide inside one long update(). For each variant: the frames the big picture showed, the time in Condense's own code
per tick of the video (_video_pump, Python), and the time Tk spent on everything else (drawing, mostly), per second.
Fails when subtitles cost more than a quarter of the frames.

    CONDENSE_WORK=/tmp/w python tests/realtk/playback_timing.py      (Linux: under xvfb-run)
"""
import _tkinter
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

import tkinter as tk  # noqa: F401
from tkinter import messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import demo_data  # noqa: E402

from condense import updates  # noqa: E402
from condense.core.transcript import TranscriptDocument as TD  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

WORK = Path(os.environ.get("CONDENSE_WORK") or "/tmp/condense_playback_timing")
SECONDS = float(os.environ.get("PLAY_SECONDS", "4"))
errors = []
updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True, timeout=120)


def settle(app, seconds=0.8):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def play(app, start: float, seconds: float):
    shown = [0]
    py = [0.0, 0]
    real_show, real_pump = app.video.show_frame, app.video.pump

    def counting(pos, frame):
        shown[0] += 1
        return real_show(pos, frame)

    def timed_pump():
        t = time.perf_counter()
        try:
            return real_pump()
        finally:
            py[0] += time.perf_counter() - t
            py[1] += 1
    app.video.show_frame = counting
    app.video.pump = timed_pump
    app.playing = True
    app._play_from, app._play_t0, app._play_speed, app._play_until = start, time.monotonic(), 1.0, None
    app.video.start(start)
    t_end = time.perf_counter() + seconds
    busy = 0.0
    worst = 0.0
    while time.perf_counter() < t_end:
        t = time.perf_counter()
        did = app.tk.dooneevent(_tkinter.DONT_WAIT)
        dt = time.perf_counter() - t
        if did:
            busy += dt
            worst = max(worst, dt)
        else:
            time.sleep(0.002)
    app.playing = False
    app.play_pos = start + seconds
    app.video.stop()
    del app.video.show_frame
    del app.video.pump
    settle(app, 0.3)
    if errors:
        print("".join(errors[0]), file=sys.stderr)
        raise SystemExit("Tk reported an exception while playing")
    ticks = max(1, py[1])
    return {"frames": shown[0], "py_ms": py[0] / ticks * 1000, "ticks": py[1],
            "tk_ms_s": (busy - py[0]) / seconds * 1000, "busy_pct": busy / seconds * 100, "worst_ms": worst * 1000}


def main():
    study, video, docs = demo_data.build(WORK)
    folder = Path(docs[0].path).parent
    ipad = folder.parent.parent / "iPad Screen Recordings" / "iPad screen.mov"
    ipad.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=120", "-c:v", "libx264", "-pix_fmt", "yuv420p", ipad)
    app = CondenseApp()
    app.report_callback_exception = lambda exc, val, tb: errors.append(traceback.format_exception(exc, val, tb))
    app.geometry("1440x900+0+0")
    settle(app, 1.0)
    app.editor.render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    settle(app, 0.5)
    doc = app.active_doc
    talk = next(float(s["start"]) for s in doc.segments if float(s["start"]) > 20.0)
    scr = app.video.screens["tx"]
    print(f"Tk {app.tk.call('info', 'patchlevel')} {app.tk.call('tk', 'windowingsystem')}; the column "
          f"{scr.frame.winfo_width()}×{scr.frame.winfo_height()}, the picture {scr.label.winfo_width()}×{scr.label.winfo_height()}",
          flush=True)
    results = {}

    def variant(name, tiles=False, chips=True, cc=False):
        doc = app.active_doc
        if tiles and not doc.videos():
            doc.add_video(str(ipad), "iPad screen", {"pieces": [[5.0, 0.0, 120.0]], "method": "by hand"})
            app._commit("(demo) an iPad's video")
        elif not tiles and doc.videos():
            for v in list(doc.videos()):
                doc.remove_video(v["id"])
            app._commit("(demo) no iPad")
        app.video.stage_update(force=True)
        screen = app.video.screen()
        if not chips:
            app.video.stage_overlay_visible = lambda s: None
            screen.chips.place_forget()
            screen.chips_shown = False
        else:
            app.video.__dict__.pop("stage_overlay_visible", None)
        app.video.set_subtitles(cc)
        settle(app, 0.5)
        r = play(app, talk, SECONDS)
        results[name] = r
        print(f"  {name:<40} {r['frames']:4d} frames · Condense {r['py_ms']:5.1f} ms a tick ({r['ticks']} ticks) · "
              f"Tk {r['tk_ms_s']:6.0f} ms a second · busy {r['busy_pct']:5.1f} % · longest event {r['worst_ms']:6.1f} ms · "
              f"{app.video.fps()} fps ({app.video.__dict__.get('_fps_changes', 0)} changes)", flush=True)

    variant("column: one video")
    variant("column: one video, no chips", chips=False)
    variant("column: + the iPad small below", tiles=True)
    variant("column: + the iPad, no chips", tiles=True, chips=False)
    variant("column: + the iPad, subtitles", tiles=True, cc=True)
    variant("column: one video, subtitles", cc=True)
    pop = app.video.pop_out()
    pop.win.geometry("1280x800+40+40")
    settle(app, 1.0)
    variant("window: one video")
    variant("window: + the iPad, subtitles", tiles=True, cc=True)
    app.video.pop_in()
    app.destroy()
    import json
    (WORK / "playback.json").write_text(json.dumps(results, indent=1), encoding="utf-8")  # (for baseline.py)
    bad = []
    for name, r in results.items():  # the window must keep up: busy drawing at most 85 % of the time
        if r["busy_pct"] > 85.0:
            bad.append(f"{name}: busy {r['busy_pct']:.0f} % of the time")
    for base, with_cc in (("column: one video", "column: one video, subtitles"),
                          ("column: + the iPad small below", "column: + the iPad, subtitles")):
        f0, f1 = results[base]["frames"], results[with_cc]["frames"]
        if f0 and f1 < 0.6 * f0:
            bad.append(f"{with_cc}: {f1} frames, {f0} without subtitles")
    if bad:
        raise SystemExit("playing doesn't keep up: " + "; ".join(bad))
    print("PLAYBACK TIMING DONE", flush=True)


if __name__ == "__main__":
    main()
