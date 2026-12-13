"""How a 5-hour session feels in the real app: times what you do while coding (on the real Tk), and how responsive
the window stays while the video plays — inline, popped out and large. Prints a table; with --budget it fails when
something takes far too long. All data is invented.

Run: PYTHONPATH=src:tests/realtk python tests/realtk/perf_long.py   (Linux: under xvfb-run)
"""
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, simpledialog

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")  # test machines have no sound card: the player still runs
WORK = Path(os.environ.get("CONDENSE_WORK") or tempfile.mkdtemp(prefix="perf_"))
os.environ.setdefault("HOME", str(WORK / "home"))
(Path(os.environ["HOME"])).mkdir(parents=True, exist_ok=True)

from condense import updates  # noqa: E402
from condense.core import coding as cod  # noqa: E402
from condense.core import project as proj  # noqa: E402
from condense.core.transcript import TranscriptDocument as TD  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

updates.due = lambda settings: False
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True
simpledialog.askstring = lambda *a, **k: "New code"
errors = []
results = []
WORDS = ("we", "built", "the", "tower", "with", "paper", "and", "tape", "it", "fell", "down", "so", "try", "again", "maybe",
         "bigger", "base", "look", "here", "mine", "is", "taller", "than", "yours", "okay", "now")


def pump(app, seconds=0.0):
    end = time.perf_counter() + seconds
    app.update()
    while time.perf_counter() < end:
        app.update()
        time.sleep(0.005)


def timed(app, label, fn, *args, repeat=1):
    """Time from the call until the window has drawn everything (what you wait for)."""
    times = []
    out = None
    for _ in range(repeat):
        t0 = time.perf_counter()
        out = fn(*args)
        app.update_idletasks()
        app.update()
        times.append(time.perf_counter() - t0)
    results.append((label, max(times) if repeat == 1 else statistics.median(times)))
    print(f"  {label:<58} {results[-1][1] * 1000:8.0f} ms", flush=True)
    return out


def _wheel(app, txt, n=20):
    """ms per wheel step (3 lines), until drawn."""
    txt.yview_moveto(0.4)
    app.update()
    t0 = time.perf_counter()
    for _ in range(n):
        txt.yview_scroll(3, "units")
        app.update()
    return (time.perf_counter() - t0) / n * 1000


def scroll_ablation(app, pt):
    """Where a wheel step's time goes on this system: the transcript as it is, without the window around it (the
    timeline), and the same text in a window of its own — with Condense's tags, and as plain text."""
    import tkinter as tk
    print("  scrolling, ms per wheel step:", flush=True)
    base = _wheel(app, pt)
    print(f"    the transcript, as it is                                  {base:6.1f}", flush=True)
    ysc = pt.cget("yscrollcommand")
    pt.configure(yscrollcommand="")
    app.update()
    print(f"    without its scrollbar and checked bar following it            {_wheel(app, pt):6.1f}", flush=True)
    pt.configure(yscrollcommand=ysc)
    app.update()
    extra = [tg for tg in pt.tag_names() if tg != "sel" and pt.tag_ranges(tg)
             and not any(tg in tags for ln in (app.editor.shown_lines or []) for _, tags in ln)]
    print(f"    (tags put on after drawing: {', '.join(sorted(extra)) or 'none'})", flush=True)
    for tg in extra:
        o = {k: v[-1] for k, v in pt.tag_configure(tg).items() if v[-1] not in ("", None)}
        print(f"      {tg}: {len(pt.tag_ranges(tg)) // 2} range(s) {o}", flush=True)
    for name, wdg in (("the timeline", getattr(app.timeline, "canvas", None)), ("the video", getattr(app.video, "frame", None)),
                      ("the check bar", getattr(app.editor, "check_bar", None))):
        if wdg is not None:
            print(f"    ({name}: {wdg.winfo_width()}×{wdg.winfo_height()}, in {wdg.winfo_manager() or '-'} of "
                  f"{wdg.master.winfo_class()} {wdg.master.winfo_manager() or '-'})", flush=True)
    canvases = []

    def walk(wdg):
        for c in wdg.winfo_children():
            if c.winfo_class() == "Canvas" and c.winfo_ismapped():
                canvases.append(c)
            walk(c)
    walk(app)
    print("    (canvases on screen: " + ", ".join(f"{c.winfo_width()}×{c.winfo_height()} {len(c.find_all())} items"
                                          for c in canvases) + ")", flush=True)
    cv = app.timeline.canvas
    if cv.winfo_manager() == "pack":
        info = cv.pack_info()
        cv.pack_forget()
        app.update()
        print(f"    without the timeline canvas                                   {_wheel(app, pt):6.1f}", flush=True)
        cv.pack(**{k: v for k, v in info.items() if k != "in"})
        app.update()
    for c in canvases:
        c.delete("all")
    app.update()
    print(f"    with every canvas emptied (timeline, overview, video, bars)   {_wheel(app, pt):6.1f}", flush=True)
    app.timeline.draw()
    try:
        app.video.resized(app.video.screen())
    except Exception:
        pass
    vf = getattr(app.video, "frame", None)
    pw = vf.master if vf is not None else None
    if pw is not None and vf.winfo_manager() == "panedwindow":
        pw.paneconfigure(vf, hide=True) if hasattr(pw, "paneconfigure") else None
        app.update()
        print(f"    without the video column                                      {_wheel(app, pt):6.1f}", flush=True)
        pw.paneconfigure(vf, hide=False)
        app.update()
    w, h = pt.winfo_width(), pt.winfo_height()
    for label, tagged in (("the same text and tags, in a window of its own", True),
                          ("the same text, plain, in a window of its own", False)):
        top = tk.Toplevel(app)
        top.geometry(f"{w}x{h}")
        t = tk.Text(top, font=pt.cget("font"), wrap=tk.WORD, padx=12, pady=12, spacing1=2, spacing3=2,
                    bg=pt.cget("bg"), fg=pt.cget("fg"), highlightthickness=0, relief=tk.FLAT)
        t.pack(fill=tk.BOTH, expand=True)
        lines = app.editor.shown_lines or []
        if tagged:
            for tag in pt.tag_names():
                if tag == "sel":
                    continue
                opts = {k: v[-1] for k, v in pt.tag_configure(tag).items() if v[-1] not in ("", None)}
                try:
                    t.tag_configure(tag, **opts)
                except Exception:
                    pass
            from condense.gui import textrender
            textrender.insert_runs(t, "end", [run for ln in lines for run in ln])
            for tg in pt.tag_names():  # and the tags put on after drawing (checked, uncertain, the open segment …)
                r = pt.tag_ranges(tg)
                if tg != "sel" and r and not any(tg in tags for ln in lines for _, tags in ln):
                    t.tag_add(tg, *r)
        else:
            t.insert("end", "".join(c for ln in lines for c, _ in ln))
        top.update()
        print(f"    {label:<58}{_wheel(app, t):6.1f}", flush=True)
        top.destroy()
    app.update()


def profiled(app, label, fn, top=14):
    """Time it, and show where the time went (the functions of Condense and Tk that took the most, in all)."""
    import cProfile
    import io
    import pstats
    pr = cProfile.Profile()
    pr.enable()
    t0 = time.perf_counter()
    out = fn()
    app.update_idletasks()
    app.update()
    dt = time.perf_counter() - t0
    pr.disable()
    results.append((label, dt))
    print(f"  {label:<58} {dt * 1000:8.0f} ms", flush=True)
    if os.environ.get("CONDENSE_PROFILE", "1") != "0" and dt > 0.05:
        buf = io.StringIO()
        st = pstats.Stats(pr, stream=buf)
        st.sort_stats("cumulative").print_stats(r"condense|tkinter", top)
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip() and ("condense" in ln or "tkinter" in ln)]
        for ln in lines[:top]:
            print("      " + ln.strip()[:150], flush=True)
        buf = io.StringIO()  # and what took the time itself (Tk's drawing, json, the file …)
        pstats.Stats(pr, stream=buf).sort_stats("tottime").print_stats(8)
        own = [ln for ln in buf.getvalue().splitlines() if re.match(r"\s+\d", ln)]
        print("      — by own time:", flush=True)
        for ln in own[:8]:
            print("      " + ln.strip()[:150], flush=True)
    return out


def responsiveness(app, label, seconds=4.0):
    """While something runs: how late a 20 ms timer fires (the window's lag), and how many frames were shown."""
    lags, state = [], {"t": None, "frames": 0}
    orig = app.video.show_frame

    def counted(*a, **k):
        state["frames"] += 1
        return orig(*a, **k)

    app.video.show_frame = counted

    def tick():
        now = time.perf_counter()
        if state["t"] is not None:
            lags.append(now - state["t"] - 0.02)
        state["t"] = now
        if not state.get("stop"):
            app.after(20, tick)

    app.after(20, tick)
    pump(app, seconds)
    state["stop"] = True
    pump(app, 0.1)
    app.video.show_frame = orig
    lags.sort()
    p95 = lags[int(len(lags) * 0.95)] if lags else 0.0
    worst = lags[-1] if lags else 0.0
    fps = state["frames"] / seconds
    results.append((label + " — lag p95", p95))
    results.append((label + " — worst lag", worst))
    print(f"  {label:<58} lag p95 {p95 * 1000:5.0f} ms · worst {worst * 1000:5.0f} ms · {fps:4.1f} frames/s", flush=True)
    return p95, worst, fps


def make_session(folder: Path, hours: float = 5.0):
    random.seed(7)
    segs, t, k = [], 1.0, 0
    speakers = ["Robin", "Sam", "Kim", "Facilitator"]
    while t < hours * 3600:
        n = random.randint(10, 26)
        ws, tt = [], t
        for _ in range(n):
            d = random.uniform(0.18, 0.45)
            ws.append({"word": " " + random.choice(WORDS), "start": round(tt, 3), "end": round(tt + d, 3), "probability": 0.9})
            tt += d + 0.05
        segs.append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": "".join(w["word"] for w in ws),
                     "speaker": speakers[k % 4], "words": ws})
        t = tt + random.uniform(0.3, 2.5)
        k += 1
    video = folder / "session.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25:d=120",
                    "-f", "lavfi", "-i", "sine=f=300:d=120", "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-c:a", "aac",
                    "-shortest", str(video)], check=True)
    doc = TD.create(folder, "G1D1_session", {"segments": segs}, "large-v3-turbo", {}, {}, {"playback": str(video), "video": str(video)}, {"inputs": []})
    for i in range(20):
        a = i * 900 + 30
        doc.add_episode("Interview" if i % 2 else "Phase", f"G1D1_I{i}", a, a + 600, False)
    doc.save()
    return doc


def main():
    study = WORK / "Study"
    folder = study / "Day 1" / "Group 1" / "Session Recordings" / "G1D1_session"
    folder.mkdir(parents=True)
    proj.create_project(study)
    proj.update_project(study, levels=["Day", "Group"])
    t0 = time.perf_counter()
    doc = make_session(folder)
    from condense.core import sections as seclib
    sd = seclib.load(study)
    names = ["Risks and features", "Risks, features, and locations", "Risk prevention", "Social media emotions",
             "Diorama public setting", "Devices in locations", "Worst case scenarios"]
    sd["days"]["Day 1"] = [{"name": n, "start": k * 2400.0, "end": (k + 1) * 2400.0 + (2400 if k == 6 else 0)} for k, n in enumerate(names)]
    for n in names:
        seclib.color_for(sd, n)
    seclib.save(study, sd)
    n_words = sum(len(s["words"]) for s in doc.segments)
    print(f"5-hour session: {len(doc.segments)} segments, {n_words} words, {doc.path.stat().st_size / 1e6:.1f} MB "
          f"(made in {time.perf_counter() - t0:.1f} s)", flush=True)

    app = CondenseApp()
    app.report_callback_exception = lambda *a: errors.append(a)
    app.geometry("1500x950+20+20")
    pump(app, 1.0)
    codes = []
    cbk = cod.Codebook.for_project(study)
    for name in ("Making", "Materials", "Help", "Ideas", "Rules", "Feelings", "Talk to adults", "Play", "Conflict", "Tools"):
        codes.append(cbk.add(name))
    cbk.save()
    # 600 codings: 500 of words, 100 by time
    words = [(si, wi, w) for si, s in enumerate(doc.segments) for wi, w in enumerate(s["words"])]
    random.seed(3)
    for k in range(500):
        i = random.randrange(0, len(words) - 12)
        a, b = words[i][2], words[i + random.randint(2, 10)][2]
        cod.add_coding(doc, random.choice(codes), a["start"], b["end"], a["wid"], b["wid"])
    for k in range(100):
        a = random.uniform(0, 5 * 3600 - 60)
        cod.add_coding(doc, random.choice(codes), a, a + random.uniform(3, 40))
    doc.save()
    print(f"with 600 codings: {doc.path.stat().st_size / 1e6:.1f} MB", flush=True)

    print("\nTranscript tab", flush=True)
    timed(app, "open the session (Transcript tab)", lambda: app.editor.open_at(doc.path))
    d = app.active_doc
    timed(app, "save the transcript (doc.save)", lambda: d.save())
    text = d.path.read_text(encoding="utf-8")
    timed(app, "an undo step (pack the previous file)", lambda: app._pack_state(text))
    timed(app, "find the codings (coding.resolve)", lambda: cod.resolve(d))

    # what a redraw replaces in the text, and how long Tk takes for each part
    from condense.gui import textrender as _tr
    _orig_show = _tr.show_lines

    def traced_show(widget, old, lines):
        import time as _t
        n_old = len(old) if old else 0
        p = 0
        if old:
            while p < n_old and p < len(lines) and old[p] == lines[p]:
                p += 1
        t0 = _t.perf_counter()
        _orig_mark = widget.mark_set
        _orig_delete = widget.delete
        times = {}

        def mark_set(*a):
            t = _t.perf_counter(); r = _orig_mark(*a); times["mark"] = times.get("mark", 0) + _t.perf_counter() - t; return r

        def delete(*a):
            t = _t.perf_counter(); r = _orig_delete(*a); times["delete"] = times.get("delete", 0) + _t.perf_counter() - t; return r
        widget.mark_set, widget.delete = mark_set, delete
        try:
            out = _orig_show(widget, old, lines)
        finally:
            del widget.mark_set, widget.delete
        dt = _t.perf_counter() - t0
        if dt > 0.05:
            print(f"      (text: {len(lines)} lines, first change at line {p + 1}; {dt * 1000:.0f} ms — "
                  + ", ".join(f"{k} {v * 1000:.0f} ms" for k, v in times.items()) + ")", flush=True)
        return out
    _tr.show_lines = traced_show
    print("\nEdit mode (the transcript, with sections on the timeline)", flush=True)
    app.notebook.select(app.tab_preview)
    app._set_tx_mode("edit")
    pump(app, 0.5)
    print(f"  (sections on the timeline: {len(app.timeline.sections())})", flush=True)
    pt = app.editor.preview_text
    pt.yview_moveto(0.5)
    pump(app, 0.3)
    mid_span = len(app.editor.word_spans) // 2
    timed(app, "click a word (open its segment)", lambda: app.editor.select_span(mid_span))
    profiled(app, "a speaker for the open segment (⌃2)", lambda: app.editor.assign_speaker_number(2))
    profiled(app, "another speaker (⌃3)", lambda: app.editor.assign_speaker_number(3))
    profiled(app, "next segment (↓)", lambda: app.editor.move_segment(+1))
    profiled(app, "scroll the transcript (page down ×10)", lambda: [pt.yview_scroll(1, "pages") or app.update() for _ in range(10)])
    profiled(app, "scroll the transcript (wheel ×40)", lambda: [pt.yview_scroll(3, "units") or app.update() for _ in range(40)])
    scroll_ablation(app, pt)
    profiled(app, "  the timeline (_cdt_draw)", app.timeline.draw)
    profiled(app, "  the sections (_cdt_sections, ×100)", lambda: [app.timeline.sections() for _ in range(100)])

    print("\nCode mode", flush=True)
    app.notebook.select(app.tab_preview)
    timed(app, "switch to Code mode (first time)", lambda: app._set_tx_mode("code"))
    timed(app, "Code → Edit (⌘E)", lambda: app._set_tx_mode("edit"))
    timed(app, "Edit → Code again", lambda: app._set_tx_mode("code"))
    profiled(app, "a speaker from Code mode (⌃2)", lambda: (app.code_mode.state.__setitem__("word", len(app.code_mode.state["words"]) // 3),
                                                       app.editor.assign_speaker_number(2)))
    profiled(app, "redraw Code mode (_cd_render)", lambda: app.code_mode.render(app.active_doc))
    timed(app, "  the coding list (_cd_fill_list)", app.code_mode.fill_list)
    timed(app, "  the stripes (_cd_draw_stripes)", app.code_mode.draw_stripes)
    timed(app, "  the timeline (_cdt_draw)", app.timeline.draw)
    timed(app, "  the codebook (_cd_fill_codebook)", app.code_mode.fill_codebook)
    t = app.code_mode.text
    t.yview_moveto(0.5)
    pump(app, 0.2)
    wl = app.code_mode.state["words"]
    mid = len(wl) // 2

    def select_and_code():
        a, b = wl[mid], wl[mid + 6]
        t.tag_remove("sel", "1.0", tk.END)
        t.tag_add("sel", f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
        return app.code_mode.apply(codes[0])

    kid = profiled(app, "code selected words (↩)", select_and_code)
    timed(app, "select a coding (click)", lambda: app.code_mode.select_coding(kid))
    timed(app, "give it another code", lambda: app.code_mode.change_code(kid, codes[1]))
    app.play_pos = 9000.0
    app.timeline.set_mark(9000.0, 9020.0)
    kt = timed(app, "code the marked range by time (↩)", lambda: app.timeline.code_mark(codes[2]))
    timed(app, "delete a coding (Del)", lambda: app.code_mode.remove(kt))
    profiled(app, "undo (⌘Z)", app._undo)
    timed(app, "timeline: zoom to 2 minutes", lambda: app.timeline.zoom("120"))
    timed(app, "timeline: whole recording", lambda: app.timeline.zoom("whole"))
    profiled(app, "scroll the coded text (page down ×10)", lambda: [t.yview_scroll(1, "pages") or app.update() for _ in range(10)])
    profiled(app, "scroll the coded text (wheel ×40)", lambda: [t.yview_scroll(3, "units") or app.update() for _ in range(40)])
    for k in ("episodes", "codes", "comments"):
        app.code_mode.var_show[k].set(False)
    pump(app, 0.3)
    profiled(app, "  the same, Show ▾ all off (no tint, no lines)", lambda: [t.yview_scroll(3, "units") or app.update() for _ in range(40)])
    for k in ("episodes", "codes", "comments"):
        app.code_mode.var_show[k].set(True)
    pump(app, 0.3)
    profiled(app, "a speaker from Code mode again (⌃3)", lambda: (app.code_mode.state.__setitem__("word", len(app.code_mode.state["words"]) // 2),
                                                               app.editor.assign_speaker_number(3)))
    timed(app, "playhead moves (follow, ×20)", lambda: [app.code_mode.follow(9000 + k) or app.timeline.playhead(9000 + k) for k in range(20)])

    print("\nPlaying the video while coding", flush=True)
    app.var_show_video.set(True)
    app.video.toggle_video_panel()
    pump(app, 0.5)
    responsiveness(app, "idle, Code mode open", 2.0)
    app.play_pos = 20.0
    app._player_start(20.0)
    pump(app, 0.5)
    proc = app.__dict__.get("_play_proc")
    print(f"  (player: playing={app.playing}, audio process={'running' if proc is not None and proc.poll() is None else proc and proc.poll()}, "
          f"video stream={'on' if app.video.proc is not None else 'off'}, media={app.video.preview_media()}, "
          f"screen={app.video.size()})", flush=True)
    responsiveness(app, "playing, video in the tab", 4.0)
    app._player_pause()
    pump(app, 0.3)
    app.video.pop_out()
    pop = app.video.popout_window
    pop.win.geometry("1400x850+60+60")
    pump(app, 1.0)
    app._player_start(30.0)
    pump(app, 0.5)
    responsiveness(app, "playing, popped out 1400×850", 4.0)
    app._player_pause()
    pump(app, 0.3)
    timed(app, "jump while paused (still frame)", lambda: (app.timeline.seek(50.0), pump(app, 0.4)))
    app.video.pop_in()
    pump(app, 0.3)

    if errors:
        import traceback
        traceback.print_exception(*errors[0])
        raise SystemExit("Tk reported exceptions")
    out = WORK / "perf.json"
    out.write_text(json.dumps({k: round(v, 4) for k, v in results}, indent=1))
    print(f"\nPERF DONE ({len(results)} measurements, {out})", flush=True)
    app.destroy()


if __name__ == "__main__":
    import faulthandler
    # a hang shows where it is (and ends the step) instead of keeping CI waiting: the whole run takes under a minute
    faulthandler.dump_traceback_later(int(os.environ.get("CONDENSE_PERF_TIMEOUT", "180")), exit=True)
    main()
