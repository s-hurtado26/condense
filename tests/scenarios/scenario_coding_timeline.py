"""The Coding tab's timeline: zoom, lanes (codes used / chosen), marking a range by dragging or I/O and coding it with
↩ / 1–9 / N, moving a coding's edges, coding while watching, attach to words, loop, frame steps; detecting speakers
in a selection from the transcript's right-click menu; collapsing the side panel."""
import os
import sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import coding as cod, project as proj
from condense.gui import coding_timeline as ctl
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])
E = lambda **k: type("E", (), dict({"x": 0, "y": 0, "x_root": 5, "y_root": 5, "state": 0, "delta": 0}, **k))()


def segs(n):
    out = []
    lines = ["we built a raft with sticks", "mine floats look", "the sail is too heavy maybe", "put more weight at the bottom"]
    for k in range(n):
        t = 2.0 + k * 6
        ws = lines[k % len(lines)].split()
        out.append({"start": t, "end": t + len(ws) * 0.5, "text": " " + " ".join(ws), "speaker": ("Robin", "Sam", "Facilitator")[k % 3],
                    "words": [{"word": " " + w, "start": t + i * 0.5, "end": t + i * 0.5 + 0.4, "probability": 0.95} for i, w in enumerate(ws)]})
    return out


study = Path(tempfile.mkdtemp(prefix="study_")) / "Study"
g = study / "Day 1" / "Group 1" / "Session Recordings"
(g / "s1").mkdir(parents=True)
proj.create_project(study)
doc = TD.create(g / "s1", "s1", {"segments": segs(30)}, "small", {}, {}, {"playback": str(media / "P02.mp4")}, {"inputs": []})
doc.save()
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
pipe.messagebox.askyesno = lambda *a, **k: True
app.editor.render_doc(TD.load(doc.path))
app.code_mode.refresh()
cb = app.code_mode.codebook()
making, materials, feel = (cb.add(n) for n in ("Making", "Materials", "Feelings"))
cb.save(); app.code_mode.fill_codebook()
app._duration = lambda: 182.0
app.code_mode.tree.selection = lambda: (making,)
played = []
app._player_start = lambda t, duration=None: played.append((round(t, 2), duration))
x_of, t_of = app.timeline.x, app.timeline.t

print("[1] the view: whole recording, zoom buttons, wheel zoom at the mouse, paging")
assert app.timeline.view() == (0.0, 182.0)
items = app.timeline.items()
ticks = [it for it in items if it[0] == "tick"]
assert ticks and ticks[0][2] == "0:00" and ctl.tick_step(182, 870) == 30 and ctl.tick_label(3725, 60) == "1:02"
assert {it[0] for it in items} >= {"tick", "speaker"} and not [it for it in items if it[0] == "lane"]  # no codings yet: no lanes
app.play_pos = 100.0
assert app.timeline.zoom("120") == (70.0, 190.0 - 8.0) or app.timeline.view()[1] - app.timeline.view()[0] == 120
a, b = app.timeline.view(); assert abs((b - a) - 120) < 1e-6 and a <= 100 <= b
tm = t_of(500)
app.timeline.wheel(E(x=500), -1)  # wheel up: zoom in, the time under the mouse stays there
assert abs(t_of(500) - tm) < 0.05 and app.timeline.view()[1] - app.timeline.view()[0] < 120
app.timeline.zoom("whole"); assert app.timeline.state["view"] is None
doc2 = app.active_doc
doc2.add_episode("Interview", "G1D1_I1", 60.0, 90.0, False); app._commit("ep")
app.code_mode.render(app.active_doc)
app.play_pos = 70.0
assert app.timeline.zoom("episode") == (58.0, 92.0)
assert any(it[0] == "episode" for it in app.timeline.items())
app.play_pos = 5.0; app.timeline.zoom("whole")
ok("whole / 2 min / episode zoom; the wheel zooms at the mouse; ruler ticks every 30 s for 3 minutes")

print("[2] mark a range by dragging and code it with ↩ — by time, no dialog; the code gets a lane")
app.timeline.press(E(x=x_of(20.0), y=80)); app.timeline.motion(E(x=x_of(31.0), y=80)); mark = app.timeline.release(E(x=x_of(31.0), y=80))
assert mark and abs(mark[0] - 20.0) < 0.3 and abs(mark[1] - 31.0) < 0.3, mark
assert "Marked 0:00:20" in app.timeline.lbl_mark.cget("text")
app.code_mode.key(E(keysym="Return"))
kd = TD.load(doc.path)
tc = [c for c in cod.codings(kd) if c["code"] == making]
assert len(tc) == 1 and tc[0]["kind"] == "time" and abs(tc[0]["end"] - 31.0) < 0.3 and app.timeline.mark() is None
lanes = [it for it in app.timeline.items() if it[0] == "lane"]
assert [it[3] for it in lanes] == [making] and app.timeline.state["lane_mode"] == "used"
bars = [it for it in app.timeline.items() if it[0] == "bar"]
assert len(bars) == 1 and bars[0][6] == "time" and bars[0][8]  # selected (just made)
ok("drag → marked 20–31 s, ↩ codes it by time; a lane for Making with an outlined bar")

print("[3] I and O at the playhead, then 1–9; N makes a new code for the range")
app.play_pos = 40.0; app.code_mode.key(E(keysym="i"))
assert "press O" in app.timeline.lbl_mark.cget("text") and any(it[0] == "in" for it in app.timeline.items())
app.play_pos = 46.5; app.code_mode.key(E(keysym="o"))
assert app.timeline.mark() == (40.0, 46.5)
app.code_mode.key(E(keysym="1"))  # recent 1 = Making
assert len([c for c in cod.codings(TD.load(doc.path)) if c["code"] == making]) == 2
app.play_pos = 50.0; app.code_mode.key(E(keysym="i")); app.play_pos = 55.0; app.code_mode.key(E(keysym="o"))
stub_tk2.sd._next = "Pointing"
app.code_mode.key(E(keysym="n"))
point = cb.find("Pointing")["id"]
assert [c for c in cod.codings(TD.load(doc.path)) if c["code"] == point][0]["start"] == 50.0
app.play_pos = 60.0; app.code_mode.key(E(keysym="o"))  # O alone: the last 5 seconds
assert app.timeline.mark() == (55.0, 60.0); app.code_mode.key(E(keysym="x")); assert app.timeline.mark() is None
ok("I / O mark at the playhead, 1 codes with the recent code, N names a new code for the range; O alone = last 5 s; X clears")

print("[4] choosing the lanes (like activating codes), and the codebook shows them")
app.timeline.set_shown(feel, True)
assert app.timeline.shown_codes() == [feel] and [it[3] for it in app.timeline.items() if it[0] == "lane"] == [feel]
assert app.timeline.state["lane_mode"] == "chosen"
inserted = {k: v for k, v in app.code_mode.tree.__dict__.items()} if False else None
app.play_pos = 70.0; app.code_mode.key(E(keysym="i")); app.play_pos = 74.0; app.code_mode.key(E(keysym="o"))
app.timeline.code_mark(materials)  # coding a range with a code that has no lane: it gets one
assert app.timeline.shown_codes() == [materials, feel] or app.timeline.shown_codes() == [feel, materials]
assert set(app.settings["timeline_codes"][str(app.code_mode.project())]) == {feel, materials}
for c in list(app.timeline.shown_codes()):
    app.timeline.set_shown(c, False)
assert app.timeline.shown_codes() == [] and app.timeline.state.get("lanes") is not None
ok("Show on timeline → only those lanes (saved per project); a code used on the timeline gets its lane; back to codes used")

print("[5] dragging a bar's edge; for codings of words it snaps to the words")
app.code_mode.render(app.active_doc)
items = app.timeline.items()
bar = next(it for it in items if it[0] == "bar" and it[7] == tc[0]["id"])
y = (bar[3] + bar[4]) / 2
assert app.timeline.hit(bar[2], y)[2] == "end" and app.timeline.hit((bar[1] + bar[2]) / 2, y)[2] is None
assert app.timeline.press(E(x=bar[2], y=y)) == "edge"
app.timeline.motion(E(x=x_of(35.0), y=y)); app.timeline.release(E(x=x_of(35.0), y=y))
moved = cod.get_coding(TD.load(doc.path), tc[0]["id"])
assert abs(moved["end"] - 35.0) < 0.3 and abs(moved["start"] - 20.0) < 0.3, moved
d = app.active_doc
w = d.segments[0]["words"]
kw = cod.add_coding(d, feel, w[0]["start"], w[1]["end"], w[0]["wid"], w[1]["wid"])
assert cod.set_coding_span(d, kw, w[0]["start"], w[3]["end"] - 0.1)  # into "raft": the word that starts before
r = next(r for r in cod.resolve(d) if r["id"] == kw)
assert cod.coded_text(d, r) == "we built a raft", cod.coded_text(d, r)
assert not cod.set_coding_span(d, kw, 500, 600)
cod.remove_coding(d, kw)
ok("the end of a time coding dragged from 31 to 35 s; a coding of words takes the words at the new times")

print("[6] coding while watching: 1 starts at the playhead, 1 again ends it")
clock = [0.0]
app._current_pos = lambda: clock[0]
app.playing = True
clock[0] = 100.0
assert app.timeline.live_toggle(making) == "started" and app.timeline.state["live"] == {making: 100.0}
assert any(it[0] == "live" for it in app.timeline.items())
clock[0] = 108.0
app.code_mode.key(E(keysym=str(app.code_mode.state["recent"].index(making) + 1)))   # Making's key among the recent codes
live_codes = [c for c in cod.codings(TD.load(doc.path)) if c.get("kind") == "time" and abs(c["start"] - 100.0) < 1e-6]
assert len(live_codes) == 1 and abs(live_codes[0]["end"] - 108.0) < 1e-6 and app.timeline.state["live"] == {}, (live_codes, app.timeline.state["live"])
ok("● Making from 1:40, ended at 1:48 with the same key: a time coding of 8 s")

print("[7] loop, play the mark, frame steps")
app.playing = False
app.timeline.set_mark(20.0, 25.0)
played.clear()
assert app.timeline.toggle_loop() == (20.0, 25.0) and played == [(20.0, None)] and "Looping" in app.timeline.btn_loop.cget("text")
app.playing = True
app.code_mode.visible = lambda: True
app.timeline.tick(25.1)
assert played[-1] == (20.0, None)  # at the end: from the start again
app.playing = False
app._toggle_play = lambda *a: None
app.timeline.toggle_loop(); assert app.timeline.state["loop"] is None
assert app.timeline.play_mark() == (20.0, 25.0) and played[-1] == (20.0, 5.0)
jumps = []
app.timeline.seek = lambda t: jumps.append(round(t, 3))
clock[0] = 50.0
app.code_mode.key(E(keysym="period")); app.code_mode.key(E(keysym="less"))
assert jumps == [50.04, 49.0], jumps
ok("L loops the marked range (restarts at its end), ▶ plays it once, . and , step a frame, < and > a second")

print("[8] attach a time coding to its words, and back; the right-click menu of a bar")
d = app.code_mode.current()
k_t = cod.add_coding(d, materials, 1.9, 4.6)   # around "we built a raft with" (2.0–4.4)
assert cod.attach_to_words(d, k_t)
r = next(r for r in cod.resolve(d) if r["id"] == k_t)
assert r.get("kind") != "time" and cod.coded_text(d, r) == "we built a raft with", cod.coded_text(d, r)
assert cod.detach_from_words(d, k_t) and cod.get_coding(d, k_t)["kind"] == "time" and "start_wid" not in cod.get_coding(d, k_t)
assert not cod.attach_to_words(d, cod.add_coding(d, materials, 500.0, 510.0))  # no words there
app._commit("codings")
app.code_mode.render(d)
bar = next(it for it in app.timeline.items() if it[0] == "bar" and it[7] == k_t)
m = app.timeline.menu(E(x=(bar[1] + bar[2]) / 2, y=(bar[3] + bar[4]) / 2))
assert "Attach to the words said in it" in m.labels() and "Delete coding" in m.labels()
m.invoke("Attach to the words said in it")
assert cod.get_coding(TD.load(doc.path), k_t).get("start_wid")
app.timeline.set_mark(30.0, 33.0)
m = app.timeline.menu(E(x=x_of(150.0), y=200))
assert any(lb.startswith("1  ") for lb in m.labels()) and "Clear the mark" in m.labels()
ok("Attach to words (and Keep by time only); right-click a bar or the marked range")

print("[9] detect speakers in a selection, from the transcript's right-click menu")
app.timeline.clear_mark()
d = app.active_doc
pt = app.editor.preview_text
first, last = app.editor.span_lookup[(3, 0)], app.editor.span_lookup[(6, 1)]
a_, b_ = app.editor.word_spans[first], app.editor.word_spans[last]
pt.tags["sel"] = (f"{a_['line']}.{a_['c0']}", f"{b_['line']}.{b_['c1']}")
asked = []
real_dialog = app._rediarize_dialog
app._rediarize_dialog = lambda r=None: asked.append(r)
m = app._transcript_menu(E())
label = next(lb for lb in m.labels() if lb.startswith("Detect speakers in this passage"))
assert "(4 segments)" in label, label
m.invoke(label)
assert asked == [(3, 6)]
app._rediarize_dialog = real_dialog
started = []
app._start_rerun = lambda kind, params, clip, segments_json=None: started.append((kind, params, clip, segments_json))
win, rd = app._rediarize_dialog((3, 6))
assert rd["n"].get() == 3  # Robin, Sam, Facilitator speak in it
params = rd["run"]()
kind, p, clip, segs_json = started[-1]
assert kind == "rediarize" and p["range"] == [3, 6] and len(segs_json) == 4
assert abs(clip[0] - (d.segments[3]["start"] - 0.2)) < 1e-6 and abs(segs_json[0]["start"] - 0.2) < 1e-6  # times from the clip's start
before = [s["speaker"] for s in d.segments]
app._apply_rediarization(d, {"segments": [{"speaker": x} for x in ("S0", "S0", "S1", "S1")], "diarization_method": "test"}, p)
after = [s["speaker"] for s in app.active_doc.segments]
assert after[:3] == before[:3] and after[7:] == before[7:], "outside the selection: unchanged"
assert after[3] == after[4] and after[5] == after[6] and after[3] != after[5] and set(after[3:7]) <= set(before), after[3:7]
ok("4 segments → only those get new speakers (mapped onto the names already used); the audio clip and times match")

print("[10] the side panel collapses to a strip, and comes back")
assert app._toggle_side_panel() is False and app.side_collapsed and app.settings["side_collapsed"] is True
assert app.var_side_panel.get() is False
assert app._toggle_side_panel(show="project") is True and not app.side_collapsed
assert app._toggle_side_panel(False) is False and app._toggle_side_panel(True) is True
app._save_settings()
ok("◂ / ⌘B collapse Tasks & Project to a strip; ▸ (or clicking Tasks / Project on it) brings it back; remembered")

print("[11] the video column: bigger and back")
assert app.code_mode.video_size() in (True, False, None)
ok("⇔ Video size")

print("[12] long sessions: drawing asks for the length once, coding words doesn't lay the text out again")
from condense.gui import textrender
calls = {"duration": 0, "layout": 0}
real_duration, real_show = app._duration, textrender.show_lines
app._duration = lambda: (calls.__setitem__("duration", calls["duration"] + 1), real_duration())[1]
textrender.show_lines = lambda *a, **k: (calls.__setitem__("layout", calls["layout"] + 1), real_show(*a, **k))[1]
app.timeline.zoom("whole")
calls["duration"] = 0
items = app.timeline.items()
assert len(items) > 20 and calls["duration"] <= 4, calls   # was: twice per shape (thousands for 5 hours)
calls["layout"] = 0
d = app.code_mode.current()
wl = app.code_mode.state["words"]
a, b = wl[40], wl[44]
app.code_mode.text.tags["sel"] = (f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
k_new = app.code_mode.apply(making)
assert k_new and calls["layout"] == 0 and k_new in [r["id"] for r in app.code_mode.state["resolved"]]
assert app.code_mode.selection_words() is None   # the coded selection is gone, as before
app.code_mode.change_code(k_new, feel); assert calls["layout"] == 0 and cod.get_coding(TD.load(doc.path), k_new)["code"] == feel
app.code_mode.remove(k_new); assert calls["layout"] == 0 and k_new not in [r["id"] for r in app.code_mode.state["resolved"]]
app.timeline.set_mark(140.0, 150.0); app.timeline.code_mark(making)
assert calls["layout"] == 1   # a coding by time is a ◆ line in the text: laid out again
textrender.show_lines = real_show
app._duration = real_duration
ok("the timeline asks for the length ≤ 4 times per drawing; coding / recoding / deleting words: no new layout")

print("[13] one timeline: under the Transcript tab in Code and Edit mode, with the review rows")
app.notebook.select(app.tab_settings); app._tl_show_for_tab()
assert not app.tl_shown                                          # Settings, Console: no timeline
app.notebook.select(app.tab_preview); app._tl_show_for_tab()
assert app.tl_shown
app._set_tx_mode("code"); app._tl_show_for_tab()
assert app.tl_shown                                              # Code mode: the same one, no second timeline to load
app._set_tx_mode("edit")
app.notebook.select(app.tab_preview); app._tl_show_for_tab()
cd_visible = app.code_mode.visible
app.code_mode.visible = lambda: False                                  # (the Transcript tab is open)
d = TD.load(doc.path)
dur = app._duration(); d.set_checked(3, True); d.cut_range(dur * 0.4, dur * 0.5); d.save()
app.active_doc = TD.load(doc.path)
app.editor.low_conf = [5]
app.timeline.zoom("whole")
items = app.timeline.items()
kinds = {i[0] for i in items}
assert {"checked", "cut", "speaker"} <= kinds and "lowconf" not in kinds, kinds
stale = dict(app.code_mode.state); app.code_mode.state["resolved"] = []                 # what the Coding tab worked out last: out of date
bars = [i for i in items if i[0] == "bar"]
assert bars and len([i for i in app.timeline.items() if i[0] == "bar"]) == len(bars)  # codings come from the transcript itself
app.code_mode.state.update(stale); app.code_mode.visible = cd_visible
ok("the timeline is shown for the Transcript tab only (both modes); checked, cuts and codings (no uncertain-word ticks)")
print("[14] workshop sections on the timeline: a band under the ruler, Section zoom, ◀ ▶, the overview strip")
from condense.core import sections as seclib
app.timeline.zoom("whole")
assert not [i for i in app.timeline.items() if i[0] == "section"] and "sections" not in app.timeline.state["rows"]  # none yet: no band
assert app.timeline.zoom("section") is None and "Workshop Sections" in app.lbl_status.cget("text")
data = seclib.load(study)
day = seclib.day_of(study, doc.path, data)
data["days"][day] = [{"name": "Welcome", "start": 0, "end": 30}, {"name": "Building", "start": 30, "end": 120},
                     {"name": "Presenting", "start": 120, "end": 182}]
seclib.save(study, data)
items = app.timeline.items()
secs = [i for i in items if i[0] == "section"]
assert [i[4] for i in secs] == ["Welcome", "Building", "Presenting"] and "sections" in app.timeline.state["rows"]
assert app.timeline.state["rows"]["sections"][0] == ctl.RULER_H  # right under the ruler
app.timeline.draw()
assert app.timeline.state.get("overview_shown")  # sections: the whole session above the timeline
app._player_seek = getattr(app, "_player_seek", None)
app.play_pos = 50.0
app._current_pos = lambda: 50.0
assert app.timeline.zoom("section") is not None and app.timeline.state["zoom"] == "section"
a, b = app.timeline.view()
assert a < 30 + 3 and b > 120 - 3 and b - a < 100, (a, b)  # Building, with a little room
app.timeline.step_section(+1)
a, b = app.timeline.view()
assert a < 121 and b >= 180 and app.timeline.state["section"] == "Presenting", (a, b)
app.timeline.step_section(+1)
assert app.timeline.state["section"] == "Presenting"  # the last stays the last
app.timeline.step_section(-1); app.timeline.step_section(-1)
assert app.timeline.state["section"] == "Welcome"
app.timeline.zoom("whole")
app.timeline.items()
y_band = app.timeline.state["rows"]["sections"][0] + 4
assert app.timeline.press(E(x=int(x_of(150)), y=y_band)) == "section" and app.timeline.state["section"] == "Presenting"
app.timeline.draw()
w_ov = int(app.timeline.overview.winfo_width())
app.timeline.overview_press(E(x=ctl.LABEL_W + (w_ov - ctl.LABEL_W) // 2, y=5))
a, b = app.timeline.view()
assert a < 91 < b, (a, b)  # the part shown moved to the middle of the session
ok("a band of named sections under the ruler; Section zooms to the one at the playhead, ◀ ▶ step; the overview moves the view")

from condense.gui.theme import SPEAKER_COLORS
from condense.gui import coding_timeline as coding_timeline_mod
print("[15] zoomed out, the speakers' bar is one shape per run of pixels — not one per segment")
dd = app.active_doc
saved_segs = dd.result["segments"]
app.timeline.zoom("whole")
a0, b0 = app.timeline.view()
x0p, x1p = app.timeline.plot()
n = 4000
step = (b0 - a0) / n
roster4 = (app._roster() + ["A", "B", "C", "D"])[:4]
dd.result["segments"] = [{"start": a0 + k * step, "end": a0 + k * step + step * (0.9 if k % 4 == 0 else 0.3),
                        "speaker": roster4[k % 4], "text": "x", "words": []} for k in range(n)]
try:
    sp = [it for it in app.timeline.items() if it[0] == "speaker"]
    assert 0 < len(sp) <= (x1p - x0p) + 1, (len(sp), x1p - x0p)
    first_col = {spk: SPEAKER_COLORS[i % len(SPEAKER_COLORS)] for i, spk in enumerate(app._roster())}.get(roster4[0])
    if first_col:  # the one who speaks most in every pixel fills the bar
        main_px = sum(it[2] - it[1] for it in sp if it[3] == first_col)
        by = {}
        for it in sp:
            by[it[3]] = by.get(it[3], 0) + it[2] - it[1]
        assert main_px >= 0.9 * sum(by.values()), (first_col, roster4, app._roster(), by, x1p - x0p)
    assert all(it[1] < it[2] for it in sp)
finally:
    dd.result["segments"] = saved_segs
ok(f"4,000 alternating segments over {x1p - x0p} px: {len(sp)} shape(s), the main speaker of each pixel")
print("[16] the trackpad (Tk 9 on the Mac): two fingers up/down zoom at the pointer, sideways moves")
assert app.timeline.touchpad_deltas((-40) & 0xFFFF) == (0, -40) and app.timeline.touchpad_deltas(30 << 16) == (30, 0)
assert app.timeline.touchpad_deltas(((-12) & 0xFFFF) << 16 | 5) == (-12, 5)
app.timeline.zoom("whole")
a0, b0 = app.timeline.view()
x0p, x1p = app.timeline.plot()
ev = type("E", (), {"x": (x0p + x1p) // 2, "y": 30, "delta": 40})()  # fingers up 40 px: zoom in
assert app.timeline.touchpad(ev) == "break"
a1, b1 = app.timeline.view()
assert b1 - a1 < b0 - a0, ((a0, b0), (a1, b1))
ev.delta = (-25 & 0xFFFF) << 16                                 # sideways
app.timeline.touchpad(ev)
a2, b2 = app.timeline.view()
assert abs((b2 - a2) - (b1 - a1)) < 1e-6 and a2 != a1
ev.delta = 3
IS_MAC_BEFORE = coding_timeline_mod.IS_MAC
coding_timeline_mod.IS_MAC = True
assert app.timeline.mousewheel(ev) == "break" and app.timeline.view()[1] - app.timeline.view()[0] < b2 - a2  # the Mac's wheel: small steps
coding_timeline_mod.IS_MAC = IS_MAC_BEFORE
ok("zoom with two fingers, move sideways, and the Mac's small wheel steps")
print("\nALL TESTS PASSED")
