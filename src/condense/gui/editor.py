"""Transcript editor: the transcript view and the segment editor. Navigation, history and review marks are in
navigation.py, history.py and review_marks.py."""
from condense.core import cuts as cutlib
from condense.core import episodes as eplib
from condense.gui import textrender
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.core.transcript import TranscriptDocument
from condense.core.util import is_blank_text, short_ts
from condense.gui import rounded
from condense.gui.popup import PopupMenu
from condense.gui.theme import MARKERS, SPEAKER_COLORS, THEME
from condense.gui.widgets import EDIT_MOD, IS_MAC, MOD, is_shortcut, kbd



def _key(fn):
    """A key of the transcript: fn, and "break". A plain <Key-c> binding also fires for ⌘C / Ctrl+C: step aside when a
    modifier is held, so copy, ⌘1–3 (tabs), ⌘R (start queue) and ⌃1–9 (Alt+1–9) keep working from the transcript.
    Shift, Caps Lock and Num Lock are not modifiers here, nor the fn bit a Mac puts on ↑/↓ (see widgets.SHORTCUT_MODS)."""
    def handler(event=None):
        if event is not None and is_shortcut(event):
            return None
        fn()
        return "break"
    return handler

class EditorMixin:
    # ------------------------------------------------------------------ transcript editor
    SHOW_FILTERS = ["All segments", "Uncertain", "Not checked", "With notes", "Cut"]
    EDIT_HINT = "Unchanged words keep their timing; corrected words are timed within the ones they replace. Every change is logged."

    def _build_tx_toolbar(self, holder):
        """Edit mode's toolbar: what you use while reviewing stays visible; the rest is one click away in a menu."""
        T = THEME
        bar = self._flow(holder, padx=4, pady=5, bg=T["bg_panel"], one_line=True)  # one row; the rest in ⋯
        bar.pack(fill=tk.X, pady=5)
        self.tx_bar = bar
        bar.add(self._dropdown(bar, "Transcript ▾", [
            ("Open transcript…", self._open_transcript),
            ("-",),
            ("Speakers…", self._show_speakers_dialog),
            ("Who is who? (name the detected speakers)…", self._match_speakers_dialog),
            ("Re-run speaker detection…", self._rediarize_dialog),
            ("-",),
            ("Episodes (interviews, phases)…", self._episodes_dialog),
            ("Find interview clips in this recording…", self._link_clips_dialog),
            ("Find untranscribed stretches…", self._gaps_dialog),
            ("-",),
            ("✎ Comment on the selection…  (⌘K)" if IS_MAC else "✎ Comment on the selection…  (Ctrl+Shift+K)", self._comment_dialog),
            ("-",),
            ("Mark whole transcript checked (100 %)", lambda: self.active_doc is not None and self._mark_transcripts_checked([self.active_doc.path], True)),
            ("Mark whole transcript not checked", lambda: self.active_doc is not None and self._mark_transcripts_checked([self.active_doc.path], False)),
            ("Restore all cuts…", self._restore_all_cuts),
        ]))
        bar.add(self._separator(bar))
        self.var_view_mode = tk.StringVar(value="Paragraphs")
        self._persist["view_mode"] = self.var_view_mode
        self._combo_values["view_mode"] = ["Paragraphs", "Segments"]
        cb = ttk.Combobox(bar, textvariable=self.var_view_mode, values=["Paragraphs", "Segments"], state="readonly", width=10, font=self.f["small"])
        cb.bind("<<ComboboxSelected>>", lambda e: (self._rerender(), self._back_to_transcript()))
        bar.add(cb)
        bar.add(self._label(bar, "Show", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]))
        self.var_show_filter = tk.StringVar(value="All segments")
        cmb_show = ttk.Combobox(bar, textvariable=self.var_show_filter, state="readonly", width=15, font=self.f["small"],
                                values=self.SHOW_FILTERS)
        self.cmb_show = cmb_show
        cmb_show.bind("<<ComboboxSelected>>", lambda e: (self._autosave_edit(rerender=False), self._rerender(), self._back_to_transcript()))
        bar.add(cmb_show)
        bar.add(self._separator(bar))
        bar.add(self._tool(bar, "Find", self._toggle_find, tip="Find and replace  ⌘F"))
        bar.add(self._tool(bar, "◀", lambda: self._jump_low_conf(-1), tip="Previous uncertain word  ←"))
        bar.add(self._label(bar, "Uncertain", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]))
        bar.add(self._tool(bar, "▶", lambda: self._jump_low_conf(+1), tip="Next uncertain word  →"))
        bar.add(self._separator(bar))
        bar.add(self._tool(bar, "✂ Cut", self._toggle_cut, tip="Cut the selection out of the analysis (or restore it)  X"))
        bar.add(self._tool(bar, "Episodes…", self._episodes_dialog))
        self.var_autoplay = tk.BooleanVar(value=True)
        self._persist["autoplay"] = self.var_autoplay
        self._persist["show_pct"] = self.var_show_pct

    def _build_segment_editor(self, frame):
        T = THEME
        # --- segment editor: under the transcript, as wide as it (the video beside them runs down to the timeline) ---
        ep = tk.Frame(frame, bg=T["bg_card"], padx=10, pady=8)
        ep.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.tx_edit_panel = ep  # Edit mode only (Code mode takes the whole column away)
        # one calm row: the segment on the left; ✓, the segmentation tools, ⋯ and Save & next on the right. The
        # speaker is chosen with the chips below (they show it too), Save and the rest are in ⋯ (⌘S still saves).
        head = tk.Frame(ep, bg=T["bg_card"])
        head.pack(fill=tk.X)
        # as wide as its text; the buttons are right-aligned, so they stay where they are while ↑/↓ change it
        self.lbl_edit_title = self._label(head, "Click a word to edit it", font="section", anchor="w")
        self.lbl_edit_title.pack(side=tk.LEFT)
        self.var_seg_speaker = tk.StringVar(value="")
        self.cmb_seg_speaker = ttk.Combobox(head, textvariable=self.var_seg_speaker, values=[], width=16, font=self.f["small"])  # (not shown)
        more = PopupMenu(self)
        more.add_command(label="Save", command=self._save_segment_edit, accelerator=kbd("⌘S"))
        more.add_command(label="Note…", command=self._open_note, accelerator="N")
        more.add_command(label="Revert my changes", command=self._revert_segment_edit)
        more.add_separator()
        more.add_command(label="Re-transcribe this passage…", command=self._retranscribe_dialog)
        markers = PopupMenu(self, parent=more)
        for label, text, _k in MARKERS:
            markers.add_command(label=label, command=lambda t=text: self._insert_marker(t))
        more.add_cascade(label="Insert marker", menu=markers)
        self.seg_more_menu = more
        row = self._flow(head, padx=5, pady=4, bg=T["bg_card"], one_line=True, align="right", extra_menu=lambda: self.seg_more_menu,
                         more_before_last=True)
        row.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(12, 0))
        self.edit_row = row
        self.btn_checked = ttk.Button(row, text="✓", style=rounded.style_for(row, "Check"), command=self._toggle_checked)
        self.btn_checked.condense_keep = True
        self._no_focus(self.btn_checked)
        self._tip(self.btn_checked, lambda: ("Checked — click to unmark" if rounded.base_style(str(self.btn_checked.cget("style"))) == "CheckOn.TButton"
                                             else "Mark checked") + "  C")
        row.add(self.btn_checked)
        # the segmentation tools are used all the time while reviewing: one click, and one key in the transcript
        row.add(self._tool(row, "Split", self._split_at_current_word, tip="Split before the selected word  S"))
        row.add(self._tool(row, "Merge", self._merge_with_next, tip="Merge with the next segment  M"))
        row.add(self._tool(row, "Insert", self._insert_segment_dialog, tip="Insert a segment  I"))
        row.add(self._tool(row, "Delete", self._delete_segment, tip="Delete this segment (asks first)  " + ("⌫" if IS_MAC else "Del")))
        save_next = self._tool(row, "✓ Save & next", self._check_and_next, primary=True, tip="Save, mark checked, open the next segment  ⌘↩")
        save_next.condense_keep = True
        row.add(save_next)
        self.btn_save_next = save_next
        self.edit_text = tk.Text(ep, height=3, wrap=tk.WORD, font=self.f["transcript"], bg=T["bg_input"], fg=T["fg_primary"],
                                 insertbackground=T["fg_primary"], relief=tk.FLAT, highlightthickness=1, highlightbackground=T["border"],
                                 highlightcolor=T["accent"], padx=8, pady=6, undo=True)
        self.spk_chips = self._flow(ep, padx=4, pady=4, bg=T["bg_card"])
        self.spk_chips.pack(fill=tk.X, pady=(6, 0))
        self.edit_text.pack(fill=tk.X, pady=(6, 2))
        for seq in (f"<{MOD}-Return>", f"<{MOD}-KP_Enter>"):  # main and number-pad Enter
            self.edit_text.bind(seq, lambda e: (self._check_and_next(), "break")[-1])
        for d in range(1, 10):
            self.bind_all(f"<{EDIT_MOD}-Key-{d}>", lambda e, d=d: (self._assign_speaker_number(d), "break")[-1])
        # the note: only there when the segment has one, or when asked for (N, or ⋯ ▸ Note…)
        extras = tk.Frame(ep, bg=T["bg_card"])
        extras.pack(fill=tk.X)
        note_row = tk.Frame(extras, bg=T["bg_card"])
        self.note_row = note_row
        self._label(note_row, "✎ Note", font="small", fg="#c4b5fd").pack(side=tk.LEFT, padx=(0, 6))
        self.var_seg_note = tk.StringVar(value="")
        self.ent_seg_note = self._entry(note_row, self.var_seg_note, font="small")
        self.ent_seg_note.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.ent_seg_note.bind("<Return>", lambda e: (self._save_segment_edit(), "break")[-1])
        for seq in (f"<{MOD}-Return>", f"<{MOD}-KP_Enter>"):
            self.ent_seg_note.bind(seq, lambda e: (self._check_and_next(), "break")[-1])
        self.edit_note_original = ""
        # only what is worth knowing about this segment (re-transcribed, Whisper wrote something else); the usual
        # hint about timing is a tooltip on the text box
        self.lbl_edit_hint = self._label(extras, "", font="small", fg=T["fg_dim"], height=1, anchor="w", justify=tk.LEFT)
        # (the timing hint is on the segment's title: a tooltip over the box being typed in was in the way — and
        # took the keys from it)
        self._tip(self.lbl_edit_title, self.EDIT_HINT)
        self.edit_seg_idx: Optional[int] = None
        self.edit_original = ("", "")

    def _build_transcript_text(self, frame):
        """Edit mode's transcript: read-only text with the checked bar in its margin, and its tags."""
        T = THEME
        self.span_starts: List[float] = []  # the drawn words: where each starts, by (segment, word), each line's tags
        self.span_lookup: Dict[Tuple[int, int], int] = {}
        self.seg_ranges: Dict[int, Tuple[str, str]] = {}
        # checked segments: a thin green bar in the margin beside their lines (instead of a ✓ in the text)
        self.check_bar = tk.Canvas(frame, width=self.CHECK_BAR_W, bg="#0b0d13", highlightthickness=0, bd=0)
        self.preview_text = tk.Text(frame, bg="#0b0d13", fg=T["fg_primary"], font=self.f["transcript"], relief=tk.FLAT, padx=12, pady=12,
                                    wrap=tk.WORD, highlightthickness=0, cursor="arrow", spacing1=2, spacing3=2, state=tk.DISABLED,
                                    insertwidth=0)
        textrender.make_readonly(self.preview_text)  # read-only without state=disabled (switching that lays it all out again)
        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=lambda a, b: (sb.set(a, b), self._schedule_check_bar()))
        frame.columnconfigure(0, weight=0)
        frame.columnconfigure(1, weight=1)
        self.check_bar.grid(row=0, column=0, sticky="ns")
        self.preview_text.grid(row=0, column=1, sticky="nsew")
        sb.grid(row=0, column=2, sticky="ns")
        self.preview_text.bind("<Configure>", lambda e: self._schedule_check_bar(), add="+")
        frame.bind("<Configure>", self._tx_frame_resized, add="+")
        pt = self.preview_text
        # the line above a paragraph — speaker and times — is small and quiet: the spoken text leads
        pt.tag_config("SEG_HDR", foreground=T["fg_dim"], font=self.f["small"], spacing1=12)
        for i, color in enumerate(SPEAKER_COLORS):
            pt.tag_config(f"SPK{i}", foreground=color, font=self.f["small_bold"], spacing1=12)
        pt.tag_config("HIGH", foreground=T["fg_primary"])
        pt.tag_config("MED", foreground="#f5c56b")
        pt.tag_config("LOW", foreground="#fb923c")
        pt.tag_config("POOR", foreground="#f87171", underline=True)
        pt.tag_config("PCT", foreground="#f87171", font=self.f["mono_small"])
        pt.tag_config("EDITSEG", background="#1c2a40")
        pt.tag_config("PLAYING", background="#1d3a2e")
        pt.tag_config("CURRENT", background="#3b4a63")
        pt.tag_config("MARKER", foreground="#8fb3ff", font=self.f["marker"])
        pt.tag_config("CUT", overstrike=True, foreground="#5b6475")
        pt.tag_config("NOTE", foreground="#c4b5fd", font=self.f["small"])
        pt.tag_config("FOUND", background="#5c4a12")
        pt.tag_config("CUT_HDR", foreground="#f59e0b", font=self.f["small_bold"])
        for i, color in enumerate(eplib.PALETTE):
            pt.tag_config(f"EPC{i}", foreground=color, font=self.f["small_bold"], spacing1=6, spacing3=2)
        pt.tag_config("MULTISEL", background="#3a2f5c")

    def _bind_transcript_keys(self, pt):
        """The single keys of the transcript (it is read-only, so they never type), and the boxes' Esc and Tab."""
        pt.bind("<ButtonRelease-1>", self._on_text_click)
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
            pt.bind(seq, lambda e: (self._transcript_menu(e), "break")[-1])  # re-transcribe / play what is highlighted
        pt.bind("<Shift-ButtonRelease-1>", self._on_shift_click)
        pt.bind("<Double-Button-1>", lambda e: (self._on_text_click(e), self._play_from_current_word(), "break")[-1])
        # A plain <Key-c> binding also fires for ⌘C / Ctrl+C: step aside when a modifier is held, so copy,
        # ⌘1–3 (tabs), ⌘R (start queue) and ⌃1–9 (Alt+1–9) keep working from the transcript. Shift, Caps Lock and
        # Num Lock are not modifiers here, nor the fn bit a Mac puts on ↑/↓ (see widgets.SHORTCUT_MODS).
        # single keys while the transcript has focus (it is read-only, so they never type anything)
        pt.bind("<Right>", _key(lambda: self._jump_low_conf(+1)))
        pt.bind("<Left>", _key(lambda: self._jump_low_conf(-1)))
        pt.bind("<Down>", _key(lambda: self._move_segment(+1)))
        pt.bind("<Up>", _key(lambda: self._move_segment(-1)))
        pt.bind("<Shift-Down>", _key(lambda: self._move_segment(+1, extend=True)))
        pt.bind("<Shift-Up>", _key(lambda: self._move_segment(-1, extend=True)))
        pt.bind("<space>", _key(self._toggle_play))
        for d in range(1, 10):
            pt.bind(f"<Key-{d}>", _key(lambda d=d: self._assign_speaker_number(d)))
            try:
                pt.bind(f"<KeyPress-KP_{d}>", _key(lambda d=d: self._assign_speaker_number(d)))  # number pad
            except tk.TclError:  # (a Tk without those key names)
                pass
        pt.bind("<Key-0>", _key(self._add_speaker_quick))
        for k in ("c", "C"):
            pt.bind(f"<Key-{k}>", _key(self._toggle_checked))
        for k in ("r", "R"):
            pt.bind(f"<Key-{k}>", _key(self._replay_segment))
        for k in ("x", "X"):
            pt.bind(f"<Key-{k}>", _key(self._toggle_cut))
        for k in ("e", "E"):
            pt.bind(f"<Key-{k}>", _key(self._mark_episode))
        for k in ("p", "P"):
            pt.bind(f"<Key-{k}>", _key(self._picture_now))  # a picture of this moment (or of the marked stretch)
        for k in ("Delete",) + (("BackSpace",) if IS_MAC else ()):  # the Mac's delete key is BackSpace; asks first
            pt.bind(f"<{k}>", _key(self._delete_segment))
        for keys, fn in ((("s", "S"), self._split_at_current_word), (("m", "M"), self._merge_with_next),
                         (("i", "I"), self._insert_segment_dialog)):
            for k in keys:
                pt.bind(f"<Key-{k}>", _key(fn))
        pt.bind("<Return>", _key(self._focus_editor))
        # Ctrl/⌘ + mouse wheel over the transcript: its text size (like a browser)
        for widget in (pt, self.edit_text):
            widget.bind(f"<{MOD}-MouseWheel>", lambda e: (self._transcript_size_step(+1 if e.delta > 0 else -1), "break")[-1])
            if not IS_MAC:
                widget.bind("<Control-Button-4>", lambda e: (self._transcript_size_step(+1), "break")[-1])
                widget.bind("<Control-Button-5>", lambda e: (self._transcript_size_step(-1), "break")[-1])
        pt.bind(f"<{MOD}-Key-a>", lambda e: (self._select_all_segments(), "break")[-1])
        self.edit_text.bind("<Tab>", _key(self._focus_transcript))  # a tab character is never wanted in a transcript
        # Esc while typing: save and go back to the transcript (↑/↓ move on, Return edits again). Outside the text
        # boxes Esc still plays and pauses; "break" keeps it from doing both.
        self.edit_text.bind("<Escape>", lambda e: (self._focus_transcript(), "break")[-1])
        self.ent_seg_note.bind("<Escape>", lambda e: (self._close_note(), "break")[-1])
        for k in ("n", "N"):
            pt.bind(f"<Key-{k}>", _key(self._open_note))
        self.cmb_seg_speaker.bind("<<ComboboxSelected>>", lambda e: self._on_speaker_combo())
        self.sel_segs: List[int] = []
        self.sel_anchor: Optional[int] = None
        self._sel_nseg = 0

    # ----- rendering -----
    def _rerender(self, keep_view: bool = True):
        if self.active_doc is None:
            return
        if self.__dict__.get("tx_mode") == "code" and self._cd_visible():
            self._tx_stale = True  # hidden while you code: drawn when you go back to Edit mode (it took ~0.5 s each time)
            return
        self._tx_stale = False
        self._cd_stale = True  # (and the other way round: Code mode is drawn again when you switch to it)
        keep = None
        if self.current_span is not None and self.current_span < len(self.word_spans):
            sp = self.word_spans[self.current_span]
            keep = (sp["seg"], sp["w"], sp["start"])
        anchor = self._view_anchor() if keep_view else None
        top = self.preview_text.yview()[0] if keep_view else 0.0
        self._render_doc(self.active_doc, reset_editor=False)
        if not (anchor and self._restore_view_anchor(anchor)):
            try:
                self.preview_text.yview_moveto(top)
            except tk.TclError:
                pass
        if keep is not None:
            idx = self.span_lookup.get(keep[:2])
            if idx is None or abs(self.word_spans[idx]["start"] - keep[2]) > 0.01:  # segments merged/split: by time
                idx = self._span_near(keep[2])
            if idx is not None:
                self._select_span(idx, scroll=False, load_editor=False)
        self._highlight_edit_segment()

    # A redraw can regroup paragraphs (a segment joins another speaker's turn, two segments merge, a cut header
    # appears or goes). Keeping the same *fraction* of the text in view then lands somewhere else, so the view is
    # anchored to words, as in a document editor: the first word on screen stays exactly where it was, and what changed
    # below it moves (a segment given to the speaker above joins that paragraph, a line or so higher). Only if the open
    # segment would then be off screen does the view follow it instead (back to the height it had).
    def _span_near(self, t: float) -> Optional[int]:
        import bisect
        if not self.span_starts:
            return None
        i = bisect.bisect_left(self.span_starts, t - 1e-6)
        cands = [j for j in (i - 1, i) if 0 <= j < len(self.span_starts)]
        return min(cands, key=lambda j: abs(self.span_starts[j] - t)) if cands else None

    CHECK_BAR_W = 8
    TX_RESIZE_REST_MS = 160

    def _show_note_row(self, show: bool):
        row = self.__dict__.get("note_row")
        if row is None:
            return
        self._note_shown = show
        if show:
            if self.lbl_edit_hint.winfo_manager():  # above a hint that is showing
                row.pack(fill=tk.X, pady=(0, 2), before=self.lbl_edit_hint)
            else:
                row.pack(fill=tk.X, pady=(0, 2))
        else:
            row.pack_forget()

    def _open_note(self):
        """N (or ⋯ ▸ Note…): the note line for the open segment, ready to type in."""
        if self.edit_seg_idx is None:
            self._move_segment(+1)
        if self.edit_seg_idx is None:
            return
        self._show_note_row(True)
        self.ent_seg_note.focus_set()
        self.ent_seg_note.icursor(tk.END)

    def _close_note(self):
        """Esc in the note: save it and back to the transcript; an empty note line goes away again."""
        self._focus_transcript()
        if not self.var_seg_note.get().strip():
            self._show_note_row(False)

    def _schedule_check_bar(self):
        """Redraw the margin bars once, after the scrolling or drawing in progress (not on every scroll event)."""
        if self.__dict__.get("_check_bar_job") is None:
            try:
                self._check_bar_job = self.after_idle(self._draw_check_bar)
            except tk.TclError:
                self._check_bar_job = None

    def _checked_bar_spans(self) -> List[Tuple[int, int]]:
        """(top, bottom) on screen of the checked segments in view, as drawn in the margin."""
        doc, pt = self.active_doc, self.preview_text
        if doc is None or not self.__dict__.get("seg_ranges"):
            return []
        try:
            h = int(pt.winfo_height())
            top_line = int(str(pt.index("@0,0")).split(".")[0])
            bot_line = int(str(pt.index(f"@0,{h}")).split(".")[0])
        except Exception:
            return []
        out = []
        rows = self.__dict__.get("_seg_rows")
        if rows is None or rows[0] is not self.seg_ranges:  # the segments by line, once per drawing of the text
            items = sorted((int(a.split(".")[0]), int(b.split(".")[0]), si, a, b) for si, (a, b) in self.seg_ranges.items())
            rows = self._seg_rows = (self.seg_ranges, items, [it[0] for it in items])
        import bisect
        items, firsts = rows[1], rows[2]
        k = max(0, bisect.bisect_left(firsts, top_line) - 1)  # a paragraph's segments: the one before may reach into view
        while k > 0 and items[k - 1][1] >= top_line:
            k -= 1
        for la, lb, si, a, b in items[k:bisect.bisect_right(firsts, bot_line)]:  # only those in view (not all 2,000)
            if lb < top_line or la > bot_line or si >= len(doc.segments) or not doc.segments[si].get("checked"):
                continue
            lb_, cb = b.split(".")
            last = f"{lb_}.{max(0, int(cb) - 1)}"
            ia, ib = pt.dlineinfo(a), pt.dlineinfo(last)
            ia = ia if isinstance(ia, tuple) else None
            ib = ib if isinstance(ib, tuple) else None
            if ia is None and ib is None and not (la < top_line and lb > bot_line):
                continue
            y0 = ia[1] + 2 if ia else 0
            y1 = ib[1] + ib[3] - 2 if ib else h
            out.append((y0, y1))
        return out

    def _draw_check_bar(self):
        self._check_bar_job = None
        cv = self.__dict__.get("check_bar")
        if cv is None:
            return
        spans = self._checked_bar_spans()
        if spans == self.__dict__.get("_check_bar_drawn"):
            return  # nothing moved (no checked segment in view, say): the canvas isn't drawn again
        self._check_bar_drawn = spans
        cv.delete("all")
        x = self.CHECK_BAR_W // 2
        for y0, y1 in spans:
            cv.create_line(x, y0, x, max(y0 + 1, y1), fill=THEME["ok"], width=3, capstyle="round")

    def _word_y(self, i: int) -> Optional[Tuple[int, int]]:
        """(top, height) on screen of word span i, or None when it is not in view."""
        sp = self.word_spans[i]
        try:
            bb = self.preview_text.bbox(f"{sp['line']}.{sp['c0']}")
        except tk.TclError:
            return None
        return (int(bb[1]), int(bb[3])) if isinstance(bb, tuple) and len(bb) == 4 else None

    def _view_anchor(self) -> Optional[Dict]:
        """Where the first word on screen and the open segment's word are now: {"top": (time, y), "cur": (time, y)}."""
        pt = self.preview_text
        out: Dict = {}
        try:
            idx = self.current_span
            if idx is not None and idx < len(self.word_spans):
                y = self._word_y(idx)
                if y is not None:
                    out["cur"] = (self.word_spans[idx]["start"], y[0])
            top_line = int(str(pt.index("@0,0")).split(".")[0])
            for line in range(top_line, top_line + 60):
                for i in self.line_spans.get(line, []):
                    y = self._word_y(i)
                    if y is not None and y[0] >= 0:
                        out["top"] = (self.word_spans[i]["start"], y[0])
                        break
                if "top" in out:
                    break
        except Exception:
            return out or None
        return out or None

    def _place_word(self, t: float, y: int) -> Optional[int]:
        """Scroll so that the word at time t is y pixels from the top, to within a display line (its own line, not its
        paragraph's first). By whole display lines, not pixels: on Linux, pixel scrolling made Tk lay out a long
        transcript again and again. Returns where it ended up."""
        i = self._span_near(t)
        if i is None:
            return None
        sp = self.word_spans[i]
        pt = self.preview_text
        index = f"{sp['line']}.{sp['c0']}"
        try:
            pt.yview(index)  # its paragraph at the top (the word may be some display lines further down) …
            got = self._word_y(i)
            if got is None:  # a paragraph taller than the window: bring the word itself into view
                pt.see(index)
                got = self._word_y(i)
            # A word cut off at the window's edge has a box only a pixel or two high: step by a whole text line, never
            # by that (it once sent the view to the end of the transcript). Lines with paragraph spacing are taller,
            # so a step falls short rather than past, and the next round makes up the rest.
            # A step that takes the word off the screen altogether is taken back and halved.
            line_h = max(1, int(self.f["transcript"].metrics("linespace")))
            cap = None
            for _ in range(8):  # … then by display lines to where it was (again: lines differ in height, can re-wrap)
                if got is None:
                    break
                lines = int(round((got[0] - y) / max(line_h, got[1])))
                if cap is not None:
                    lines = max(-cap, min(cap, lines))
                if not lines:
                    break
                pt.yview_scroll(lines, "units")
                new = self._word_y(i)
                if new is None:
                    pt.yview_scroll(-lines, "units")
                    cap = abs(lines) // 2
                    if not cap:
                        break
                    continue
                got = new
        except Exception:
            return None
        return got[0] if got else None

    def _restore_view_anchor(self, anchor) -> bool:
        if isinstance(anchor, tuple):  # (time, y) of one word
            anchor = {"cur": anchor}
        placed = False
        if anchor.get("top"):
            placed = self._place_word(*anchor["top"]) is not None
        cur = anchor.get("cur")
        if cur:
            i = self._span_near(cur[0])
            got = self._word_y(i) if i is not None else None
            h = max(1, int(self.preview_text.winfo_height()))
            line_h = max(got[1] if got else 0, int(self.f["transcript"].metrics("linespace")))  # a cut-off box is too low
            if got is None or got[0] < 0 or got[0] + 2 * line_h > h:  # the open segment would be out of view: follow it
                placed = self._place_word(cur[0], max(0, min(cur[1], h - 3 * line_h))) is not None or placed
        return placed

    @staticmethod
    def _render_group_key(doc, group, rsegs, cut_set, spk_tag, first, last, opts):
        """What a paragraph's drawing depends on: its segments, their speakers, notes, cut marks and words (text,
        times, confidence) — and the thresholds, the % switch and the speakers' colours."""
        parts = [opts, first.get("start"), last.get("end"), spk_tag.get(first.get("speaker"))]
        for si in group:
            seg = rsegs[si]
            words = seg.get("words") or ()
            parts.append((si, seg.get("speaker"), si in cut_set, getattr(doc, "_notes_now", {}).get(si),
                          None if words else seg.get("text"),
                          hash(tuple((w.get("word"), w.get("start"), w.get("end"), w.get("probability", w.get("prob")))
                                     for w in words))))
        return tuple(parts)

    def _render_group(self, doc, group, rsegs, cut_set, spk_tag, first, last, high_t, med_t, poor_t, show_pct):
        """A paragraph drawn on its own (from column 0): its runs of (text, tags), its words (line relative to its
        first line), which words are uncertain, and each segment's range."""
        out = textrender.Lines()
        rput = out.put
        wspans: List = []
        lows: List[int] = []
        ranges: Dict = {}
        spk = first.get("speaker")
        if group[0] in cut_set:
            rput("✂ cut  ", "CUT_HDR")
        if spk:
            rput(f"{spk}  ", spk_tag.get(spk, "SPK0"))
        rput(f"{short_ts(first['start'])} – {short_ts(last['end'])}\n", "SEG_HDR")
        for si in group:
            seg = rsegs[si]
            l0, c0s = out.line, out.col
            words = seg["words"]
            in_marker = False
            if words:
                for wi, w in enumerate(words):
                    w_str = str(w.get("word", ""))
                    if wi == 0 and out.col > 0 and not w_str.startswith(" "):
                        rput(" ")
                    prob = float(w.get("probability", w.get("prob", 0.85)))
                    tag = "HIGH" if prob >= high_t else ("MED" if prob >= med_t else ("LOW" if prob >= poor_t else "POOR"))
                    token = w_str.strip()
                    if token.startswith("["):
                        in_marker = True
                    if in_marker:
                        tag = "MARKER"
                        if token.endswith("]"):
                            in_marker = False
                    c0 = out.col + (len(w_str) - len(w_str.lstrip()))
                    if si in cut_set:
                        rput(w_str, tag, "CUT")
                    else:
                        rput(w_str, tag)
                    c1 = out.col
                    if show_pct and prob < poor_t:
                        rput(f"{int(round(prob * 100))}%", "PCT")
                    wspans.append((out.line - 1, c0, c1, float(w.get("start", seg["start"])), float(w.get("end", seg["end"])),
                                   prob, w_str.strip(), seg.get("speaker"), si, wi))
                    if prob < med_t:
                        lows.append(len(wspans) - 1)
            else:
                rput((" " if out.col > 0 else "") + (seg["text"] or "…"), *(("HIGH", "CUT") if si in cut_set else ("HIGH",)))
            ranges[si] = (l0 - 1, c0s, out.line - 1, out.col)
            note = getattr(doc, "_notes_now", {}).get(si)
            if note:
                rput(f"  ✎ {note}", "NOTE")
        rput("\n")
        return out.lines[:-1], wspans, lows, ranges

    def _render_doc(self, doc: TranscriptDocument, reset_editor: bool = True):
        """Draw a transcript in Edit mode (and Code mode, if shown): only the paragraphs that changed are built again
        (_render_cache), and only the lines that changed are sent to Tk (gui/textrender.py)."""
        if reset_editor and self.active_doc is not None and doc is not self.active_doc:
            self._remember_position()
            self._autosave_edit(rerender=False)  # the old document is about to be replaced
            self._player_pause()
        new_doc = doc is not self.active_doc
        self.active_doc = doc
        if new_doc:
            self._render_tidy(doc)
        report = doc.confidence_report(all_segments=True)
        cut_set = {i for i in range(len(doc.segments)) if doc.is_segment_cut(i)} if doc.cuts else set()
        high_t, med_t, poor_t = report["high_thresh"], report["med_thresh"], report["poor_thresh"]
        show_pct = bool(self.var_show_pct.get())
        if new_doc:
            self._project_follow_doc(doc)
            self._forget_project_cache()
            if self.project_panel.ready:
                self.project_panel.mark_open()
        roster = self._roster()
        spk_tag = {spk: f"SPK{i % len(SPEAKER_COLORS)}" for i, spk in enumerate(roster)}
        rsegs = report["segments"]
        groups, show = self._render_groups(doc, rsegs, cut_set, med_t)
        txt = self.preview_text
        out, spans, line_spans, low, seg_ranges, new_cache = self._render_lines(
            doc, groups, rsegs, cut_set, spk_tag, (high_t, med_t, poor_t, show_pct))
        self._render_cache, self._render_cache_doc = new_cache, doc
        self._shown_lines = textrender.show_lines(txt, self.__dict__.get("_shown_lines"), out.lines)
        for tag in ("sel", "FOUND", "MULTISEL", "EDITSEG", "PLAYING", "CURRENT"):  # as after a full redraw; repainted below
            txt.tag_remove(tag, "1.0", tk.END)
        for tag in ("CUT", "FOUND", "MULTISEL", "EDITSEG", "PLAYING", "CURRENT"):
            txt.tag_raise(tag)

        self.word_spans, self.line_spans, self.low_conf, self.current_span = spans, line_spans, low, None
        self.span_starts = [sp["start"] for sp in spans]
        self.span_lookup = {(sp["seg"], sp["w"]): i for i, sp in enumerate(spans)}
        self.seg_ranges = seg_ranges
        self._schedule_check_bar()  # checked marks are in the margin: the text itself may not have changed
        if new_doc:
            self.sel_segs, self.sel_anchor = [], None
        self._paint_multi_selection()
        self._paint_found()
        self._render_summary(doc, report, spans, low, roster, groups, show)
        self.cmb_seg_speaker.configure(values=roster)
        if self.__dict__.get("cmb_show") is not None:
            self.cmb_show.configure(values=self.SHOW_FILTERS + [f"In {t}" for t in self._episode_types()])
        self._refresh_speaker_chips()
        if new_doc:
            self._render_opened(doc)
        self._update_time_label()
        self._timeline_redraw()
        if new_doc:
            self._video_stop()
            self._toggle_video_panel()
            self._video_still(self.play_pos)
        if self.__dict__.get("cd_text") is not None and self._cd_visible():
            self._cd_refresh()  # the Coding tab shows the same transcript (also after undo)
        else:
            self._cd_stale = True  # (drawn when you switch to Code mode)

    def _render_tidy(self, doc: TranscriptDocument):
        """A transcript just opened: its text matched to its timed words, empty segments removed (saved, and said)."""
        synced = doc.sync_text_with_words()
        removed = doc.remove_empty_segments()
        if synced or removed:
            try:
                doc.save()
                doc.export_all()
                parts = []
                if synced:
                    parts.append(f"matched the text of {synced} segment(s) to their timed words")
                if removed:
                    parts.append(f"removed {removed} empty segment(s)")
                self._append_log(f"{doc.base_name}: {' and '.join(parts)}; exports regenerated, logged in the edit history.", "INFO")
            except Exception as exc:
                self._append_log(f"Could not save cleanup: {exc}", "WARN")

    def _render_groups(self, doc: TranscriptDocument, rsegs, cut_set, med_t) -> Tuple[List[List[int]], str]:
        """What is shown, as groups of segments: a filter shows the matching segments one by one; otherwise paragraphs,
        or every segment. Returns (groups, the filter's name)."""
        show = self.var_show_filter.get() if self.__dict__.get("var_show_filter") is not None else "All segments"
        if show != "All segments":  # a filter shows matching segments one by one
            def wanted(i):
                if show == "Uncertain":
                    return any(float(w.get("probability", w.get("prob", 0.85))) < med_t for w in rsegs[i].get("words") or [])
                if show == "Not checked":
                    return not doc.segments[i].get("checked") and i not in cut_set
                if show == "With notes":
                    return i in notes_now
                if show.startswith("In "):
                    return i in in_episode
                return i in cut_set
            in_episode = set()
            notes_now = doc.segment_notes()
            if show.startswith("In "):
                for ep in doc.episodes:
                    if ep["type"] == show[3:]:
                        in_episode.update(doc.episode_segments(ep))
            groups = [[i] for i in range(len(rsegs)) if not is_blank_text(rsegs[i].get("text")) and wanted(i)]
        elif self.var_view_mode.get() == "Paragraphs":
            groups = [p["segments"] for p in doc.paragraphs(include_cut=True)]
        else:
            groups = [[i] for i in range(len(rsegs)) if not is_blank_text(rsegs[i].get("text"))]
        return groups, show

    def _render_lines(self, doc: TranscriptDocument, groups, rsegs, cut_set, spk_tag, render_opts):
        """The text's lines with their tags, built in Python, each paragraph from the cache when nothing in it changed
        (a 5-hour transcript has 40 000 words: building them all again took ~0.4 s); the episodes' start and end lines
        between them. Returns (lines, word spans, spans by line, uncertain words, segment ranges, the new cache)."""
        high_t, med_t, poor_t, show_pct = render_opts
        spans: List[Dict] = []
        line_spans: Dict[int, List[int]] = {}
        low: List[int] = []
        seg_ranges: Dict[int, Tuple[str, str]] = {}
        # built in Python first, then only what changed is sent to Tk (gui/textrender.py)
        out = textrender.Lines()
        put = out.put
        eps, next_ep, open_eps = doc.episodes, 0, []
        old_cache = self.__dict__.get("_render_cache") or {}
        if self.__dict__.get("_render_cache_doc") is not doc:
            old_cache = {}
        new_cache: Dict = {}
        doc._notes_now = doc.segment_notes()  # (once per drawing: the notes are comments on the segments' words)
        for group in groups:
            first, last = rsegs[group[0]], rsegs[group[-1]]
            gstart = float(doc.segments[group[0]].get("start", 0.0))
            for ep in list(open_eps):  # episodes that ended before this paragraph
                if gstart >= ep["end"] - 0.05:
                    put(f"■ end of {ep['type']} {ep.get('label') or ''}\n", self._episode_tag(ep["type"]))
                    open_eps.remove(ep)
            while next_ep < len(eps) and eps[next_ep]["start"] <= gstart + 0.05:
                ep = eps[next_ep]
                next_ep += 1
                if ep["end"] <= gstart:
                    continue
                approx = "≈ " if ep.get("approx") else ""
                put(f"▶ {ep['type']} {ep.get('label') or ''}   {approx}{short_ts(ep['start'])[:-2]} – {short_ts(ep['end'])[:-2]}\n",
                    self._episode_tag(ep["type"]))
                open_eps.append(ep)
            # the paragraph as it was drawn last time, if nothing in it changed (a 5-hour transcript has 40 000 words:
            # building them all again after every change took ~0.4 s; a speaker changes one paragraph)
            gkey = self._render_group_key(doc, group, rsegs, cut_set, spk_tag, first, last, render_opts)
            built = old_cache.get(gkey)
            if built is None:
                built = self._render_group(doc, group, rsegs, cut_set, spk_tag, first, last, high_t, med_t, poor_t, show_pct)
            new_cache[gkey] = built
            glines, wspans, lows, ranges = built
            line0 = out.line
            textrender.extend_lines(out, glines)
            base = len(spans)
            for (dl, c0, c1, ws, we, prob, word, speaker, si, wi) in wspans:
                spans.append({"line": line0 + dl, "c0": c0, "c1": c1, "start": ws, "end": we, "prob": prob, "word": word,
                              "speaker": speaker, "seg": si, "w": wi})
                line_spans.setdefault(line0 + dl, []).append(len(spans) - 1)
            low.extend(base + k for k in lows)
            for si, (dl0, col0, dl1, col1) in ranges.items():
                seg_ranges[si] = (f"{line0 + dl0}.{col0}", f"{line0 + dl1}.{col1}")
        return out, spans, line_spans, low, seg_ranges, new_cache

    def _render_summary(self, doc: TranscriptDocument, report, spans, low, roster, groups, show: str):
        """The line above the transcript: checked, words, uncertain, mean p, speakers, edited, cuts, the filter."""
        total = max(1, len(spans))
        edited = sum(1 for s in doc.segments if s.get("edited"))
        self.lbl_ci_summary.config(
            # short and calm: one line beside "Aa", the cuts and the filter still fit (p: mean word probability)
            text=f"{doc.base_name}  ·  {doc.checked_fraction() * 100:.0f}% checked  ·  {len(spans)} words  ·  "
                 f"{len(low)} uncertain ({len(low) * 100 / total:.0f}%)  ·  mean p {report['overall_ci'][0] * 100:.0f}%  ·  "
                 f"{len(roster)} speaker{'' if len(roster) == 1 else 's'}" + (f"  ·  {edited} edited" if edited else "")
                 + (f"  ·  ✂ {cutlib.describe(doc.cuts)}" if doc.cuts else "")
                 + (f"  ·  showing {len(groups)} {show.lower()}" if show != "All segments" else "")
        )

    def _render_opened(self, doc: TranscriptDocument):
        """A transcript just opened: the editor empty, the task's progress, a hint (or that its media is missing), and
        where you left it."""
        self.play_pos = 0.0
        self._clear_editor()
        self._update_task_progress(doc)
        media = self._media()
        if media:
            self.lbl_word.config(text="")
            self.lbl_status.config(text=kbd("Click a word to edit its segment · drag or ⇧-click to select several · 1–9 assigns a speaker · "
                                            "↑/↓ segments · ←/→ uncertain words · View ▸ Keyboard Shortcuts"))
        else:
            self.lbl_word.config(text="")
            self.lbl_status.config(text="⚠ Playback media not found (moved or deleted?) — see 'media' in the .transcript.json")
        self._resume_position(doc)

    def _select_span(self, idx: int, autoplay: bool = False, scroll: bool = True, load_editor: bool = True):
        if not (0 <= idx < len(self.word_spans)):
            return
        sp = self.word_spans[idx]
        if load_editor and sp["seg"] != self.edit_seg_idx and self._editor_dirty():
            target = (sp["start"], sp["word"])  # by time + text: segment numbers may shift if the edit deleted a segment
            self._save_segment_edit(reload=False)  # never lose an edit by clicking elsewhere
            idx = next((i for i, x in enumerate(self.word_spans) if x["start"] == target[0] and x["word"] == target[1]), None)
            if idx is None:
                return
            sp = self.word_spans[idx]
        self.current_span = idx
        a, b = f"{sp['line']}.{sp['c0']}", f"{sp['line']}.{sp['c1']}"
        self.preview_text.tag_remove("CURRENT", "1.0", tk.END)
        self.preview_text.tag_add("CURRENT", a, b)
        if scroll:
            self.preview_text.see(a)
        pos = f"  ·  uncertain {self.low_conf.index(idx) + 1} of {len(self.low_conf)}" if idx in self.low_conf else ""
        # (the speaker is the filled chip below)
        self.lbl_word.config(text=f"“{sp['word']}”  {short_ts(sp['start'])}  ·  p {sp['prob'] * 100:.0f}%{pos}", fg=THEME["fg_dim"])
        if load_editor and sp["seg"] != self.edit_seg_idx:
            self._load_segment_into_editor(sp["seg"])
        if not self.playing:
            self.play_pos = max(0.0, sp["start"] - 0.5)
            self._update_time_label()
            self._video_still(sp["start"])
        if autoplay:
            self._player_start(max(0.0, sp["start"] - 1.0), duration=max(3.0, sp["end"] - sp["start"] + 2.5))

    def _span_at(self, event) -> Optional[int]:
        index = self.preview_text.index(f"@{event.x},{event.y}")
        line, col = (int(v) for v in index.split("."))
        for i in self.line_spans.get(line, []):
            sp = self.word_spans[i]
            if sp["c0"] <= col < max(sp["c1"], sp["c0"] + 1):
                return i
        return None

    def _on_text_click(self, event):
        self._take_keys(self.preview_text)  # (also when no window of Condense had the keys)
        dragged = self._segments_in_sel()  # read before a save re-renders the text (which drops the selection)
        doc = self.active_doc
        n_before = len(doc.segments) if doc is not None else 0
        i = self._span_at(event)
        if i is not None:
            self._select_span(i)
            if self.playing:
                self._player_start(max(0.0, self.word_spans[self.current_span]["start"] - 0.5))
        if len(dragged) > 1 and doc is not None and len(doc.segments) == n_before:
            anchor = dragged[-1] if self.edit_seg_idx == dragged[0] else dragged[0]
            self._set_multi_selection(dragged, anchor)
        else:
            self._clear_multi_selection()

    def _on_shift_click(self, event):
        """⇧-click: select every segment from the open one (or the selection's start) to the clicked one."""
        self.preview_text.focus_set()
        anchor = self.sel_anchor if self.sel_anchor is not None else self.edit_seg_idx
        i = self._span_at(event)
        if i is None:
            return None
        self._select_span(i)
        if anchor is not None and self.current_span is not None:
            self._extend_selection(anchor, self.word_spans[self.current_span]["seg"])
        return None  # let Tk's own release handling run (it stops drag auto-scrolling)

    # ----- segment editor -----
    def _clear_editor(self):
        self.edit_seg_idx = None
        self.edit_original = ("", "")
        self.edit_text.delete("1.0", tk.END)
        self.var_seg_speaker.set("")
        self.edit_note_original = ""
        self.var_seg_note.set("")
        self._show_note_row(False)
        self.lbl_edit_title.config(text="Click a word to edit it")
        self.preview_text.tag_remove("EDITSEG", "1.0", tk.END)

    def _editor_dirty(self) -> bool:
        if self.edit_seg_idx is None:
            return False
        text = " ".join(self.edit_text.get("1.0", "end-1c").split())
        note = " ".join(self.var_seg_note.get().split())
        return (text != " ".join(self.edit_original[0].split()) or self.var_seg_speaker.get().strip() != self.edit_original[1]
                or note != self.edit_note_original)

    def _load_segment_into_editor(self, seg_idx: int):
        doc = self.active_doc
        if doc is None or not (0 <= seg_idx < len(doc.segments)):
            return
        seg = doc.segments[seg_idx]
        words = seg.get("words") or []
        # exactly what is highlighted in the transcript: the timed words
        text = ("".join(str(w.get("word", "")) for w in words) if words else (seg.get("text") or "")).strip()
        speaker = seg.get("speaker") or ""
        self.edit_seg_idx = seg_idx
        self.edit_original = (text, speaker)
        self.edit_text.delete("1.0", tk.END)
        self.edit_text.insert("1.0", text)
        self.edit_text.edit_reset()
        self.var_seg_speaker.set(speaker)
        self.edit_note_original = doc.segment_note(seg_idx)
        self.var_seg_note.set(self.edit_note_original)
        self._show_note_row(bool(self.edit_note_original))
        self._refresh_speaker_chips()
        mark = " ✎" if seg.get("edited") else ""  # (checked: the ✓ button beside it is green)
        self.btn_checked.configure(style=rounded.style_for(self.btn_checked.master, "CheckOn" if seg.get("checked") else "Check"))
        self.lbl_edit_title.config(text=f"{seg_idx + 1}/{len(doc.segments)} · {short_ts(seg.get('start', 0))} – {short_ts(seg.get('end', 0))}{mark}")
        orig = seg.get("text_whisper")
        rt = seg.get("retranscribed") or {}
        if rt and not seg.get("edited"):
            what = "translated to English" if rt.get("task") == "translate" else "re-transcribed"
            self.lbl_edit_hint.config(text=kbd(f"This segment was {what} with Whisper {rt.get('model')} (language: {rt.get('language')}). "
                                               "Undo (⌘Z) brings back the previous version."), fg="#8fb3ff")
            self.lbl_edit_hint.pack(fill=tk.X)
        elif orig and " ".join(str(orig).split()) != " ".join(text.split()) and not seg.get("edited"):
            self.lbl_edit_hint.config(text=f"Whisper's own text for this segment differed: “{str(orig).strip()[:110]}” — listen and correct if needed.",
                                      fg=THEME["warn"])
            self.lbl_edit_hint.pack(fill=tk.X)
        else:
            self.lbl_edit_hint.config(text="", fg=THEME["fg_dim"])  # the usual hint is on the text box, on hover
            self.lbl_edit_hint.pack_forget()
        self._highlight_edit_segment()

    def _highlight_edit_segment(self):
        self.preview_text.tag_remove("EDITSEG", "1.0", tk.END)
        rng = self.seg_ranges.get(self.edit_seg_idx) if self.edit_seg_idx is not None else None
        if rng:
            self.preview_text.tag_add("EDITSEG", *rng)
