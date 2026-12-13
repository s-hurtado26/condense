"""Drives the real Tk app (not the stand-in): builds every tab and dialog, renders a demo transcript and a 3-hour one,
and uses the editor through real key events. Fails on any exception, including ones Tk reports from callbacks.

Run by tests/test_real_tk.py (needs a display; CI uses Xvfb on Linux). With CONDENSE_SCREENSHOTS=<dir> on Linux it also
saves the screenshots used in docs/user-guide.md — all content is invented demo data.
"""
import os
import random
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import demo_data  # noqa: E402

from condense import updates  # noqa: E402
from condense.core import coding as cod  # noqa: E402
from condense.core import project as proj  # noqa: E402
from condense.core.transcript import TranscriptDocument as TD  # noqa: E402
from condense.gui.app import CondenseApp  # noqa: E402

SHOTS = Path(os.environ["CONDENSE_SCREENSHOTS"]) if os.environ.get("CONDENSE_SCREENSHOTS") else None
WORK = Path(os.environ["CONDENSE_WORK"])
errors = []
dialogs = []

updates.due = lambda settings: False  # no network at start-up
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda title, msg=None, _n=name, **k: dialogs.append((_n, title, msg)))
messagebox.askyesno = lambda *a, **k: True
messagebox.askokcancel = lambda *a, **k: True
messagebox.askyesnocancel = lambda *a, **k: True
simpledialog.askstring = lambda *a, **k: "Co-facilitator"


def ok(msg):
    print("  ✓", msg, flush=True)


def check_video_picture(app, pos=20.0):
    """The video column shows a picture — still and playing — and when not, what ffmpeg said."""
    import queue as _queue
    import subprocess as _sp
    media = app.video.preview_media()
    assert media is not None, "no video for the open transcript"

    def why(single):
        vpos, _ = app.video.map(pos)
        cmd = app._video_ffmpeg(media, vpos if vpos is not None else pos, single=single, duration=1.0)
        r = _sp.run(cmd, capture_output=True, timeout=30)
        return f"{' '.join(cmd)}\n→ exit {r.returncode}, {len(r.stdout)} bytes, {r.stderr.decode(errors='replace')[-800:]}"
    app.video.img = None
    app.video.still(pos)
    for _ in range(80):
        pump(app, 0.1)
        if app.video.img is not None:
            break
    assert app.video.img is not None, "no still picture: " + why(True)
    assert str(app.video.target().label.cget("image")), "the picture isn't on the screen"
    app.video.start(pos)
    got = None
    for _ in range(80):
        try:
            got = app.video.big.q.get(timeout=0.1)
            break
        except _queue.Empty:
            pump(app, 0.02)
    app.video.stop()
    assert got is not None, "no frames while playing: " + why(False)
    w, h, data = got[2]
    assert w > 40 and h > 40 and len(data) == w * h * 3, (w, h, len(data))
    app.video.show_frame(pos, got[2])
    pump(app, 0.1)
    print(f"video picture: still and playing ({w}×{h}) from {media.name}", flush=True)


STRIP_W_MAX = 240


def check_video_sources(app):
    """Another device's video of the session: an iPad-like clip (lined up by its sound), one without sound (by hand);
    the chips above the picture, the timeline's lanes, the sync-by-hand window — then removed again."""
    import subprocess as _sp
    import tempfile as _tf
    from tkinter import messagebox as _mb
    audio = app._media()
    assert audio is not None
    tmp = Path(_tf.mkdtemp(prefix="sources_"))
    ipad, silent = tmp / "iPad screen.mov", tmp / "silent.mov"
    ff = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    _sp.run(ff + ["-ss", "12", "-t", "20", "-i", str(audio), "-f", "lavfi", "-i", "testsrc2=size=240x320:rate=30:duration=20",
                  "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(ipad)],
            check=True, timeout=120)
    _sp.run(ff + ["-f", "lavfi", "-i", "testsrc2=size=240x320:rate=30:duration=15", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                  str(silent)], check=True, timeout=120)
    app.video.select_video(None)
    app.video.add_video_dialog(str(ipad), wait=True, label="iPad screen")
    v = app.video.selected_video()
    assert v is not None and v["method"] == "matched by sound" and abs(v["pieces"][0][0] - 12.0) < 0.2, v
    scr = app.video.screens["tx"]
    app.play_pos = 18.0
    app.video.still(18.0)
    for _ in range(60):
        pump(app, 0.1)
        if app.video.img is not None:
            break
    pump(app, 0.3)
    mode = "compact" if scr.strip_compact else "beside" if scr.strip_beside else "below"
    print(f"    the video column {scr.frame.winfo_width()}×{scr.frame.winfo_height()}: the small videos {mode}", flush=True)
    if scr.strip_compact:  # (CI's small screens: only their names under the big picture)
        assert scr.compact_items == 2 and scr.strip.winfo_ismapped(), "the main video's name isn't under the iPad's"
    else:
        assert list(scr.tiles) == [""], list(scr.tiles)
        assert scr.tiles[""].frame.winfo_ismapped(), ("the main video isn't shown small below the iPad's", scr.frame.winfo_height(),
                                                      scr.head.winfo_reqheight(), scr.stage.winfo_height(),
                                                      scr.strip.winfo_reqheight(), scr.strip.winfo_ismapped())
    assert scr.caption.cget("text") == "iPad screen ▾"
    assert app.video.img is not None, "no picture from the iPad video"
    # a long name and an unsynced video must not push the big picture away (it did, in 0.41.1)
    v_long = app.active_doc.add_video(str(ipad), "RPReplay_Final1786609650_a_very_long_name", {"pieces": [], "method": "x"})
    app._commit("(test) a video with a long name")
    for _ in range(4):
        app.video.stage_update(force=True)
        pump(app, 0.2)
    pump(app, 0.4)
    cw, ch = scr.frame.winfo_width(), scr.frame.winfo_height()  # (CI's Mac has a tiny screen: shares, not sizes)
    assert scr.label.winfo_width() >= 0.5 * cw and scr.label.winfo_height() >= 0.35 * ch, (
        "the big picture is squeezed", scr.label.winfo_width(), scr.label.winfo_height(), "column",
        scr.frame.winfo_width(), scr.frame.winfo_height(), "strip", scr.strip.winfo_reqwidth(), scr.strip.winfo_reqheight(),
        "beside" if scr.strip_beside else "below", "tiles", [(t.key[:6], t.frame.winfo_reqwidth()) for t in scr.tiles.values()])
    for t in scr.tiles.values():
        assert t.frame.winfo_reqwidth() <= STRIP_W_MAX, ("a small video is too wide", t.key, t.frame.winfo_reqwidth())
    refs = [w for w in scr.frame.winfo_children() if w.winfo_ismapped() and any(
        "Reference picture" in str(c.cget("text")) for c in w.winfo_children() if "text" in c.keys())]
    assert len(refs) == 1, f"{len(refs)} “+ Reference picture” buttons"
    shot(app, "video_column_long_name")
    app.active_doc.remove_video(v_long)
    app._commit("(test) removed")
    pump(app, 0.2)
    app.timeline.draw()
    pump(app, 0.3)
    assert "videos" in app.timeline.state["rows"] and len(app.timeline.state["video_lanes"]) == 2
    shot(app, "video_sources")
    asked = []
    real = _mb.askyesno
    messagebox.askyesno = lambda *a, **k: asked.append(a) or True
    try:
        app.video.add_video_dialog(str(silent), wait=True, label="iPad (no mic)")
    finally:
        messagebox.askyesno = real
    assert asked and "Sync it by hand" in asked[-1][1], asked
    st = app.video.hand_sync
    st["set_to"](4.0)
    for _ in range(60):
        pump(app, 0.1)
        if st["img"] is not None:
            break
    assert st["img"] is not None and st["img_left"] is not None, "no pictures in the sync-by-hand window"
    sw = st["win"]
    assert sw.winfo_reqwidth() < 1300 and sw.winfo_reqheight() < 900, ("the sync-by-hand window is too big",
                                                                       sw.winfo_reqwidth(), sw.winfo_reqheight())
    match = [b for b in st["btns"].winfo_children() if "Match" in str(b.cget("text"))]
    assert match and match[0].winfo_ismapped(), "no Match button to be seen"
    shot(app, "video_sync_by_hand", st["win"])
    assert st["use"]()
    pump(app, 0.2)
    if st["win"].winfo_exists():  # (it offers a second moment near the end: Done)
        assert st["steps"].cget("text").startswith("✓ Matched")
        st["done"]()
        pump(app, 0.2)
    assert not st["win"].winfo_exists()
    # the iPad's video as an episode: the Episodes dialog with its stretch; its own transcript, kept in step
    w_ep, ed = app._video_episode_dialog(v["id"])
    pump(app, 0.2)
    ep_id = ed["apply"]()
    pump(app, 0.2)
    own = tmp / "iPad screen" / f"iPad screen{TD.SUFFIX}"
    assert own.exists() and app._episode_of_video(v["id"])["id"] == ep_id, "no transcript of the episode's own video"
    assert TD.load(own).segments, "the episode's own transcript is empty"
    vw = app._videos_window()
    pump(app, 0.3)
    assert "Open its transcript" in vw["rows"][f"video:{v['id']}"]["actions"]
    shot(app, "video_episode", vw["win"])
    vw["win"].destroy()
    w_ep.destroy()
    app.active_doc.remove_episode(ep_id)
    app._commit("Removed the test episode")
    for x in list(app.active_doc.videos()):
        app.video.remove_video(x["id"])
    pump(app, 0.2)
    assert not scr.tiles and app.video.selected_video() is None
    print("video sources: an iPad clip lined up by its sound, a silent one by hand; chips, lanes; removed", flush=True)


def check_pictures(app):
    """A picture of this moment and of a marked stretch, two photos placed by hand; the timeline's lane, a picture's
    window, the photos-to-place window (screenshots) — then removed again."""
    import tempfile as _tf
    from PIL import Image
    from condense.core import pictures as _pl
    tmp = Path(_tf.mkdtemp(prefix="photos_"))
    for i, col in enumerate(((190, 120, 60), (60, 120, 190))):
        im = Image.new("RGB", (1200, 800), col)
        ex = Image.Exif()
        ex[271], ex[272] = "Leica Camera AG", "LEICA Q2"
        ex.get_ifd(0x8769)[36867] = f"2025:06:12 10:00:{i * 15:02d}"
        im.save(tmp / f"L10001{i:02d}.JPG", exif=ex.tobytes())
    app.video.select_video(None)
    app.play_pos = 8.0
    p1 = app._picture_now(title="First sketch")
    assert p1, app.lbl_status.cget("text")
    app.timeline.state["in"], app.timeline.state["out"] = 14.0, 22.0
    assert app._picture_now()
    app.timeline.state["in"] = app.timeline.state["out"] = None
    real = messagebox.askyesno
    messagebox.askyesno = lambda *a, **k: True
    try:
        st = app._add_photos_dialog([str(p) for p in sorted(tmp.iterdir())])
        pump(app, 0.3)
        shot(app, "pictures_to_place", st["win"])
        st["choose"](0)
        app.play_pos = 26.0
        st["place"]()
    finally:
        messagebox.askyesno = real
    pump(app, 0.2)
    st["win"].destroy()
    assert len(_pl.placed(app.active_doc)) == 4 and not _pl.unplaced(app.active_doc), _pl.all_pictures(app.active_doc)
    app.timeline.draw()
    for _ in range(40):  # the lane's small pictures are made in the background
        pump(app, 0.1)
        if all(isinstance((app.__dict__.get("_pic_thumbs") or {}).get(p["id"], (0, None))[1], tk.PhotoImage)
               for p in _pl.placed(app.active_doc)):
            break
    assert "pictures" in app.timeline.state["rows"]
    assert all(isinstance(app._pic_thumbs[p["id"]][1], tk.PhotoImage) for p in _pl.placed(app.active_doc)), "no small pictures"
    shot(app, "pictures_timeline")
    pw = app._open_picture(p1)
    pump(app, 0.3)
    assert pw["img"] is not None, "the picture's window shows no image"
    shot(app, "picture_window", pw["win"])
    pw["save"](close=True)
    for p in list(_pl.all_pictures(app.active_doc)):
        _pl.remove(app.active_doc, p["id"])
    app._commit("(smoke) pictures removed again")
    app.timeline.draw()
    pump(app, 0.2)
    print("pictures: a moment, a stretch, two Leica photos placed by hand; lane, windows; removed", flush=True)


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while True:
        app.update()
        if time.time() >= end:
            break
        time.sleep(0.02)
    check_errors()


def check_errors():
    if errors:
        print("".join(errors[0]), file=sys.stderr)
        raise SystemExit(f"Tk reported {len(errors)} exception(s) in callbacks")


def toplevels(app):
    return [w for w in app.winfo_children() if isinstance(w, tk.Toplevel)]


def new_window(app, before):
    new = [w for w in toplevels(app) if w not in before]
    assert new, "no window opened"
    return new[-1]


def shot(app, name, win=None):
    if SHOTS is None or not sys.platform.startswith("linux"):
        return
    win = win or app
    pump(app, 0.6)
    win.lift()
    pump(app, 0.2)
    SHOTS.mkdir(parents=True, exist_ok=True)
    wid = win.wm_frame() if win is not app else app.wm_frame()
    subprocess.run(["import", "-window", wid, str(SHOTS / f"{name}.png")], check=True, timeout=30)
    print(f"    (screenshot {name}.png)")


def shot_screen(app, name):
    """The screen where the main window is: with what floats over it (an open menu is a window of its own)."""
    if SHOTS is None or not sys.platform.startswith("linux"):
        return
    pump(app, 0.4)
    SHOTS.mkdir(parents=True, exist_ok=True)
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", "+repage", str(SHOTS / f"{name}.png")],
                   check=True, timeout=30)
    print(f"    (screenshot {name}.png)")


def to_foreground(app):
    """Windows only lets a process take the foreground right after an input event, and CI starts the app in the
    background. Minimising and restoring the window usually activates it."""
    if sys.platform != "win32":
        return
    import ctypes
    user32 = ctypes.windll.user32
    user32.keybd_event(0x87, 0, 0, 0)  # F24 down/up: an input event nobody uses
    user32.keybd_event(0x87, 0, 2, 0)
    user32.SetForegroundWindow(int(app.wm_frame(), 16))
    app.iconify()
    pump(app, 0.2)
    app.deiconify()
    app.lift()
    pump(app, 0.3)


def _direct(app, sequence):
    """What a key does, for a Windows CI machine that never gives the app the keyboard focus. The key bindings
    themselves are platform-independent Tk and are checked with real key events on macOS and Linux."""
    from condense.gui.widgets import EDIT_MOD, MOD
    m = re.fullmatch(r"<(?:(\w+)-)?Key-(\d)>", sequence)
    if m and m.group(1) in (None, EDIT_MOD):
        app.editor.assign_speaker_number(int(m.group(2)))
    elif m and m.group(1) == MOD:
        n = int(m.group(2))
        app.notebook.select(app.tab_settings) if n == 1 else app.notebook.select(app.tab_console) if n == 2 else \
            app._set_tx_mode("edit" if n == 3 else "code")
    elif sequence == f"<{MOD}-Key-e>":
        app._set_tx_mode()
    elif sequence == "<Control-Shift-Key-L>":
        app.editor.insert_marker("[laughs]")
    elif sequence in ("<Down>", "<Up>"):
        app.editor.move_segment(+1 if sequence == "<Down>" else -1)
    elif sequence == "<Escape>":
        app.editor.focus_transcript()
    elif sequence == "<Return>":
        app.editor.focus_editor()
    pump(app, 0.1)


def check_editing_loop(app, pt):
    """The way of working, with real keys and clicks, three times over: ↓/↑ move, Return edits, typing types, Esc goes
    back; resting the mouse on a button (its tooltip shows) and on the segment box leaves the keys where they are;
    clicking the segment box lets you type, clicking a word goes back to the transcript. Unlike key(), keys go to
    whatever has them — nothing is forced, so a "lockout" (the keys nowhere, or somewhere else) fails here."""
    def press(sequence, expect=None):
        w = app.focus_get()
        assert w is not None, f"nobody has the keys (before {sequence})"
        if expect is not None:
            assert w is expect, f"the keys are on {w}, not {expect} (before {sequence})"
        w.event_generate(sequence)
        pump(app, 0.15)

    def mouse(w, x, y):
        w.event_generate("<Enter>", x=x, y=y)
        w.event_generate("<Motion>", x=x, y=y)
        w.event_generate("<ButtonPress-1>", x=x, y=y)
        w.event_generate("<ButtonRelease-1>", x=x, y=y)
        pump(app, 0.25)

    def hover(w, seconds=0.9):  # long enough for a tooltip (and for a window that wanted the keys to take them)
        w.event_generate("<Enter>", x=4, y=4)
        pump(app, seconds)
        w.event_generate("<Leave>")
        pump(app, 0.2)

    et = app.editor.edit_text
    starts = []
    app._player_start = lambda p_, duration=None: starts.append(p_)
    try:
        key(app, pt, "<Up>")  # (once: the transcript has the keys to start with)
        for round_ in range(3):
            i = app.editor.edit_seg_idx
            press("<Down>", expect=pt)
            assert app.editor.edit_seg_idx == i + 1, (round_, i, app.editor.edit_seg_idx)
            press("<Return>", expect=pt)
            assert app.focus_get() is et, f"Return did not open the segment for editing: {app.focus_get()}"
            before = et.get("1.0", "end-1c")
            press("<KeyPress-x>", expect=et)
            assert et.get("1.0", "end-1c") != before, "typing in the segment box did nothing"
            press("<BackSpace>", expect=et)
            assert et.get("1.0", "end-1c") == before
            hover(et)
            press("<Escape>", expect=et)
            assert app.focus_get() is pt, f"Esc did not go back to the transcript: {app.focus_get()}"
            hover(app.btn_fwd)
            assert app.focus_get() is pt, f"resting on ⟳ (its tooltip) took the keys: {app.focus_get()}"
            press("<Up>", expect=pt)
            assert app.editor.edit_seg_idx == i, (round_, i, app.editor.edit_seg_idx)
            mouse(et, 30, 10)  # click into the segment box: type at once
            assert app.focus_get() is et, f"clicking the segment box did not let you type: {app.focus_get()}"
            press("<KeyPress-x>", expect=et)
            press("<BackSpace>", expect=et)
            press("<Escape>", expect=et)
            sp = app.editor.word_spans[app.editor.current_span]
            bb = pt.bbox(f"{sp['line']}.{sp['c0']}")
            assert bb, "the open segment is not in view"
            mouse(pt, bb[0] + 2, bb[1] + 2)  # click a word: the transcript has the keys
            assert app.focus_get() is pt, f"clicking a word did not give the transcript the keys: {app.focus_get()}"
            n_starts = len(starts)
            press("<space>", expect=pt)
            assert len(starts) == n_starts + 1, "Space in the transcript did not play"
            app._player_pause()
    finally:
        del app._player_start
        app._player_pause()
    ok("three rounds of ↓ · Return · type · Esc · hover ⟳ · ↑ · click the box · type · Esc · click a word · Space — "
       "the keys always where you are")


def check_scrollbars(app, pt):
    """Option D: the scrollbars are thin (they were massive on the Mac) and the wheel over one scrolls its list."""
    sb = next(w for w in app.tx_text_frame.winfo_children() if w.winfo_class() == "TScrollbar")
    # the drawn ones are in use (Tk's own were 9 px on Linux by chance, 25 px with Tk 9 on the Mac: they replaced them)
    assert "Thin.Vertical.Scrollbar" in str(app.style.layout("Vertical.TScrollbar")), app.style.layout("Vertical.TScrollbar")
    assert sb.winfo_width() <= 12, f"the scrollbar is {sb.winfo_width()} px wide"
    assert str(sb.cget("style")).startswith("On"), sb.cget("style")
    pt.yview_moveto(0.0)
    pump(app, 0.2)
    before = pt.yview()[0]
    for _ in range(3):
        sb.event_generate("<MouseWheel>", delta=-120, x=4, y=40, rootx=sb.winfo_rootx() + 4, rooty=sb.winfo_rooty() + 40)
        pump(app, 0.1)
    assert pt.yview()[0] > before, "the wheel over the scrollbar did not scroll the transcript"
    assert app.text_size_scale.winfo_ismapped() and str(app.text_size_scale.cget("from")) in ("60", "60.0")
    ok(f"scrollbars {sb.winfo_width()} px wide; the wheel over one scrolls; the text size slider (60–250 %) is back")


def key(app, widget, sequence, state=None):
    """A real key press. Key events go to the focused widget, so wait until it really has the focus. state: the
    modifier bits the system adds to the key (the Mac's fn bit on arrows, Num Lock)."""
    for attempt in range(40):
        widget.focus_force()
        pump(app, 0.05)
        if app.focus_get() is widget:
            break
        if attempt % 10 == 9:
            to_foreground(app)
    if app.focus_get() is not widget and sys.platform == "win32":
        if not KEYS["warned"]:
            print("    (this Windows machine gives the app no keyboard focus: key actions checked by direct calls)")
            KEYS["warned"] = True
        _direct(app, sequence)
        return
    assert app.focus_get() is widget, f"{widget} did not get the keyboard focus"
    if state is None:
        widget.event_generate(sequence)
    else:
        widget.event_generate(sequence, state=state)
    pump(app, 0.15)


KEYS = {"warned": False}


def main():
    study, video, docs = demo_data.build(WORK)
    if SHOTS is not None:  # the guide shows a working GPU set-up, not the CI runner's missing PyTorch
        from condense.platform import SystemProbe
        SystemProbe.detect_gpu = staticmethod(lambda: {"gpu_name": "AMD Radeon RX 7900 XTX", "torch_gpu": True, "gpu_api": "ROCm",
                                                       "vaapi_ok": True, "gpu_test": {"vram_gb": 24}})
    app = CondenseApp()
    app.report_callback_exception = lambda exc, val, tb: errors.append(traceback.format_exception(exc, val, tb))
    app.geometry("1560x960+0+0" if SHOTS is not None else "1440x860+0+0")  # a laptop screen
    pump(app, 1.0)
    to_foreground(app)

    print("[1] main window, queue, settings")
    tasks = []
    for i, (doc, status) in enumerate(zip(docs, ("Completed", "Completed", "Pending"))):
        done = status == "Completed"
        t = app.queue.new_task([str(video)], name=doc.base_name)
        t.update(status=status, stage="Done ✓" if done else "Queued", progress=100.0 if done else 0.0,
                 doc_path=str(doc.path) if done else None, output_dir=str(doc.out_dir))
        tasks.append(t)
    app.queue.add_tasks(tasks)
    app.queue.queue_tree.selection_set(tasks[0]["id"])
    app.queue.on_job_selected()
    for d in docs[:2]:
        app.editor.update_task_progress(TD.load(d.path))  # "Done ✓ · 27% checked", as after reviewing
    pump(app, 1.0)
    # the tasks as cards: a click selects one, and its details open right under its card
    app.left_tabs.select(app.tab_tasks)
    pump(app, 0.3)
    cards = app.queue.queue_tree
    y0, y1, iid = cards._spans[1]
    cards.cv.event_generate("<Button-1>", x=40, y=int((y0 + y1) / 2 - cards.cv.canvasy(0)))
    pump(app, 0.4)
    assert cards.selection() == (iid,), cards.selection()
    assert app.queue.task_details_card.winfo_ismapped(), "the details did not open under the card"
    y1 = next(b for a, b, i in cards._spans if i == iid)  # (the cards moved: the details now open under this one)
    dy = app.queue.task_details_card.winfo_rooty() - cards.cv.winfo_rooty() + cards.cv.canvasy(0)
    assert y1 <= dy <= y1 + 20, ("the details are not under the selected card", y1, dy)
    # its right-click menu belongs to the window (the menu's own check asks Tk which windowing system it is on)
    from condense.gui.popup import PopupMenu as _PM
    _popup, _PM.tk_popup = _PM.tk_popup, lambda self, x, y, entry=None: (self.native(), None)[1]
    try:
        app.queue.show_menu(type("E", (), {"y": 0, "x_root": 300, "y_root": 300})())
        assert "Open Transcript" in app.queue.ctx_menu.labels(), app.queue.ctx_menu.labels()
    finally:
        _PM.tk_popup = _popup
    ok("a click on a task's card selects it; its details open right under it; its right-click menu")
    app.queue.queue_tree.selection_set(tasks[0]["id"])
    pump(app, 0.3)
    shot(app, "task-cards")
    app.notebook.select(app.tab_settings)
    shot(app, "main-window")
    app.notebook.select(app.tab_console)
    pump(app)
    ok("queue with tasks, task details, settings and console tabs")

    print("[1b] ↑/↓ keep the layout still and scroll only when needed")
    app.editor.render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    pump(app, 0.8)
    pt = app.editor.preview_text
    lines = pt.winfo_height() / app.f["transcript"].metrics("linespace")
    if app.winfo_height() >= 820:  # some CI machines have a 1024x768 screen; a laptop has more
        assert lines >= 4, f"the transcript shows only {lines:.1f} lines in a {app.winfo_width()}x{app.winfo_height()} window"
    assert lines >= 2, f"the timeline left the transcript {lines:.1f} lines in a {app.winfo_width()}x{app.winfo_height()} window"
    print(f"    (transcript: {lines:.1f} lines in a {app.winfo_width()}x{app.winfo_height()} window)")
    app.editor.var_autoplay.set(False)
    app.editor.goto_segment(0)
    pump(app, 0.5)
    layout = []
    moves = []
    for i in range(14):
        nxt = app.editor.seg_ranges.get(app.editor.edit_seg_idx + 1) if app.editor.edit_seg_idx is not None else None
        visible = bool(nxt and pt.bbox(nxt[0]) and pt.bbox(f"{nxt[0]} lineend") is not None)
        y0 = pt.yview()[0]
        key(app, pt, "<Down>")
        pump(app, 0.2)
        layout.append((pt.winfo_height(), pt.winfo_rooty(), app.editor.edit_text.winfo_rooty()))
        moves.append((visible, y0, pt.yview()[0]))
    assert len(set(layout)) == 1, f"the layout moved while pressing ↓: {layout}"
    # a segment that is only partly visible is scrolled fully into view: a few pixels, not a jump
    small = 1.5 * app.f["transcript"].metrics("linespace") / max(1, pt.winfo_height()) * (pt.yview()[1] - pt.yview()[0])
    jumped = [(i, y0, y1) for i, (vis, y0, y1) in enumerate(moves) if vis and abs(y1 - y0) > small]
    assert not jumped, f"the transcript scrolled although the next segment was visible: {jumped}"
    assert any(abs(y1 - y0) > 1e-6 for _, y0, y1 in moves) or all(v for v, _, _ in moves)
    # assigning another speaker regroups the paragraphs; merging joins two segments: the open segment stays put
    def screen_y():
        sp = app.editor.word_spans[app.editor.current_span]
        bb = pt.bbox(f"{sp['line']}.{sp['c0']}")
        return bb[1] if bb else None

    d0 = TD.load(docs[0].path)
    k = next(i for i in range(10, len(d0.segments) - 2) if d0.segments[i]["speaker"] != d0.segments[i - 1]["speaker"])
    if lines < 5:  # too small a screen on this CI machine to see a jump; Linux CI runs this at laptop size
        print("    (screen too small here to measure jumps; checked on Linux)")
        y_before = y_after = y_merged = "-"
    else:
        y_before, y_after, y_merged = check_no_jump(app, pt, k, d0, screen_y)
        check_top_stays(app, pt, k, d0)
    app.editor.var_autoplay.set(True)
    ok(f"14 × ↓: layout unchanged; scrolled only when needed; speaker change and merge keep the segment in place "
       f"(y {y_before} → {y_after} → {y_merged})")

    print("[1b2] the keys stay with the transcript after clicking the player and toolbars")
    def click(w):
        w.event_generate("<Enter>")
        w.event_generate("<ButtonPress-1>", x=4, y=4)
        w.event_generate("<ButtonRelease-1>", x=4, y=4)
        pump(app, 0.2)
    app.editor.var_autoplay.set(False)
    for _ in range(40):
        pt.focus_force()
        pump(app, 0.05)
        if app.focus_get() is pt:
            break
    seg0 = app.editor.edit_seg_idx
    native_menus = str(app.tk.call("tk", "windowingsystem")) == "aqua"  # the Mac's own menus wait for a real click
    clicks = (app.btn_fwd, app.btn_back) + (() if native_menus else (app.btn_step,)) + (app.btn_mode_edit, app.editor.btn_checked, app.editor.btn_checked)
    for w in clicks:  # (✓ twice: as it was)
        click(w)
        m = getattr(w, "menu", None)
        if m is not None and m.is_open:
            m.unpost()
            pump(app, 0.2)
        assert app.focus_get() is pt, f"clicking {w.cget('text')!r} took the keys from the transcript: {app.focus_get()}"
    app._player_pause()
    pt.event_generate("<Down>")
    pump(app, 0.3)
    assert app.editor.edit_seg_idx != seg0, "↓ after the clicks did not move on"
    app.editor.cmb_show.event_generate("<<ComboboxSelected>>")
    pump(app, 0.3)
    assert app.focus_get() is pt, f"a choice in Show kept the keys: {app.focus_get()}"
    app.editor.var_autoplay.set(True)
    ok("after ⟲ / ⟳, Step ▾, the Code | Edit switch, ✓ and a Show choice the arrows still go to the transcript")
    # a tooltip does not take the keys (every new window was given them: the tooltip's too, and when it closed the
    # keys went nowhere — on the Mac until a dialog was opened and closed)
    tip = app.btn_fwd.condense_tooltip
    tip._show()
    pump(app, 0.4)
    assert tip.win is not None and app.focus_get() is pt, f"a tooltip took the keys: {app.focus_get()}"
    tip._hide()
    pump(app, 0.3)
    assert app.focus_get() is pt, f"after a tooltip the keys are elsewhere: {app.focus_get()}"
    # Space after clicking ⟳: play / pause, not ⟳ again; Esc in the speed box: back to the transcript, nothing else
    starts = []
    app._player_start = lambda p_, duration=None: starts.append(p_)  # (no sound on CI: count what Space asks for)
    try:
        click(app.btn_fwd)
        pos = app.play_pos
        key(app, app.focus_get() or pt, "<space>")
        pump(app, 0.3)
        assert starts and abs(app.play_pos - pos) < 0.5, ("Space after ⟳ did not play (or pressed ⟳ again)", starts, app.play_pos, pos)
        n_starts = len(starts)
        key(app, app.speed_entry, "<Escape>")
        pump(app, 0.3)
        assert app.focus_get() is pt and len(starts) == n_starts, ("Esc in the speed box should only go back", app.focus_get(), starts)
    finally:
        del app._player_start
        app._player_pause()
    # no button or check box in the main window can take the keys (Space would press it again)
    for w in (app.btn_fwd, app.btn_play, app.speed_scale):
        assert not app.tk.getboolean(app.tk.call("ttk::takefocus", str(w))), f"{w} can take the keys"
    ok("tooltips leave the keys with the transcript; Space after ⟳ plays; Esc in the speed box only goes back")

    print("[1c] Esc while editing")

    # Esc while typing in the segment box: back to the transcript, no play/pause; then ↓ moves on, Return edits again
    app.editor.goto_segment(3)
    pump(app, 0.2)
    app.editor.focus_editor()
    pump(app, 0.2)
    was_playing = app.playing
    if sys.platform != "win32":  # Windows CI gives the app no reliable keyboard focus (see key())
        key(app, app.editor.edit_text, "<Escape>")
        assert app.focus_get() is pt, f"Esc left the focus on {app.focus_get()}"
        assert app.playing == was_playing, "Esc in the segment box must not start or stop playback"
        key(app, pt, "<Down>")
        assert app.editor.edit_seg_idx == 4, app.editor.edit_seg_idx
        key(app, pt, "<Return>")
        assert app.focus_get() is app.editor.edit_text
        key(app, app.editor.edit_text, "<Escape>")
        ok("Esc in the segment box → back to the transcript; ↓ moves on; Return edits again")
        # A Mac sends ↑/↓ with its fn and keypad bits set, and Num Lock adds a bit on Linux; neither is a shortcut
        extra = 0x40 | 0x20 if sys.platform == "darwin" else 0x10
        before = app.editor.edit_seg_idx
        key(app, pt, "<Down>", state=extra)
        assert app.editor.edit_seg_idx == before + 1, (before, app.editor.edit_seg_idx)
        key(app, pt, "<Up>", state=extra)
        assert app.editor.edit_seg_idx == before, (before, app.editor.edit_seg_idx)
        ok("↑/↓ still move between segments with the Mac's fn bit / Num Lock set")
        check_editing_loop(app, pt)
    check_scrollbars(app, pt)
    # the transcript is read-only without state=disabled (switching that laid out all of a long transcript again):
    # typing, pasting and inserting do nothing — Condense's own redraws still work
    assert getattr(pt, "_condense_ro", False), "make_readonly did not install"
    pump(app, 0.3)
    n_before = len(pt.get("1.0", "end-1c"))
    pt.insert("1.0", "QQTYPEDQQ")
    after_insert = pt.get("1.0", "end-1c")
    assert "QQTYPEDQQ" not in after_insert and len(after_insert) == n_before, "insert reached the transcript"
    pt.delete("1.0", "1.5")
    assert len(pt.get("1.0", "end-1c")) == n_before, "delete reached the transcript"
    pt.focus_force()
    pump(app, 0.2)
    pt.event_generate("<Key>", keysym="Q")  # (a key every keyboard has: Windows has no keycode for "§")
    pump(app, 0.2)
    assert len(pt.get("1.0", "end-1c")) == n_before, "a key typed into the transcript"
    assert str(pt.cget("state")) == "normal"
    app.editor.rerender()
    pump(app, 0.3)
    assert pt.get("1.0", "end-1c").strip(), "the redraw wrote nothing"
    ok("the transcript text: read-only (typing and inserting do nothing) without switching its state; redraws work")
    # the footer: one slim row; a small progress bar beside the memory meter only while something runs
    foot_h = app.btn_run.master.master.winfo_height()
    assert foot_h <= 44, ("the footer is tall", foot_h)
    assert not app.progress_bar.winfo_ismapped()
    app._progress(0.43)
    pump(app, 0.2)
    assert app.progress_bar.winfo_ismapped() and app.progress_bar.winfo_width() <= 130
    assert app.progress_bar.winfo_rootx() < app.lbl_memory.winfo_rootx(), "the bar is not beside the memory meter"
    shot(app, "footer-progress")
    app._progress(None)
    pump(app, 0.2)
    assert not app.progress_bar.winfo_ismapped()
    ok(f"footer {foot_h} px high; the small progress bar shows beside Memory while something runs")
    # every export in one place: Export ▾ in the top bar and the Export menu
    labels = [it[0] for it in app._export_items() if it[2]]
    assert app.export_menu.index("end") + 1 == len(app._export_items()), app.export_menu.index("end")
    assert any(x.startswith("Report…") for x in labels) and any(x.startswith("Video…") for x in labels)
    assert app.btn_export.winfo_ismapped() and app.btn_export.winfo_rootx() < app.btn_project.winfo_rootx()
    if app.tk.call("tk", "windowingsystem") != "aqua":  # (a native menu would wait for a click)
        app.btn_export.invoke()
        pump(app, 0.3)
        assert app.btn_export.menu.is_open
        mw = app.btn_export.menu.win
        assert mw.winfo_rootx() + mw.winfo_width() <= app.winfo_rootx() + app.winfo_width() + 2, "the menu runs off the window"
        shot_screen(app, "export-menu")
        app.btn_export.menu.unpost()
        pump(app, 0.2)
    ok(f"Export ▾ in the top bar: {len(labels)} exports in one menu (and the Export menu)")

    print("[2] transcript editor with real key events")
    app.editor.render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    pump(app, 0.5)
    pt = app.editor.preview_text
    content = pt.get("1.0", tk.END)
    assert "paper boat" in content, content[:300]
    assert any(pt.tag_ranges(t) for t in pt.tag_names() if t.startswith("SPK")), "no speaker colours"
    app.editor.goto_segment(2)
    pump(app, 0.8)
    shot(app, "editor")
    # one timeline, under the Transcript and Coding tabs (not Settings / Console)
    assert app.tl_shown and app.tl_frame.winfo_ismapped() and app.timeline.canvas.winfo_height() > 60, "no timeline"
    assert "speaker" in {it[0] for it in app.timeline.items()}, {it[0] for it in app.timeline.items()}
    app.notebook.select(app.tab_settings); pump(app, 0.3)
    assert not app.tl_shown and not app.tl_frame.winfo_ismapped(), "timeline under Settings"
    app.notebook.select(app.tab_preview); pump(app, 0.5)
    assert app.tl_shown and app.tl_frame.winfo_ismapped()
    roster = app._roster()
    key(app, pt, "<Key-2>")
    assert TD.load(docs[0].path).segments[2]["speaker"] == roster[1], TD.load(docs[0].path).segments[2]["speaker"]
    before_multi = [TD.load(docs[0].path).segments[i]["speaker"] for i in (4, 5, 6)]
    app.editor.set_multi_selection([4, 5, 6])
    pump(app)
    shot(app, "multi-select")
    key(app, pt, "<Key-3>")
    d = TD.load(docs[0].path)
    assert {d.segments[i]["speaker"] for i in (4, 5, 6)} == {roster[2]}
    app.editor.clear_multi_selection()
    app._undo()
    pump(app)
    assert [TD.load(docs[0].path).segments[i]["speaker"] for i in (4, 5, 6)] == before_multi
    app._redo()
    pump(app)
    assert {TD.load(docs[0].path).segments[i]["speaker"] for i in (4, 5, 6)} == {roster[2]}
    ok("number keys assign speakers (one and several segments), undo/redo")

    # Modifier shortcuts, as real key events. Mac: ⌃digit assigns, ⌘digit switches tabs. Linux/Windows: Alt+digit
    # assigns, Ctrl+digit switches tabs, and Ctrl+C/Ctrl+I are left alone (copy, insert segment); markers are Ctrl+Shift.
    from condense.gui.widgets import EDIT_MOD, IS_MAC, MOD
    app.editor.goto_segment(3)
    pump(app, 0.2)
    app.editor.focus_editor()
    key(app, app.editor.edit_text, f"<{EDIT_MOD}-Key-4>")
    assert TD.load(docs[0].path).segments[3]["speaker"] == roster[3], "speaker number while typing"
    key(app, app.editor.edit_text, f"<{MOD}-Key-1>")
    assert app.notebook.select() == str(app.tab_settings), "tab shortcut"
    app.notebook.select(app.tab_preview)
    pump(app)
    if not IS_MAC:
        assert not app.bind_all("<Control-Key-c>"), "Ctrl+C is bound app-wide"
        before_text = app.editor.edit_text.get("1.0", "end-1c")
        key(app, app.editor.edit_text, "<Control-Key-c>")
        assert app.editor.edit_text.get("1.0", "end-1c") == before_text, "Ctrl+C changed the text"
    app.editor.focus_editor()
    app.editor.edit_text.mark_set("insert", "end-1c")
    key(app, app.editor.edit_text, "<Control-Shift-Key-L>")
    assert "[laughs]" in app.editor.edit_text.get("1.0", "end-1c"), "marker shortcut"
    app.editor.revert_segment_edit()
    pump(app)
    ok("modifier shortcuts: speaker while typing, tab switching, markers; Ctrl+C left to copy")

    app.editor.goto_segment(7)
    app.editor.var_seg_note.set("Robin shows the drawing to the group")
    app.editor.save_segment_edit()
    assert TD.load(docs[0].path).segment_note(7)  # (a note on a segment: a comment on its words since 0.38)
    app.editor.goto_segment(8)
    app._toggle_cut()
    pump(app)
    assert TD.load(docs[0].path).cuts, "cut not saved"
    assert pt.tag_ranges("CUT"), "cut not shown"
    app.editor.goto_segment(7)
    pump(app, 0.5)
    shot(app, "notes-and-cuts")
    for flt in ("Uncertain", "Not checked", "With notes", "Cut", "All segments"):
        app.editor.var_show_filter.set(flt)
        app.editor.rerender()
        pump(app, 0.1)
    ok("notes, cut (struck through), show filter")

    app._toggle_find()
    app.var_find.set("boat")
    pump(app, 0.3)
    assert pt.tag_ranges("FOUND"), "find did not highlight (variable trace)"
    app._find_step(+1)
    pump(app)
    shot(app, "find")
    app._hide_find()
    before = toplevels(app)
    win, st = app._search_all_dialog()
    pump(app)
    win.destroy()
    ok("find bar (live highlight through the real variable trace), search all transcripts")

    print("[3] dialogs")
    before = toplevels(app)
    app.editor.show_shortcuts()
    w = new_window(app, before)
    shot(app, "shortcuts", w)
    w.focus_force()  # (a key goes to the window with the focus: a new window takes it once it is up)
    pump(app, 0.2)
    w.event_generate("<Escape>")  # every window: Escape closes it (gui/dialogs.py)
    pump(app, 0.2)
    assert not w.winfo_exists(), "Escape didn't close the window"
    # Enter presses the one primary button — from a field, not from a text box; the window opens over the main one
    pressed, cleaned = [], []
    tw = app._dialog("Enter and Escape")
    ent = ttk.Entry(tw)
    ent.pack()
    txt = tk.Text(tw, height=3, width=30)
    txt.pack()
    app._tool(tw, "Other", lambda: pressed.append("other")).pack()
    app._tool(tw, "Do it", lambda: pressed.append("primary"), primary=True).pack()
    tw.protocol("WM_DELETE_WINDOW", lambda: (cleaned.append(1), tw.destroy()))
    pump(app, 0.4)
    ent.focus_force()
    pump(app, 0.1)
    ent.event_generate("<Return>")
    txt.focus_force()
    pump(app, 0.1)
    txt.event_generate("<Return>")
    pump(app, 0.1)
    assert pressed == ["primary"], pressed
    mx, my, mw, mh = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    cx = tw.winfo_rootx() + tw.winfo_width() // 2
    assert abs(cx - (mx + mw // 2)) < 40 and my <= tw.winfo_rooty() <= my + mh, (cx, mx, mw, tw.winfo_rooty(), my, mh)
    txt.focus_force()
    pump(app, 0.1)
    txt.event_generate("<Escape>")  # (from inside the window too)
    pump(app, 0.2)
    assert cleaned == [1] and not tw.winfo_exists(), "Escape didn't close it as its close button does"
    ok("windows: Escape closes (with their own clean-up), Enter presses the primary button (not in a text box), "
       "centred over the main window")
    app.editor.render_doc(TD.load(docs[2].path))  # a session whose speakers have no names yet
    pump(app, 0.3)
    assert app.editor.generic_speakers(), app._roster()
    w_who, ww = app.editor.match_speakers_dialog()
    pump(app, 0.3)
    shot(app, "who-is-who", w_who)
    w_who.destroy()
    app.editor.render_doc(TD.load(docs[0].path))
    pump(app, 0.3)
    before = toplevels(app)
    app.editor.show_speakers_dialog()
    w = new_window(app, before)
    pump(app)
    shot(app, "speakers", w)
    w.destroy()
    # projects: opening a transcript of the study opened its project; the overview scans in the background
    assert app._project_dir() == study.resolve(), app._project_dir()
    assert app.btn_project.cget("text") == "Project: Demo study"
    app._set_project(None)
    win0, _ = app._project_start_dialog()
    pump(app)
    shot(app, "project-start", win0)
    win0.destroy()
    win0, nd = app._new_project_dialog()
    nd["folder"].set(str(study))
    nd["name"].set("Demo study")
    pump(app)
    shot(app, "project-new", win0)
    nd["create"]()  # the folder is already a project: keeps its speakers, opens the overview
    for w in toplevels(app):
        if w.title().startswith("Project —"):
            w.destroy()
    assert app._project_dir() == study.resolve()
    win, st = app._project_overview()
    for _ in range(100):
        pump(app, 0.1)
        if st["rows"]:
            break
    assert len(st["rows"]) == 3, st["lbl"].cget("text")
    days = sorted({st["tree"].set(i, "a:Day") for i in st["tree"].get_children()})
    assert len(st["tree"].get_children()) == 3 and days == ["Day 1 2026-03-12", "Day 2 2026-03-13"], days
    st["filter"].set("day 2")
    pump(app, 0.1)
    assert len(st["tree"].get_children()) == len([r for r in st["rows"] if "Day 2" in r["auto"].get("Day", "")]) >= 1
    st["filter"].set("")
    shot(app, "project-overview", win)
    # a window opened from another window comes to the front with the focus (it used to appear behind its opener)
    if sys.platform != "win32":
        st["tree"].focus_force()
        pump(app, 0.2)
        w_spk, _sp = app._project_speakers_dialog(group="Group 1")
        for _ in range(20):
            pump(app, 0.1)
            if app.focus_get() is not None and app.focus_get().winfo_toplevel() is w_spk:
                break
        assert app.focus_get() is not None and app.focus_get().winfo_toplevel() is w_spk, app.focus_get()
        # stays above the dialog it came from — except on the Mac, where every window is free (to go to another screen)
        want = "" if app._on_aqua() else str(win)
        assert str(w_spk.wm_transient()) == want, (w_spk.wm_transient(), want)
        shot(app, "speakers-groups", w_spk)
        w_spk.destroy()
    w_set, ps = app._project_settings_dialog()
    pump(app)
    shot(app, "project-settings", w_set)
    w_set.destroy()
    app.left_tabs.select(app.tab_project)
    for _ in range(100):
        pump(app, 0.1)
        if app.project_panel.items:
            break
    names = {it["media"].name: it for it in app.project_panel.items.values() if it.get("media") and not it.get("episode")}
    assert names["final_video.mp4"]["row"] is None and names["demo_G1D1.mp4"]["row"] is not None, sorted(names)
    fv_iid = next(i for i, it in app.project_panel.items.items() if it.get("media") and it["media"].name == "final_video.mp4" and not it.get("episode"))
    for _ in range(100):  # lengths are measured in the background
        pump(app, 0.1)
        if app.project_panel.row_text(fv_iid, "length") not in ("…", ""):
            break
    assert app.project_panel.row_text(fv_iid, "length") == "0:02:00", app.project_panel.row_text(fv_iid, "length")
    # a recording without a transcript has a Transcribe button; the switch shows the project
    assert app.project_panel.row_is_button(fv_iid) and app.project_panel.row_text(fv_iid, "chip") == "Transcribe"
    assert "SegOn" in str(app.btn_side_project.cget("style"))
    # clicks on the canvas: a row selects it, a heading folds its day and opens it again
    cv = app.project_panel.canvas
    def click_item(item):
        x0, y0, x1, y1 = cv.bbox(item)
        cv.event_generate("<Button-1>", x=int((x0 + x1) / 2 - cv.canvasx(0)), y=int((y0 + y1) / 2 - cv.canvasy(0)))
        pump(app, 0.2)
    click_item(app.project_panel.rows[fv_iid]["length"])
    assert app.project_panel.sel == [fv_iid], app.project_panel.sel
    head_tag = next(t for t, (kind, _k) in app.project_panel.hit.items() if kind == "head")
    fold_key = app.project_panel.hit[head_tag][1]
    click_item(cv.find_withtag(head_tag)[-1])
    assert fold_key in app.project_panel.folded(), "clicking a day's heading did not fold it"
    click_item(cv.find_withtag(next(t for t, (kind, k) in app.project_panel.hit.items() if kind == "head" and k == fold_key))[-1])
    assert fold_key not in app.project_panel.folded()
    # right-click: Compress is offered for any video
    from condense.gui.popup import PopupMenu as _PM
    _popup, _PM.tk_popup = _PM.tk_popup, lambda self, x, y, entry=None: None  # (built, not opened: the Mac's would wait)
    try:
        app.project_panel.select([fv_iid])
        m = app.project_panel.menu(type("E", (), {"x_root": 300, "y_root": 300})())
        assert "Compress Video…" in m.labels() and "Transcribe 1 Recording(s)…" in m.labels(), m.labels()
    finally:
        _PM.tk_popup = _popup
    # by group: the cards the other way round, and back
    app.project_panel.set_arrange(1)
    pump(app, 0.2)
    shot(app, "project-panel-by-group")
    app.project_panel.set_arrange(0)
    pump(app, 0.3)
    shot(app, "project-panel")
    # moving the side panel's divider settles (on macOS a wrapping label once kept the layout going for ever)
    for tab in (app.tab_tasks, app.tab_project):
        app.left_tabs.select(tab)
        for k in range(6):
            t0 = time.perf_counter()
            app.paned.sash_place(0, 380 + (k % 3) * 70, 0)
            app.update_idletasks()
            app.update()
            assert time.perf_counter() - t0 < 10, "moving the divider did not settle"
    app._restore_sash()
    pump(app, 0.3)
    app.left_tabs.select(app.tab_tasks)
    w_tidy, td = app._tidy_dialog()
    pump(app, 0.3)
    plan = {it["src"].name: it for it in td["plan"]()}
    assert plan["G1D2_I2.mp4"]["ok"] and not plan["IMG_0042.mp4"]["ok"], plan
    shot(app, "tidy", w_tidy)
    w_tidy.destroy()
    win2, sp = app._project_speakers_dialog(study)
    pump(app)
    shot(app, "project-speakers", win2)
    win2.destroy()
    win.destroy()
    # episodes: the session's phases, then the cut-out interview found by its sound
    app.editor.render_doc(TD.load(docs[0].path))
    pump(app, 0.3)
    assert "▶ Phase Dioramas" in pt.get("1.0", tk.END)
    w_link, lk = app._link_clips_dialog()
    assert [p.name for p in lk["clips"]] == ["G1D1_I1.mp4"], lk["clips"]
    lk["find"]()
    for _ in range(300):
        pump(app, 0.1)
        if not lk["busy"] and lk["results"]:
            break
    r = next(iter(lk["results"].values()))
    assert r.get("confident") and abs(r["start"] - 70.0) < 0.1, r
    shot(app, "find-clips", w_link)
    assert lk["add"]() == (1, 0)
    w_link.destroy()
    w_ep, es = app._episodes_dialog()
    pump(app, 0.3)
    iv = [e for e in TD.load(docs[0].path).episodes if e["type"] == "Interview"][0]
    es["select"](iv["id"])
    pump(app, 0.3)
    shot(app, "episodes", w_ep)
    w_ep.destroy()
    app.editor.goto_segment(TD.load(docs[0].path).episode_segments(iv)[0])
    pump(app, 0.6)
    shot(app, "editor-episodes")
    ok("episodes: phases shown, interview clip found at 70.0 s by its sound and added")

    # coding: Code mode with the demo codebook; code a selection for real; stripes; a moment without speech
    from condense.gui.widgets import EDIT_MOD, MOD
    app.editor.render_doc(TD.load(docs[0].path))
    app.notebook.select(app.tab_preview)
    pump(app, 0.3)
    app.editor.goto_segment(9)
    pump(app, 0.3)
    width_edit = app.editor.preview_text.winfo_width()
    key(app, app.editor.preview_text, f"<{MOD}-Key-e>")                    # Edit → Code: ⌘E / Ctrl+E
    pump(app, 1.0)
    assert app.tx_mode == "code" and app.code_mode.visible(), "⌘E did not switch to Code mode"
    assert app.code_mode.state["words"] and app.code_mode.state["resolved"], "Code mode shows nothing"
    assert app.code_mode.text is app.editor.preview_text, "Code mode has a text of its own"  # one transcript
    shown = app.code_mode.folded_strip if app.settings.get("codebook_folded") else app.code_mode.left
    assert shown.winfo_ismapped() and app.code_mode.text.winfo_ismapped(), "no codebook / transcript in Code mode"
    assert app.code_mode.list_panel.winfo_ismapped() and not app.editor.tx_edit_panel.winfo_ismapped(), "Edit mode's panel shown"
    assert app.code_mode.stripes.winfo_ismapped() and not app.editor.check_bar.winfo_ismapped(), "no stripes in the margin"
    def expected_width():  # the codebook's room comes from the video (down to what it keeps), the rest from the text
        shown = app.code_mode.__dict__.get("_column_shown")
        return width_edit - (app.code_mode.column_width(shown) - app.code_mode.__dict__.get("_borrowed", 0))
    assert abs(app.editor.preview_text.winfo_width() - expected_width()) <= 3, (
        "the transcript's width", width_edit, app.editor.preview_text.winfo_width(), expected_width())
    folded0 = bool(app.settings.get("codebook_folded"))
    for fold in (not folded0, folded0):
        app.code_mode.fold_codebook(fold)
        pump(app, 0.4)
        shown = app.code_mode.folded_strip if fold else app.code_mode.left
        assert shown.winfo_ismapped(), ("codebook fold", fold)
        assert abs(app.editor.preview_text.winfo_width() - expected_width()) <= 3, (
            "folding: the transcript's width", fold, app.editor.preview_text.winfo_width(), expected_width())
    ok("one transcript for both modes: Code mode around it (codebook, stripes, codings); the codebook's room from the video, also folded")
    assert app.code_mode.bar.winfo_ismapped() and not app.editor.tx_bar.winfo_ismapped()
    w9 = app.code_mode.state["words"][app.code_mode.state["word"]]
    assert w9[3] == 9, w9                                              # the same place as in Edit mode
    ct = app.code_mode.text
    words = app.code_mode.state["words"]
    first = next(n for n, w in enumerate(words) if w[3] == 9)       # "Green, because green is the colour of the river."
    last = max(n for n, w in enumerate(words) if w[3] == 9)
    ct.tag_add("sel", f"{words[first][0]}.{words[first][1]}", f"{words[last][0]}.{words[last][2]}")
    cb = app.code_mode.codebook()
    feelings = cb.find("Feelings")["id"]
    app.code_mode.tree.selection_set(feelings)
    pump(app, 0.2)
    kid = app.code_mode.apply(feelings)
    assert kid and any(r["id"] == kid for r in app.code_mode.state["resolved"])
    ct.tag_remove("sel", "1.0", "end")
    ct.see(f"{words[first][0]}.0")
    pump(app, 0.5)
    assert app.code_mode.state.get("stripe_hits"), ("no coding stripes drawn", "text h", ct.winfo_height(), ct.yview(),
        "word", ct.dlineinfo(f"{words[first][0]}.{words[first][1]}"), "stripes", app.code_mode.stripes.winfo_width(),
        app.code_mode.stripes.winfo_height(), app.code_mode.stripes.winfo_ismapped(), "list", app.code_mode.list_panel.winfo_height(),
        "timeline", app.tl_frame.winfo_height(), "window", app.winfo_width(), app.winfo_height(),
        "resolved", [(r.get("kind"), r.get("words")) for r in app.code_mode.state.get("resolved") or []][:4])
    # episodes, codes and comments in Code mode: the episode's text tinted with its line in the margin, codes as
    # lines, a comment as ✎ at the end of its line; each can be switched off (Show ▾) and back on
    w9_index = f"{words[first][0]}.{words[first][1]}"
    assert app.code_mode.state.get("ep_spans"), "no episodes in Code mode"
    assert any(str(n).startswith("EPB") for n in ct.tag_names(w9_index)), ("segment 9 not tinted", ct.tag_names(w9_index))
    lines = [i for i in app.code_mode.stripes.find_all() if app.code_mode.stripes.type(i) == "line"]
    assert len(lines) >= 2, ("no episode and code lines in the margin", len(lines))
    # paging through the coded text settles: the margin beside it only widens (narrowing rewrapped the text, which
    # could widen it again — on Linux, paging down in a 5-hour session never returned)
    real_stripes, calls = app.code_mode.draw_stripes, [0]

    def counted_stripes():
        calls[0] += 1
        if calls[0] <= 400:  # (past that: a loop — stop drawing, so the test fails instead of hanging)
            real_stripes()
    app.code_mode.draw_stripes = counted_stripes
    widths = []
    ct.yview_moveto(0.0)
    for _ in range(15):
        ct.yview_scroll(1, "pages")
        app.update()
        widths.append(int(app.code_mode.stripes.cget("width")))
    del app.code_mode.draw_stripes
    assert calls[0] < 400 and widths == sorted(widths), (calls[0], widths)
    ok(f"paging through the coded text settles ({calls[0]} margin redraws for 15 pages; it only widens)")
    ct.tag_add("sel", f"{words[first][0]}.{words[first][1]}", f"{words[last][0]}.{words[last][2]}")
    w_c9, c9 = app._comment_dialog()
    c9["text"].insert("1.0", "Green like the river.")
    k_c9 = c9["save"]()
    pump(app, 0.4)
    ct.tag_remove("sel", "1.0", "end")
    ct.see(f"{words[first][0]}.0")
    pump(app, 0.3)
    assert app.code_mode.state.get("pens_shown", 0) >= 1, ("no ✎ for the comment", app.code_mode.visible(),
        app.code_mode.stripes.winfo_ismapped(), ct.dlineinfo(f"{words[last][0]}.{words[last][2]}"), ct.yview(),
        [r.get("kind") for r in app.code_mode.state.get("resolved") or []], app.code_mode.state.get("pens_shown"))
    pen = app.code_mode.pens[0]
    assert pen.winfo_ismapped() and pen.winfo_x() > 20, (pen.winfo_ismapped(), pen.winfo_x())
    shot(app, "coding-margin")
    for k in ("episodes", "codes", "comments"):
        app.code_mode.var_show[k].set(False)
    pump(app, 0.3)
    assert not app.code_mode.state.get("ep_spans") and not app.code_mode.state.get("stripe_hits") and not app.code_mode.state.get("pens_shown"), "Show ▾ did not hide"
    assert not any(str(n).startswith("EPB") for n in ct.tag_names(w9_index))
    for k in ("episodes", "codes", "comments"):
        app.code_mode.var_show[k].set(True)
    pump(app, 0.3)
    assert app.code_mode.state.get("ep_spans") and app.code_mode.state.get("stripe_hits") and app.code_mode.state.get("pens_shown"), "Show ▾ did not show again"
    assert app.settings.get("cd_show_codes") is True
    assert app.code_mode.remove(k_c9)
    pump(app, 0.3)
    ok("Code mode: an episode tinted with its line, codes as lines, a comment's ✎; Show ▾ hides and shows them")
    shot(app, "coding")
    # speakers in Code mode: the selected words' segments (a real key press)
    roster = app._roster()
    spk10 = app.active_doc.segments[10]["speaker"]
    other = next(k for k, r in enumerate(roster) if r != spk10) + 1
    w10 = [n for n, w in enumerate(app.code_mode.state["words"]) if w[3] == 10]
    ws = app.code_mode.state["words"]
    ct.tag_add("sel", f"{ws[w10[0]][0]}.{ws[w10[0]][1]}", f"{ws[w10[-1]][0]}.{ws[w10[-1]][2]}")
    top_before = app.code_mode.top_word()
    key(app, ct, f"<{EDIT_MOD}-Key-{other}>")
    pump(app, 0.4)
    top_after = app.code_mode.top_word()
    assert top_before and top_after and abs(top_after[0] - top_before[0]) < 0.05 and abs(top_after[1] - top_before[1]) <= app.f["transcript"].metrics("linespace"), (
        "Code mode's view moved", top_before, top_after)
    assert app.active_doc.segments[10]["speaker"] == roster[other - 1], (
        "no speaker from Code mode", app.lbl_status.cget("text"), app.tx_mode, app.code_mode.visible(), ct.tag_ranges("sel"),
        app.code_mode.speaker_segments(), str(app.focus_get()), ct.bindtags(), errors[-1:] if errors else None)
    app._undo()
    pump(app, 0.4)
    assert app.active_doc.segments[10]["speaker"] == spk10
    ct.tag_remove("sel", "1.0", "end")
    w_m, tdlg = app.code_mode.time_dialog(30.0, 36.0)
    pump(app, 0.3)
    shot(app, "coding-moment", w_m)
    w_m.destroy()
    w_e, ce = app.code_mode.edit_code(cb.find("Making")["id"])
    pump(app, 0.3)
    shot(app, "coding-code", w_e)
    w_e.destroy()
    # the timeline: code by time (no dialog), zoomed, with frames of the video; the side panel collapsed for room
    making = cb.find("Making")["id"]
    app._toggle_side_panel(False)
    pump(app, 0.4)
    assert app.side_collapsed and str(app.side_strip.winfo_manager()) == "pack"
    app.play_pos = 40.0
    app.timeline.mark_in()
    app.play_pos = 49.0
    app.timeline.mark_out()
    kt = app.timeline.code_mark(making)
    assert kt and cod.get_coding(app.active_doc, kt)["kind"] == "time"
    app.timeline.set_mark(62.0, 70.0)
    app.timeline.zoom("120")
    deadline = time.time() + 20
    while time.time() < deadline and not any(isinstance(v, tk.PhotoImage) for v in app.timeline.state["thumbs"].values()):
        pump(app, 0.3)
    pump(app, 0.5)
    assert any(isinstance(v, tk.PhotoImage) for v in app.timeline.state["thumbs"].values()), "no frames on the timeline"
    kinds = {it[0] for it in app.timeline.items()}
    assert {"tick", "frame", "speaker", "lane", "bar", "mark"} <= kinds, kinds
    assert len(app.timeline.canvas.find_all()) > 20
    need = app.timeline.state["rows"]["bottom"][1]
    tab_h = app.right_area.winfo_height() - app.tl_frame.winfo_height()
    assert app.timeline.canvas.winfo_height() >= need - 2 or tab_h <= app.timeline.keep() + 40, (
        app.timeline.canvas.winfo_height(), need, tab_h)  # every lane in view (a short screen: the text keeps its room)
    shot(app, "coding-timeline")
    # a comment on the marked range (by time), then the commentary export with frames, written for real
    w_c, cst = app._comment_dialog()
    cst["text"].insert("1.0", "The group tests the raft together; Sam holds it, the others watch.")
    pump(app, 0.3)
    assert not str(w_c.wm_transient()), ("the comment window is tied to the main one (on the Mac: can't go to another screen)", w_c.wm_transient())
    w_c.geometry("+60+80")
    pump(app, 0.3)
    shot(app, "comment", w_c)
    k_c = cst["save"]()
    assert k_c and cod.get_coding(app.active_doc, k_c)["code"] == cod.COMMENT
    pump(app, 0.3)
    w_c2, cst2 = app._comment_dialog(kid=k_c)
    pump(app, 0.4)
    assert app.__dict__.get("_comment_geometry"), "the comment window's place was not kept"
    x_saved = int(app._comment_geometry.split("+")[1])
    assert abs(w_c2.winfo_x() - x_saved) <= 30, (w_c2.winfo_x(), app._comment_geometry)
    w_c2.destroy()
    ok("the comment window is a window of its own (not transient) and opens where the last one was")
    assert cod.COMMENT in app.timeline.lane_codes(app.code_mode.state["resolved"])
    xst = app._report_dialog()                                  # Report…, in blocks of a few minutes
    w_x = xst["win"]
    xst["layout"].set("blocks")
    xst["minutes"].set("1"); xst["frames"].set(1)
    for k_, v_ in xst["include"].items():
        v_.set(k_ in ("comment", "memo"))
    pump(app, 0.3)
    assert xst["layout_options"]["blocks"].winfo_ismapped() and not xst["layout_options"]["overview"].winfo_ismapped()
    shot(app, "report-blocks", w_x)
    out_x = WORK / "commentary.xlsx"
    res_x = xst["go"](target=out_x, wait=True, open_after=False)
    assert out_x.exists() and res_x["rows"] >= 2 and res_x["frames"] >= 1, res_x
    w_x.destroy()
    # workshop sections: the day's agenda for all its groups; the comment report draws them
    w_sec, sst = app._sections_dialog()
    for name, a_, b_ in (("Welcome", "0:00", "0:25"), ("Building", "0:25", "1:20"), ("Presenting", "1:20", "1:56")):
        sst["add"]()
        sst["rows"][-1][1].set(name); sst["rows"][-1][2].set(a_); sst["rows"][-1][3].set(b_)
    if len(sst["modes"]) > 1:
        list(sst["modes"].values())[1].set("shifted")
        list(sst["shifts"].values())[1].set("+0:04")
    pump(app, 0.4)
    shot(app, "sections", w_sec)
    # however long the list (many interview clips), Save stays in view: the window squeezed, the list scrolls
    if sst.get("toggle_clips"):
        sst["toggle_clips"]()
        pump(app, 0.3)
        assert sst["show_clips"], "the clips did not unfold"
    w_sec.geometry(f"{max(600, w_sec.winfo_width())}x420")
    pump(app, 0.5)
    save_btn = next(w for w in w_sec.winfo_children() if isinstance(w, tk.Frame) and any(
        str(c.cget("text")) == "Save" for c in w.winfo_children() if hasattr(c, "cget") and "text" in c.keys()))
    bottom_edge = save_btn.winfo_y() + save_btn.winfo_height()
    assert save_btn.winfo_ismapped() and bottom_edge <= w_sec.winfo_height(), (bottom_edge, w_sec.winfo_height())
    assert int(sst["scroll"].canvas.cget("height")) <= 300
    assert sst["save"]()
    w_sec.destroy()
    ok("workshop sections: an agenda for the day, one group shifted; Save in view in a 420 px window (the list scrolls)")
    # on the timeline: the band under the ruler, the overview, Section zoom
    app.timeline.zoom("whole")
    pump(app, 0.4)
    names = [i[4] for i in app.timeline.items() if i[0] == "section"]
    if names:  # (the open transcript is on that day)
        assert app.timeline.overview.winfo_ismapped(), "no overview strip"
        app.play_pos = 40.0
        app.timeline.zoom("section")
        pump(app, 0.5)
        assert app.timeline.state.get("zoom") == "section"
        shot(app, "timeline-sections")
        app.timeline.zoom("whole")
        pump(app, 0.3)
        ok(f"the timeline shows the sections ({', '.join(names)}); Section zooms to one; the overview strip above")
    txst = app._report_dialog()                                 # Report…, the overview
    w_tx = txst["win"]
    txst["layout"].set("overview")
    pump(app, 0.3)
    assert txst["layout_options"]["overview"].winfo_ismapped() and not txst["layout_options"]["blocks"].winfo_ismapped()
    shot(app, "report-overview", w_tx)
    tx_out = WORK / "timeline.xlsx"
    grid_tx = txst["go"](target=tx_out, open_after=False)
    assert tx_out.exists() and any(r["kind"] == "day" for r in grid_tx["rows"])
    w_tx.destroy()
    ok(f"the timeline overview: {sum(1 for r in grid_tx['rows'] if r['kind'] == 'day')} day(s), {grid_tx['slots']} columns, in Excel")
    # the comment report: each comment as an entry of a Word document, with frames; a spreadsheet beside it
    crst = app._report_dialog()                                 # Report…, one entry each (Word)
    w_cr = crst["win"]
    crst["layout"].set("entries"); crst["sheet"].set(True); crst["frames"].set(2)
    for k_, v_ in crst["include"].items():
        v_.set(k_ in ("comment", "memo"))
    pump(app, 0.4)
    assert not any(f.winfo_ismapped() for f in crst["layout_options"].values())
    shot(app, "comment-report", w_cr)
    out_cr = WORK / "comments.docx"
    res_cr = crst["go"](target=out_cr, wait=True, open_after=False)
    assert out_cr.exists() and res_cr["entries"] >= 1 and res_cr["frames"] >= 1, res_cr
    import zipfile as _zf
    assert "Building" in _zf.ZipFile(out_cr).read("word/document.xml").decode("utf-8"), "no sections in the report"
    assert out_cr.with_suffix(".xlsx").exists()
    w_cr.destroy()
    ok(f"comment report: {res_cr['entries']} entries with {res_cr['frames']} frames in Word, and a spreadsheet")
    # coded passages across the project: the table, a row chosen, the overview, a click on a count, the workbook
    before = toplevels(app)
    rv = app._retrieval_window()
    pump(app, 0.4)
    assert rv["shown"] and len(rv["tree"].get_children()) == len(rv["shown"]), "no coded passages in the table"
    first = rv["tree"].get_children()[0]
    rv["tree"].selection_set(first)
    pump(app, 0.2)
    assert rv["memo"].get("1.0", "end-1c") == rv["shown"][0]["memo"] and rv["detail"].cget("text")
    shot(app, "coded-passages", rv["win"])
    rv["view"].set("overview")
    pump(app, 0.3)
    ovt = rv["overview_tree"]
    assert ovt.winfo_ismapped() and not rv["tree"].winfo_ismapped() and ovt.get_children()
    shot(app, "codes-overview", rv["win"])
    hit = next(c for c in rv["chosen_codes"]() if rv["ov"]["totals"].get(c))
    key0 = next(k for k, _h in rv["ov"]["columns"] if rv["ov"]["counts"][hit].get(k))
    n_cell = rv["open_cell"](hit, key0)
    pump(app, 0.2)
    assert n_cell == rv["ov"]["counts"][hit][key0], (n_cell, rv["ov"]["counts"][hit], key0, rv["column"] if "column" in rv else None)
    assert rv["tree"].winfo_ismapped(), "the table is not back after a click on a count"
    rp = rv["to_report"]()
    pump(app, 0.3)
    shot(app, "report-codes-workbook", rp["win"])
    res_wb = rp["go"](target=WORK / "codes.xlsx", wait=True, open_after=False)
    assert (WORK / "codes.xlsx").exists() and res_wb["rows"] == n_cell, res_wb
    rp["win"].destroy()
    rv["win"].destroy()
    pump(app, 0.2)
    assert len(toplevels(app)) == len(before)
    ok(f"coded passages: {len(rv['rows'])} in a table, the overview by transcript, a count opens its passages, "
       f"Report… as the codes workbook of what is shown")
    # naming recordings by a pattern: the preview, and (if the demo study has recordings to rename) rename + undo
    w_r, rst = app._rename_dialog()
    n_r = rst["preview"](wait=True)
    pump(app, 0.4)
    shot(app, "rename", w_r)
    if n_r:
        open_before = Path(app.active_doc.path)
        res_r = rst["rename"](wait=True)
        pump(app, 0.4)
        assert res_r["files"] >= 1 and Path(app.active_doc.path).exists()
        assert rst["undo"]() == res_r["files"]
        pump(app, 0.4)
        assert Path(app.active_doc.path).resolve() == open_before.resolve(), (app.active_doc.path, open_before)
    w_r.destroy()
    # the picture itself: a still frame, and frames while playing (ffmpeg → PPM → the screen)
    check_video_picture(app)
    check_video_sources(app)
    check_pictures(app)
    # the video in a window of its own is not tied to the main window (on macOS a tied window can't go to another screen)
    pop = app.video.pop_out()
    pump(app, 0.5)
    assert str(app.tk.call("wm", "transient", pop.win._w)) == "", "the video window is transient"
    app.video.pop_in()
    pump(app, 0.2)
    app.timeline.clear_mark()
    app._toggle_side_panel(True)
    pump(app, 0.4)
    assert not app.side_collapsed
    app.code_mode.show_word(12, 0)
    mode_before = app.tx_mode
    key(app, app.code_mode.text, f"<{MOD}-Key-e>")                          # Code → Edit, at the same place
    pump(app, 0.5)
    assert app.tx_mode == "edit" and app.editor.tx_edit_panel.winfo_ismapped() and app.editor.preview_text.winfo_ismapped(), (
        mode_before, app.tx_mode, app.editor.tx_edit_panel.winfo_ismapped(), app.editor.preview_text.winfo_ismapped(), str(app.focus_get()),
        app.lbl_status.cget("text"), errors[-1:] if errors else None)
    assert not app.code_mode.list_panel.winfo_ismapped() and app.editor.edit_seg_idx == 12, app.editor.edit_seg_idx
    ok("Code mode (⌘E): demo codebook, a real selection coded, stripes, speakers by key, moment and code dialogs; "
       "timeline: coded by I/O, zoomed to 2 min with video frames; side panel collapsed and back; ⌘E back to Edit")

    res = app._trim_dialog(video)
    assert res is not None
    win, st = res
    pump(app, 1.5)
    st["set_pos"](20.0)
    st["mark_start"]()
    st["set_pos"](32.0)
    st["mark_end"]()
    pump(app, 1.5)
    shot(app, "trim", win)
    st["close"]()
    pump(app)
    for z in (1.2, 0.9, 1.0):
        app._set_zoom(z, save=False)
        pump(app, 0.1)
    size0 = int(app.f["transcript"].cget("size"))
    app._transcript_size_step(+1)
    app._transcript_size_step(+1)
    pump(app, 0.1)
    assert int(app.f["transcript"].cget("size")) > size0, "transcript text size did not change"
    assert abs(app.var_text_size.get() - app.transcript_scale * 100) < 3, "the slider did not follow the size"
    # every action that moved into a menu is still there
    dropdowns = {}
    def collect(w):
        for c in w.winfo_children():
            if c in (app.code_mode.left, app.code_mode.bar, app.code_mode.list_panel, app.code_mode.folded_strip):
                continue  # Code mode's own menus (its codebook has a More ▾ too)
            if hasattr(c, "menu"):
                dropdowns[c.cget("text")] = c.menu
            collect(c)
    collect(app.tab_preview)
    labels = lambda m: m.labels()
    assert {"Transcript ▾", "Playback ▾"} <= set(dropdowns), sorted(dropdowns)
    assert "Speakers…" in labels(dropdowns["Transcript ▾"]) and "Skip cut parts" in labels(dropdowns["Playback ▾"])
    # the segment editor's ⋯: Save, Revert, Re-transcribe, markers
    assert {"Save", "Re-transcribe this passage…", "Insert marker"} <= set(labels(app.editor.seg_more_menu)), labels(app.editor.seg_more_menu)
    app._set_transcript_size(1.0, save=False)
    ok("shortcuts, speakers, project overview + speakers, trim (with frames from ffmpeg), zoom")

    print("[4] a 3-hour transcript in the real text widget")
    long_doc = demo_data.long_session(WORK)
    t0 = time.perf_counter()
    app.editor.render_doc(TD.load(long_doc.path))
    pump(app, 0.2)
    secs = time.perf_counter() - t0
    assert secs < 60, f"rendering 3 hours took {secs:.1f}s"
    n = len(app.active_doc.segments)
    app.editor.goto_segment(n - 3)
    pump(app, 0.3)
    key(app, pt, "<Key-1>")
    assert TD.load(long_doc.path).segments[n - 3]["speaker"] == app._roster()[0]
    t0 = time.perf_counter()
    app._toggle_cut()
    pump(app, 0.1)
    edit_secs = time.perf_counter() - t0
    ok(f"{n} segments rendered in {secs:.1f}s; an edit near the end takes {edit_secs:.2f}s")

    print("[4b] popup menus")
    from condense.gui.popup import PopupMenu
    on_mac = str(app.tk.call("tk", "windowingsystem")) == "aqua"
    if on_mac:
        # macOS keeps the system's own menus (their tk_popup waits for a choice, so only build one here)
        m = PopupMenu(app)
        m.add_command(label="First", command=lambda: None)
        m.add_separator()
        sub = PopupMenu(app)
        sub.add_command(label="Inner", command=lambda: None)
        m.add_cascade(label="More", menu=sub)
        native = m.native_menu()
        assert m.native() and native.index("end") == 2 and native.type(2) == "cascade"
        ok("popup menus: the system's own on macOS")
    else:
        chosen = []
        m = PopupMenu(app)
        m.add_command(label="First", command=lambda: chosen.append(1))
        m.add_separator()
        sub = PopupMenu(app)
        sub.add_command(label="Inner", command=lambda: chosen.append(2))
        m.add_cascade(label="More", menu=sub)
        m.add_command(label="Off", state="disabled", command=lambda: chosen.append(3))
        x0, y0 = app.winfo_rootx() + 60, app.winfo_rooty() + 60
        m.tk_popup(x0, y0)
        pump(app, 0.3)
        assert m.is_open and m.win.winfo_ismapped() and len(m.rows) == 2  # the disabled entry cannot be chosen
        shot(app, "popup-menu", m.win)
        m.win.event_generate("<ButtonPress-1>", x=-40, y=-40, rootx=m.win.winfo_rootx() - 40, rooty=m.win.winfo_rooty() - 40)
        pump(app, 0.2)
        assert not m.is_open, "a click outside did not close the menu"
        assert app.grab_current() is None, "the menu kept its grab after closing"
        m.tk_popup(x0, y0)
        pump(app, 0.2)
        m.rows[0][2][1].event_generate("<ButtonRelease-1>")
        pump(app, 0.2)
        assert chosen == [1] and not m.is_open
        m.tk_popup(x0, y0)
        pump(app, 0.2)
        m.rows[1][2][1].event_generate("<Enter>")
        pump(app, 0.2)
        assert sub.is_open, "hovering a submenu entry did not open it"
        sub.rows[0][2][1].event_generate("<ButtonRelease-1>")
        pump(app, 0.2)
        assert chosen == [1, 2] and not sub.is_open and not m.is_open and app.grab_current() is None
        pp = app.project_panel.menu(type("E", (), {"y": 0, "x_root": x0, "y_root": y0})())
        pump(app, 0.2)
        assert pp.is_open and "Refresh" in pp.labels()
        pp.unpost()
        ok("popup menus: themed, a click outside closes them, rows and submenus choose, the grab is released")

    print("[5] close")
    app._on_close()
    check_errors()
    unexpected = [d for d in dialogs if d[0] == "showerror"]
    assert not unexpected, unexpected
    ok("closed cleanly; no error dialogs")
    print("REAL TK PASSED")


def check_top_stays(app, pt, k, d0):
    """Giving segments, one after the other, the speaker of the paragraph above (as when sorting out who speaks):
    the first word on screen stays where it is, and the open segment stays in view — no drift that adds up."""
    line_h = app.f["transcript"].metrics("linespace")
    h = pt.winfo_height()
    speaker = d0.segments[k - 1]["speaker"]
    n_done = 0
    for j in range(k, min(k + 3, len(d0.segments))):
        if TD.load(app.active_doc.path).segments[j]["speaker"] == speaker:
            continue
        app.editor.goto_segment(j)
        pump(app, 0.3)
        if n_done == 0:  # the open segment low on the screen, paragraphs above it in view
            app.editor.place_word(app.editor.word_spans[app.editor.current_span]["start"], int(h - 4 * line_h))
            pump(app, 0.2)
        before = app.editor.view_anchor()
        assert before and before.get("top") and before.get("cur"), before
        key(app, pt, f"<Key-{app._roster().index(speaker) + 1}>")
        pump(app, 0.4)
        assert TD.load(app.active_doc.path).segments[j]["speaker"] == speaker
        i_top = app.editor.span_near(before["top"][0])
        y_top = app.editor.word_y(i_top)
        assert y_top is not None and abs(y_top[0] - before["top"][1]) < line_h, f"the view moved: {before['top']} → {y_top}"
        cur = app.editor.word_y(app.editor.current_span)
        assert cur is not None and 0 <= cur[0] and cur[0] + cur[1] <= h, f"the open segment left the screen: {cur}, {h}"
        n_done += 1
    for _ in range(n_done):
        app._undo()
    pump(app, 0.3)
    assert n_done >= 1, "no segment to give the speaker above"
    print(f"    {n_done} segment(s) given the speaker above: the first word on screen stayed, the open one in view")
    return n_done


def check_no_jump(app, pt, k, d0, screen_y):
    app.editor.goto_segment(k)
    pump(app, 0.4)
    sp0 = app.editor.word_spans[app.editor.current_span]
    pt.yview(f"{sp0['line']}.{sp0['c0']}")  # the open segment a line below the top: a jump would show
    pump(app, 0.1)
    pt.yview_scroll(-1, "units")
    pump(app, 0.2)
    y_before = screen_y()
    assert y_before is not None and y_before > 5, (y_before, pt.winfo_height())
    prev_speaker = d0.segments[k - 1]["speaker"]
    key(app, pt, f"<Key-{app._roster().index(prev_speaker) + 1}>")
    pump(app, 0.4)
    assert TD.load(app.active_doc.path).segments[k]["speaker"] == prev_speaker
    y_after = screen_y()
    line_h = app.f["transcript"].metrics("linespace")
    assert y_after is not None and abs(y_after - y_before) <= line_h * 1.5, f"the transcript jumped: {y_before} → {y_after}"
    app.editor.merge_with_next()
    pump(app, 0.4)
    y_merged = screen_y()
    assert y_merged is not None and abs(y_merged - y_before) <= line_h * 2.5, f"merging made the transcript jump: {y_before} → {y_merged}"
    app._undo()
    app._undo()
    pump(app, 0.3)
    return y_before, y_after, y_merged


if __name__ == "__main__":
    main()
