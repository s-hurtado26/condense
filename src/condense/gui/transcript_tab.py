"""The Transcript tab's layout: the mode switch (Code | Edit) with the mode's toolbar beside it, the player row, the
summary line with the text size, and the pane beside the video where Edit and Code mode lie one above the other."""
from typing import Optional, Tuple
import tkinter as tk
from tkinter import ttk
from condense.gui import rounded
from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME
from condense.gui.widgets import IS_MAC, kbd, later


class TranscriptTabMixin:
    """Builds the Transcript tab and keeps its pane steady while the window or a divider is dragged."""

    def _build_preview_tab(self):
        """The Transcript tab, top to bottom: the mode switch and Edit's toolbar, the player, the info line, then the
        transcript (Edit mode's text with the segment editor under it; Code mode lies under it) beside the video."""
        tab = self.tab_preview
        self._build_mode_switch(tab)
        self.editor.build_tx_toolbar(self.mode_holder)
        self._build_player_row(tab)
        self._build_info_row(tab)
        frame = self._build_tx_area(tab)
        self.editor.build_segment_editor(frame)
        self.video.build_video_panel()
        self.editor.build_transcript_text(frame)
        self.editor.bind_transcript_keys(self.editor.preview_text)
        self._init_player_state()

    def _build_mode_switch(self, tab):
        """The mode (Code / Edit, ⌘E) at the top left; the toolbar of the mode beside it (in mode_holder)."""
        T = THEME
        toprow = tk.Frame(tab, bg=T["bg_panel"])
        toprow.pack(fill=tk.X)
        switch = tk.Frame(toprow, bg=T["bg_panel"])
        switch.pack(side=tk.LEFT, anchor="n", padx=(5, 2), pady=5)
        self.btn_mode_code = self._tool(switch, "Code", lambda: self._set_tx_mode("code"))
        self.btn_mode_edit = self._tool(switch, "Edit", lambda: self._set_tx_mode("edit"))
        for b in (self.btn_mode_code, self.btn_mode_edit):
            b.configure(width=6)  # the same width: a switch, whichever is on
        self.btn_mode_code.pack(side=tk.LEFT)
        self.btn_mode_edit.pack(side=tk.LEFT)  # side by side: one switch
        self.mode_holder = tk.Frame(toprow, bg=T["bg_panel"])
        self.mode_holder.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.tx_mode = "edit"

    def _build_info_row(self, tab):
        """The open transcript's summary line, and the transcript's text size on its right."""
        T = THEME
        info = tk.Frame(tab, bg=T["bg_panel"])
        info.pack(fill=tk.X, pady=(6, 4))
        # Fixed heights for the lines that change on every ↑/↓: if they grew or shrank, the transcript would jump.
        top = tk.Frame(info, bg=T["bg_panel"])
        top.pack(fill=tk.X)
        # the transcript's text size: "Aa", a thin slider like the speed's (60–250 %), the size; double-click the size
        # for 100 %, right-click for the steps (also View ▸, ⌘⌥+ / ⌘⌥−)
        size = tk.Frame(top, bg=T["bg_panel"])
        size.pack(side=tk.RIGHT)
        aa = self._label(size, "Aa", font="small_bold", fg=T["fg_dim"], bg=T["bg_panel"])
        aa.pack(side=tk.LEFT, padx=(8, 4))
        self.var_text_size = tk.DoubleVar(value=self.transcript_scale * 100)
        self.text_size_scale = ttk.Scale(size, from_=self.TRANSCRIPT_SIZES[0] * 100, to=self.TRANSCRIPT_SIZES[-1] * 100,
                                         orient=tk.HORIZONTAL, length=90, variable=self.var_text_size,
                                         style=rounded.surface_style(size, "Horizontal.TScale"),
                                         command=lambda v: self._set_transcript_size(float(v) / 100, save=False))
        self.text_size_scale.pack(side=tk.LEFT)
        self.text_size_scale.bind("<ButtonRelease-1>", lambda e: self._set_transcript_size(self.var_text_size.get() / 100))
        self._no_focus(self.text_size_scale)
        self._tip(self.text_size_scale, "Text size of the transcript  ⌘⌥+ / ⌘⌥−")
        self.lbl_text_size = self._label(size, f"{self.transcript_scale * 100:.0f}%", font="small", fg=T["fg_dim"], bg=T["bg_panel"], width=5,
                                         cursor="hand2")
        self.lbl_text_size.pack(side=tk.LEFT)
        self.lbl_text_size.bind("<Double-Button-1>", lambda e: self._set_transcript_size(1.0))
        size_menu = PopupMenu(self)
        size_menu.add_command(label="Larger transcript text", command=lambda: self._transcript_size_step(+1),
                              accelerator="⌘⌥+" if IS_MAC else "Ctrl+Alt++")
        size_menu.add_command(label="Smaller transcript text", command=lambda: self._transcript_size_step(-1),
                              accelerator="⌘⌥−" if IS_MAC else "Ctrl+Alt+−")
        size_menu.add_command(label="Default size", command=lambda: self._set_transcript_size(1.0))
        for w in (aa, self.lbl_text_size):
            for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if IS_MAC else ()):
                w.bind(seq, lambda e: size_menu.tk_popup(e.x_root, e.y_root))
        self.lbl_ci_summary = self._label(top, kbd("No transcript open. Select a finished job or use Open… (⇧⌘O)."), font="small",
                                          fg=T["fg_secondary"], bg=T["bg_panel"], height=1, anchor="w", justify=tk.LEFT)
        self.lbl_ci_summary.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _build_tx_area(self, tab):
        """The pane beside the video where Edit and Code mode lie one above the other; returns Edit mode's frame."""
        T = THEME
        self.tx_paned = tk.PanedWindow(tab, orient=tk.HORIZONTAL, sashwidth=6, sashrelief=tk.FLAT, bd=0, bg=T["bg_panel"], showhandle=False)
        self.tx_paned.pack(fill=tk.BOTH, expand=True)
        self._build_find_bar(tab, before=self.tx_paned)
        # Edit mode and Code mode fill the same place, one above the other: a switch only raises the other one. (Taking
        # one out of the pane and putting the other in made both texts lay out every line again: on the Mac, with a
        # 5-hour transcript, a switch took 2 s.)
        self.tx_modes = tk.Frame(self.tx_paned, bg=T["bg_panel"], width=600, height=400)
        self.tx_paned.add(self.tx_modes, minsize=300, stretch="always")
        frame = tk.Frame(self.tx_modes, bg=T["bg_panel"])
        frame.place(x=0, y=0, relwidth=1, relheight=1)
        self.tx_text_frame = frame  # Edit mode; Code mode (cd_split: the codebook and the coding view) lies under it
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return frame

    VIDEO_KEEPS = 360  # px the video keeps when Code mode's codebook borrows room from it

    def keep_text_width(self, delta: int) -> int:
        """Something `delta` px wide came (or went, < 0) left of the transcript: the divider to the video moves by as
        much, so the text keeps its width (a narrower text wraps again: up to 2 s for a 5-hour session on the Mac).
        Returns how far it moved (Tk stops it at the video's least width): what is to be given back later."""
        if not delta:
            return 0
        try:
            n = len(self.tx_paned.panes())
        except (tk.TclError, TypeError):
            return 0
        if n < 2 or not self.video.__dict__.get("panel_shown"):
            return 0  # no video beside it: the text gives the room
        try:
            x, y = self.tx_paned.sash_coord(n - 2)
            if delta > 0:  # the video keeps a useful width: beyond that, the text gives the rest (and wraps again)
                video_w = int(self.tx_paned.winfo_width()) - int(x) - int(self.tx_paned.cget("sashwidth"))
                delta = min(int(delta), max(0, video_w - self.VIDEO_KEEPS))
                if not delta:
                    return 0
            self._tx_keep_width = True
            self.tx_paned.sash_place(n - 2, int(x) + int(delta), int(y))
            moved = int(self.tx_paned.sash_coord(n - 2)[0]) - int(x)
        except (tk.TclError, ValueError, TypeError, IndexError):
            self.__dict__.pop("_tx_keep_width", None)
            return 0
        later(self, 300, lambda: self.__dict__.pop("_tx_keep_width", None))
        return moved

    def _tx_frame_resized(self, event):
        """While the window (or a divider) is dragged, the transcript keeps its width: Tk would wrap a long session
        anew for every pixel of the drag. It wraps once, at the new width, when the drag rests."""
        size = (int(event.width), int(event.height))
        last = self.__dict__.get("_txf_size")
        self._txf_size = size
        if self.__dict__.get("_tx_keep_width"):  # the codebook came or went: the text itself kept its width
            return
        pt = self.editor.preview_text
        if not last or last[0] < 50 or size[0] == last[0]:
            if self.__dict__.get("_tx_frozen"):
                self._tx_freeze_height(size)
            return  # the first time, or only taller / shorter: nothing to wrap again
        if not self.__dict__.get("_tx_frozen"):
            try:
                self._tx_frozen = (pt.winfo_x(), pt.winfo_y(), pt.winfo_width(), last[1] - pt.winfo_height())
                pt.grid_remove()
            except tk.TclError:
                self._tx_frozen = None
                return
        self._tx_freeze_height(size)
        job = self.__dict__.get("_tx_unfreeze_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._tx_unfreeze_job = self.after(self.editor.TX_RESIZE_REST_MS, self._tx_unfreeze)

    def _tx_freeze_height(self, size):
        x, y, w, margin = self._tx_frozen
        try:
            self.editor.preview_text.place(in_=self.tx_text_frame, x=x, y=y, width=w, height=max(40, size[1] - margin))
        except tk.TclError:
            pass

    def _tx_unfreeze(self):
        self._tx_unfreeze_job = None
        if not self.__dict__.get("_tx_frozen"):
            return
        self._tx_frozen = None
        anchor = self.editor.view_anchor() if self.editor.__dict__.get("word_spans") else None
        try:
            self.editor.preview_text.place_forget()
            self.editor.preview_text.grid()
        except tk.TclError:
            return
        if anchor:  # the same words at the top after wrapping anew
            self.after_idle(lambda: self.editor.restore_view_anchor(anchor))

    # ================================================================== Code / Edit
    def _mode_buttons(self):
        code = self.__dict__.get("tx_mode") == "code"
        self.btn_mode_code.configure(style=rounded.style_for(self.btn_mode_code.master, "SegOn" if code else "Seg"))
        self.btn_mode_edit.configure(style=rounded.style_for(self.btn_mode_edit.master, "Seg" if code else "SegOn"))

    def _tx_word_now(self) -> Optional[Tuple[int, int]]:
        """(segment, word) of where you are in the mode shown: the word clicked or selected, else the playhead's."""
        doc = self.active_doc
        if doc is None:
            return None
        if self.__dict__.get("tx_mode") == "code":
            words = self.code_mode.state.get("words") or []
            span = self.code_mode.selection_words()
            n = span[0] if span else self.code_mode.state.get("word")
            if n is not None and n < len(words) and self.code_mode.state.get("doc") is doc:
                return words[n][3], words[n][4]
        else:
            i = self.editor.__dict__.get("current_span")
            spans = self.editor.__dict__.get("word_spans") or []
            if i is not None and i < len(spans):
                sp = spans[i]
                if sp.get("seg") is not None:
                    return sp["seg"], sp.get("w", 0)
        return None

    def _set_tx_mode(self, mode: Optional[str] = None, select_tab: bool = True):
        """Code (codebook, stripes, codings) or Edit (segment editor, speakers, review marks) — one transcript, one
        video, one timeline. ⌘E / Ctrl+E switches; you stay at the same place in the transcript."""
        cur = self.__dict__.get("tx_mode", "edit")
        mode = ("edit" if cur == "code" else "code") if mode is None else mode
        if select_tab:
            self.notebook.select(self.tab_preview)
        if mode == cur:
            if mode == "code":
                self.code_mode.refresh()
            return mode
        here = self._tx_word_now()
        # one transcript for both modes: it stays where it is, with its width (nothing is wrapped again); only what is
        # around it changes (code_mode.show), and each mode's marks
        if mode == "code":
            self.editor.autosave_edit(rerender=False)  # a correction still being typed is kept
            if self.__dict__.get("_find_visible"):
                self._hide_find()
            self.editor.tx_bar.pack_forget()
            self.code_mode.bar.pack(fill=tk.X, pady=5)
        else:
            self.code_mode.bar.pack_forget()
            self.editor.tx_bar.pack(fill=tk.X, pady=5)
        self.tx_mode = mode
        self.code_mode.show(mode == "code")
        self.settings["tx_mode"] = mode
        self._mode_buttons()
        if mode == "code":
            self.code_mode.refresh(if_changed=True)  # (its marks painted again only if the transcript changed)
            if here is not None:  # the open segment's word is where you are in Code mode (scrolled to only if off screen)
                self.code_mode.show_word(*here)
            try:
                self.code_mode.text.focus_set()
            except tk.TclError:
                pass
        else:
            if here is not None:  # the word you were at in Code mode is the open segment's
                key = (here[0], here[1])
                i = (self.editor.__dict__.get("span_lookup") or {}).get(key)
                if i is not None:
                    self.editor.select_span(i, scroll=False)
            try:
                self.editor.preview_text.focus_set()
            except tk.TclError:
                pass
        # (the timeline shows the same in both modes, and the video column keeps its width: neither is drawn again —
        # if the timeline's height changes below, its own resize draws it)
        fit = (self.timeline.__dict__.get("state") or {}).get("fit_h")
        if fit:  # Edit mode needs more height for the tab (the segment editor): the timeline gives it back
            self.after_idle(lambda: self.timeline.fit_height(fit))
        return mode
