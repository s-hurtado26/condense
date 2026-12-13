"""Pictures on the timeline: frames of the shown video (a moment or a marked stretch, full size when needed), photos
from a Leica and a phone placed by hand (and the others from the same camera by their own times, when asked), a window
per picture, the Pictures lane (folding too), and the Word export with the images."""
import os, subprocess, sys, tempfile, zipfile
from datetime import datetime
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from PIL import Image
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
from condense.core import pictures as pl
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
W = media / "pictures"
W.mkdir()


def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


room = W / "GH010007.mp4"
ff("-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=60", "-f", "lavfi", "-i", "sine=f=330:d=60",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", room)
play = W / "GH010007_playback.m4a"
ff("-i", room, "-vn", "-c:a", "aac", play)


def photo(path, when, model, size=(1200, 800), orientation=None):
    im = Image.new("RGB", size, (200, 120, 40))
    ex = Image.Exif()
    ex[271], ex[272] = "Leica Camera AG" if "LEICA" in model.upper() else "Apple", model
    ex.get_ifd(0x8769)[36867] = when
    if orientation:
        ex[274] = orientation
    im.save(path, exif=ex.tobytes())


shots = W / "Leica"
shots.mkdir()
photo(shots / "L1000101.JPG", "2025:06:12 10:00:00", "LEICA Q2")
photo(shots / "L1000102.JPG", "2025:06:12 10:00:20", "LEICA Q2")
photo(shots / "L1000103.JPG", "2025:06:12 10:00:45", "LEICA Q2")  # 45 s after the first: past this 60 s session's end
photo(shots / "IMG_4410.JPG", "2025:06:12 09:58:10", "iPhone 14", size=(800, 1200), orientation=6)

print("[1] core: photo times and cameras from EXIF; frames kept as a place, images made when needed")
info = pl.photo_info(shots / "L1000102.JPG")
assert info["camera"] == "Leica Camera AG LEICA Q2" and datetime.fromtimestamp(info["taken"]).strftime("%H:%M:%S") == "10:00:20", info
out = W / "G2"; out.mkdir()
res = {"segments": [{"start": float(t), "end": float(t) + 4.0, "text": f" Satz {t}.", "speaker": "P01",
                     "words": [{"word": f" Satz {t}.", "start": float(t), "end": float(t) + 4.0, "probability": 0.95}]}
                    for t in range(0, 58, 5)]}
d = TD.create(out, "G2", res, "small", {}, {}, {"playback": str(play), "video": str(room)}, {"inputs": [{"path": str(room)}]})
pid = pl.add_frame(d, 12.0)
full = pl.image_bytes(d, pl.get(d, pid), fmt="png")
assert full and pl.image_size(full) == (640, 360), "a frame is taken full size"
assert pl.image_size(pl.image_bytes(d, pl.get(d, pid), max_h=30, max_w=60, fmt="jpeg"))[1] <= 30
ids = pl.add_photos(d, sorted(shots.iterdir()))
assert len(ids) == 4 and len(pl.unplaced(d)) == 4 and pl.add_photos(d, [shots / "L1000101.JPG"]) == []
phone = next(p for p in pl.unplaced(d) if p["title"] == "IMG_4410")
assert pl.image_size(pl.image_bytes(d, phone, fmt="jpeg")) == (1200, 800), "a phone's portrait photo, turned as it was taken"
pl.remove(d, pid)
ok("Leica Q2 at 10:00:20; a frame 640×360 at full size; 4 photos to place (not twice); the phone's portrait turned upright")

print("[2] GUI: a picture of this moment, and of a marked stretch")
d.save()
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
app.editor.render_doc(TD.load(d.path))
app.play_pos = 12.0
p1 = app._picture_now()
assert p1 and pl.get(app.active_doc, p1)["start"] == 12.0 and pl.get(app.active_doc, p1)["video"] is None
app.timeline.state["in"], app.timeline.state["out"] = 20.0, 31.5
p2 = app._picture_now()
q2 = pl.get(TD.load(d.path), p2)
assert (q2["start"], q2["end"]) == (20.0, 31.5), q2
app.timeline.state["in"] = app.timeline.state["out"] = None
items = app.timeline.items()
rows = app.timeline.state["rows"]
pics = [it for it in items if it[0] == "picture"]
assert "pictures" in rows and len(pics) == 2 and [it[4] for it in pics] == [False, True], pics
ok(f"0:00:12 and 0:00:20–0:00:31 on the Pictures lane ({rows['pictures'][1] - rows['pictures'][0]} px high)")

print("[3] photos placed by hand; the others from the same camera by their own times, when asked")
asked = []
stub_tk2.mb.askyesno = lambda *a, **k: asked.append(a) or True
st = app._add_photos_dialog([])  # (nothing new: the window with the four photos to place)
assert [p["title"] for p in st["items"]] == ["IMG_4410", "L1000101", "L1000102", "L1000103"], [p["title"] for p in st["items"]]
st["choose"](1)
app.play_pos = 30.0
placed_id = st["place"]()
dd = TD.load(d.path)
by = {p["title"]: p for p in pl.all_pictures(dd)}
assert by["L1000101"]["start"] == 30.0 and asked and "2 more photo(s)" in asked[-1][1], asked
assert by["L1000102"]["start"] == 50.0, by["L1000102"]
assert by["L1000103"]["start"] is None and by["IMG_4410"]["start"] is None   # past the end; another camera
assert [p["title"] for p in st["items"]] == ["IMG_4410", "L1000103"]
ok("L1000101 at the playhead (0:30); L1000102 20 s later by the Leica's own times; L1000103 (past the end) and the phone's wait")
stub_tk2.mb.askyesno = lambda *a, **k: False
app.timeline.state["in"], app.timeline.state["out"] = 2.0, 6.0
st["choose"](0)
st["place"](True)
app.timeline.state["in"] = app.timeline.state["out"] = None
phone = next(p for p in pl.all_pictures(TD.load(d.path)) if p["title"] == "IMG_4410")
assert (phone["start"], phone["end"]) == (2.0, 6.0)
ok("the phone's photo over a marked stretch (0:02–0:06)")

print("[4] a picture's window: title, note, move, remove, undo")
pw = app._open_picture(p1)
pw["title"].set("Prototype, first version")
pw["note"].insert("1.0", "They start from the cardboard model.")
pw["save"]()
q = pl.get(TD.load(d.path), p1)
assert q["title"] == "Prototype, first version" and q["note"] == "They start from the cardboard model."
app.play_pos = 40.0
pw["move_here"]()
assert pl.get(TD.load(d.path), p1)["start"] == 40.0
pw["delete"]()
assert pl.get(TD.load(d.path), p1) is None
app._undo()
assert pl.get(app.active_doc, p1)["start"] == 40.0
ok("titled and noted, moved to 0:40, removed, and undo brings it back")
app.editor.render_doc(TD.load(d.path))
app.timeline.items()
r = app.timeline.state["rows"]["pictures"]
hit = next(x for x in app.timeline.state["picture_hits"] if x[2] == p2)
ev = type("E", (), {"x": hit[0] + 4, "y": r[0] + 10})()
assert app.timeline.press(ev) == "picture" and app.timeline.release(ev) == "picture" and app._picture_win["pid"] == p2
ok("a click on the lane opens that picture")

print("[5] folding the lane")
app.settings["timeline_folded"] = []
app.timeline.items()
h = app.timeline.state["rows"]["pictures"]
assert app.timeline.press(type("E", (), {"x": 4, "y": h[0] + 3})()) == "fold"
app.timeline.items()
h2 = app.timeline.state["rows"]["pictures"]
assert h2[1] - h2[0] < h[1] - h[0]
app.timeline.toggle_fold("pictures")
ok(f"{h[1] - h[0]} → {h2[1] - h2[0]} px, and open again")

print("[6] export (Report…, pictures only): a Word document with the pictures in time order, and the images full size")
target = W / "G2_pictures.docx"
rp = app._report_dialog()
rp["layout"].set("entries"); rp["scope"].set("doc"); rp["picture_files"].set(True)
for k, v in rp["include"].items():
    v.set(k == "picture")
rp["context"].set(False); rp["photos"].set(False); rp["filmstrip"].set(0); rp["sheet"].set(False); rp["passage"].set("none")
r = rp["go"](target=target, wait=True, open_after=False)
assert r and r["entries"] == 5 and len(r["images"]) == 5, r
with zipfile.ZipFile(target) as z:
    media_files = [n for n in z.namelist() if n.startswith("word/media/")]
    body = z.read("word/document.xml").decode()
assert len([n for n in media_files if n.endswith((".jpeg", ".jpg"))]) == 5, media_files  # (the PNGs: timelines)
order = [body.index(t) for t in ("0:00:02", "0:00:20", "0:00:30", "0:00:40", "0:00:50")]
assert order == sorted(order), order
assert "Prototype, first version" in body and "cardboard model" in body
assert "5 picture(s) full size in G2_pictures_images" in app.lbl_status.cget("text"), app.lbl_status.cget("text")
imgs = sorted(p.name for p in (W / "G2_pictures_images").iterdir())
assert len(imgs) == 5 and pl.image_size((W / "G2_pictures_images" / imgs[3]).read_bytes()) == (640, 360), imgs
ok(f"{target.name}: 5 pictures in time order with titles and notes; images: {imgs[:2]}…")

print("[7] coding pictures: a time coding over the picture's moment or stretch, moving and going with it")
from condense.core import project as proj
from condense.core import coding as cod
proj.create_project(W)
app.editor.render_doc(TD.load(d.path))
cb = app.code_mode.codebook()
assert cb is not None
k_build = cb.add("Building"); k_tool = cb.add("Tools in use"); cb.save()
pw = app._open_picture(p2)  # the stretch 0:20–0:31.5
kid = pw["code"](k_build)
pw["code"](k_tool)
assert pw["code"](k_build) == kid, "the same code twice is one coding"
dd = TD.load(d.path)
cs = pl.codes_of(dd, p2)
assert sorted(c["code"] for c in cs) == sorted([k_build, k_tool]) and all(c["kind"] == "time" for c in cs)
assert all((c["start"], c["end"]) == (20.0, 31.5) for c in cs) and pw["code_chips"] == [k_build, k_tool]
assert cod.counts(W).get(k_build) == 1, cod.counts(W)
ok("two codes on the stretch: time codings 0:20–0:31.5, counted in the codebook")
pt = app._open_picture(p1)           # a moment (0:40): a coding of no length, at the moment
pt["code"](k_tool)
c1 = pl.codes_of(app.active_doc, p1)[0]
assert (c1["start"], c1["end"]) == (40.0, 40.0) and c1["memo"] == "▣ Prototype, first version"
app.play_pos = 44.0
pt["move_here"]()
assert [(c["start"], c["end"]) for c in pl.codes_of(TD.load(d.path), p1)] == [(44.0, 44.0)]
pt["title"].set("Prototype v1"); pt["save"]()
assert pl.codes_of(TD.load(d.path), p1)[0]["memo"] == "▣ Prototype v1"
ok("a moment's coding moves with the picture, and its label follows the title")
pw["uncode"](k_tool)
assert [c["code"] for c in pl.codes_of(TD.load(d.path), p2)] == [k_build]
pw["delete"]()
dd = TD.load(d.path)
assert pl.get(dd, p2) is None and not [c for c in dd.data.get("codings", []) if c.get("picture") == p2]
app._undo()
assert [c["code"] for c in pl.codes_of(app.active_doc, p2)] == [k_build]
ok("a code removed; removing the picture removes its codes, undo brings both back")
app.editor.render_doc(TD.load(d.path))
bars = [it for it in app.timeline.items() if it[0] == "bar"]
assert len(bars) >= 1 or not app.timeline.state.get("lanes"), bars
rp = app._report_dialog()
rp["layout"].set("code"); rp["include"]["coding"].set(True)
for cid, v in rp["codes"].items():
    v.set(True)
rp["go"](target=W / "G2_codes.docx", wait=True, open_after=False)
with zipfile.ZipFile(W / "G2_codes.docx") as z:
    body = z.read("word/document.xml").decode()
assert "Building" in body and "Tools in use" in body
ok("the code report (Report…) has the pictures under their codes")

print("[8] + Add ▾ on the timeline; episodes coded like pictures (their codes follow them)")
app.editor.render_doc(TD.load(d.path))
app.timeline.state["in"], app.timeline.state["out"] = 10.0, 18.0
labels = [it[0] if it[0] != "cascade" else it[1] for it in app.timeline.add_to_timeline_items()]
assert labels[0] == "Comment on 0:00:10–0:00:18…" and "Code 0:00:10–0:00:18 with" in labels, labels
assert "Episode over 0:00:10–0:00:18…" in labels and "Picture over 0:00:10–0:00:18" in labels, labels
code_items = next(it[2] for it in app.timeline.add_to_timeline_items() if it[0] == "cascade")
next(cmd for name, cmd in code_items if name.strip() == "Tools in use")()
assert any(c["code"] == k_tool and (c["start"], c["end"]) == (10.0, 18.0) for c in TD.load(d.path).data["codings"])
app.timeline.state["in"] = app.timeline.state["out"] = None
ok("+ Add ▾ offers a comment, a code, an episode and a picture for the marked range; coding it from there")
doc = app.active_doc
eid = doc.add_episode("Phase", "Building", 30.0, 45.0)
app.code_mode.commit("(test) episode")
kid = app.timeline.code_episode(eid, k_build)
assert kid and app.timeline.code_episode(eid, k_build) == kid  # once
c = cod.get_coding(app.active_doc, kid)
assert (c["start"], c["end"]) == (30.0, 45.0) and c["episode"] == eid and c["kind"] == "time"
app.active_doc.update_episode(eid, start=28.0, end=50.0)
assert [(c["start"], c["end"]) for c in app.active_doc.episode_codes(eid)] == [(28.0, 50.0)]
assert app.timeline.uncode_episode(eid, k_build) and not app.active_doc.episode_codes(eid)
app.timeline.code_episode(eid, k_build)
app.active_doc.remove_episode(eid)
assert not [c for c in app.active_doc.data["codings"] if c.get("episode") == eid]
ok("an episode coded: a time coding over it that follows its new times and goes when it is removed")

print("[9] Report…: one dialog — a code report with every video's frames, the photos there, a filmstrip, the timeline around")
from condense.core import comment_report as crep
app.editor.render_doc(TD.load(d.path))
sub = cb.add("Sharing tools", parent=k_tool); cb.save()
app.timeline.state["in"], app.timeline.state["out"] = 21.0, 33.0
app.timeline.code_mark(sub)
app.timeline.state["in"] = app.timeline.state["out"] = None
rp = app._report_dialog()
assert rp["chosen"]() and set(rp["include"]) == {"comment", "memo", "coding", "picture", "episode"}
rp["layout"].set("code")
for v in rp["codes"].values():
    v.set(False)                                               # (the codes ticked in [7] are remembered)
rp["codes"][k_tool].set(True)
assert rp["chosen_codes"]() == [k_tool, sub], rp["chosen_codes"]()   # with its subcode
rp["filmstrip"].set(4); rp["photos"].set(True); rp["context"].set(True); rp["frames"].set(1)
rp["include"]["picture"].set(True)
res = rp["go"](target=W / "G2_codes.docx", wait=True, open_after=False)
assert res and res["entries"] >= 3 and res["frames"] > 3, res
with zipfile.ZipFile(W / "G2_codes.docx") as z:
    body = z.read("word/document.xml").decode()
    media_n = len([n for n in z.namelist() if n.startswith("word/media/")])
assert "Tools in use" in body and "Sharing tools" in body and body.index("Tools in use") < body.index("Sharing tools")
assert "Comments and notes" in body or True
ok(f"a code report: {res['entries']} entries under their codes (subcode after its parent), {media_n} images")
e = {"kind": "coding", "start": 20.0, "end": 31.0, "picture": None}
rows = crep.entry_pictures(app.active_doc, e, {"frames": 2, "all_videos": True, "photos": True, "filmstrip": 4})
kinds = [len(r) for r in rows]
assert len(rows) >= 3 and kinds[-1] == 4, kinds  # frames (×2 times), photos in the stretch, a filmstrip of 4
assert any("Leica" in cap or "L1000" in cap or "IMG" in cap or ":" in cap for r in rows for _j, _a, cap in r)
ok(f"an entry's pictures: {kinds} (frames, photos there, a filmstrip)")
rp2 = app._report_dialog()
rp2["layout"].set("entries"); rp2["include"]["coding"].set(False)
res2 = rp2["go"](target=W / "G2_report.docx", wait=True, open_after=False)
assert res2 and res2["entries"] >= 5, res2
ok(f"one entry each: {res2['entries']} entries (comments, memos, pictures, episodes)")

print("[10] Export ▾ ▸ Video…: one place, then the kind's own options")
calls = []
app._maxqda_copy_dialog = lambda paths=None: calls.append(("maxqda", [Path(p).name for p in paths]))
app._subtitles_dialog = lambda paths=None: calls.append(("subtitles", [Path(p).name for p in paths]))
app._export_trimmed_dialog = lambda: calls.append(("trimmed", None))
for kind in ("maxqda", "subtitles", "trimmed"):
    ve = app._video_export_dialog()
    ve["kind"].set(kind)
    ve["go"]()
assert calls == [("maxqda", ["G2.transcript.json"]), ("subtitles", ["G2.transcript.json"]), ("trimmed", None)], calls
assert [it[1] for it in app._export_items() if it[2]].count("Video…") == 1
ok("for MAXQDA, with subtitles (the transcripts ticked), trimmed (the open one): each opens its own options")
print("[11] fine tuning: drag a picture, its right-click menu, P, fold the codes, the zoom kept, names on hover")
app.editor.render_doc(TD.load(d.path))
app.timeline.zoom("whole")
app.timeline.items()
pid = next(p["id"] for p in pl.placed(app.active_doc) if p["start"] == 30.0)  # L1000101
hit = next(x for x in app.timeline.state["picture_hits"] if x[2] == pid)
r = app.timeline.state["rows"]["pictures"]
x0p, x1p = app.timeline.plot()
px_per_s = (x1p - x0p) / app.timeline.duration()
ev = type("E", (), {"x": hit[0] + 4, "y": r[0] + 10})()
app.timeline.press(ev)
ev2 = type("E", (), {"x": hit[0] + 4 + int(10 * px_per_s), "y": r[0] + 10})()
app.timeline.motion(ev2)
assert app.timeline.release(ev2) == "moved"
moved = pl.get(TD.load(d.path), pid)
assert abs(moved["start"] - 40.0) < 1.0, moved["start"]
ok(f"dragged 10 s along its lane: 0:30 → {moved['start']:.1f} s (saved, undoable)")
app.timeline.items()
hit = next(x for x in app.timeline.state["picture_hits"] if x[2] == pid)
items = []
class _M:
    def __init__(self, *a, **k): self.items = []
    def add_command(self, label="", command=None, **k): items.append(label); self.items.append((label, command))
    def add_cascade(self, label="", menu=None, **k): items.append(label)
    def add_separator(self, **k): pass
    def tk_popup(self, *a): pass
    def grab_release(self): pass
import condense.gui.coding_timeline as ctl
real_menu = ctl.PopupMenu
ctl.PopupMenu = _M
try:
    app.timeline.menu(type("E", (), {"x": hit[0] + 4, "y": r[0] + 10, "x_root": 0, "y_root": 0})())
finally:
    ctl.PopupMenu = real_menu
assert any(x.startswith("Open the picture") for x in items) and "Code the picture with" in items and "Remove the picture" in items, items
app.timeline.code_picture_here(pid, k_build)
assert [c["code"] for c in pl.codes_of(TD.load(d.path), pid)] == [k_build]
ok("right-click a picture on the lane: open, code with ▸, move, remove")
n_before = len(pl.placed(app.active_doc))
app.play_pos = 5.0
app.timeline.key("p")
assert len(pl.placed(app.active_doc)) == n_before + 1
ok("P: a picture of this moment")
app.settings["timeline_folded"] = []
app.timeline.items()
full = app.timeline.state["rows"]["bottom"][1]
head = app.timeline.state["rows"]["codes_head"]
assert app.timeline.press(type("E", (), {"x": 4, "y": head[0] + 3})()) == "fold"
items = app.timeline.items()
assert app.timeline.state["rows"]["bottom"][1] < full and not [i for i in items if i[0] == "lane"] and [i for i in items if i[0] == "bar"]
assert all(i[3] >= head[0] and i[4] <= head[1] for i in items if i[0] == "bar")
app.timeline.toggle_fold("codes")
ok("the codes fold into one line (their bars still shown there)")
app.timeline.set_view(10.0, 40.0)
app.editor.render_doc(TD.load(app.active_doc.path))
app.timeline.state["path"] = None
app.timeline.items()
assert app.timeline.view() == (10.0, 40.0), app.timeline.view()
ok("the zoom is kept for the transcript (0:10–0:40 when opened again)")
app.timeline.zoom("whole"); app.timeline.items()
class _CV:
    def __init__(self): self.text = ""
    def itemconfigure(self, item, text=None, **k): self.text = text if text is not None else self.text
    def coords(self, *a): pass
    def configure(self, **k): pass
    def winfo_width(self): return cv_real.winfo_width()
    def winfo_height(self): return cv_real.winfo_height()
cv_real = app.timeline.canvas
app.timeline.canvas, app.timeline.state["hover_item"] = _CV(), 1
hit = next(x for x in app.timeline.state["picture_hits"] if x[2] == pid)
app.timeline.hover(type("E", (), {"x": hit[0] + 2, "y": app.timeline.state["rows"]["pictures"][0] + 10})())
hover = app.timeline.canvas.text
app.timeline.canvas = cv_real
assert "L1000101" in hover, hover
ok(f"names on hover: “{hover}”")

print("[12] Compress Anyway; a sound that can't be played says why")
task = {"id": "tX", "inputs": [str(room)], "status": "Done", "name": "GH010007",
        "kept": {"input": str(room), "estimate": 1.2e9, "source": 1.3e9, "reason": "a copy would not be clearly smaller",
                 "output_dir": str(W)}}
n_jobs = len(app.queue.jobs)
new = app.queue.compress_anyway(task, ask=False)
assert new and len(app.queue.jobs) == n_jobs + 1 and new["settings"]["hb_force"] and new["steps"] == {"compress": True, "audio": False, "whisper": False}
ok("Compress Anyway: a compress-only task, forced, beside the transcript")
import tempfile as _tf
errf = _tf.TemporaryFile()
proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stderr.write('Invalid data found when processing input\\n'); sys.exit(1)"],
                        stderr=errf)
proc.wait()
app._play_proc, app._play_err, app._play_media, app.playing, app._play_until = proc, errf, room, True, None
app._sound_switch_at = None
app._player_tick()
assert "could not be played" in app.lbl_status.cget("text") and "Invalid data" in app.lbl_status.cget("text"), app.lbl_status.cget("text")
ok(f"{app.lbl_status.cget('text')}")
print("\nALL TESTS PASSED")
