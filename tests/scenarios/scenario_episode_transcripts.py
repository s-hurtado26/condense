"""An episode with a video of its own gets a transcript of its own, kept in step with the session: a phone filming an
interview (on the phone video's clock, drift and nudges included; its exports rewritten; cut parts left out), a video
already transcribed on its own (taken over, or overwritten), an episode exported as a clip — and counts across the
project don't count them twice."""
import os
import shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import cliplink as cl, coding as cod, project as proj, retrieval as rt
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
LINES = ["we built a raft with sticks", "mine floats look", "the sail is too heavy maybe", "put more weight at the bottom",
         "I am scared of strangers online", "my brother plays games all night"]


def segs(n, t0=2.0, step=6.0, who=("Robin", "Sam", "Facilitator"), lines=LINES):
    out = []
    for k in range(n):
        t = t0 + k * step
        ws = lines[k % len(lines)].split()
        out.append({"start": t, "end": t + len(ws) * 0.5, "text": " " + " ".join(ws), "speaker": who[k % len(who)],
                    "words": [{"word": " " + w, "start": t + i * 0.5, "end": t + i * 0.5 + 0.4, "probability": 0.95}
                              for i, w in enumerate(ws)]})
    return out


study = Path(tempfile.mkdtemp(prefix="study_")) / "Study"
proj.create_project(study)
proj.update_project(study, levels=["Day", "Group"])
g = study / "Day 1" / "Group 1"
(g / "Session Recordings" / "G1D1").mkdir(parents=True)
(g / "Phone").mkdir()
phone = g / "Phone" / "Interview Robin.mp4"
shutil.copy(media / "P02.mp4", phone)
phone2 = g / "Phone" / "Phone 2.mp4"
shutil.copy(media / "P02.mp4", phone2)
doc = TD.create(g / "Session Recordings" / "G1D1", "G1D1", {"segments": segs(20)}, "small", {"srt": True, "txt": True}, {},
                {"playback": str(media / "P02.mp4")}, {"inputs": []})
doc.ensure_word_ids()
cb = cod.Codebook.for_project(study)
c_risk = cb.add("Online risk")
cb.save()
w = doc.segments[4]["words"]  # 26 s: "I am scared of strangers online"
k_risk = cod.add_coding(doc, c_risk, w[0]["start"], w[-1]["end"], w[0]["wid"], w[-1]["wid"], memo="first mention")
# the phone: transcript 20 s … 60 s is the phone's 5 s … 45 s
vid = doc.add_video(str(phone), "Phone (Robin)", {"pieces": [[20.0, 5.0, 40.0]], "method": "by hand"})
doc.save()

holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
pipe.messagebox.askyesno = lambda *a, **k: True
app.editor.render_doc(TD.load(doc.path))

print("[1] a phone's video made an episode: the Episodes dialog with its stretch; its own transcript, on its clock")
win, ed = app._video_episode_dialog(vid)
assert ed["type"].get() == "Interview" and ed["label"].get() == "Phone (Robin)"
assert ed["start"].get() and ed["end"].get()
ep_id = ed["apply"]()
d = app.active_doc
ep = d.get_episode(ep_id)
own = g / "Phone" / "Interview Robin" / "Interview Robin.transcript.json"
assert ep["source"]["video"] == vid and Path(ep["source"]["transcript"]).resolve() == own.resolve() and own.exists(), ep
clip = TD.load(own)
assert [round(s["start"], 2) for s in clip.segments] == [5.0, 11.0, 17.0, 23.0, 29.0, 35.0, 41.0], [s["start"] for s in clip.segments]
assert clip.segments[1]["text"].strip() == "I am scared of strangers online" and clip.segments[1]["speaker"] == "Sam"
assert [c["id"] for c in cod.codings(clip)] == [k_risk] and abs(cod.codings(clip)[0]["start"] - 11.0) < 0.01
assert "Interview Robin.mp4" in str(clip.data.get("media")) and clip.data["linked_session"]["episode"] == ep_id
assert (own.parent / "Interview Robin.srt").exists() and "strangers online" in (own.parent / "Interview Robin.txt").read_text()
assert cl.clip_state(ep) == "in step"
ok("Interview Robin.transcript.json next to the phone video: its 7 segments at the phone's 5 s, 11 s …; the coding; SRT, TXT")
assert app._episode_of_video(vid)["id"] == ep_id
vw = app._videos_window()
assert "Open its transcript" in vw["rows"][f"video:{vid}"]["actions"]
assert "with its own transcript" in vw["rows"][f"video:{vid}"]["info"]
assert "its transcript is in step" in vw["rows"][f"clip:{ep_id}"]["info"]
ok("the Videos & clips window: the video says it is the episode; the episode's transcript is in step")

print("[2] corrections in the session go into it — and into its SRT and TXT")
d = app.active_doc
seg = d.segments[5]  # 32 s: "my brother plays games all night"
seg["words"][1]["word"] = " big"
seg["text"] = "".join(x["word"] for x in seg["words"])
app._commit("Corrected a word")
clip = TD.load(own)
assert clip.segments[2]["text"].strip() == "my big plays games all night"
assert "my big plays games" in (own.parent / "Interview Robin.txt").read_text()
d.cut_segments([7])  # 44 s: "mine floats look"
app._commit("Cut a segment")
clip = TD.load(own)
assert clip.cuts and abs(clip.cuts[0][0] - 29.0) < 0.6, clip.cuts
assert "mine floats look" not in (own.parent / "Interview Robin.txt").read_text()
ok("a word corrected in the session is in the episode's transcript and its TXT; a cut part is left out of its exports")
d.update_video(vid, pieces=[[20.0, 5.5, 40.0]])  # synced again: the phone half a second later
app._commit("Synced again")
assert abs(TD.load(own).segments[0]["start"] - 5.5) < 0.01
ok("synced again (or nudged): its times follow the phone's clock")

print("[3] changed on its own: not overwritten; written into it when asked")
clip = TD.load(own)
clip.segments[0]["text"] = " changed in the clip"
clip.save()
seg = app.active_doc.segments[6]
seg["words"][0]["word"] = " The"
seg["text"] = "".join(x["word"] for x in seg["words"])
app._commit("Another correction")
assert TD.load(own).segments[0]["text"] == " changed in the clip" and "changed on its own" in app.lbl_status.cget("text")
vw = app._videos_window()
assert "Write this transcript into it" in vw["rows"][f"clip:{ep_id}"]["actions"] and vw["rows"][f"clip:{ep_id}"]["warn"]
assert app._push_episode(ep_id)
assert TD.load(own).segments[0]["text"].strip() == "put more weight at the bottom" and cl.clip_state(app.active_doc.get_episode(ep_id)) == "in step"
ok("its own change is kept (the status line says so); Write this transcript into it overwrites it, with a backup")

print("[4] a video transcribed on its own: its text used in the session (or the session's written into it)")
vid2 = app.active_doc.add_video(str(phone2), "Phone 2", {"pieces": [[80.0, 0.0, 30.0]], "method": "by hand"})
(g / "Phone" / "Phone 2").mkdir()
theirs = TD.create(g / "Phone" / "Phone 2", "Phone 2", {"segments": segs(3, t0=1.0, step=8.0, who=("Kim",),
                                                                           lines=["hello from the phone", "the second line"])},
                   "small", {}, {}, {"playback": str(phone2)}, {"inputs": []})
theirs.save()
ep2 = app.active_doc.add_episode("Interview", "Phone 2", 80.0, 110.0)
assert Path(app._link_episode_video(ep2, vid2, use="theirs")).resolve() == Path(theirs.path).resolve()
d = app.active_doc
inside = [s for s in d.segments if 80.0 <= s["start"] < 110.0]
assert [s["text"].strip() for s in inside] == ["hello from the phone", "the second line", "hello from the phone"], inside
assert [round(s["start"], 1) for s in inside] == [81.0, 89.0, 97.0] and inside[0]["speaker"] == "Kim"
assert cl.clip_state(d.get_episode(ep2)) == "in step"
ok("its own transcript replaced the session's text in the episode (at the session's 81 s, 89 s …), linked from then on")
ep3 = d.add_episode("Activity", "Raft", 95.0, 110.0)
assert app._link_episode_video(ep3, vid2, use="session")
assert (d.get_episode(ep2).get("source") or {}).get("video") is None and d.get_episode(ep3)["source"]["video"] == vid2
assert [s["start"] for s in TD.load(theirs.path).segments] == [17.0]  # the session's 97 s, on the phone's clock
ok("one episode per video: linked to another episode, the session's text is written into the video's transcript")

print("[5] an episode exported as a clip: its transcript is linked too")
d = app.active_doc
ep4 = d.add_episode("Interview", "", 2.0, 14.0)
out = g / "Semi-structured Interviews"
out.mkdir()
app._on_episode_msg({"event": "done", "dst": str(out / "G1D1_I1.mp4"), "kept": [[2.0, 14.0]], "ep": d.get_episode(ep4),
                     "name": "G1D1_I1", "out_dir": str(out), "src": str(media / "P02.mp4"), "mode": "exact",
                     "doc": str(d.path)})
d = app.active_doc
src = d.get_episode(ep4)["source"]
assert src.get("linked") and Path(src["transcript"]).exists() and cl.clip_state(d.get_episode(ep4)) == "in step", src
seg = d.segments[0]
seg["words"][0]["word"] = " They"
seg["text"] = "".join(x["word"] for x in seg["words"])
app._commit("Corrected in the session")
assert TD.load(Path(src["transcript"])).segments[0]["text"].strip().startswith("They built")
ok("Export clip: its transcript follows the session's corrections from then on")

print("[6] its own transcript: open it (to export only it); counted once across the project")
sessions = [{"path": str(d.path), "levels": [["Day", "Day 1"], ["Group", "Group 1"]], "type": "Session"},
            {"path": str(own), "levels": [["Day", "Day 1"], ["Group", "Group 1"]], "type": "Interview"}]
rows = rt.collect(sessions, study)
assert [r["code"] for r in rows].count(c_risk) == 1
assert [r["name"] for r in rt.collect(sessions[1:], study)] == ["Interview Robin"]
ok("Online risk once with both transcripts chosen; the interview's own transcript on its own has it too")
assert Path(app._open_episode_transcript(ep_id)).resolve() == own.resolve() and Path(app.active_doc.path).resolve() == own.resolve()
ok("Open its transcript: the interview alone, for Export ▾")
app.editor.open_at(str(d.path))
app.active_doc.remove_video(vid)
assert ep_id not in [e["id"] for e in cl.linked_episodes(app.active_doc)]
ok("its video removed from the session: the episode is no longer kept in step (its transcript stays)")
print("ALL OK")
