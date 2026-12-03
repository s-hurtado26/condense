"""Playing in the real app, timed: the demo session with an iPad's video small below the big one, played for a few
seconds (without sound: CI has none) with subtitles off, then on — in the column beside the transcript and in the
video's own window. Prints how many frames the big picture showed and the longest wait between two updates of the
window. Fails when subtitles cost more than a quarter of the frames, or make the window wait half a second.

    CONDENSE_WORK=/tmp/w python tests/realtk/playback_timing.py      (Linux: under xvfb-run)
"""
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
SECONDS = float(os.environ.get("PLAY_SECONDS", "6"))
errors = []
updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True, timeout=120)


def play(app, start: float, seconds: float):
    """(frames the big picture showed, the longest gap between two window updates in ms, its mean in ms)"""
    shown = [0]
    real_show = app._show_frame

    def counting(pos, frame):
        shown[0] += 1
        return real_show(pos, frame)
    app._show_frame = counting
    app.playing = True
    app._play_from, app._play_t0, app._play_speed, app._play_until = start, time.monotonic(), 1.0, None
    app._video_start(start)
    gaps = []
    counts = {}
    names = ("_stage_relayout", "_stage_fit", "_stage_update", "_video_resized", "_video_refresh", "_video_start",
             "_tiles_start", "_tiles_still", "_video_still", "_subtitles_update", "_stage_pack")
    for n in names:
        real = getattr(app, n)

        def counted(*a, _n=n, _real=real, **k):
            counts[_n] = counts.get(_n, 0) + 1
            return _real(*a, **k)
        setattr(app, n, counted)
    import cProfile
    import io
    import pstats
    prof = cProfile.Profile()
    prof.enable()
    last = time.perf_counter()
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        now = time.perf_counter()
        gaps.append((now - last) * 1000)
        last = now
        time.sleep(0.005)
    prof.disable()
    for n in names:
        app.__dict__.pop(n, None)
    print("    calls:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])), flush=True)
    if max(gaps[5:] or [0.0]) > 300:
        out = io.StringIO()
        pstats.Stats(prof, stream=out).sort_stats("cumulative").print_stats(25)
        print("    where the time went (cumulative):\n" + "\n".join("      " + ln for ln in out.getvalue().splitlines()[-34:]),
              flush=True)
    app.playing = False
    app.play_pos = start + seconds
    app._video_stop()
    del app._show_frame
    if errors:
        print("".join(errors[0]), file=sys.stderr)
        raise SystemExit("Tk reported an exception while playing")
    return shown[0], max(gaps[5:] or [0.0]), sum(gaps) / max(1, len(gaps))


def main():
    study, video, docs = demo_data.build(WORK)
    folder = Path(docs[0].path).parent
    ipad = folder.parent.parent / "iPad Screen Recordings" / "iPad screen.mov"
    ipad.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=120", "-c:v", "libx264", "-pix_fmt", "yuv420p", ipad)
    app = CondenseApp()
    app.report_callback_exception = lambda exc, val, tb: errors.append(traceback.format_exception(exc, val, tb))
    app.geometry("1440x900+0+0")
    end = time.time() + 1.0
    while time.time() < end:
        app.update()
    app._render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    doc = app.active_doc
    doc.add_video(str(ipad), "iPad screen", {"pieces": [[5.0, 0.0, 120.0]], "method": "by hand"})
    app._commit("(demo) an iPad's video")
    app._set_video_layout("big")
    talk = next(float(s["start"]) for s in doc.segments if float(s["start"]) > 20.0)
    results = {}
    for where in ("column", "window"):
        if where == "window":
            pop = app._video_pop_out()
            pop.win.geometry("1280x800+40+40")
            end = time.time() + 1.0
            while time.time() < end:
                app.update()
        for cc in (False, True):
            app._set_subtitles(cc)
            frames, worst, mean = play(app, talk, SECONDS)
            results[(where, cc)] = (frames, worst)
            print(f"{where:<7} subtitles {'on ' if cc else 'off'}: {frames:4d} frames in {SECONDS:.0f} s, "
                  f"longest wait {worst:6.1f} ms, mean {mean:5.1f} ms", flush=True)
    app._video_pop_in()
    app.destroy()
    bad = []
    for where in ("column", "window"):
        (f_off, w_off), (f_on, w_on) = results[(where, False)], results[(where, True)]
        if f_off and f_on < 0.75 * f_off:
            bad.append(f"{where}: {f_on} frames with subtitles, {f_off} without")
        if w_on > 500 and w_on > 2 * w_off:
            bad.append(f"{where}: the window waited {w_on:.0f} ms with subtitles ({w_off:.0f} without)")
    if bad:
        raise SystemExit("subtitles slow playing down: " + "; ".join(bad))
    print("PLAYBACK TIMING OK", flush=True)


if __name__ == "__main__":
    main()
