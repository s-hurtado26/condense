"""One workspace: the Transcript tab in Code and Edit mode — the switch (⌘E, ⌘3 / ⌘4), staying at the same place,
speakers with ⌃1–9 / Alt+1–9 in both modes (on what is selected in the mode shown), Find going to Edit mode, one video
screen, and no Coding tab any more."""
import os
import sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ["CONDENSE_TESTS"])
import stub_tk2
HOME = Path(tempfile.mkdtemp(prefix="home_")); (HOME / "Desktop").mkdir(); os.environ["HOME"] = str(HOME)
from _compat import pipe
from condense.core import coding as cod, project as proj
ok = lambda m: print("  ✓", m)
TD = pipe.TranscriptDocument
media = Path(os.environ["CONDENSE_TEST_MEDIA"])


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
doc = TD.create(g / "s1", "s1", {"segments": segs(20)}, "small", {}, {}, {"playback": str(media / "P02.mp4")}, {"inputs": []})
doc.save()
holder = {}
stub_tk2.tk.Tk.mainloop = lambda self: holder.setdefault("app", self)
pipe.launch_gui(); app = holder["app"]
pipe.messagebox.askyesno = lambda *a, **k: True
app.editor.render_doc(TD.load(doc.path))
app.notebook.select(app.tab_preview)

print("[1] one tab, two modes")
assert "tab_coding" not in app.__dict__                     # the Coding tab is gone
assert app.tx_mode == "edit" and not app.code_mode.visible()
assert app.btn_mode_edit.cget("style") == "SegOn.TButton" and app.btn_mode_code.cget("style") == "Seg.TButton"
assert set(app.video.screens) <= {"tx", "pop"}               # one video screen in the tab (and the pop-out)
ok("Edit mode first; no Coding tab, one video screen")

print("[2] Edit → Code: the same place")
app.editor.goto_segment(7)
assert app.editor.edit_seg_idx == 7
assert app._set_tx_mode("code") == "code" and app.code_mode.visible() and app.settings["tx_mode"] == "code"
assert app.btn_mode_code.cget("style") == "SegOn.TButton"
cb = app.code_mode.codebook()
making = cb.add("Making"); cb.save(); app.code_mode.fill_codebook()
app.code_mode.refresh()
w = app.code_mode.state["words"][app.code_mode.state["word"]]
assert (w[3], w[4]) == (7, 0), w                            # Code mode shows where Edit mode was
ok("switching keeps the place: the segment being edited is the word shown in Code mode")
assert app.code_mode.text is app.editor.preview_text                      # one transcript for both modes
assert app.code_mode.__dict__.get("_tab_before") is not None             # Code mode brought up the Codes tab
ok("one transcript; the codebook in the side panel's Codes tab")
cm = app.code_mode
assert not app.settings.get("code_confidence") and "LOW" in cm._blanked       # plain in Code mode at first
cm.var_confidence.set(True); cm.confidence_changed()  # (the stub runs no traces)
assert app.settings["code_confidence"] and not set(cm.CONFIDENCE) & cm._blanked  # shown at once
app._set_tx_mode("edit")
assert not set(cm.EDIT_LOOK) & cm._blanked and "CODED" in cm._blanked          # Edit mode: its own marks; Code's plain
app._set_tx_mode("code")
assert not set(cm.CONFIDENCE) & cm._blanked and "EDITSEG" in cm._blanked     # remembered
cm.var_confidence.set(False); cm.confidence_changed()
assert set(cm.CONFIDENCE) <= cm._blanked
ok("Show ▾ ▸ Confidence colours: off at first, on at once, remembered across switches")

print("[3] speakers in Code mode act on what is selected there")
roster = app._roster()
words = app.code_mode.state["words"]
first = next(k for k, x in enumerate(words) if x[3] == 3)
last = max(k for k, x in enumerate(words) if x[3] == 4)
a, b = words[first], words[last]
app.code_mode.text.tags["sel"] = (f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
target = roster.index("Facilitator") + 1
before7 = TD.load(doc.path).segments[7]["speaker"]
app.editor.assign_speaker_number(target)
d = TD.load(doc.path)
assert d.segments[3]["speaker"] == d.segments[4]["speaker"] == "Facilitator", [s["speaker"] for s in d.segments[:6]]
assert d.segments[7]["speaker"] == before7                  # not the segment the (hidden) editor had open
assert app.code_mode.state.get("doc") is app.active_doc                 # Code mode shows the new speakers
app.code_mode.text.tags.pop("sel", None)
app.code_mode.state["word"] = next(k for k, x in enumerate(app.code_mode.state["words"]) if x[3] == 10)
app.editor.assign_speaker_number(roster.index("Robin") + 1)
assert TD.load(doc.path).segments[10]["speaker"] == "Robin"
app._undo()
assert TD.load(doc.path).segments[10]["speaker"] != "Robin"  # one undo step
ok("⌃1–9 / Alt+1–9 in Code mode: the selected words' segments, else the clicked word's; the hidden editor is untouched")

print("[4] coding still works, then Code → Edit at the same place")
app.code_mode.refresh()
words = app.code_mode.state["words"]
k0 = next(k for k, x in enumerate(words) if x[3] == 12)
a, b = words[k0], words[k0 + 2]
app.code_mode.text.tags["sel"] = (f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
kid = app.code_mode.apply(making)
assert kid and cod.get_coding(TD.load(doc.path), kid)["code"] == making
app.code_mode.state["word"] = k0 + 1
assert app._set_tx_mode() == "edit" and not app.code_mode.visible()   # ⌘E: back to Edit
sp = app.editor.word_spans[app.editor.current_span]
assert (sp["seg"], sp["w"]) == (12, 1), sp
assert app.editor.edit_seg_idx == 12 and app.settings["tx_mode"] == "edit"
ok("coding in Code mode; ⌘E back to Edit mode opens the segment where you were")

print("[5] Find, ⌘3 / ⌘4, the timeline in both modes")
app._set_tx_mode("code")
app._toggle_find()
assert app.tx_mode == "edit" and app._find_visible           # Find searches in Edit mode
app._hide_find()
app._set_tx_mode("code"); app._tl_show_for_tab()
assert app.tl_shown
app._set_tx_mode("edit"); app._tl_show_for_tab()
assert app.tl_shown
app.notebook.select(app.tab_settings); app._tl_show_for_tab()
assert not app.tl_shown and not app.code_mode.visible()
app._set_tx_mode("code")                                     # ⌘4: the Transcript tab, Code mode
assert app.notebook.select() == str(app.tab_preview) and app.code_mode.visible()
ok("Find goes to Edit mode; ⌘3 / ⌘4 open the Transcript tab in a mode; one timeline for both modes")

print("[6] back to Code mode: drawn again only if the transcript changed in Edit mode")
renders = []
real_render = app.code_mode.render
app.code_mode.render = lambda d: (renders.append(1), real_render(d))[-1]
app._set_tx_mode("edit"); app._set_tx_mode("code")
assert renders == [], "redrawn though nothing changed"
app._set_tx_mode("edit")
app.editor.select_span(0)
spk_before = app.active_doc.segments[0].get("speaker")
app.editor.assign_speaker_number(2)                                # a change in Edit mode (saved, Edit mode redrawn)
spk_after = app.active_doc.segments[0].get("speaker")
assert spk_after and spk_after != spk_before, (spk_before, spk_after)
app._set_tx_mode("code")
assert renders == [1], "not redrawn after a change in Edit mode"
assert spk_after in app.code_mode.text.get("1.0", "end"), "Code mode doesn't show the new speaker"
app._set_tx_mode("edit"); app._set_tx_mode("code")
assert renders == [1]
del app.code_mode.render
ok("Edit → Code without a change keeps Code mode as it was; after a speaker change it is drawn again and shows it")
print("\nALL TESTS PASSED")
