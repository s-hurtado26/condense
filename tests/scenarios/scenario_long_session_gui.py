"""A 5-hour session in the editor: edits redraw only what changed (and the result is the same as a full redraw), the
timeline stays small, exports of long sessions are written in the background, dragging along the timeline jumps once,
Go to time, and video frame grabs never pile up."""
import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
import test_long_recording as tl
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])

tl.LENGTH = 5 * 3600.0
out = Path(tempfile.mkdtemp())
formats = {k: True for k in ("srt", "vtt", "txt", "rtf", "para_rtf", "para_txt")}
video = media / "Interview O'Brien.mp4"
doc = TD.create(out, "five_hours", tl.long_result(), "small", formats, {}, {"playback": str(video), "video": str(video)}, {"inputs": []})
doc.save()
print(f"[1] open a 5-hour transcript ({len(doc.segments)} segments)")
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
calls = []
real_insert = stub_tk2.Text.insert
stub_tk2.Text.insert = lambda self, *a: (calls.append(len(a)), real_insert(self, *a))[1]
t0 = time.perf_counter()
app.editor.render_doc(TD.load(doc.path))
pt = app.editor.preview_text
print(f"    {len(calls)} Tk insert calls for {len(app.editor.word_spans)} words, {time.perf_counter() - t0:.2f} s")
assert len(calls) < 200, len(calls)
assert pt.content == "".join(chars for line in app.editor.shown_lines for chars, _ in line)
ok("the whole session goes into the transcript view with a few large inserts")


def check_same_as_full_redraw(what):
    incremental = pt.content
    lines = pt.content.split("\n")
    for sp in app.editor.word_spans[:: max(1, len(app.editor.word_spans) // 300)]:  # spans point at their words
        assert lines[sp["line"] - 1][sp["c0"]:sp["c1"]] == sp["word"], (what, sp)
    app.editor.shown_lines = None
    app.editor.rerender()
    assert pt.content == incremental, what


def edit(what, fn, max_calls=3):
    calls.clear()
    fn()
    n = len(calls)
    check_same_as_full_redraw(what)
    assert n <= max_calls, (what, n)
    return n


mid = len(app.active_doc.segments) // 2
def fix_text():
    app.editor.select_span(app.editor.span_lookup[(mid, 0)])
    app.editor.edit_text.content = "corrected words here"
    app.editor.save_segment_edit()
n = edit("text correction", fix_text)
ok(f"a correction in the middle: {n} Tk insert call(s), same text as a full redraw, every word findable")
edit("speaker", lambda: (app.editor.select_span(app.editor.span_lookup[(mid + 3, 0)]), app.editor.assign_speaker_number(2)))
edit("checked", app.editor.toggle_checked)
edit("split", lambda: (app.editor.select_span(app.editor.span_lookup[(mid + 5, 2)]), app.editor.split_at_current_word()))
edit("merge", lambda: (app.editor.select_span(app.editor.span_lookup[(mid + 8, 0)]), app.editor.merge_with_next()))
packed = app._undo_stacks[str(doc.path)][0][-1][1]
assert isinstance(packed, bytes) and len(packed) * 3 < doc.path.stat().st_size, (len(packed), doc.path.stat().st_size)  # (the file itself is compact now: one line per segment)
edit("undo", app._undo)
edit("redo", app._redo)
app.editor.var_view_mode.set("Segments")
edit("view: segments", app.editor.rerender, max_calls=200)
app.editor.var_view_mode.set("Paragraphs")
edit("view: paragraphs", app.editor.rerender, max_calls=200)
ok("speaker, checked, split, merge, undo, redo and switching the view: always identical to a full redraw")

print("[2] coding tab")
cd = app.code_mode.text
calls.clear()
app.code_mode.render(app.active_doc)
first = cd.content
assert len(calls) < 100 and first.strip(), len(calls)
app.active_doc.segments[mid + 20]["words"][0]["word"] = " Zwischenruf"
calls.clear()
app.code_mode.render(app.active_doc)
assert len(calls) <= 2 and "Zwischenruf" in cd.content, len(calls)
again = cd.content
app.code_mode.state["shown_lines"] = None
app.code_mode.render(app.active_doc)
assert cd.content == again
w = app.code_mode.state["words"][len(app.code_mode.state["words"]) // 2]
assert cd.content.split("\n")[w[0] - 1][w[1]:w[2]] == app.active_doc.segments[w[3]]["words"][w[4]]["word"].strip()
ok("the Coding tab: first draw in a few inserts, a change redraws one line")

print("[3] timeline and exports")
items = app.timeline.items()
print(f"    {len(items)} timeline shapes for {len(app.active_doc.segments)} segments and {len(app.editor.low_conf)} uncertain words")
assert len(items) < len(app.active_doc.segments) + 1000 and not any(i[0] == "lowconf" for i in items)
ok("timeline: shapes on the same pixels are merged")
app.editor.select_span(app.editor.span_lookup[(mid + 30, 0)])
app.editor.edit_text.content = "exported later"
assert app._commit("x") == {}  # long session: written in the background
app.editor.save_segment_edit()
app._wait_for_exports()
assert "exported later" in (out / "five_hours.srt").read_text(encoding="utf-8")
created = app._commit("re-export", undoable=False, export_now=True)
assert created and all(p.exists() for p in created.values())
ok("exports of a long session are written in the background (re-export: at once); quitting waits for them")

print("[4] navigation")
jumps = []
real_jump = app.timeline.seek
app.timeline.seek = lambda pos: (jumps.append(pos), real_jump(pos))
class Ev:
    def __init__(self, x, y=5): self.x, self.y, self.state = x, y, 0  # y: on the ruler (the whole recording shown)
app.timeline.zoom("whole")
assert app.timeline.press(Ev(200)) == "scrub"
for x in range(200, 600, 5):
    app.timeline.motion(Ev(x))
assert jumps == [] and app.timeline.scrub_target is not None and app.lbl_time.cget("text").startswith(pipe.short_ts(app.timeline.scrub_target)[:-2])
app.timeline.settle()  # the mouse rests …
assert len(jumps) == 1 and abs(jumps[0] - app.timeline.t(595)) < 1e-6
app.timeline.release(Ev(595))  # … and is released: the same place again, no harm
assert app.timeline.scrub_target is None
app.timeline.zoom("120")
px = app.timeline.x(app._current_pos())
assert app.timeline.press(Ev(px, 40)) == "scrub"; app.timeline.release(Ev(px, 40))  # grabbing the playhead scrubs …
assert app.timeline.press(Ev(px + 60, 40)) == "range"; app.timeline.release(Ev(px + 60, 40))  # … elsewhere a drag marks a range
app.timeline.zoom("whole")
ok("dragging along the timeline moves the playhead only; one jump when the mouse rests or is released")
app._goto_time_dialog("2:15:30")
assert abs(app.play_pos - 8130) < 1e-6 and abs(app.editor.word_spans[app.editor.current_span]["start"] - 8130) < 30
app._goto_time_dialog("nonsense")
assert "not a time" in app.lbl_status.cget("text")
stub_tk2.sd._next = "1:00:00"
app._goto_time_dialog()
assert abs(app.play_pos - 3600) < 1e-6
ok("Go to time (⌘J / Ctrl+J): 2:15:30 → 8130 s; nonsense is refused")

grabs = []
big = app.video.big
big._grab = lambda req, pos, cmd: (grabs.append(pos), setattr(big, "still_busy", True))
big.still_busy = False
for k in range(30):  # holding ↓: 30 frames asked for while the first is still being decoded
    app.video.still(100.0 + k)
assert len(grabs) == 1 and big.still_pending[1] == 129.0
big.still_q.put((big.still_req - 29, 100.0, None, ""))  # the first grab finishes
app.video.pump()
assert grabs == [100.0, 129.0]
ok("video frames: one grab at a time, only the newest request waits (no pile of ffmpeg processes)")

print("[5] redrawing after a change reuses the paragraphs that did not change — exactly as drawn from scratch")
import time as _t
d5 = app.active_doc
app.editor.rerender()

def snapshot():
    return ([list(map(tuple, ln)) for ln in (app.editor.shown_lines or [])][:],
            [(sp["line"], sp["c0"], sp["c1"], sp["start"], sp["word"], sp["speaker"], sp["seg"], sp["w"]) for sp in app.editor.word_spans],
            list(app.editor.low_conf), dict(app.editor.seg_ranges))
k = len(d5.segments) // 2
other = next(n for n in d5.roster() if n != d5.segments[k].get("speaker")) if len(d5.roster()) > 1 else "Robin"
d5.set_segment_speaker(k, other)
d5.edit_segment_text(k + 40, d5.segments[k + 40]["text"].strip() + " extra")
d5.set_segment_note(k + 80, "a note")
t0 = _t.perf_counter(); app.editor.rerender(); t_cached = _t.perf_counter() - t0
cached = snapshot()
app.editor.render_cache = {}
t0 = _t.perf_counter(); app.editor.rerender(); t_full = _t.perf_counter() - t0
assert snapshot() == cached, "a reused paragraph differs from one drawn anew"
print(f"    redraw after a change: {t_cached * 1000:.0f} ms reusing paragraphs, {t_full * 1000:.0f} ms from scratch")
ok("a speaker, a corrected text and a note: the redraw that reuses paragraphs equals one from scratch")

print("[6] Code mode reuses its paragraphs too — exactly as drawn from scratch; Edit mode catches up when shown")
app._set_tx_mode("code")
app.code_mode.render(d5)

def cd_snapshot():
    return ([list(map(tuple, ln)) for ln in (app.code_mode.state.get("shown_lines") or [])], list(app.code_mode.state["words"]),
            dict(app.code_mode.state["line_words"]))
k2 = len(d5.segments) // 3
other2 = next(n for n in d5.roster() if n != d5.segments[k2].get("speaker")) if len(d5.roster()) > 1 else "Robin"
d5.set_segment_speaker(k2, other2)
d5.edit_segment_text(k2 + 30, d5.segments[k2 + 30]["text"].strip() + " more")
t0 = _t.perf_counter(); app.code_mode.render(d5); t_cached = _t.perf_counter() - t0
cached = cd_snapshot()
app.code_mode.para_cache = {}
t0 = _t.perf_counter(); app.code_mode.render(d5); t_full = _t.perf_counter() - t0
assert cd_snapshot() == cached, "a reused Code-mode paragraph differs from one drawn anew"
print(f"    Code-mode redraw after a change: {t_cached * 1000:.0f} ms reusing paragraphs, {t_full * 1000:.0f} ms from scratch")
app.editor.rerender()  # (hidden while coding: only marked)
assert app.editor.__dict__.get("tx_stale"), "Edit mode's text was redrawn while hidden"
app._set_tx_mode("edit")
assert not app.editor.__dict__.get("tx_stale")
assert any(sp["seg"] == k2 + 30 and sp["word"].strip(" .,") == "more" for sp in app.editor.word_spans), "Edit mode didn't catch up"
ok("a speaker and a corrected text: Code mode's reused paragraphs equal a fresh drawing; Edit mode is brought up to date when shown")
print("\nALL TESTS PASSED")
