"""Code mode of the Transcript tab: the project's codebook on the left, the open transcript with a coloured line
for every coding (each episode tinted, each comment a ✎), and the transcript's codings below. Edit mode (editor.py) is the same tab with the segment editor;
⌘E / Ctrl+E switches, and the player, the video and the timeline belong to both.

Code words: select them in the text, then double-click a code (or press Return to use the selected code, or 1–9 for
the recent codes, or N for a new code). Code by time — what happens without words, or before the transcript is
checked: mark a range on the timeline below (coding_timeline.py) and code it the same way. Codings are saved in the transcript (with backups and undo); the codebook in the study folder.
"""
import bisect

from condense.core import coding as cod
from condense.core import episodes as eplib
from condense.core import project as proj
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import simpledialog, ttk
from condense.core.transcript import TranscriptDocument
from condense.core.util import short_ts
from condense.gui.editor import moments_key
from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME
from condense.gui.widgets import EDIT_MOD, IS_MAC, MOD, is_shortcut

from condense.gui.codebook_panel import CodebookPanelPart
from condense.gui.coding_stripes import EP_LANE, MAX_COLS, SHOW_KINDS, STRIPE_GAP, STRIPE_W, CodingStripesPart, _mix


class CodeMode(CodebookPanelPart, CodingStripesPart):
    """Code mode of the Transcript tab: the project's codebook, the open transcript with a coloured line per coding in its margin, and the list of codings. A part of the main window of its own: the app holds it as app.code_mode, and it reaches the rest of the app through self.app. Made of three parts: this module (building, state, coding actions, codings list), CodebookPanelPart (codebook_panel.py) and CodingStripesPart (coding_stripes.py)."""
    def __init__(self, app):
        self.app = app
    # ================================================================== building
    def build(self):
        """Code mode of the Transcript tab: the codebook left of the text, the transcript with stripes, the codings under
        it; its toolbar in place of the Edit toolbar. The player, the video and the timeline are the tab's own."""
        T = THEME
        self.state = {"doc": None, "words": [], "line_words": {}, "resolved": [], "sel": None, "tl_drag": None,
                    "recent": [], "rendered_for": None}
        frame = self.app.tx_text_frame  # one transcript for both modes: Code mode's parts are put around it
        self._build_codebook(self.app.tab_codes)
        self._build_toolbar()
        self._build_text(frame)
        self._build_list(frame)
        self.app.notebook.bind("<<NotebookTabChanged>>", lambda e: self._on_tab(), add="+")
        self.show_state()
        for seq in (f"<{MOD}-Key-e>", f"<{MOD}-Key-E>"):
            self.app.bind_all(seq, lambda e: (self.app._set_tx_mode(), "break")[-1])
        self.app._bind_comment_keys()
        self.app._mode_buttons()
        mode = self.app.settings.get("tx_mode")
        if mode == "code":
            self.app.after_idle(lambda: self.app._set_tx_mode("code", select_tab=False))

    def _build_codebook(self, tab):
        """The codebook (or: open a project first), in the side panel's Codes tab: Code mode brings it up, and the
        side panel's ◂ hides it with the rest. The transcript keeps its width in both modes."""
        T = THEME
        self.left = tk.Frame(tab, bg=T["bg_panel"], padx=2)
        self.left.pack(fill=tk.BOTH, expand=True)
        self._none = tk.Frame(self.left, bg=T["bg_panel"])
        self._none_lbl = self.app._wrapping_label(self._none, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        self._none_lbl.pack(fill=tk.X, pady=(0, 8))
        row = tk.Frame(self._none, bg=T["bg_panel"])
        row.pack(fill=tk.X)
        self.app._tool(row, "New Project…", self.app._new_project_dialog, primary=True).pack(side=tk.LEFT)
        self.app._tool(row, "Open Project…", self.app._open_project_dialog).pack(side=tk.LEFT, padx=(6, 0))

        left = self._book = tk.Frame(self.left, bg=T["bg_panel"])
        hdr = tk.Frame(left, bg=T["bg_panel"])
        hdr.pack(fill=tk.X)
        self.app._heading(hdr, "Codebook", bg=T["bg_panel"]).pack(side=tk.LEFT)
        self._var_search = tk.StringVar(value="")
        ent = self.app._entry(left, self._var_search, font="small", width=20)
        ent.pack(fill=tk.X, pady=(6, 4))
        self.app._placeholder(ent, self._var_search, "Search codes")
        self._var_search.trace_add("write", lambda *a: self.fill_codebook())
        # one row: + Code, + Subcode, Edit…; the rest (and what doesn't fit) in ⋯
        bar = self.app._flow(left, padx=3, pady=3, bg=T["bg_panel"], one_line=True, extra_menu=lambda: self._book_menu)
        bar.pack(fill=tk.X)
        bar.add(self.app._tool(bar, "+ Code", lambda: self.new_code(parent=None), tip="A new top-level code"))
        bar.add(self.app._tool(bar, "+ Subcode", lambda: self.new_code(parent=self.selected_code()), tip="A new code under the chosen one"))
        bar.add(self.app._tool(bar, "Edit…", lambda: self.edit_code(self.selected_code()), tip="Name, colour and description of the chosen code"))
        bar.add(self.app._tool(bar, "Passages…", lambda: self.app._retrieval_window([self.selected_code()] if self.selected_code() else None),
                           tip="Every coded passage across the project — a table to sort and filter, and the counts"))
        self._book_menu = self.app._make_menu([
            ("Merge into another code…", lambda: self.merge_dialog(self.selected_code())),
            ("Delete code…", lambda: self.delete_code(self.selected_code())),
            ("-",),
            ("Show on the timeline / hide", lambda: self.app.timeline.set_shown(self.selected_code(),
                                                                         self.selected_code() not in self.app.timeline.shown_codes())),
            ("Timeline: back to the codes used", lambda: [self.app.timeline.set_shown(c, False) for c in self.app.timeline.shown_codes()]),
            ("-",),
            ("Refresh counts", lambda: self.fill_codebook(recount=True)),
        ])
        tf = tk.Frame(left, bg=T["bg_panel"])
        tf.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        tree = ttk.Treeview(tf, columns=("n",), show="tree", style="Queue.Treeview", selectmode="browse")
        tree.column("#0", width=200, stretch=True)
        tree.column("n", width=44, anchor="e", stretch=False)
        sb = ttk.Scrollbar(tf, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.bind("<Double-Button-1>", lambda e: self.apply(self.selected_code()))
        tree.bind("<<TreeviewSelect>>", lambda e: (self._show_code_info(), self.fill_list()))
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
            tree.bind(seq, self._code_menu)
        self.tree = tree
        self._lbl_info = self.app._wrapping_label(left, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        self._lbl_info.pack(fill=tk.X, pady=(6, 0))

    def _build_toolbar(self):
        """The Code toolbar, in place of the Edit toolbar: one row; the rest in ⋯ (the recent codes' chips at its end)."""
        T = THEME
        top = self.app._flow(self.app.mode_holder, padx=4, pady=5, bg=T["bg_panel"], one_line=True)  # one row; the rest in ⋯
        self.bar = top
        top.add(self.app._tool(top, "Code selection", lambda: self.apply(self.selected_code()),
                           tip="Code the selection with the chosen code  ↩   (or 1–9 for a recent code)"))
        top.add(self.app._tool(top, "New code", lambda: self.new_code(parent=self.selected_code(), apply=True),
                           tip="A new code for the selection  N"))
        top.add(self.app._tool(top, "By time…", lambda: self.time_dialog(*(self.app.timeline.mark() or (None, None))),
                           tip="Code a stretch of the video by its times (I and O on the timeline)"))
        top.add(self.app._tool(top, "✎ Comment", lambda: self.app._comment_dialog(), tip="Comment on the selection or the open segment  M"))
        top.add(self.app._separator(top))
        top.add(self.app._tool(top, "▶ Selection", self._play_selection, tip="Play what is selected"))
        top.add(self.app._tool(top, "⇔ Video", self.video_size, tip="Make the video larger or smaller"))
        self.var_show = {k: tk.BooleanVar(value=bool(self.app.settings.get(f"cd_show_{k}", True))) for k in SHOW_KINDS}
        for k, v in self.var_show.items():
            v.trace_add("write", lambda *_a, k=k: self.show_changed(k))
        self.var_confidence = tk.BooleanVar(value=bool(self.app.settings.get("code_confidence")))
        self.var_confidence.trace_add("write", lambda *_a: self.confidence_changed())
        show = self.app._dropdown(top, "Show ▾", [("check", "Episodes", self.var_show["episodes"]),
                                              ("check", "Codes", self.var_show["codes"]),
                                              ("check", "Comments", self.var_show["comments"]),
                                              ("check", "Confidence colours", self.var_confidence)])
        self.app._tip(show, "What shows in and beside the text: episodes (tinted, with their line), codes (lines), "
                            "comments (✎), and the words' confidence colours as in Edit mode (off at first)")
        self._btn_show = show
        top.add(show)
        self._recent_items: List = []  # the recent codes: chips at the end of the same row (what doesn't fit: in ⋯)

    def _build_text(self, frame):
        """Code mode on the one transcript text (the editor's): its tags and keys, and the codes' stripes in the margin
        beside it, where Edit mode has its checked bar."""
        T = THEME
        self.stripes = tk.Canvas(self.app.editor.margin, width=STRIPE_W * 3, bg=THEME["bg_text"], highlightthickness=0, bd=0)
        self.text = t = self.app.editor.preview_text
        self.app.editor.scroll_hooks.append(lambda: self.visible() and self._draw_stripes_soon())
        t.tag_config("TS", foreground=T["fg_dim"], font=self.app.f["small"])
        t.tag_config("EP", font=self.app.f["small_bold"], spacing1=8)
        t.tag_config("CODED", underline=True)
        t.tag_config("KSEL", background="#47395c")
        t.tag_config("MOMENT", font=self.app.f["small_bold"], spacing1=6, spacing3=4, elide=True)  # (shown in Code mode)
        self.ep_tints = [_mix(c, THEME["bg_text"], 0.09) for c in eplib.PALETTE]
        for k, tint in enumerate(self.ep_tints):
            t.tag_config(f"EPB{k}", background=tint)
            try:
                t.tag_config(f"EPB{k}", lmargincolor=tint, rmargincolor=tint)  # Tk 8.6.6 and later
            except tk.TclError:
                pass
            t.tag_lower(f"EPB{k}")  # under codings, selections and what plays
        t.tag_raise("sel")
        # Code mode's handlers on the shared text (ModeText runs them only in Code mode): read-only, but selectable
        t.binding_mode = "code"
        try:
            t.bind("<Key>", self.key)
            for d in range(1, 10):  # speakers (more specific than <Key>, so it doesn't depend on which state bit Alt is)
                t.bind(f"<{EDIT_MOD}-Key-{d}>", lambda e, d=d: (self.app.editor.assign_speaker_number(d), "break")[-1])
            t.bind("<Double-Button-1>", self._play_word)
            t.bind("<ButtonRelease-1>", lambda e: self._click(e))
            for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
                t.bind(seq, self._text_menu)
            t.bind("<Configure>", lambda e: self.visible() and self._draw_stripes_soon())
        finally:
            t.binding_mode = "edit"
        self.stripes.bind("<Button-1>", self._stripe_click)

    def _build_list(self, frame):
        """Under the transcript in Code mode (where Edit mode has the segment editor): the transcript's codings — only
        the selected code's, if ticked; Memo…, Change code…, Delete."""
        T = THEME
        lst = self.list_panel = tk.Frame(frame, bg=T["bg_panel"], height=200)
        lst.pack_propagate(False)
        frame.bind("<Configure>", self.fit_list, add="+")
        self._lbl_doc = self.app._label(lst, "", font="small_bold", bg=T["bg_panel"], anchor="w")
        self._lbl_doc.pack(fill=tk.X, pady=(6, 0))
        lbar = tk.Frame(lst, bg=T["bg_panel"])
        lbar.pack(fill=tk.X, pady=(4, 2))
        self._lbl_list = self.app._heading(lbar, "Codings", bg=T["bg_panel"])
        self._lbl_list.pack(side=tk.LEFT)
        self._var_only = tk.BooleanVar(value=False)
        self.app._check(lbar, "only the selected code", self._var_only, bg=T["bg_panel"], font="small").pack(side=tk.LEFT, padx=(10, 0))
        self._var_only.trace_add("write", lambda *a: self.fill_list())
        acts = self.app._flow(lbar, padx=4, pady=2, bg=T["bg_panel"], one_line=True, align="right")  # what doesn't fit: in ⋯
        acts.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 0))
        acts.add(self.app._tool(acts, "Memo…", lambda: self.memo(self._list_selected()), tip="A memo on the chosen coding"))
        acts.add(self.app._tool(acts, "Change code…", lambda: self.change_code(self._list_selected()), tip="Give the chosen coding another code"))
        acts.add(self.app._tool(acts, "Delete", lambda: self.remove(self._list_selected()), tip="Delete the chosen coding  Del"))
        # columns that fit the pane: all but the time share the room, none narrower than its heading
        cl = ttk.Treeview(lst, columns=("time", "code", "who", "text"), show="headings", style="Queue.Treeview", height=6, selectmode="browse")
        for c, w, mw, title in (("time", 64, 64, "Time"), ("code", 120, 70, "Code"), ("who", 90, 70, "Speaker"),
                                ("text", 260, 90, "Coded text / memo")):
            cl.heading(c, text=title, anchor="w")
            cl.column(c, width=w, minwidth=mw, anchor="w", stretch=c != "time")
        cl.pack(fill=tk.BOTH, expand=True)
        cl.bind("<Configure>", lambda e: self._fit_columns(e.width), add="+")
        cl.bind("<<TreeviewSelect>>", lambda e: self.select_coding(self._list_selected(), from_list=True))
        cl.bind("<Double-Button-1>", lambda e: self.play_coding(self._list_selected()))
        cl.bind("<Delete>", lambda e: self.remove(self._list_selected()))
        self._list = cl

    def _fit_columns(self, width: int):
        """The codings list's columns share the pane's width (Tk only clips them): the time as it is, the rest in parts."""
        cl = self.__dict__.get("_list")
        if cl is None or width <= 1:
            return
        rest = max(0, width - 66)
        for c, part, least in (("code", 0.28, 70), ("who", 0.22, 64), ("text", 0.50, 90)):
            try:
                cl.column(c, width=max(least, int(rest * part)))
            except Exception:  # noqa: BLE001
                return

    # ================================================================== state
    def project(self) -> Optional[Path]:
        doc = self.app.active_doc
        if doc is not None:
            f = proj.find_project_file(Path(doc.path).parent)
            if f is not None:
                return f.parent
        return self.app._project_dir()

    def codebook(self) -> Optional["cod.Codebook"]:
        project = self.project()
        if project is None:
            return None
        cb = self.__dict__.get("_cb")
        if cb is None or cb.path.parent != project:
            cb = self._cb = cod.Codebook.for_project(project)
            self._counts = None
        return cb

    def show_state(self):
        project = self.project()
        if project is None:
            self._book.pack_forget()
            self._none_lbl.config(text="Coding works in a project: the codebook is kept in the study's folder and shared by all its "
                                         "transcripts. Open or create the project of this study first.")
            self._none.pack(fill=tk.X, padx=6, pady=10)
            return False
        self._none.pack_forget()
        self._book.pack(fill=tk.BOTH, expand=True)
        return True

    def visible(self) -> bool:
        """Is Code mode on screen (the Transcript tab open, in Code mode)?"""
        if self.app.__dict__.get("tx_mode") != "code":
            return False
        try:
            return self.app.notebook.select() == str(self.app.tab_preview)
        except Exception:
            return False

    def top_word(self) -> Optional[Tuple[float, int]]:
        """(time, y on screen) of the first word in view of Code mode's text."""
        t, doc, words = self.text, self.state.get("doc"), self.state.get("words") or []
        try:
            line0 = int(str(t.index("@0,0")).split(".")[0])
            for line in range(line0, line0 + 60):
                for n in self.state.get("line_words", {}).get(line, []):
                    w = words[n]
                    bb = t.bbox(f"{w[0]}.{w[1]}")
                    if isinstance(bb, tuple) and len(bb) == 4 and bb[1] >= 0:
                        return float(doc.segments[w[3]]["words"][w[4]]["start"]), int(bb[1])
        except Exception:
            return None
        return None

    def place_word(self, when: float, y: int) -> Optional[int]:
        """Scroll Code mode's text so that the word at time `when` is (to within a line) y pixels from the top. By
        whole display lines, not pixels: on Linux, pixel scrolling made Tk lay out a long transcript again and again."""
        doc, words, t = self.state.get("doc"), self.state.get("words") or [], self.text
        if doc is None or not words:
            return None
        try:
            starts = [float(doc.segments[w[3]]["words"][w[4]]["start"]) for w in words]
            n = min(len(words) - 1, max(0, bisect.bisect_left(starts, when - 1e-6)))
            index = f"{words[n][0]}.{words[n][1]}"
            t.yview(index)
            bb = t.bbox(index)
            for _ in range(3):  # lines differ in height (speaker headers have space around them): correct again
                if not (isinstance(bb, tuple) and len(bb) == 4 and bb[3] > 0):
                    break
                lines = int(round((int(bb[1]) - y) / bb[3]))
                if not lines:
                    break
                t.yview_scroll(lines, "units")
                bb = t.bbox(index)
            return int(bb[1]) if isinstance(bb, tuple) and len(bb) == 4 else None
        except Exception:
            return None

    def show_word(self, seg: int, word: int):
        """Scroll Code mode's text to a word and remember it as the place you are."""
        words = self.state.get("words") or []
        n = next((k for k, w in enumerate(words) if w[3] == seg and w[4] >= word), None)
        if n is None:
            n = next((k for k, w in enumerate(words) if w[3] >= seg), None)
        if n is None:
            return None
        self.state["word"] = n
        line, c0, _c1 = words[n][0], words[n][1], words[n][2]
        try:
            self.text.see(f"{line}.{c0}")
            self.text.mark_set(tk.INSERT, f"{line}.{c0}")
        except tk.TclError:
            pass
        return n

    def follow_to(self, pos: float):
        doc = self.state.get("doc")
        words = self.state.get("words") or []
        if doc is None or not words:
            return None
        starts = [float(doc.segments[w[3]]["words"][w[4]]["start"]) for w in words]
        n = max(0, bisect.bisect_right(starts, pos) - 1)
        return self.show_word(words[n][3], words[n][4])

    def speaker_segments(self) -> List[int]:
        """Code mode: the segments ⌃1–9 / Alt+1–9 give a speaker — those of the selected words, else the clicked word's."""
        words = self.state.get("words") or []
        span = self.selection_words()
        if span is not None:
            return sorted({words[k][3] for k in range(span[0], span[1] + 1)})
        n = self.state.get("word")
        return [words[n][3]] if n is not None and n < len(words) else []

    def assign_speaker(self, name: str) -> int:
        top = (self.app.editor.view_anchor() or {}).get("top")  # the first word on screen stays put (saving and redrawing move it)
        segs = self.speaker_segments()  # first: bringing the view up to date (below) would clear the selection
        doc = self.current()
        segs = segs if doc is not None else []
        if not segs:
            self.app.lbl_status.config(text="Click a word (or select a stretch), then press "
                                        f"{'⌃' if IS_MAC else 'Alt+'}1–9 for its speaker.")
            return 0
        changed = [k for k in segs if doc.set_segment_speaker(k, name)]
        if not changed:
            self.app.lbl_status.config(text=f"Already {name}.")
            return 0
        if self.app._commit(f"Assigned {name} to {len(changed)} segment(s) ({'⌘' if IS_MAC else 'Ctrl+'}Z undoes).") is not None:
            self.app.editor.rerender()
            sel = self.text.tag_ranges("sel")
            self.render(self.app.active_doc)
            if sel:
                self.text.tag_add("sel", sel[0], sel[-1])
            if top is not None:
                self.app.editor.place_word(*top)
            self.app.lbl_status.config(text=f"{name}: {len(changed)} segment(s).")
        return len(changed)

    def _on_tab(self):
        if self.visible():
            self.refresh()

    def refresh(self, force: bool = False, if_changed: bool = False):
        """(Re)draw everything for the open transcript. Called when the tab is shown and after changes. if_changed:
        only if it changed since Code mode drew it (switching back from Edit mode: on the Mac the full redraw took
        half a second or more, mostly for nothing)."""
        if not self.show_state():
            return
        self.fill_codebook(recount=self.__dict__.get("_counts") is None)
        doc = self.app.active_doc
        if doc is None:
            self._lbl_doc.config(text="Open a transcript (Project tab, or Transcript ▸ Open…) to code it.")
            self.text.delete("1.0", tk.END)
            self.state["shown_lines"] = None
            return
        if if_changed and not force and self._up_to_date(doc):
            return
        self.render(doc)

    def _up_to_date(self, doc) -> bool:
        """Code mode shows doc as it is now: the same document, saved at the same moment, and Edit mode drew nothing
        new meanwhile."""
        return (self.state.get("doc") is doc and self.state.get("rendered_for") == str(doc.path)
                and self.state.get("rendered_updated") == doc.data.get("updated")
                and not self.__dict__.get("stale"))

    # ================================================================== selecting and coding
    def key(self, event):
        nav = {"Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End", "Shift_L", "Shift_R", "Control_L", "Control_R"}
        mods = is_shortcut(event)
        if event.keysym in nav or (mods and event.keysym.lower() in ("c", "a")):
            return None  # moving and selecting with the keyboard, copy, select all
        if mods:
            return None  # other shortcuts (undo …) go to the app
        k = event.keysym
        if k in ("Return", "KP_Enter"):
            self.apply(self.selected_code())
        elif k in ("n", "N"):
            self.new_code(parent=self.selected_code(), apply=True)
        elif k in ("Delete", "BackSpace"):
            self.remove(self.state.get("sel"))
        elif k == "space":
            self.app._toggle_play()
        elif k.isdigit() and k != "0":
            rec = self.state["recent"]
            if int(k) <= len(rec):
                code = rec[int(k) - 1]
                if self.selection_words() is None and self.app.timeline.mark() is None and (
                        self.app.__dict__.get("playing") or code in (self.app.timeline.state.get("live") or {})):
                    self.app.timeline.live_toggle(code)  # while watching: start, and end, a coding at the playhead
                else:
                    self.apply(code)
        else:
            self.app.timeline.key(k)
        return "break"

    def selection_words(self) -> Optional[Tuple[int, int]]:
        rng = self.text.tag_ranges("sel")
        if not rng:
            return None
        a, b = str(rng[0]), str(rng[-1])
        la, ca = map(int, a.split("."))
        lb, cb_ = map(int, b.split("."))
        words = self.state["words"]
        inside = [n for n, (line, c0, c1, *_r) in enumerate(words) if (line, c1) > (la, ca) and (line, c0) < (lb, cb_)]
        return (inside[0], inside[-1]) if inside else None

    def apply(self, code_id: Optional[str]):
        doc = self.current()
        cb = self.codebook()
        if doc is None or cb is None:
            return None
        if not code_id or cb.get(code_id) is None:
            self._lbl_doc.config(text="Choose a code in the codebook first (or press N for a new one).")
            return None
        span = self.selection_words()
        if span is None and self.app.timeline.mark() is not None:
            return self.app.timeline.code_mark(code_id)  # the range marked on the timeline: by time
        if span is None:
            self._lbl_doc.config(text="Select the words to code first (drag over them), or mark a range on the timeline.")
            return None
        words = self.state["words"]
        a, b = words[span[0]], words[span[1]]
        wa = doc.segments[a[3]]["words"][a[4]]
        wb = doc.segments[b[3]]["words"][b[4]]
        kid = cod.add_coding(doc, code_id, float(wa["start"]), float(wb["end"]), wa["wid"], wb["wid"])
        self.commit(f"Coded “{cb.get(code_id)['name']}”: {short_ts(float(wa['start']))[:-2]}")
        self.count(code_id, +1)
        self.use_recent(code_id)
        self.refresh_codings(doc)
        self.fill_codebook()
        self.select_coding(kid)
        return kid

    def time_dialog(self, start: Optional[float] = None, end: Optional[float] = None, coding_id: Optional[str] = None):
        """A moment without speech (interaction with the materials, a gesture …): code, time and what happens."""
        doc = self.current()
        cb = self.codebook()
        if doc is None or cb is None:
            return None
        T = THEME
        existing = cod.get_coding(doc, coding_id) if coding_id else None
        if start is None:
            pos = self.app._current_pos()
            start, end = (existing["start"], existing["end"]) if existing else (pos, pos + 10)
        choices = self.code_choices()
        win = self.app._dialog("Code by time")
        self.app._label(win, "Code a stretch of the recording by time — what happens without words (materials, devices, gestures), "
                         "or before the transcript is checked. It shows in the transcript at its time, with your description.", font="small", fg=T["fg_secondary"],
                    bg=T["bg_panel"], wraplength=460, justify=tk.LEFT).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        v_start, v_end = tk.StringVar(value=short_ts(start)), tk.StringVar(value=short_ts(end))
        sel_name = next((n.strip() for i, n in choices if i == ((existing or {}).get("code") or self.selected_code())), "")
        v_code = tk.StringVar(value=sel_name)
        self.app._label(win, "From", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=1, column=0, sticky="w")
        self.app._entry(win, v_start, font="small", width=12).grid(row=1, column=1, sticky="w")
        self.app._label(win, "To", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=2, column=0, sticky="w")
        self.app._entry(win, v_end, font="small", width=12).grid(row=2, column=1, sticky="w")
        self.app._tool(win, "▶ Play", lambda: (eplib.parse_time(v_start.get()) is not None and self.app._player_start(
            eplib.parse_time(v_start.get()), max(1.0, (eplib.parse_time(v_end.get()) or 0) - eplib.parse_time(v_start.get()))))).grid(row=1, column=2, padx=(8, 0))
        self.app._label(win, "Code", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Combobox(win, textvariable=v_code, values=[n.strip() for _, n in choices], state="readonly", width=34,
                     font=self.app.f["small"]).grid(row=3, column=1, columnspan=2, sticky="w", pady=(6, 0))
        self.app._label(win, "What happens", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=4, column=0, sticky="nw", pady=(6, 0))
        memo = tk.Text(win, height=4, width=48, wrap=tk.WORD, font=self.app.f["small"], bg=T["bg_input"], fg=T["fg_primary"],
                       insertbackground=T["fg_primary"], relief=tk.FLAT, highlightthickness=1, highlightbackground=T["border"])
        memo.insert("1.0", (existing or {}).get("memo", ""))
        memo.grid(row=4, column=1, columnspan=2, sticky="we", pady=(6, 0))
        lbl = self.app._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        lbl.grid(row=5, column=0, columnspan=3, sticky="w")

        def save():
            a, b = eplib.parse_time(v_start.get()), eplib.parse_time(v_end.get())
            code = next((i for i, n in choices if n.strip() == v_code.get()), None)
            if a is None or b is None or b <= a:
                lbl.config(text="From and to as h:mm:ss, the end after the start.")
                return None
            if code is None:
                lbl.config(text="Choose a code (or create one in the codebook first).")
                return None
            text = memo.get("1.0", "end-1c").strip()
            if existing:
                existing["start"], existing["end"] = round(a, 3), round(b, 3)
                cod.update_coding(doc, existing["id"], code=code, memo=text)
                kid = existing["id"]
            else:
                kid = cod.add_coding(doc, code, a, b, memo=text)
                self.count(code, +1)
            self.commit(f"Moment coded “{cb.get(code)['name']}” {short_ts(a)[:-2]}–{short_ts(b)[:-2]}")
            self.use_recent(code)
            win.destroy()
            self.render(doc)
            self.fill_codebook()
            self.select_coding(kid)
            return kid

        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.grid(row=6, column=0, columnspan=3, sticky="e", pady=(10, 0))
        self.app._tool(bar, "Cancel", win.destroy).pack(side=tk.LEFT, padx=(0, 6))
        self.app._tool(bar, "Save", save, primary=True).pack(side=tk.LEFT)
        return win, {"start": v_start, "end": v_end, "code": v_code, "memo": memo, "save": save, "error": lbl}

    def commit(self, message: str):
        """Codings don't change the exports: save the transcript with a backup and an undo step, nothing else."""
        doc = self.app.active_doc
        if doc is None:
            return
        try:
            previous = doc.saved_text() if doc.path.exists() else None
            doc.save(backup=True)
        except Exception as exc:
            self.app._report_error("Could not save transcript", str(exc), parent=self.app)
            return
        if previous is not None:
            self.app._push_undo(doc.path, message, previous)
        self.app.lbl_status.config(text=message)
        self.app._sync_linked_clips(doc)  # codings and comments in a linked interview go into its clip too

    def count(self, code_id: str, delta: int):
        counts = self.__dict__.get("_counts")
        if counts is None:
            counts = self._counts = {}
        counts[code_id] = max(0, counts.get(code_id, 0) + delta)

    def use_recent(self, code_id: str):
        rec = [c for c in self.state["recent"] if c != code_id]
        self.state["recent"] = ([code_id] + rec)[:9]
        self._fill_recent()

    def _fill_recent(self):
        fr = self.bar
        for w in self._recent_items:
            fr.remove(w)
        self._recent_items = []
        cb = self.codebook()
        rec = [c for c in self.state["recent"] if cb and cb.get(c)]
        self.state["recent"] = rec
        if not rec:
            return
        sep = self.app._separator(fr)
        fr.add(sep)
        self._recent_items.append(sep)
        for k, cid in enumerate(rec):
            c = cb.get(cid)
            # no outline: the code's name in its colour, the key before it
            chip = self.app._name_chip(fr, f"{k + 1}  {c['name']}", c["color"], lambda cid=cid: self.apply(cid),
                                   bg=THEME["bg_panel"], tip=f"Code the selection with “{c['name']}”  {k + 1}")
            fr.add(chip)
            self._recent_items.append(chip)

    # ================================================================== codings: select, list, change
    def _click(self, event):
        """A click (not a drag) on coded words selects the innermost coding there."""
        t = self.text
        if t.tag_ranges("sel"):
            return None  # a selection was made: that's for coding
        idx = t.index(f"@{event.x},{event.y}")
        line, col = map(int, idx.split("."))
        ws = self.state["line_words"].get(line, [])
        n = next((n for n in ws if self.state["words"][n][1] <= col <= self.state["words"][n][2]), None)
        if n is None:
            return None
        self.state["word"] = n  # where you are: ⌃1–9 / Alt+1–9 give this word's segment a speaker, ⌘E edits it
        hits = []
        for r in self.state["resolved"]:
            span = self._word_index(r)
            if span and span[0] <= n <= span[1]:
                hits.append((span[1] - span[0], r["id"]))
        if hits:
            return self.select_coding(min(hits)[1])
        self.select_coding(None)
        return None

    def select_coding(self, kid: Optional[str], from_list: bool = False):
        self.state["sel"] = kid
        t = self.text
        t.tag_remove("KSEL", "1.0", tk.END)
        r = next((r for r in self.state["resolved"] if r["id"] == kid), None) if kid else None
        if r is not None:
            span = self._word_index(r)
            if span:
                a, b = self.state["words"][span[0]], self.state["words"][span[1]]
                t.tag_add("KSEL", f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")
                t.see(f"{a[0]}.{a[1]}")
            elif r.get("kind") == "time":
                rng = t.tag_ranges(f"MC{kid}")
                if rng:
                    t.tag_add("KSEL", rng[0], rng[-1])
                    t.see(rng[0])
            if not from_list and self._list.exists(kid):
                self._list.selection_set(kid)
                self._list.see(kid)
        self.draw_stripes()
        return kid

    def _list_selected(self) -> Optional[str]:
        sel = self._list.selection()
        return sel[0] if sel else self.state.get("sel")

    def fill_list(self):
        lst = self.__dict__.get("_list")
        doc = self.state.get("doc") if self.__dict__.get("state") else None
        if lst is None:
            return
        for iid in lst.get_children():
            lst.delete(iid)
        if doc is None:
            return
        cb = self.codebook()
        only = self.selected_code() if self._var_only.get() else None
        keep = set([only] + cb.descendants(only)) if only and cb else None
        n = 0
        for r in self.state["resolved"]:
            if keep is not None and r["code"] not in keep:
                continue
            c = cb.get(r["code"]) if cb else None
            if r["code"] == cod.COMMENT:  # a comment: what you wrote first, then what it is about
                about = "" if r.get("kind") == "time" or r.get("orphan") else f"   — “{cod.coded_text(doc, r)}”"
                text = "✎ " + (r.get("memo") or "").replace("\n", " ⏎ ") + about
            else:
                text = ("◆ " + (r.get("memo") or "(coded by time)")) if r.get("kind") == "time" else (
                    "⚠ (its words were deleted)" if r.get("orphan") else cod.coded_text(doc, r))
                if r.get("memo") and r.get("kind") != "time":
                    text += f"   ✎ {r['memo']}"
            text = text.replace("\n", " ⏎ ")
            tag = f"col{c['color']}" if c else ""
            if c:
                lst.tag_configure(tag, foreground=c["color"])
            lst.insert("", tk.END, iid=r["id"], values=(short_ts(r["start"])[:-2], cb.path_name(r["code"]) if c else "?",
                                                        ", ".join(cod.speakers_of(doc, r)), text[:300]), tags=(tag,) if tag else ())
            n += 1
        self._lbl_list.config(text=f"Codings ({n})")

    def remove(self, kid: Optional[str]):
        doc = self.current()
        if doc is None or not kid:
            return False
        c = cod.get_coding(doc, kid)
        if c is None or not cod.remove_coding(doc, kid):
            return False
        self.count(c["code"], -1)
        self.commit("Coding removed")
        self.state["sel"] = None
        self.render(doc) if c.get("kind") == "time" else self.refresh_codings(doc)
        self.fill_codebook()
        return True

    def change_code(self, kid: Optional[str], code_id: Optional[str] = None):
        """Give a coding another code — also how a code that grew too big is split: make the new code, then move the
        codings that belong to it, one by one from the list."""
        doc, cb = self.current(), self.codebook()
        c = cod.get_coding(doc, kid) if doc is not None and kid else None
        if c is None or cb is None:
            return None
        if c.get("kind") == "time" and code_id is None:
            return self.time_dialog(coding_id=kid)
        if code_id is None:
            choices = self.code_choices()
            T = THEME
            win = self.app._dialog("Change code")
            v = tk.StringVar(value=next((n.strip() for i, n in choices if i == c["code"]), ""))
            ttk.Combobox(win, textvariable=v, values=[n.strip() for _, n in choices], state="readonly", width=40, font=self.app.f["small"]).pack(anchor="w")
            go = lambda: (win.destroy(), self.change_code(kid, next((i for i, n in choices if n.strip() == v.get()), None)))
            self.app._tool(win, "Change", go, primary=True).pack(anchor="e", pady=(10, 0))
            return win, {"var": v, "go": go}
        if cb.get(code_id) is None or not cod.update_coding(doc, kid, code=code_id):
            return None
        self.count(c["code"], -1)
        self.count(code_id, +1)
        self.commit(f"Coding moved to “{cb.get(code_id)['name']}”")
        self.render(doc) if c.get("kind") == "time" else self.refresh_codings(doc)
        self.fill_codebook()
        self.select_coding(kid)
        return kid

    def memo(self, kid: Optional[str], text: Optional[str] = None):
        doc = self.current()
        c = cod.get_coding(doc, kid) if doc is not None and kid else None
        if c is None:
            return None
        if c.get("code") == cod.COMMENT and text is None:
            return self.app._comment_dialog(kid)
        if c.get("kind") == "time" and text is None:
            return self.time_dialog(coding_id=kid)
        if text is None:
            text = simpledialog.askstring("Memo", "Memo for this coding:", initialvalue=c.get("memo", ""), parent=self.app)
            if text is None:
                return None
        if cod.update_coding(doc, kid, memo=text):
            self.commit("Coding memo changed")
            self.render(doc)
            self.select_coding(kid)
        return kid

    def _text_menu(self, event):
        m = PopupMenu(self.app)
        sel = self.selection_words()
        code = self.selected_code()
        cb = self.codebook()
        if sel and code and cb and cb.get(code):
            m.add_command(label=f"Code with “{cb.get(code)['name']}”", command=lambda: self.apply(code))
        if sel:
            m.add_command(label="New code from selection…", command=lambda: self.new_code(parent=code, apply=True))
            for k, cid in enumerate(self.state["recent"][:9]):
                if cb and cb.get(cid):
                    m.add_command(label=f"{k + 1}  {cb.get(cid)['name']}", command=lambda cid=cid: self.apply(cid))
        m.add_command(label="✎ Comment on this…  (M)", command=lambda: self.app._comment_dialog())
        kid = self.state.get("sel")
        c = cod.get_coding(self.app.active_doc, kid) if kid and self.app.active_doc is not None else None
        if c is not None and c.get("code") == cod.COMMENT:
            m.add_separator()
            m.add_command(label="Edit this comment…", command=lambda: self.app._comment_dialog(kid))
            m.add_command(label="Delete this comment", command=lambda: self.remove(kid))
        elif kid:
            m.add_separator()
            m.add_command(label="Memo for this coding…", command=lambda: self.memo(kid))
            m.add_command(label="Change its code…", command=lambda: self.change_code(kid))
            m.add_command(label="Delete this coding", command=lambda: self.remove(kid))
        m.add_separator()
        m.add_command(label="Code by time…", command=lambda: self.time_dialog(*(self.app.timeline.mark() or (None, None))))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()
        return m

    # ================================================================== playing
    def _play_word(self, event):
        t = self.text
        line, col = map(int, t.index(f"@{event.x},{event.y}").split("."))
        n = next((n for n in self.state["line_words"].get(line, []) if self.state["words"][n][1] <= col <= self.state["words"][n][2]), None)
        if n is not None:
            w = self.state["words"][n]
            self.app._player_start(float(self.state["doc"].segments[w[3]]["words"][w[4]]["start"]))
        return "break"

    def _play_selection(self):
        span = self.selection_words()
        doc = self.current()
        if not span or doc is None:
            r = next((r for r in self.state["resolved"] if r["id"] == self.state.get("sel")), None)
            if r is not None:
                return self.play_coding(r["id"])
            return None
        a, b = self.state["words"][span[0]], self.state["words"][span[1]]
        t0 = float(doc.segments[a[3]]["words"][a[4]]["start"])
        t1 = float(doc.segments[b[3]]["words"][b[4]]["end"])
        self.app._player_start(t0, t1 - t0 + 0.3)
        return t0

    def play_coding(self, kid: Optional[str]):
        r = next((r for r in self.state["resolved"] if r["id"] == kid), None)
        if r is None:
            return None
        self.select_coding(kid)
        self.app._player_start(max(0.0, r["start"] - 0.3), r["end"] - r["start"] + 0.6)
        return r["start"]

    def follow(self, pos: float):
        """While playing: the word being spoken, in the Coding tab too."""
        if self.__dict__.get("state") is None or self.state.get("doc") is None or not self.visible():
            return
        doc, words = self.state["doc"], self.state["words"]
        if not words:
            return
        starts = self.state.get("starts")
        if starts is None or len(starts) != len(words):
            starts = self.state["starts"] = [float(doc.segments[w[3]]["words"][w[4]]["start"]) for w in words]
        n = max(0, bisect.bisect_right(starts, pos) - 1)
        w = words[n]
        t = self.text
        t.tag_remove("PLAYING", "1.0", tk.END)
        t.tag_add("PLAYING", f"{w[0]}.{w[1]}", f"{w[0]}.{w[2]}")
        if self.app.var_follow.get():
            t.see(f"{w[0]}.{w[1]}")
