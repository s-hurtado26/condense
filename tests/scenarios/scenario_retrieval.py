"""Coded passages across a project: the table (filters, subcodes, sort, a column of the overview), Play / Go there /
the memo, the counts per transcript, Group and Day, co-occurrence, the workbook — and the cache."""
import os
import sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import coding as cod, project as proj, retrieval as rt, sections as seclib
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
LINES = ["we built a raft with sticks", "mine floats look", "the sail is too heavy maybe", "put more weight at the bottom",
         "I am scared of strangers online", "my brother plays games all night"]


def segs(n, who=("Robin", "Sam", "Facilitator")):
    out = []
    for k in range(n):
        t = 2.0 + k * 6
        ws = LINES[k % len(LINES)].split()
        out.append({"start": t, "end": t + len(ws) * 0.5, "text": " " + " ".join(ws), "speaker": who[k % len(who)],
                    "words": [{"word": " " + w, "start": t + i * 0.5, "end": t + i * 0.5 + 0.4, "probability": 0.95}
                              for i, w in enumerate(ws)]})
    return out


study = Path(tempfile.mkdtemp(prefix="study_")) / "Study"
proj.create_project(study)
proj.update_project(study, levels=["Day", "Group"])
docs = {}
for day, group in (("Day 1", "Group 1"), ("Day 1", "Group 2"), ("Day 2", "Group 1")):
    g = study / day / group / "Session Recordings"
    name = f"{day[-1]}{group[-1]}"
    (g / name).mkdir(parents=True)
    d = TD.create(g / name, name, {"segments": segs(12)}, "small", {"srt": True}, {}, {"playback": str(media / "P02.mp4")}, {"inputs": []})
    d.save()
    docs[(day, group)] = d
cb = cod.Codebook.for_project(study)
c_build = cb.add("Building")
c_float = cb.add("Floating", parent=c_build)
c_risk = cb.add("Online risk")
c_unused = cb.add("Never used")
cb.save()


def code(d, code_id, seg, w0=0, w1=None, memo=""):
    ws = d.segments[seg]["words"]
    w1 = len(ws) - 1 if w1 is None else w1
    return cod.add_coding(d, code_id, ws[w0]["start"], ws[w1]["end"], ws[w0]["wid"], ws[w1]["wid"], memo=memo)


d11, d12, d21 = docs[("Day 1", "Group 1")], docs[("Day 1", "Group 2")], docs[("Day 2", "Group 1")]
for d in (d11, d12, d21):
    d.ensure_word_ids() if hasattr(d, "ensure_word_ids") else None
k_raft = code(d11, c_build, 0, memo="first idea of a raft")       # 2 s
code(d11, c_float, 1)                                              # 8 s: a subcode
code(d11, c_build, 2)
code(d11, c_risk, 4)                                               # 26 s
code(d11, c_build, 4, 0, 2)                                        # overlaps Online risk
code(d12, c_build, 3)
code(d12, c_risk, 10)
code(d21, c_float, 7)
cod.add_coding(d21, c_risk, 100.0, 104.0, memo="pointing at the screen")  # by time
cod.add_coding(d21, cod.COMMENT, 2.0, 4.0, memo="a comment: not a passage")
d11.add_episode("Activity", "raft test", 0.0, 20.0)
for d in (d11, d12, d21):
    d.save()
data = seclib.load(study)
data["days"]["Day 1"] = seclib.normalized([{"name": "Warm-up", "start": 0, "end": 20}, {"name": "Making", "start": 20, "end": 300}])
seclib.save(study, data)

print("[1] the core: every coding (no comments) with where, who, the passage, the memo")
sessions = [{"path": str(d.path), "type": "Session", "levels": [["Day", day], ["Group", grp]]} for (day, grp), d in docs.items()]
cache = rt.RowsCache()
rows = rt.collect(sessions, study, cache)
assert len(rows) == 9, len(rows)
raft = next(r for r in rows if r["id"] == k_raft)
assert raft["passage"] == "we built a raft with sticks" and raft["memo"] == "first idea of a raft" and raft["speakers"] == "Robin"
assert raft["section"] == "Warm-up" and raft["episode"] == "Activity raft test" and raft["name"] == "11", raft
by_time = next(r for r in rows if r["kind"] == "time")
assert by_time["passage"] == "" and by_time["memo"] == "pointing at the screen" and by_time["section"] == ""  # (Day 2: no sections)
ok("9 codings across 3 transcripts; passage, speaker, memo, Workshop section and episode; the comment left out")
assert rt.with_subcodes(cb, [c_build]) == [c_build, c_float]
assert len(rt.filter_rows(rows, [c_build])) == 4 and len(rt.filter_rows(rows, rt.with_subcodes(cb, [c_build]))) == 6
assert [r["id"] for r in rt.filter_rows(rows, None, text="STICKS")] == [k_raft]  # passage, memo, section, episode
assert len(rt.filter_rows(rows, None, speaker="sam")) == 5  # segments 1, 4, 7, 10: Sam
assert len(rt.filter_rows(rows, None, column=("Day", "Day 2"))) == 2
ok("filters: a code with its subcodes, text in the passage or memo, speaker, a Day")

print("[2] the counts: per transcript / Group / Day, minutes, co-occurrence")
codes = [c_build, c_float, c_risk, c_unused]
ov = rt.overview(rows, codes, "Group")
assert ov["columns"] == [("Group 1", "Group 1"), ("Group 2", "Group 2")], ov["columns"]
assert ov["counts"][c_build] == {"Group 1": 3, "Group 2": 1} and ov["counts"][c_risk] == {"Group 1": 2, "Group 2": 1}
assert ov["totals"][c_unused] == 0 and ov["col_totals"] == {"Group 1": 7, "Group 2": 2}
ovt = rt.overview(rows, codes, "transcript")
assert [h for _k, h in ovt["columns"]] == ["11", "12", "21"] and abs(ovt["seconds"][c_risk][str(d21.path)] - 4.0) < 0.01
co = rt.cooccurrence(rows, codes)
assert co == {(c_risk, c_build): 1, (c_build, c_risk): 1}, co
ok("Building 3 in Group 1, 1 in Group 2; minutes; Online risk overlaps Building once")

print("[3] the cache: read again only what changed")
again = rt.collect(sessions, study, cache)
assert [r["id"] for r in again] == [r["id"] for r in rows] and again[0] is rows[0]
d12 = TD.load(d12.path)
code(d12, c_float, 5)
d12.save()
os.utime(d12.path, (os.path.getmtime(d12.path) + 5,) * 2)
again = rt.collect(sessions, study, cache)
assert len(again) == 10 and again[0] is rows[0]
ok("unchanged transcripts from memory; the changed one read again")

print("[4] the workbook: Passages, Overview, Co-occurrence, Codebook")
from openpyxl import load_workbook
out = rt.write_workbook(study / "codes.xlsx", again, cb, codes, ["Day", "Group"], {"Robin": "P1"})
wb = load_workbook(out)
assert wb.sheetnames == ["Passages", "Counts by transcript", "Counts by Day", "Counts by Group", "Co-occurrence", "Codebook"], wb.sheetnames
p = list(wb["Passages"].values)
assert p[0][:5] == ("Code", "Day", "Group", "Transcript", "Start") and len(p) == 11
assert ("Building", "Day 1", "Group 1", "11", "0:00:02") == p[1][:5] or any(r[:5] == ("Building", "Day 1", "Group 1", "11", "0:00:02") for r in p)
assert "Robin" not in str(p) and "P1" in str(p)  # pseudonyms
o = list(wb["Counts by Group"].values)
assert o[0] == ("Code", "Group 1", "Group 2", "Total", "Minutes") and o[1][:4] == ("Building", 3, 1, 4) and o[-1][0] == "Total"
c = list(wb["Co-occurrence"].values)
assert c[1][0] == "Building" and c[1][1] == "—" and c[1][3] == 1
assert [r[0] for r in list(wb["Codebook"].values)[1:]] == ["Building", "Floating", "Online risk", "Never used"]
d = list(wb["Counts by Day"].values)
assert d[0][:3] == ("Code", "Day 1", "Day 2") and d[1][:3] == ("Building", 4, 0) and d[2][:3] == ("Floating", 2, 1), d
assert rt._safe("=SUM(A1)") == "'=SUM(A1)"
ok("a row per passage with Day and Group (pseudonyms); counts by transcript, Day and Group; co-occurrence; codebook")

print("[5] the window: the project's passages, filters, sort, a click on a count, Play / Go there / the memo")
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
pipe.messagebox.askyesno = lambda *a, **k: True
app.editor.render_doc(TD.load(d11.path))
win = app._retrieval_window([c_build])
win["scope"].set("project")
win["load"]()
assert len(win["shown"]) == 7 and {r["code"] for r in win["shown"]} == {c_build, c_float}, len(win["shown"])  # with subcodes
win["subcodes"].set(False)
win["show"]()
assert len(win["shown"]) == 4
win["sort_by"]("dur")
assert [r["end"] - r["start"] for r in win["shown"]] == sorted(r["end"] - r["start"] for r in win["shown"])
win["sort_by"]("dur")
assert win["shown"][0]["end"] - win["shown"][0]["start"] >= win["shown"][-1]["end"] - win["shown"][-1]["start"]
ok("the chosen code (with subcodes, or without) across the project; sorted by length, both ways")
win["pick_codes"]([])
win["view"].set("overview")
win["by"].set("Day")
win["show"]()
assert win["ov"]["columns"] == [("Day 1", "Day 1"), ("Day 2", "Day 2")] and win["ov"]["counts"][c_build] == {"Day 1": 4}
assert win["ov"]["counts"][c_risk] == {"Day 1": 2, "Day 2": 1} and win["ov"]["totals"][c_unused] == 0
n = win["open_cell"](c_risk, "Day 2")
assert n == 1 and win["view"].get() == "passages" and win["shown"][0]["memo"] == "pointing at the screen"
ok("the overview by Day; a click on Online risk × Day 2 lists that one passage")
r = win["shown"][0]
win["choose"](r=r)
assert win["go_there"](r) == r["id"] and Path(app.active_doc.path).resolve() == Path(d21.path).resolve()
win["memo"].delete("1.0", "end")
win["memo"].insert("1.0", "pointing at the screen, then at the raft")
assert win["save_memo"](r)
assert cod.get_coding(TD.load(d21.path), r["id"])["memo"] == "pointing at the screen, then at the raft"
ok("Go there opens its transcript; the memo changed from the table is saved in the transcript")
started = []
app._player_start = lambda pos, dur=None: started.append((pos, dur))
assert win["play"](r) == r["id"] and started == [(100.0, 4.0)]
ok("▶ Play plays the passage")
rp = win["to_report"]()
assert rp["layout"].get() == "workbook" and [c for c, v in rp["codes"].items() if v.get()] == [c_risk]
assert rp["scope"].get() == "project" and rp["only"] is not None
target = study / "from_window.xlsx"
res = rp["go"](target=target, wait=True, open_after=False)
assert res["rows"] == 1 and len(list(load_workbook(target)["Passages"].values)) == 2  # (the column chosen: one passage)
rp["only_var"].set(False)
assert rp["go"](target=target, wait=True, open_after=False)["rows"] == 3  # Online risk in all the transcripts
ok("Report… from the window: Export ▾ ▸ Report…, as a codes workbook of these codes, only what is shown (or all)")
labels = [it[1] for it in app._export_items() if it[2]]
assert labels.count("Report…") == 1 and not any("orkbook" in x for x in labels)
rp2 = app._report_dialog()
rp2["layout"].set("workbook")
for cid, v in rp2["codes"].items():
    v.set(cid == c_build)
rp2["scope"].set("project")
rp2["subcodes"].set(True)
res2 = rp2["go"](target=study / "from_export.xlsx", wait=True, open_after=False)
assert res2["rows"] == 7, res2  # Building (4) with its subcode Floating (3)
ok("Export ▾ ▸ Report… ▸ Codes workbook: the same workbook, from where every export is")
print("ALL OK")
