"""Comments: on selected words (Code mode), a range marked on the timeline, the open segment (Edit mode), a whole block
of the timeline; editing, deleting, undo; the Comments lane and the codings list; the commentary export (one transcript
and the whole project) as a spreadsheet with a video frame per block, the Word report and the overview — all layouts of
Export ▾ ▸ Report…"""
import os
import sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import coding as cod, commentary as cm, project as proj
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])


def segs(n, offset=0):
    out = []
    lines = ["we built a raft with sticks", "mine floats look", "the sail is too heavy maybe", "put more weight at the bottom"]
    for k in range(n):
        t = 2.0 + k * 6
        ws = lines[(k + offset) % len(lines)].split()
        out.append({"start": t, "end": t + len(ws) * 0.5, "text": " " + " ".join(ws), "speaker": ("Robin", "Sam", "Facilitator")[k % 3],
                    "words": [{"word": " " + w, "start": t + i * 0.5, "end": t + i * 0.5 + 0.4, "probability": 0.95} for i, w in enumerate(ws)]})
    return out


study = Path(tempfile.mkdtemp(prefix="study_")) / "Study"
import shutil, subprocess
long_video = Path(tempfile.mkdtemp()) / "long.mp4"  # as long as the transcripts (the test media are 3 s)
if shutil.which("ffmpeg"):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=2:duration=250",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(long_video)], check=True)
docs = []
for day, group in (("Day 1", "Group 1"), ("Day 1", "Group 2")):
    g = study / day / group / "Session Recordings"
    (g / "s").mkdir(parents=True)
    d = TD.create(g / "s", f"{group[-1]}D1", {"segments": segs(40, len(docs))}, "small", {}, {},
                  {"playback": str(media / "P02.mp4"), "video": str(long_video)}, {"inputs": []})
    d.save()
    docs.append(d)
proj.create_project(study)
proj.update_project(study, levels=["Day", "Group"])
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
pipe.messagebox.askyesno = lambda *a, **k: True
opened = []
app.video.open_externally = lambda p: opened.append(p) or True
app.editor.render_doc(TD.load(docs[0].path))
app.notebook.select(app.tab_preview)
comments = lambda: [c for c in cod.codings(TD.load(docs[0].path)) if c["code"] == cod.COMMENT]

print("[1] Code mode: a comment on selected words")
app._set_tx_mode("code")
cb = app.code_mode.codebook()
making = cb.add("Making"); cb.save(); app.code_mode.fill_codebook()
words = app.code_mode.state["words"]
k0 = next(k for k, w in enumerate(words) if w[3] == 4)
k1 = max(k for k, w in enumerate(words) if w[3] == 6)
a, b = words[k0], words[k1]
app.code_mode.text.tags["sel"] = (f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
win, st = app._comment_dialog()
assert getattr(win, "condense_free", False)  # not tied to the main window: on the Mac it can go to another screen
st["text"].insert("1.0", "They test the raft together.\nSam leads.")
kid = st["save"]()
c = cod.get_coding(TD.load(docs[0].path), kid)
assert c["code"] == cod.COMMENT and c["memo"] == "They test the raft together.\nSam leads." and c.get("start_wid")
assert app.code_mode.state["sel"] == kid
lanes = app.timeline.lane_codes(app.code_mode.state["resolved"])
assert lanes[0] == cod.COMMENT                                        # a Comments lane, first
assert cb.get(cod.COMMENT)["name"] == "✎ Comment"
ok("selected words → a comment (paragraphs kept), on its words; the timeline gets a Comments lane")

print("[2] a range marked on the timeline, then Edit mode: the open segment")
app.code_mode.text.tags.pop("sel", None)
app.timeline.set_mark(100.0, 130.0)
win, st = app._comment_dialog()
st["text"].insert("1.0", "Everyone at the table, nobody talks")
k_time = st["save"]()
assert cod.get_coding(TD.load(docs[0].path), k_time)["kind"] == "time"
app.timeline.clear_mark()
app._set_tx_mode("edit")
app.editor.goto_segment(12)
win, st = app._comment_dialog()
st["text"].insert("1.0", "Robin explains the sail")
k_seg = st["save"]()
cs = cod.get_coding(TD.load(docs[0].path), k_seg)
seg12 = TD.load(docs[0].path).segments[12]
assert abs(cs["start"] - seg12["words"][0]["start"]) < 1e-6 and abs(cs["end"] - seg12["words"][-1]["end"]) < 1e-6
assert [i for i in app.timeline.items() if i[0] == "lane"][0][3] == cod.COMMENT   # Edit mode's timeline shows them too
ok("a marked range → a comment by time; in Edit mode the open segment; both on the timeline")

print("[3] a whole block, editing, deleting, undo")
app.settings["commentary_minutes"] = 1
win, st = app._comment_on_block(130.0)
st["text"].insert("1.0", "Block description: building phase")
k_blk = st["save"]()
cb_ = cod.get_coding(TD.load(docs[0].path), k_blk)
assert (cb_["start"], cb_["end"]) == (120.0, 180.0)
app._set_tx_mode("code")
win, st = app.code_mode.memo(k_blk)                                       # Memo… on a comment edits the comment
assert st["text"].get("1.0", "end").strip() == "Block description: building phase"
st["text"].delete("1.0", "end"); st["text"].insert("1.0", "Building phase: raft 2")
st["save"]()
assert cod.get_coding(TD.load(docs[0].path), k_blk)["memo"] == "Building phase: raft 2"
win, st = app._comment_dialog(k_blk)
st["text"].delete("1.0", "end")
st["save"]()                                                         # empty: the comment goes
assert cod.get_coding(TD.load(docs[0].path), k_blk) is None
app._undo()
assert cod.get_coding(TD.load(docs[0].path), k_blk) is not None     # undo brings it back
assert len(comments()) == 4
ok("a comment on a 1-minute block (2:00–3:00); edited (also via Memo…); emptied = deleted; undo")

print("[4] the export: this transcript")
w2 = cod.get_coding(app.active_doc, kid)
app.active_doc.set_segment_note(20, "check the word 'raft'")
cod.update_coding(app.active_doc, cod.add_coding(app.active_doc, making, 30.0, 40.0), memo="making by time")
app.code_mode.commit("test")
st = app._report_dialog()                                    # Export ▾ ▸ Report…, in blocks
st["layout"].set("blocks"); st["minutes"].set("1"); st["frames"].set(1)
for k, v in st["include"].items():
    v.set(k in ("comment", "memo"))
out = Path(tempfile.mkdtemp()) / "c.xlsx"
res = st["go"](target=out, wait=True, open_after=False)
assert out.exists() and res["sessions"] == 1
from openpyxl import load_workbook
ws = load_workbook(out)["Commentary"]
head = [x.value for x in ws[1]]
assert head[:3] == ["Day", "Group", "Type"] and "Session" in head and head[-len(cm.COLUMNS):] == cm.COLUMNS
vals = [[x.value for x in r] for r in ws.iter_rows(min_row=2)]
kinds = [v[head.index("Kind")] for v in vals]
assert kinds.count("Comment") == 5 and kinds.count("Coding memo") == 1 and kinds.count("Note") == 0  # (a note: a comment)
dur = cm.duration_of(app.active_doc)
assert len({v[head.index("Block")] for v in vals}) == len(cm.blocks(dur, 1))  # every block, also empty ones
print(f"    {res['rows']} rows, {res['frames']} frames")
if shutil.which("ffmpeg"):
    assert res["frames"] == len(cm.blocks(dur, 1)) and len(ws._images) == res["frames"]
assert "rows from 1 transcript" in app.lbl_status.cget("text")
ok("one transcript: every 1-minute block a row, comments + coding memo + note, a video frame per block")

print("[5] the export: the whole project")
st = app._report_dialog()
assert st["layout"].get() == "blocks" and st["minutes"].get() == "1"          # as chosen last time
st["scope"].set("project"); st["minutes"].set("5"); st["per_sheet"].set(True)
out2 = out.with_suffix(".csv")
res2 = st["go"](target=out2, wait=True, open_after=False)
assert res2["sessions"] == 2 and res2["frames"] == 0
import csv
rows = list(csv.reader(open(out2, encoding="utf-8-sig")))
groups = {r[1] for r in rows[1:]}
assert rows[0][:2] == ["Day", "Group"] and groups == {"Group 1", "Group 2"}
assert app.settings["commentary_minutes"] == 5
ok("the whole project in one sheet (CSV here), with Day and Group of each transcript")

print("[6] the comment report (Word)")
import zipfile
st = app._report_dialog()                                    # one entry each (Word)
assert set(st["filters"]) >= {"Day", "Group"} and set(st["filters"]["Group"]) == {"Group 1", "Group 2"}
st["layout"].set("entries"); st["scope"].set("doc"); st["passage"].set("short"); st["sheet"].set(True); st["frames"].set(2)
for k, v in st["include"].items():
    v.set(k in ("comment", "memo"))
docx_out = out.with_name("report.docx")
res3 = st["go"](target=docx_out, wait=True, open_after=False)
assert docx_out.exists() and res3["sessions"] == 1 and res3["entries"] == 6, res3
assert docx_out.with_suffix(".xlsx").exists()
xml = zipfile.ZipFile(docx_out).read("word/document.xml").decode("utf-8")
assert ">1</w:t>" in xml and "coding memo" in xml and "check the word" in xml and "Comment 1" not in xml  # titles: just the number
if shutil.which("ffmpeg"):
    assert res3["frames"] > 0 and any(n.startswith("word/media/") for n in zipfile.ZipFile(docx_out).namelist())
assert "Comment report: 6 entries" in app.lbl_status.cget("text")
ok(f"this transcript: {res3['entries']} entries, {res3['frames']} frames, a spreadsheet beside it")
st = app._report_dialog()
st["scope"].set("project")
st["filters"]["Group"]["Group 2"].set(False)  # only Group 1
assert [str(Path(x["path"]).parent.name) for x in st["chosen"]()] and len(st["chosen"]()) == 1
st["frames"].set(0); st["passage"].set("none"); st["sheet"].set(False)
res4 = st["go"](target=docx_out, wait=True, open_after=False)
assert res4["frames"] == 0 and res4["sessions"] == 1 and res4["spreadsheet"] is None
xml = zipfile.ZipFile(docx_out).read("word/document.xml").decode("utf-8")
assert "Group 1" in xml and "Group 2" not in xml
assert app.settings["comment_report_frames"] == 0 and app.settings["comment_report_passage"] == "none"
st["filters"]["Group"]["Group 1"].set(False)
assert st["go"](target=docx_out, wait=True, open_after=False) is None and "No transcript" in st["progress"].cget("text")
ok("the project narrowed to Group 1: no frames, no passage, no spreadsheet; nothing ticked → nothing written")

print("[7] workshop sections: a day's agenda, a group shifted; the report draws and names them")
from condense.core import sections as seclib
win, st = app._sections_dialog()
assert st["day"].get(), "no day to set an agenda for"
for name, a, b in (("Welcome", "0:00", "0:20"), ("Building", "0:20", "1:10"), ("Presenting", "1:10", "2:00")):
    st["add"]()
    row = st["rows"][-1]
    for k in range(1, len(name) + 1):  # typed letter by letter: the preview must not hand out a colour per letter
        row[1].set(name[:k]); st["recolor"](st["rows"])
    row[2].set(a); row[3].set(b)
assert not any(k in (st["data"].get("colors") or {}) for k in ("W", "We", "B", "Bu")), st["data"].get("colors")
pop, pick = st["choose_color"](st["rows"][1][0], st["rows"])
pick("#e11d48")  # Building: chosen
keys = list(st["modes"])
assert len(keys) >= 2, keys
st["modes"][keys[1]].set("shifted"); st["shifts"][keys[1]].set("+0:05")
assert st["save"]()
data = seclib.load(app._project_dir())
day = st["day"].get()
assert [r["name"] for r in data["days"][day]] == ["Welcome", "Building", "Presenting"]
assert data["transcripts"][keys[1]] == {"mode": "shift", "shift": 5.0, "own": []}
first = next(r for r in data["days"][day] if r["name"] == "Building")
assert first["start"] == 20.0
assert data["colors"]["Building"] == "#e11d48" and set(data["colors"]) == {"Welcome", "Building", "Presenting"}, data["colors"]
assert len(set(data["colors"].values())) == 3
win.destroy()
st = app._report_dialog()
st["scope"].set("doc"); st["frames"].set(2); st["passage"].set("short")
res5 = st["go"](target=docx_out, wait=True, open_after=False)
xml = zipfile.ZipFile(docx_out).read("word/document.xml").decode("utf-8")
assert "Building" in xml and "Welcome 0:00:00" in xml, "the sections are not in the report"
assert sum(1 for n in zipfile.ZipFile(docx_out).namelist() if n.endswith(".png")) >= 2  # overview and an entry's strip
ok("an agenda for the day, one group shifted 5 s; the report's timelines and titles show the sections")

print("[8] the timeline overview: days, their sections, each group's episodes — a layout of Report…")
st = app._report_dialog()
st["layout"].set("overview")
ov = app._report_overview_choices(st, app.code_mode.project())
assert ov["days"] and ov["groups"], ov
xl = docx_out.with_name("timeline.xlsx")
grid = st["go"](target=xl, open_after=False)
assert xl.exists() and grid["rows"][0]["kind"] == "day"
names = [t for r in grid["rows"] if r["kind"] == "day" for t, _c in r["cells"].values() if t]
joined = " · ".join(names)  # (this agenda is 2 minutes: all three share the first 5-minute column)
assert all(n in joined for n in ("Welcome", "Building", "Presenting")), names
st["comment_rows"].set(True); st["slot"].set(60)
grid = st["go"](target=xl.with_suffix(".csv"), open_after=False)
assert any(r["kind"] == "comments" for r in grid["rows"]) and grid["slot_s"] == 60
assert app.settings["timeline_slot"] == 60 and app.settings["report_layout"] == "overview"
st["filters"]["Group"]["Group 2"].set(False)
assert app._report_overview_choices(st, app.code_mode.project())["groups"] == ["Group 1"]
for v in st["filters"]["Day"].values():
    v.set(False)
assert st["go"](target=xl, open_after=False) is None and "Tick at least one day" in st["progress"].cget("text")
ok("Excel and CSV; the days' sections; comment rows on request; a column of 1 min remembered; nothing ticked → nothing")
print("\nALL TESTS PASSED")
