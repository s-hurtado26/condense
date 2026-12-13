"""Changing the open transcript's segments: saving what is typed (and saving it before quitting), reverting, inserting,
deleting, splitting at a word and merging with the next."""
from typing import Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.core.util import is_blank_text, parse_time, short_ts
from condense.gui.theme import THEME
from condense.gui.widgets import MOD, kbd


class SegmentsPart:
    """Part of the TranscriptEditor (app.editor): save, revert, insert, delete, split and merge segments."""
    """Save, revert, insert, delete, split and merge segments of the open transcript."""


    def insert_defaults(self) -> Tuple[float, float, str]:
        """Start = where you paused; end = start of the next segment (if close) or +3 s; speaker = the one speaking before."""
        doc = self.app.active_doc
        pos = self.app._current_pos()
        starts = sorted(float(sg.get("start", 0.0)) for sg in doc.segments)
        nxt = next((t for t in starts if t > pos + 0.05), None)
        end = nxt if nxt is not None and nxt - pos <= 15 else pos + 3.0
        before = [sg for sg in doc.segments if float(sg.get("start", 0.0)) <= pos and sg.get("speaker")]
        if self.edit_seg_idx is not None and self.edit_seg_idx < len(doc.segments) and doc.segments[self.edit_seg_idx].get("speaker"):
            speaker = doc.segments[self.edit_seg_idx]["speaker"]
        else:
            speaker = before[-1]["speaker"] if before else (doc.roster()[0] if doc.roster() else "")
        return pos, end, speaker

    def insert_segment_dialog(self):
        doc = self.app.active_doc
        if doc is None:
            self.app.lbl_status.config(text="Open a transcript first.")
            return
        self.autosave_edit()
        if self.app.playing:
            self.app._player_pause()
        start, end, speaker = self.insert_defaults()
        T = THEME
        win = self.app._dialog("Insert missing segment")
        self.app._label(win, "Add speech the transcript missed", font="body_bold", bg=T["bg_panel"]).grid(row=0, column=0, columnspan=3, sticky="w")
        self.app._label(win, "Start is where you paused. Keep listening with Esc (play/pause) and press 'End = now' when the missing part ends.",
                    font="small", fg=T["fg_dim"], bg=T["bg_panel"], wraplength=440, justify=tk.LEFT).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        var_start = tk.StringVar(value=short_ts(start))
        var_end = tk.StringVar(value=short_ts(end))
        var_spk = tk.StringVar(value=speaker)
        for r, (label, var, which) in enumerate((("Start", var_start, "start"), ("End", var_end, "end")), start=2):
            self.app._label(win, label, font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=r, column=0, sticky="w", pady=3)
            self.app._entry(win, var, width=12, font="mono_small").grid(row=r, column=1, sticky="w", pady=3, padx=(10, 6))
            self.app._tool(win, f"{label} = now", lambda v=var: v.set(short_ts(self.app._current_pos()))).grid(row=r, column=2, sticky="w")
        self.app._label(win, "Speaker", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=4, column=0, sticky="w", pady=3)
        ttk.Combobox(win, textvariable=var_spk, values=self.app._roster(), width=20, font=self.app.f["small"]).grid(row=4, column=1, columnspan=2, sticky="w", pady=3, padx=(10, 0))
        self.app._label(win, "Text", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=5, column=0, sticky="nw", pady=3)
        text_box = tk.Text(win, height=4, width=48, wrap=tk.WORD, font=self.app.f["transcript"], bg=T["bg_input"], fg=T["fg_primary"],
                           insertbackground=T["fg_primary"], relief=tk.FLAT, highlightthickness=1, highlightbackground=T["border"],
                           highlightcolor=T["accent"], padx=6, pady=4, undo=True)
        text_box.grid(row=5, column=1, columnspan=2, sticky="nsew", pady=3, padx=(10, 0))
        win.columnconfigure(2, weight=1)
        win.rowconfigure(5, weight=1)
        msg = self.app._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        msg.grid(row=6, column=0, columnspan=3, sticky="w")
        btns = tk.Frame(win, bg=T["bg_panel"])
        btns.grid(row=7, column=0, columnspan=3, sticky="e", pady=(10, 0))

        def do_insert():
            error = self.do_insert_segment(var_start.get(), var_end.get(), var_spk.get(), text_box.get("1.0", "end-1c"))
            if error:
                msg.configure(text=error)
            else:
                win.destroy()
            return "break"

        self.app._tool(btns, "Cancel", win.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        self.app._tool(btns, kbd("Insert  ⌘↩"), do_insert, primary=True).pack(side=tk.RIGHT)
        for seq in (f"<{MOD}-Return>", f"<{MOD}-KP_Enter>"):
            text_box.bind(seq, lambda e: (do_insert(), "break")[-1])  # break: must not also reach the window-wide Ctrl+Enter
        text_box.focus_set()

    def do_insert_segment(self, start_text: str, end_text: str, speaker: str, text: str) -> Optional[str]:
        """Validate and insert; returns an error message for the dialog, or None on success."""
        doc = self.app.active_doc
        if doc is None:
            return "No transcript open."
        start, end = parse_time(start_text), parse_time(end_text)
        if start is None or (end is None and (end_text or "").strip()):
            return "Times must look like 1:23.4 or 0:01:23.4."
        end = end if end is not None else start  # End is optional
        if is_blank_text(text):
            return "Type the missing words first."
        if end <= start:
            end = start + max(1.0, 0.35 * len(text.split()))  # sensible length if End wasn't set
        idx = doc.insert_segment(start, end, text, speaker)
        if self.app._commit(f"Inserted segment {idx + 1} at {short_ts(start)}.") is None:
            return "Could not save the transcript."
        self.rerender()
        self.load_segment_into_editor(idx)
        first = self.span_lookup.get((idx, 0))
        if first is not None:
            self.select_span(first, load_editor=False)
        self.app._append_log(f"Inserted a missed segment at {short_ts(start)} ({speaker or 'no speaker'}); logged in the edit history.", "SUCCESS")
        return None

    def delete_segment(self, ask: bool = True):
        doc, idx = self.app.active_doc, self.edit_seg_idx
        if doc is None or idx is None or idx >= len(doc.segments):
            return
        text = (doc.segments[idx].get("text") or "").strip()
        if ask and not is_blank_text(text) and not self.app._confirm(
                "Delete segment?", f"Delete segment {idx + 1}?\n\n“{text[:160]}”\n\nThe deletion is logged in the transcript's edit history.", parent=self.app, danger=True):
            return
        self.edit_original = ("", "")  # nothing left to autosave
        self.edit_text.delete("1.0", tk.END)
        if doc.delete_segment(idx) and self.app._commit(f"Deleted segment {idx + 1}.") is not None:
            self._clear_editor()
            self.rerender()
            if doc.segments:
                self.load_segment_into_editor(min(idx, len(doc.segments) - 1))

    def save_segment_edit(self, rerender: bool = True, reload: bool = True):
        doc, idx = self.app.active_doc, self.edit_seg_idx
        if doc is None or idx is None or idx >= len(doc.segments):
            return
        if is_blank_text(self.edit_text.get("1.0", "end-1c")) and not is_blank_text(self.edit_original[0]):
            self.delete_segment()  # saving an emptied segment = delete it (asks first)
            return
        changed = doc.edit_segment_text(idx, self.edit_text.get("1.0", "end-1c"))
        changed = doc.set_segment_speaker(idx, self.var_seg_speaker.get()) or changed
        changed = doc.set_segment_note(idx, self.var_seg_note.get()) or changed
        if not changed:
            return
        if self.app._commit(f"Saved segment {idx + 1} — transcript and exports updated.") is not None:
            self.edit_original = ((doc.segments[idx].get("text") or "").strip(), doc.segments[idx].get("speaker") or "")
            self.edit_note_original = doc.segment_note(idx)
            if rerender:
                self.rerender()
            if reload:
                self.load_segment_into_editor(idx)

    def autosave_edit(self, rerender: bool = True):
        if self.editor_dirty():
            self.save_segment_edit(rerender=rerender, reload=rerender)

    def save_before(self, what: str, doc_too: bool = False) -> bool:
        """Before quitting, updating or renaming: save what is typed in the open segment (and the transcript). If that
        fails, say why and ask whether to go on anyway — it used to be passed over, and the typing was lost."""
        try:
            self.autosave_edit(rerender=False)
            if doc_too and self.app.active_doc is not None:
                self.app.active_doc.save()
            return True
        except Exception as exc:  # noqa: BLE001  (a UI boundary: shown, and the choice is yours)
            self.app._append_log(f"Could not save the open transcript before {what}: {exc}", "ERROR")
            return self.app._confirm("Not saved", f"The open transcript could not be saved before {what}:\n\n{exc}\n\n"
                                       f"Go on anyway? What you typed in the open segment would be lost.",
                                       icon="warning", default="no", parent=self.app)

    def revert_segment_edit(self):
        if self.edit_seg_idx is None:
            return
        self.edit_text.delete("1.0", tk.END)
        self.edit_text.insert("1.0", self.edit_original[0])
        self.var_seg_speaker.set(self.edit_original[1])
        self.var_seg_note.set(self.edit_note_original)

    def split_at_current_word(self):
        doc = self.app.active_doc
        if doc is None or self.current_span is None:
            self.app.lbl_status.config(text="Click the word that should start the new segment, then Split.")
            return
        self.autosave_edit()
        if self.current_span is None:
            return
        sp = self.word_spans[self.current_span]
        if doc.split_segment(sp["seg"], sp["w"]) and self.app._commit(f"Split segment {sp['seg'] + 1} before “{sp['word']}”.") is not None:
            self.rerender()
            self.load_segment_into_editor(sp["seg"] + 1)
        else:
            self.app.lbl_status.config(text="Pick a word in the middle of a segment to split before it.")

    def merge_with_next(self):
        doc, idx = self.app.active_doc, self.edit_seg_idx
        if doc is None or idx is None:
            return
        self.autosave_edit()
        if doc.merge_with_next(idx) and self.app._commit(f"Merged segments {idx + 1} and {idx + 2}.") is not None:
            self.rerender()
            self.load_segment_into_editor(idx)
