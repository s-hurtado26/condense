"""More videos of one session: an iPad's screen recording that covers part of it (lined up by its sound, or by hand
when it has none), a phone video, clocks that drift apart, switching what the preview shows, and the timeline's lanes."""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
from condense.core import videolink as vl
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
W = media / "sources"
W.mkdir()


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))


NOISE = "anoisesrc=d=90:c=pink:seed=11:a=0.6,volume=eval=frame:volume='0.05+abs(sin(0.29*t)*sin(0.13*t*t/9))'"
room = W / "GH010042.mp4"  # the main camera: 90 s, with the room's sound
ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=90", "-f", "lavfi", "-i", NOISE,
   "-c:v", "libx264", "-g", "50", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", room)
play = W / "GH010042_playback.m4a"
ff("-i", room, "-vn", "-c:a", "aac", "-b:a", "96k", play)
ipad = W / "ScreenRecording_iPad.mov"  # started 20 s into the session, 30 s long, microphone on (the room's sound)
ff("-ss", 20, "-t", 30, "-i", play, "-f", "lavfi", "-i", "testsrc2=size=240x320:rate=30:duration=30",
   "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", ipad)
silent = W / "ScreenRecording_silent.mov"  # the same, microphone off: nothing to compare
ff("-f", "lavfi", "-i", "testsrc2=size=240x320:rate=30:duration=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", silent)

print("[1] core: offsets, coverage, nudging")
assert vl.offset_pieces(-20.0, 90, 30) == [[20.0, 0.0, 30.0]]           # starts 20 s after the transcript
assert vl.offset_pieces(5.0, 90, 200) == [[0.0, 5.0, 90.0]]            # started earlier, longer
assert vl.offset_pieces(-100.0, 90, 30) == []                          # doesn't overlap
assert vl.covered([[20, 0, 30], [50.2, 30.1, 10]], 90) == [(20.0, 60.2)]
assert vl.shift_pieces([[20, 0, 30]], 0.5) == [[20.5, 0.0, 29.5]]      # its first 0.5 s would be before the video
assert vl.shift_pieces([[0, 5, 30]], -0.1) == [[0.0, 5.1, 30.0]]
assert abs(vl.offset_at([[20, 0, 30]], 25) + 20) < 1e-9
ok("an offset gives one piece for the stretch both cover; covered stretches merge; nudging keeps the transcript's stretch")

print("[2] core: an iPad recording with its microphone on is found by its sound")
link = vl.find_extra_link(play, ipad, dur(play), dur(ipad))
assert link["confident"] and len(link["pieces"]) == 1, link
ts, vs, ln = link["pieces"][0]
assert abs(ts - 20.0) < 0.1 and vs == 0.0 and abs(ln - dur(ipad)) < 0.15, link["pieces"]
ok(f"starts at {ts:.2f} s of the transcript (it was 20 s), score {link['score']:.0%}")

print("[3] core: two clocks drifting apart are followed")
drifty = W / "phone_drift.m4a"  # the room's sound, but this device's clock runs 0.6 % slow
ff("-i", play, "-af", "atempo=0.994", "-c:a", "aac", drifty)
pieces, checks = vl.follow_drift(play, drifty, [[0.0, 0.0, 90.0]], step=20.0)
assert len(checks) == 3 and len(pieces) >= 3, (pieces, checks)
offs = [p[1] - p[0] for p in pieces]
assert offs == sorted(offs) and offs[-1] - offs[0] > 0.25, offs  # (0.6 % of 60 s ≈ 0.36 s)
for t in (15.0, 45.0, 75.0):  # where the picture is now taken from: what the slow clock recorded then
    v, _ = vl.to_video_time(pieces, t)
    assert abs(v - t / 0.994) < 0.15, (t, v, t / 0.994)
ok(f"offsets along the way {[round(o, 2) for o in offs]} s: each stretch shows what was recorded then (±0.15 s)")
pieces2, _ = vl.follow_drift(play, play, [[0.0, 0.0, 90.0]], step=20.0)
assert pieces2 == [[0.0, 0.0, 90.0]]
ok("no drift: one piece, unchanged")

print("[4] GUI: add the iPad recording — lined up by sound, shown big (the room's small below it), a lane on the timeline")
out = W / "G1"; out.mkdir()
res = {"segments": [{"start": float(t), "end": float(t) + 4.0, "text": f" Satz {t}.", "speaker": "P0" + str(t % 3),
                     "words": [{"word": f" Satz {t}.", "start": float(t), "end": float(t) + 4.0, "probability": 0.95}]}
                    for t in range(0, 88, 5)]}
d = TD.create(out, "G1", res, "small", {}, {}, {"playback": str(play), "video": str(room)}, {"inputs": [{"path": str(room)}]})
d.save()
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
app.editor.render_doc(TD.load(d.path))
app.video.still(0.0)
scr = app.video.screens["tx"]
assert not scr.tiles  # one video: nothing small below it
app.video.add_video_dialog(str(ipad), wait=True, label="iPad screen")
dd = TD.load(d.path)
vids = dd.videos()
assert len(vids) == 1 and vids[0]["label"] == "iPad screen" and vids[0]["method"] == "matched by sound", vids
assert abs(vids[0]["pieces"][0][0] - 20.0) < 0.1
assert dd.find_video() == room.resolve() or dd.find_video() == room, "the main video stays the transcript's"
assert app.video.selected_video()["id"] == vids[0]["id"] and app.video.preview_media() == ipad.resolve() or app.video.preview_media() == ipad
assert list(scr.tiles) == [""] and scr.caption.cget("text") == "iPad screen ▾"  # the iPad big, the room's video small
assert "starts 0:00:20 after the transcript" in app.lbl_status.cget("text") or "0:00:20 after" in app.lbl_status.cget("text"), \
    app.lbl_status.cget("text")
ok(f"{app.lbl_status.cget('text')}")
app.video.still(10.0)
assert "has no picture for this moment" in app.video.label.cget("text"), app.video.label.cget("text")
assert app.video.map(30.0)[0] is not None and abs(app.video.map(30.0)[0] - 10.0) < 0.15
ok("before the iPad started: 'no picture for this moment'; at 0:30 it shows its 10th second")
items = app.timeline.items()
lanes = app.timeline.state["video_lanes"]
assert [l[1] for l in lanes] == ["GH010042", "iPad screen"] and lanes[1][3], lanes
vbars = [it for it in items if it[0] == "video"]
assert {it[1] for it in vbars} == {0, 1} and "videos" in app.timeline.state["rows"], vbars
ok("the timeline: a lane per video, the shown one marked")

print("[4b] the sound: the transcript's audio, or the iPad's where it recorded (and back at its edges)")
ipad_id = vids[0]["id"]
assert app.video.sound_source(30.0)[0] in (play, play.resolve()) and app.video.sound_choice() == ""
app.video.set_sound_choice(ipad_id)
assert TD.load(d.path).data["sound_from"] == ipad_id
f, at, sw = app.video.sound_source(30.0)
assert f.resolve() == ipad.resolve() and abs(at - 10.0) < 0.15 and abs(sw - (20.0 + 30.0)) < 0.2, (f, at, sw)
f, at, sw = app.video.sound_source(10.0)                    # before it started: the transcript's, until it starts
assert f.resolve() == play.resolve() and at == 10.0 and abs(sw - 20.0) < 0.15, (f, at, sw)
started = []
real_start, real_pos = app._player_start, app._current_pos
app._player_start = lambda pos, duration=None: started.append(round(pos, 2))
app.playing, app._play_until, app._sound_switch_at, app._play_proc = True, None, 20.0, None
app._current_pos = lambda: 20.05
app._player_tick()
assert started == [20.05], started                     # the iPad's stretch began: the player switches over
app._player_start, app._current_pos, app.playing = real_start, real_pos, False
app.video.set_sound_choice("shown")
app.video.select_video(None)
assert app.video.sound_source(30.0)[0].resolve() == play.resolve()  # the main video shown: the transcript's audio
app.video.select_video(ipad_id)
assert app.video.sound_source(30.0)[0].resolve() == ipad.resolve()
app.video.set_sound_choice("")
ok("♪ from the iPad at 0:30 (its 0:10); the transcript's before 0:20, switching there; 'the video shown big' follows the big one")

print("[5] switching: a small video, or a video's lane on the timeline, shows it big")
app.video.select_video(None)
assert app.video.selected_video() is None and app.video.preview_media() in (room, room.resolve())
assert app.video.map(10.0)[0] == 10.0
r = app.timeline.state["rows"]["videos"]
ev = type("E", (), {"x": 2, "y": r[0] + 1 * 11 + 3})()
app.timeline.items()
assert app.timeline.press(ev) == "video" and app.video.selected_video() is not None
ok("a click on a video's lane shows that video big")
app.video.select_video(None)
app.video.stage_update(force=True)
assert list(scr.tiles) == [ipad_id] and scr.tiles[ipad_id].status.cget("text") == "● synced"
scr.tiles[ipad_id].img._binds["<Button-1>"](None)
assert app.video.selected_video()["id"] == ipad_id and list(scr.tiles) == [""]
ok("a click on the small iPad video shows it big (and the room's goes small)")

print("[6] nudging: 0.1 s steps, saved as one change once you stop")
p_before = app.video.selected_video()["pieces"][0]
off_before = p_before[1] - p_before[0]
app.video.nudge_video(+0.1)
save = app.video.nudge_video(+0.1)
assert TD.load(d.path).videos()[0]["pieces"][0] == [round(x, 3) for x in p_before], "saved before you stopped"
save()  # (the stub runs no timers: what the 0.9 s pause would do)
dd = TD.load(d.path)
p0 = dd.videos()[0]["pieces"][0]
assert abs((p0[1] - p0[0]) - (off_before - 0.2)) < 1e-6, (p_before, p0)  # the same picture 0.2 s later
assert abs(app.video.map(30.0)[0] - (30.0 + off_before - 0.2)) < 1e-6
ok(f"two ▸ nudges: picture 0.2 s later → piece {p0}")

print("[7] an iPad recording without sound: asks, then sync by hand")
asked = []
stub_tk2.mb.askyesno = lambda *a, **k: asked.append(a) or True
app.editor.render_doc(TD.load(d.path))
app.play_pos = 40.0
app.video.add_video_dialog(str(silent), wait=True, label="iPad (no mic)")
assert asked and "Sync it by hand" in asked[-1][1], asked
st = app.video.hand_sync
assert st["t"] == 40.0
st["set_to"](12.5)       # the moment in the silent recording that matches 0:40 of the transcript
st["use"]()
dd = TD.load(d.path)
v2 = next(v for v in dd.videos() if v["label"] == "iPad (no mic)")
assert v2["method"] == "synced by hand" and abs(v2["pieces"][0][0] - 27.5) < 1e-6 and v2["pieces"][0][1] == 0.0, v2
assert abs(app.video.map(40.0)[0] - 12.5) < 1e-6
ok(f"its 0:12.5 matched to the transcript's 0:40 → it starts at 0:27.5: {v2['pieces']}")
app.play_pos = 50.0
app.HAND_SYNC_APART_S = 5.0  # (the test's clip is 25 s long: two moments 10 s apart)
st2 = app.video.sync_by_hand_dialog(v2["id"])
st2["set_to"](22.6)      # at the transcript's 0:50 it shows its 0:22.6: its clock runs 1 % fast
st2["use"]()
v2b = next(v for v in TD.load(d.path).videos() if v["id"] == v2["id"])
assert v2b["method"] == "synced by hand at two moments" and len(v2b["anchors"]) == 2 and len(v2b["pieces"]) > 1, v2b
assert abs(app.video.map(45.0)[0] - 17.55) < 0.06  # (between the two: the drift followed)
for t, want in ((40.0, 12.5), (50.0, 22.6)):
    got = app.video.map(t)[0]
    assert abs(got - want) < 0.06, (t, got, want)
ok(f"a second moment by hand (0:50 ↔ its 0:22.6): the drift between them is followed, {len(v2b['pieces'])} pieces")

print("[8] rename, remove, undo")
stub_tk2.sd = getattr(stub_tk2, "sd", None)
from condense.gui import video_sources as vs_mod
vs_mod.simpledialog.askstring = lambda *a, **k: "Tablet"
app.video.rename_video(v2["id"])
assert any(v["label"] == "Tablet" for v in TD.load(d.path).videos())
app.video.remove_video(v2["id"])
assert not any(v["label"] == "Tablet" for v in TD.load(d.path).videos()) and v2["id"] not in [v["id"] for v in app.active_doc.videos()]
assert (silent).exists()
app._undo()
assert any(v["label"] == "Tablet" for v in app.active_doc.videos())
ok("renamed, removed (the file stays), and undo brings it back")

print("[9] the timeline's rows fold away: click a row's name")
app.settings["timeline_folded"] = []
app.timeline.items()
full = app.timeline.state["rows"]["bottom"][1]
head = app.timeline.state["rows"]["videos_head"]
assert app.timeline.press(type("E", (), {"x": 4, "y": head[0] + 3})()) == "fold"
items = app.timeline.items()
rows = app.timeline.state["rows"]
assert "videos" not in rows and rows["bottom"][1] < full and [it for it in items if it[0] == "videohead"], rows
assert not [it for it in items if it[0] == "video"]
fr = rows["frames"]
assert app.timeline.press(type("E", (), {"x": 4, "y": fr[0] + 2})()) == "fold"
items = app.timeline.items()
assert not [it for it in items if it[0] == "frame"] and app.timeline.state["rows"]["frames"][1] - app.timeline.state["rows"]["frames"][0] < 15
assert set(app.settings["timeline_folded"]) == {"videos", "frames"}
small = app.timeline.state["rows"]["bottom"][1]
app.timeline.toggle_fold("videos"); app.timeline.toggle_fold("frames")
app.timeline.items()
assert app.timeline.state["rows"]["bottom"][1] == full and "videos" in app.timeline.state["rows"]
ok(f"videos and video frames folded: {full} → {small} px; open again by the same click (kept in the settings)")
print("[10] Videos & clips: one window for the transcript's own video, the session's others and its clips")
app.editor.render_doc(TD.load(d.path))
st = app._videos_window()
rows = st["rows"]
vids = app.active_doc.videos()
assert "main" in rows and "GH010042" in rows["main"]["title"] and "Show it big" in rows["main"]["actions"], rows.get("main")
for v in vids:
    r = rows[f"video:{v['id']}"]
    assert {"Show it big", "Sync by its sound", "Sync by hand…", "Remove"} <= set(r["actions"]), r
ipad_row = next(r for k, r in rows.items() if k.startswith("video:") and "iPad screen" in r["title"])
assert "matched by sound" in ipad_row["info"] and "0:00:2" in ipad_row["info"], ipad_row["info"]
tab = next(v for v in vids if v["label"] == "Tablet")
moved = W / "moved" / "silent_renamed.mov"
moved.parent.mkdir()
silent.rename(moved)
st["refresh"]()
r = st["rows"][f"video:{tab['id']}"]
assert r["warn"] and "Locate…" in r["actions"] and "moved or deleted" in r["info"], r
assert app._locate_video(tab["id"], str(moved))
st["refresh"]()
r = st["rows"][f"video:{tab['id']}"]
assert not r["warn"] and "synced by hand" in r["info"] and app.active_doc.video_file(next(
    v for v in app.active_doc.videos() if v["id"] == tab["id"])).resolve() == moved.resolve()
ok("rows for the main video and each other video (how synced, what it shows); a moved file found again, its sync kept")
print("\nALL TESTS PASSED")
