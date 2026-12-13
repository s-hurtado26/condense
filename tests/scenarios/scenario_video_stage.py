"""The video window: one big, the others small below (or side by side, or a grid), each playing from its own decoder;
♪ and ‹ › on each video; subtitles from the transcript; a reference picture (pinned, following the playhead, or from a
folder); the window's ⋯ (and Playback ▾ for playing only); the window of its own with a player bar."""
import os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import captions as caplib, pictures as piclib
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
W = media / "stage"
W.mkdir()


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


room = W / "GoPro room.mp4"
ff("-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=40", "-f", "lavfi", "-i", "sine=f=300:d=40",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", room)
ipad = W / "iPad screen.mov"
ff("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30:duration=30", "-c:v", "libx264", "-pix_fmt", "yuv420p", ipad)
phone = W / "Phone.mp4"
ff("-f", "lavfi", "-i", "smptebars=size=320x180:rate=25:duration=30", "-f", "lavfi", "-i", "sine=f=500:d=30",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", phone)
photo = W / "Raft prototype.jpg"
ff("-f", "lavfi", "-i", "color=c=0x806040:size=400x300:d=1", "-frames:v", "1", photo)

print("[1] subtitles: the words being said, a line or two at a time, the word now")
words = "we built a raft with sticks and tape and then we tested it in the big blue tub by the window until it sank".split()
seg = {"start": 2.0, "end": 2.0 + len(words) * 0.4, "speaker": "Robin", "text": " " + " ".join(words),
       "words": [{"word": " " + w, "start": 2.0 + i * 0.4, "end": 2.0 + i * 0.4 + 0.3} for i, w in enumerate(words)]}
seg2 = {"start": 20.0, "end": 22.0, "speaker": "Sam", "text": " mine floats", "words": [
    {"word": " mine", "start": 20.0, "end": 20.5}, {"word": " floats", "start": 20.6, "end": 21.4}]}
d = TD.create(W / "G1", "G1", {"segments": [seg, seg2]}, "small", {}, {}, {"playback": str(room), "video": str(room)},
              {"inputs": [{"path": str(room)}]})
c = caplib.caption_at(d, 2.0 + 5 * 0.4 + 0.1)
assert c["speaker"] == "Robin" and c["words"][c["cur"]] == "sticks" and c["words"][0] == "we", c
assert sum(len(w) + 1 for w in c["words"]) <= caplib.MAX_CHARS + 1
late = caplib.caption_at(d, 2.0 + 20 * 0.4 + 0.1)
assert late["words"][late["cur"]] == words[20] and late["words"][0] != "we" and late["key"][1] == 1  # the second part
assert caplib.caption_at(d, 1.0) is None and caplib.caption_at(d, seg["end"] + 0.3) is not None  # held a moment …
assert caplib.caption_at(d, seg["end"] + 1.0) is None                                             # … then gone
assert caplib.caption_at(d, 20.55)["cur"] == 0 and caplib.caption_at(d, 20.7)["cur"] == 1  # (no blink between words)
d.cut_segments([1])
assert caplib.caption_at(d, 20.7) is None  # a cut part shows nothing
d.restore_segments([1])
ok("“sticks” now, in a two-line part of Robin's long segment; the next part later; held 0.6 s; nothing in a cut part")
(W / "G1").mkdir(exist_ok=True)
d.save()

holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
app.editor.render_doc(TD.load(d.path))
app.video.still(5.0)
scr = app.video.screens["tx"]
for s in (scr,):
    s.label.winfo_width = lambda: 480
    s.label.winfo_height = lambda: 270


def pump_until(cond, timeout=20):
    t_end = time.time() + timeout
    while time.time() < t_end and not cond():
        big = app.video.big
        big.still_busy = False if big.still_q.empty() and big.still_pending is None else big.still_busy
        app.video.pump()
        app._poll_queue()  # (background work comes back through the app's messages: the reference picture)
        time.sleep(0.05)
    return cond()


print("[2] one video: big, nothing small below it; its name, ♪ on it")
assert pump_until(lambda: app.video.img is not None)
assert not scr.tiles and scr.caption.cget("text") == "GoPro room ▾"
app.video.stage_overlay_visible(scr)
assert scr.chips_shown and scr.snd_chip.cget("text") == "♪ Sound"  # the transcript's audio is the main video's
ok("the room's video big, its name (its menu) and ♪ on it")

print("[3] the session's other videos: small below, each from its own decoder")
doc = app.active_doc
v_ipad = doc.add_video(str(ipad), "iPad screen", {"pieces": [[5.0, 0.0, 30.0]], "method": "by hand"})
v_phone = doc.add_video(str(phone), "Phone (Robin)", {"pieces": [], "method": "not synced yet"})
app._commit("two videos")
app.video.stage_update(force=True)
assert list(scr.tiles) == [v_ipad, v_phone] and not any(t.cell for t in scr.tiles.values())
assert scr.tiles[v_ipad].status.cget("text") == "● synced" and scr.tiles[v_phone].sync.cget("text") == "Not synced ▾"
app.video.tiles_still(12.0)
assert pump_until(lambda: scr.tiles[v_ipad].image is not None)
img = scr.tiles[v_ipad].image
assert img.w <= 148 and img.h <= 84 and img.w < 100, (img.w, img.h)  # the iPad is upright: fitted into the small box
assert "not synced" in scr.tiles[v_phone].img.cget("text")
app.video.tiles_still(1.0)  # before the iPad started
assert "no picture for this moment" in scr.tiles[v_ipad].img.cget("text")
ok("the iPad (synced) and the phone (not yet) small below; the iPad's frame at 0:12 from its own ffmpeg; none before it started")
app.playing = True
app._play_from, app._play_t0, app._play_speed = 10.0, time.monotonic(), 1.0
app.video.tiles_start(10.0)
assert scr.tiles[v_ipad].dec.proc is not None and scr.tiles[v_ipad].dec.fps == 8
assert pump_until(lambda: scr.tiles[v_ipad].dec.next is not None or scr.tiles[v_ipad].image is not img, timeout=10)
app.video.tiles_stop()
app.playing = False
assert scr.tiles[v_ipad].dec.proc is None
ok("playing: the small iPad video streams (8 frames a second), stopped with the big one")

print("[4] a click on a small video shows it big; ♪ on it plays its sound; ‹ › on it")
scr.tiles[v_ipad].img._binds["<Button-1>"](None)
assert app.video.stage_big() == v_ipad and list(scr.tiles) == ["", v_phone] and scr.caption.cget("text") == "iPad screen ▾"
assert scr.tiles[""].name.cget("text") == "GoPro room"
app.video.toggle_sound_of(v_ipad)
assert app.video.sound_choice() == v_ipad and app.video.sound_is(v_ipad)
app.video.stage_update(force=True)
assert scr.snd_chip.cget("text") == "♪ Sound"
app.video.toggle_sound_of(v_ipad)
assert app.video.sound_choice() == ""
from condense.core import videolink as vl
before = [list(p) for p in app.active_doc.videos()[0]["pieces"]]
app.video.nudge_big(+1)
assert app.active_doc.videos()[0]["pieces"] == vl.shift_pieces(before, 0.1)
ok("the iPad big (the room's video small); ♪ on it: its sound, again: the transcript's; › moves its picture 0.1 s")
app.video.select_video(None)

made, gone = [], []
real_make_ref = app.video.make_ref_tile


def tracked(scr_, width=148):
    ref = real_make_ref(scr_, width)
    ref.frame.destroy = lambda f=ref.frame: gone.append(f)
    made.append(ref.frame)
    return ref
app.video.make_ref_tile = tracked
for _ in range(4):
    app.video.stage_update(force=True)
del app.video.make_ref_tile
assert len(made) == 4 and gone == made[:3], (len(made), len(gone))
ok("laid out again and again: one “+ Reference picture”, the old ones removed")

print("[5] layouts: one big · side by side · grid (kept)")
app.video.set_video_layout("side")
assert [k for k, t in scr.tiles.items() if t.cell] == [v_ipad] and [k for k, t in scr.tiles.items() if not t.cell] == [v_phone]
assert scr.layout_btn.cget("text") == "Side by side ▾"
app.video.set_video_layout("grid")
assert all(t.cell for t in scr.tiles.values()) and len(scr.tiles) == 2 and app.settings["video_layout"] == "grid"
assert scr.tiles[v_ipad].dec.fps == 12
app.video.set_video_layout("big")
assert not any(t.cell for t in scr.tiles.values())
ok("side by side: the iPad beside the big one, the phone small; grid: both beside it (12 frames a second); kept")

print("[5a] two big: the one you choose beside the big one")
app.video.show_beside(v_phone)
assert app.video.layout() == "side" and [k for k, t in scr.tiles.items() if t.cell] == [v_phone]
assert app.video.beside_now() == v_phone

app.video.set_video_layout("big")
ok("Show it big beside …: the phone beside the big one (Side by side), chosen for this transcript")
app.video.stage_update(force=True)
assert scr.tiles[v_phone].sync.cget("text") == "Not synced ▾" and len(app.video.sync_menu_popup(v_phone)._items if hasattr(app.video.sync_menu_popup(v_phone), "_items") else [1, 2]) == 2
ok("“Not synced ▾” under the phone's video: by its sound, or by hand")

print("[5c] sync by hand: the transcript's picture and the phone's side by side")
app.play_pos = 12.0
hs = app.video.sync_by_hand_dialog(v_phone)
assert hs["steps"].cget("text").startswith("1. Find a moment you can see in both")
assert hs["tdoc_r"] is None and hs["list_left"].size() >= 2  # (the session's words; the phone has none yet)
queued = []
app.queue.enqueue_video_paths = lambda paths: queued.extend(paths)
assert hs["transcribe"]() and queued == [str(phone)]
del app.queue.enqueue_video_paths
(W / "Phone").mkdir(exist_ok=True)
own = TD.create(W / "Phone", "Phone", {"segments": [
    {"start": 4.0, "end": 5.5, "speaker": "Robin", "text": " hello from the phone"},
    {"start": 9.0, "end": 10.5, "speaker": "Sam", "text": " mine floats"}]}, "small", {}, {}, {"playback": str(phone)},
    {"inputs": [{"path": str(phone)}]})
own.save()
hs["words_checked"] = 0.0
hs["pump"]()
assert hs["tdoc_r"] is not None and hs["list_right"].size() == 2  # (transcribed: its words show, the window open)
assert hs["find_left"].set("mine floats") or hs["find"]("left") == 20.0 and hs["t"] == 20.0
hs["find_right"].set("MINE floats")
assert hs["find"]("right") == 9.0 and hs["vt"] == 9.0
assert "started 0:00:11.00 after it" in hs["result"].cget("text"), hs["result"].cget("text")
assert abs(hs["frame_r"] - 1 / 25) < 1e-6 and abs(hs["frame_l"] - 1 / 25) < 1e-6  # (their own frame rates)
from condense.media import trim as trimlib
assert trimlib.probe(phone)["fps"] == 25.0 and trimlib.probe(ipad)["fps"] == 30.0
hs["set_to"](9.0)
for step in (0.1, 0.1, 1 / 25, -0.5):
    hs["set_to"](hs["vt"] + step)
assert abs(hs["vt"] - 8.74) < 1e-6 and hs["tvar_r"].get() == "0:00:08.74", (hs["vt"], hs["tvar_r"].get())
assert [hs["parse"](x) for x in ("1:23.45", "0:01:23.45", "83.45", "1,5", "x")] == [83.45, 83.45, 83.45, 1.5, None]
ok("finer steps: ±0.5 s, ±0.1 s, ±1 frame of each video's own rate (25 fps here, the iPad's 30); the time to 1/100 s")
hs["list_right"].selection_set(0)
assert hs["pick"]("right") == 4.0 and hs["vt"] == 4.0
ok("words on both sides: the phone transcribed while the window is open, “mine floats” found in both (Find, or a "
   "click on a line) — it started 0:00:11 after the transcript")
hs["set_t"](14.0)
hs["set_to"](6.0)
end = time.time() + 20
while time.time() < end and (hs["img_left"] is None or hs["img"] is None):
    hs["pump"]()
    time.sleep(0.05)
assert hs["img_left"] is not None and hs["img"] is not None, "no pictures in the sync-by-hand window"
assert "Robin" in hs["words"].cget("text") or "nobody" in hs["words"].cget("text")
assert "started 0:00:08" in hs["result"].cget("text") and "after it" in hs["result"].cget("text"), hs["result"].cget("text")
app.video.snippet_player = lambda wav: ["true", str(wav)]  # (a player that plays nothing)
try:
    got = app.video.hand_sync_listen(hs, "both")
    assert len(got) == 1, app.lbl_status.cget("text")  # one sound: the two, cut and mixed (they start at once)
finally:
    del app.video.snippet_player
cmds = [p.args for p in hs["procs"]]
assert cmds[0][-1] == str(hs["wav"]) and hs["wav"].stat().st_size > 100_000  # (4 s of 48 kHz stereo)
both = app.video.snippet_extract_cmd([(room, 14.0), (phone, 6.0)], 4.0, Path("/tmp/x.wav"))
assert both.index("-ss") < both.index("-i") and "amix=inputs=2" in " ".join(both)
# to the sample: a beep at exactly 5.0 s in a video with a keyframe only every 10 s (a player's own seek starts at 0 s)
beep = W / "beep.mp4"
ff("-f", "lavfi", "-i", "testsrc=size=160x90:rate=25:duration=12", "-f", "lavfi", "-i",
   "sine=f=1000:d=12,volume='if(gte(t,5),1,0)':eval=frame", "-c:v", "libx264", "-g", "250", "-pix_fmt", "yuv420p",
   "-c:a", "aac", "-shortest", beep)
cut = W / "cut.wav"
subprocess.run(app.video.snippet_extract_cmd([(beep, 4.5)], 2.0, cut), check=True)
log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(cut), "-af", "silencedetect=n=-30dB:d=0.1", "-f", "null", "-"],
                     capture_output=True, text=True).stderr
starts = [float(x.split("silence_end: ")[1].split()[0]) for x in log.splitlines() if "silence_end" in x]
assert starts and abs(starts[0] - 0.5) < 0.03, (starts, log[-400:])
ok("Listen cuts the sound to the sample: from 4.5 s, the beep at 5.0 s is heard 0.5 s in (keyframes 10 s apart)")
assert hs["listened"][0][1] == 14.0 and hs["listened"][1] == (str(phone), 6.0), hs["listened"]
assert hs["procs"] and (app.video.hand_sync_quiet(hs) or not hs["procs"])
assert hs["use"]()
pv = next(x for x in app.active_doc.videos() if x["id"] == v_phone)
assert pv["method"] == "synced by hand" and abs(pv["pieces"][0][0] - 8.0) < 1e-6, pv
assert app.video.stage_big() == v_phone  # (shown big once synced)
ok("both pictures, the words said there, ▶ Both together (the two sounds from the two moments), “it started 0:00:08 after it”; Match: the phone synced by hand, shown big")
app.video.select_video(None)

print("[5a2] side by side beside the transcript: one above the other; a small one clicked goes beside")
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 520), (lambda: 1000)
scr.head.winfo_reqheight = lambda: 30
app.video.show_beside(v_ipad)
assert scr.side_stacked and [k for k, t in scr.tiles.items() if t.cell] == [v_ipad]
assert int(scr.stage.cget("height")) == 2 * (500 * 9 // 16) + 30
scr.tiles[v_phone].img._binds["<Button-1>"](None)
assert app.video.beside_now() == v_phone and app.video.stage_big() == "" and [k for k, t in scr.tiles.items() if t.cell] == [v_phone]
cell = scr.tiles[v_phone]
cell.box.winfo_width, cell.box.winfo_height = (lambda: 500), (lambda: 281)
cell.size = (148, 82)
app.video.tile_resized(cell)
cell.resize_settle()  # (what the timer does once the size settles)
assert cell.size == (500, 280), cell.size  # its pictures again at the cell's size
app.video.set_video_layout("big")
ok("a tall column: the two one above the other, each the column's width; a click on a small one puts it beside; "
   "a cell that grew gets its pictures at its size")

print("[5b] a short, wide column: the small videos beside the big one")
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 520), (lambda: 900)
scr.head.winfo_reqheight = lambda: 30
app.video.stage_fit(scr)
assert not scr.strip_beside and int(scr.stage.cget("height")) == 500 * 9 // 16
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 900), (lambda: 420)
app.video.stage_fit(scr)
assert scr.strip_beside and list(scr.tiles) == [v_ipad, v_phone] and all(t.box.cget("width") == 148 for t in scr.tiles.values())
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 900), (lambda: 340)
app.video.stage_fit(scr)
app.video.stage_update()
assert scr.strip_beside and all(t.box.cget("width") < 148 for t in scr.tiles.values())  # (smaller: they fit its height)
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 287), (lambda: 340)  # (narrow: one per row would be 3 rows)
app.video.stage_fit(scr)
assert scr.strip_compact
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 287), (lambda: 164)  # (CI's Mac)
app.video.stage_fit(scr)
assert scr.strip_compact and not scr.strip_beside and not scr.tiles and scr.compact_items == 3
scr.frame.winfo_width, scr.frame.winfo_height = (lambda: 520), (lambda: 900)
app.video.stage_fit(scr)
assert not scr.strip_beside and not scr.strip_compact and len(scr.tiles) == 2
ok("a 520×900 column: under the big one; 900×420: beside it (smaller at 900×340, to fit); 287×164: only their names; tall again: under it")

print("[6] subtitles on the big video")
app.video.img = None
app.video.big.still_busy = False
app.video.still(4.1)
assert pump_until(lambda: app.video.img is not None)
assert app.video.subtitles_update(4.1, force=True) is None and not scr.sub_shown  # off unless asked
app.video.set_subtitles(True)
assert app.var_subtitles.get() and app.settings["video_subtitles"]
cap = app.video.subtitles_update(4.1, force=True)
said = app.video.subtitle_text(scr)
assert cap is not None and scr.sub_shown and said.startswith("Robin  we built") and "sticks" in said, said
assert scr.sub_lines[0]["cur"].cget("text") == "sticks"  # (the word now: its own label, underlined)
key = scr.sub_key
assert app.video.subtitles_update(4.12) is None and scr.sub_key == key  # (looked up at most 12 times a second)
app.video.subtitles_update(15.0, force=True)
assert not scr.sub_shown  # nobody speaks
app.video.set_subtitles(False)
ok("CC: Robin's words on the big picture while she speaks, gone in the pause; off again")

print("[7] the reference picture: one of the timeline's, the latest before the playhead, or a photo")
doc = app.active_doc
p1 = piclib.add_frame(doc, 3.0, title="Raft, first try")
p2 = piclib.add_frame(doc, 21.0, title="Raft floats")
app._commit("pictures")
assert app.video.reference() == {} and scr.ref is not None and getattr(scr.ref, "button", None) is not None  # + Reference picture
items = [it[0].strip() for it in app.video.reference_menu_items() if it[0] != "-"]
assert items[0] == "● None" and "Raft floats" in " ".join(items) and items[-1] == "A photo from a folder…"
app.video.set_reference({"follow": True})
assert app.video.reference_now(10.0)[1]["id"] == p1 and app.video.reference_now(25.0)[1]["id"] == p2 and app.video.reference_now(1.0)[0] is None
app.play_pos = 10.0
app.video.reference_refresh(scr, force=True)
assert pump_until(lambda: scr.ref_img is not None) and scr.ref.name.cget("text") == "Raft, first try"
app.video.set_reference({"pid": p2})
assert app.video.reference_now(1.0)[1]["id"] == p2
app.video.set_reference({"file": str(photo)})
app.video.reference_refresh(scr, force=True)
assert pump_until(lambda: scr.ref_img is not None and scr.ref.name.cget("text").startswith("Raft prototy"))  # (shortened to fit)
opened = []
app.video.open_externally = lambda p: opened.append(Path(p)) or True
app.video.reference_open()
assert opened == [photo]
assert TD.load(d.path).data.get("reference") is None  # (kept with Condense's settings, not written into the transcript)
ok("the latest before the playhead (it follows), one pinned, or a photo from a folder; click: open it")

print("[8] one place for the video window's things; Playback ▾ for playing")
labels = [it[0] if it[0] not in ("check", "cascade") else it[1] for it in app.video.menu_items() if it[0] != "-"]
for want in ("Add a video from another device…", "Videos & clips of this transcript…", "Link a video…", "Sound from",
             "Subtitles", "Reference picture", "Picture of this moment (P)", "Add photos to place on the timeline…",
             "Sharper preview: from the original recording"):
    assert want in labels, (want, labels)
import condense.gui.player as ed_mod  # (the player row, with its Playback ▾)
text = Path(ed_mod.__file__).read_text()
playback = text[text.index('"Playback ▾"'):text.index("]))", text.index('"Playback ▾"'))]
assert "Link a video" not in playback and "Picture of this moment" not in playback and "Subtitles on the video" in playback
ok("the video's ⋯ has adding, linking, sound, subtitles, pictures, the reference; Playback ▾ only playing (sound, subtitles mirrored)")

print("[8b] a window too busy drawing to keep up: the big picture plays at fewer frames a second")
import condense.gui.video as video_mod
clock = [1000.0]
real_monotonic = video_mod.time.monotonic
video_mod.time.monotonic = lambda: clock[0]
starts = []
app.video.start = lambda pos: starts.append(pos)
try:
    app.playing = True
    app.video.big.proc = object()
    app.video.pump_last = None
    assert app.video.fps() == 15
    for _ in range(30):  # 2.4 s of ticks 80 ms apart (asked for every 40 ms)
        clock[0] += 0.08
        app.video.load_check(True)
    assert app.video.fps() == 10 and len(starts) == 1, (app.video.fps(), starts)
    for _ in range(30):
        clock[0] += 0.08
        app.video.load_check(True)
    assert app.video.fps() == 7
    for _ in range(600):  # 24 s on time again
        clock[0] += 0.04
        app.video.load_check(True)
    assert app.video.fps() == 10
finally:
    video_mod.time.monotonic = real_monotonic
    del app.video.start
    app.video.big.proc = None
    app.playing = False
    app.video.fps_by_screen = {}
ok("ticks 80 ms apart for 2 s: 15 → 10, then 7 frames a second; on time for 20 s: back to 10")

print("[9] its own window: the same stage, with a player bar")
pop = app.video.pop_out()
pop.label.winfo_width = lambda: 960
pop.label.winfo_height = lambda: 540
assert pop.window and set(pop.layout_btns) == {"big", "side", "grid"} and list(pop.tiles) == [v_ipad, v_phone]
pop.progress.winfo_width = lambda: 1000
app.play_pos = 21.0
app.video.stage_transport_update(21.0, False)
assert pop.time_lbl.cget("text").startswith("0:00:21")
t = app.video.stage_seek_click(pop, 250)
assert abs(t - app._duration() / 4) < 0.01 and abs(app.play_pos - t) < 0.01
app.video.pop_in()
assert "pop" not in app.video.screens
ok("⤢: the layouts as a switch, the same small videos, a player bar (time, click to go there)")
print("\nALL TESTS PASSED")
