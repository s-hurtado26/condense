"""Project ▸ Coded Passages… (and right-click a code ▸ Its Passages…): every coding of the chosen codes in the chosen
transcripts as a table to sort and filter — hundreds of them for one workshop — with the passage, the memo, who speaks,
where (Day, Group, the transcript, the time, the section, the episode). The row chosen: its passage and memo below
(the memo can be changed), ▶ Play it, Go there in its transcript.

The Overview: how often each code is used per transcript, Group or Day (and how many minutes), and which codes
overlap; a click on a number lists those passages. Report… there is Export ▾ ▸ Report… with these codes and
transcripts (the codes workbook, or a code report in Word): exports are written in one place.
"""
from typing import Sequence

from condense.core import retrieval as rt
from pathlib import Path
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import ttk
from condense.gui.theme import THEME
from condense.core.log import logged

COLS = (("code", "Code", 150), ("where", "Where", 140), ("name", "Transcript", 140), ("time", "Time", 70),
        ("dur", "Length", 56), ("speakers", "Speakers", 110), ("section", "Section", 100), ("text", "Passage / memo", 360))


class RetrievalMixin:
    def _retrieval_window(self, codes: Optional[Sequence[str]] = None):
        cb = self.code_mode.codebook()
        if cb is None:
            self.lbl_status.config(text="Coded passages come from a project's codebook: open a project (or a transcript in one).")
            return None
        st = self._retrieval_win = RetrievalWindow(self, cb, self.code_mode.project(), codes)
        return st


class RetrievalWindow(dict):
    """The window's state as a dict (what the tests read: "rows", "shown", "load", …), its parts as methods: the choice
    of transcripts and codes on top, the passages (or the overview) in the middle, the row chosen below."""

    def __init__(self, app, cb, project, codes: Optional[Sequence[str]] = None):
        super().__init__()
        self.app, self.cb, self.project = app, cb, project
        self.bg = THEME["bg_panel"]
        self.win = app._dialog("Coded passages", bg=self.bg, pad=(12, 10))
        self.win.geometry("1100x720")
        self.update(win=self.win, rows=[], shown=[], column=None, sort=("time", False))
        self.cache = app.__dict__.setdefault("_retrieval_cache", rt.RowsCache())
        self.ordered = [(d, c) for d, c in cb.ordered()]
        self._build_choices()
        self._build_filters()
        self._build_table()
        self._build_chosen_row()
        self.tree.bind("<<TreeviewSelect>>", self.choose)
        self.tree.bind("<Double-Button-1>", lambda e: self.go_there())
        self.ovt.bind("<Button-1>", self.ov_click)
        self["view"].trace_add("write", lambda *a: self.show() if self["rows"] else None)
        self["by"].trace_add("write", lambda *a: self.show() if self["rows"] and self["view"].get() == "overview" else None)
        self.pick_codes(codes)
        self.update(load=self.load, show=self.show, open_cell=self.open_cell, play=self.play, go_there=self.go_there,
                    save_memo=self.save_memo, sort_by=self.sort_by, to_report=self.to_report, pick_codes=self.pick_codes,
                    chosen_codes=self.chosen_codes, choose=self.choose)
        self.load()

    # ----- the window -----
    def _build_choices(self):
        """Top: which transcripts (left) and which codes (right)."""
        app, bg, T = self.app, self.bg, THEME
        top = tk.Frame(self.win, bg=bg)
        top.pack(fill=tk.X)
        left = tk.Frame(top, bg=bg)
        left.pack(side=tk.LEFT, fill=tk.X, expand=True, anchor="n")
        self.update(app._transcript_picker(left, bg))
        if self.project is not None:
            self["scope"].set("project")
        right = tk.Frame(top, bg=bg)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=(16, 0), anchor="n")
        app._label(right, "Codes", font="small", bg=bg).pack(anchor="w")
        code_list = self.code_list = tk.Listbox(
            right, selectmode="extended", height=8, width=34, exportselection=False, bg=T["bg_input"], fg=T["fg_primary"],
            selectbackground=T["accent"], selectforeground="#ffffff", font=app.f["small"], relief=tk.FLAT,
            highlightthickness=0)
        code_list.pack(anchor="w")
        for d, c in self.ordered:
            code_list.insert(tk.END, ("   " * d) + c["name"])
        self["code_ids"] = [c["id"] for _d, c in self.ordered]
        self["code_list"] = code_list
        self["subcodes"] = tk.BooleanVar(value=True)
        app._check(right, "with their subcodes", self["subcodes"], bg=bg, font="small").pack(anchor="w")

    def _build_filters(self):
        """Containing · Speaker · Passages | Overview by … · ↻ Read again · Report…, and the count under them."""
        app, bg = self.app, self.bg
        frow = tk.Frame(self.win, bg=bg)
        frow.pack(fill=tk.X, pady=(8, 4))
        self["text"], self["speaker"] = tk.StringVar(value=""), tk.StringVar(value="")
        app._label(frow, "Containing", font="small", bg=bg).pack(side=tk.LEFT)
        app._entry(frow, self["text"], width=24).pack(side=tk.LEFT, padx=(4, 12))
        app._label(frow, "Speaker", font="small", bg=bg).pack(side=tk.LEFT)
        app._entry(frow, self["speaker"], width=14).pack(side=tk.LEFT, padx=(4, 12))
        self["view"] = tk.StringVar(value="passages")
        app._radio(frow, "Passages", self["view"], "passages").pack(side=tk.LEFT, padx=(8, 0))
        app._radio(frow, "Overview", self["view"], "overview").pack(side=tk.LEFT, padx=(8, 0))
        self["by"] = tk.StringVar(value="transcript")
        app._label(frow, "  by", font="small", bg=bg).pack(side=tk.LEFT)
        for key in ["transcript"] + list(self["levels"]):
            app._radio(frow, "Transcript" if key == "transcript" else key, self["by"], key).pack(side=tk.LEFT, padx=(4, 0))
        app._tool(frow, "Report…", lambda: self.to_report(),
                  tip="Export ▾ ▸ Report… with these codes and transcripts: the codes workbook (passages, counts, "
                      "co-occurrence) or a code report in Word").pack(side=tk.RIGHT)
        app._tool(frow, "↻ Read again", lambda: self.load(),
                  tip="Read the transcripts ticked above again").pack(side=tk.RIGHT, padx=4)
        self["count"] = app._label(self.win, "", font="small", fg=THEME["fg_secondary"], bg=bg, anchor="w")
        self["count"].pack(fill=tk.X)

    def _build_table(self):
        """Middle: the passages' table, or the overview (only one is shown)."""
        mid = tk.Frame(self.win, bg=self.bg)
        mid.pack(fill=tk.BOTH, expand=True)
        tree = self.tree = ttk.Treeview(mid, columns=[k for k, _h, _w in COLS], show="headings", selectmode="browse")
        for k, h, w in COLS:
            tree.heading(k, text=h, command=lambda k=k: self.sort_by(k))
            tree.column(k, width=w, anchor="w", stretch=k == "text")
        sb = self.sb = ttk.Scrollbar(mid, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        self.ovt = ttk.Treeview(mid, show="headings", selectmode="none")
        self["tree"], self["overview_tree"], self["sb"] = tree, self.ovt, sb

    def _build_chosen_row(self):
        """Bottom: the row chosen — where it is, its passage, its memo (to change) — and ▶ Play, Go there."""
        app, bg, T = self.app, self.bg, THEME
        bottom = tk.Frame(self.win, bg=bg)
        bottom.pack(fill=tk.X, pady=(6, 0))
        self["detail"] = app._label(bottom, "", font="small", fg=T["fg_secondary"], bg=bg, anchor="w", wraplength=1040,
                                    justify=tk.LEFT)
        self["detail"].pack(fill=tk.X)
        self["memo"] = tk.Text(bottom, height=3, wrap=tk.WORD, bg=T["bg_card"], fg=T["fg_primary"],
                               insertbackground=T["fg_primary"], relief=tk.FLAT, font=app.f["body"])
        self["memo"].pack(fill=tk.X, pady=(4, 0))
        brow = tk.Frame(bottom, bg=bg)
        brow.pack(fill=tk.X, pady=(4, 0))
        app._tool(brow, "▶ Play", lambda: self.play()).pack(side=tk.LEFT)
        app._tool(brow, "Go there", lambda: self.go_there()).pack(side=tk.LEFT, padx=4)
        app._tool(brow, "Save the memo", lambda: self.save_memo()).pack(side=tk.LEFT)
        app._tool(brow, "Close", self.win.destroy).pack(side=tk.RIGHT)

    # ----- which codes, reading, showing -----
    def pick_codes(self, ids):
        self.code_list.selection_clear(0, tk.END)
        for cid in ids or []:
            if cid in self["code_ids"]:
                self.code_list.selection_set(self["code_ids"].index(cid))
        self["picked"] = [c for c in (ids or []) if c in self["code_ids"]]

    def chosen_codes(self) -> List[str]:
        sel = [self["code_ids"][int(i)] for i in self.code_list.curselection()]
        if len(self.get("picked") or []) > len(sel):  # (several picked at once, as from a code's right-click)
            sel = list(self["picked"])
        if not sel:
            sel = list(self["code_ids"])  # none picked: all
        return rt.with_subcodes(self.cb, sel) if self["subcodes"].get() else sel

    def load(self, column=None):
        sessions = self["chosen"]()

        def progress(k, n):
            if k % 4 == 0 and n > 4:
                self["count"].config(text=f"Reading the transcripts… {k} of {n}")
                try:
                    self.win.update_idletasks()
                except tk.TclError:
                    pass
        self["rows"] = rt.collect(sessions, self.project, self.cache, progress)
        self["column"] = column
        self.show()

    def name_of(self, cid) -> str:
        c = self.cb.get(cid)
        return c["name"] if c else "?"

    def _sort_key(self, key: str):
        order = [c["id"] for _d, c in self.ordered]
        return {"code": lambda r: order.index(r["code"]) if self.cb.get(r["code"]) else 1e9,
                "where": lambda r: [str(v) for _n, v in r["levels"]], "name": lambda r: r["name"].lower(),
                "time": lambda r: ([str(v) for _n, v in r["levels"]], r["name"], r["start"]),
                "dur": lambda r: r["end"] - r["start"], "speakers": lambda r: r["speakers"].lower(),
                "section": lambda r: r["section"].lower(), "text": lambda r: (r["passage"] or r["memo"]).lower()}[key]

    def show(self):
        if self["view"].get() == "overview":
            return self.show_overview()
        tree = self.tree
        self.ovt.pack_forget()
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.sb.pack(side=tk.LEFT, fill=tk.Y)
        rows = rt.filter_rows(self["rows"], self.chosen_codes(), self["text"].get(), self["speaker"].get(), self["column"])
        key, rev = self["sort"]
        rows = sorted(rows, key=self._sort_key(key), reverse=rev)
        self["shown"] = rows
        tree.delete(*tree.get_children())
        for i, r in enumerate(rows):
            text = (r["passage"] or "") + (f"  — {r['memo']}" if r["memo"] else "")
            if r["kind"] == "time" and not r["passage"]:
                text = ("▣ " if r.get("picture") else "◆ ") + (r["memo"] or "(by time)")
            tree.insert("", tk.END, iid=str(i), values=(
                self.name_of(r["code"]), " · ".join(str(v) for _n, v in r["levels"]), r["name"], rt.hms(r["start"]),
                f"{max(0.0, r['end'] - r['start']):.0f} s", r["speakers"], r["section"], text.replace("\n", " ")[:300]))
        n_tr = len({r["path"] for r in rows})
        col = self["column"]
        where = f" · in {col[1] if col[0] != 'transcript' else next((r['name'] for r in rows), '')}" if col else ""
        self["count"].config(text=f"{len(rows)} passage(s) in {n_tr} transcript(s){where}"
                                  + (" — click a column's name to sort" if rows else ""))
        return None

    def show_overview(self):
        ovt, name_of = self.ovt, self.name_of
        self.tree.pack_forget()
        self.sb.pack_forget()
        ovt.pack(fill=tk.BOTH, expand=True)
        codes = self.chosen_codes()
        rows = rt.filter_rows(self["rows"], codes, self["text"].get(), self["speaker"].get())
        ov = rt.overview(rows, codes, self["by"].get())
        co = rt.cooccurrence(rows, codes)
        cols = ["code"] + [k for k, _h in ov["columns"]] + ["total", "minutes", "with"]
        ovt.configure(columns=cols)
        ovt.heading("code", text="Code")
        ovt.column("code", width=170, anchor="w")
        for k, h in ov["columns"]:
            ovt.heading(k, text=h[:18])
            ovt.column(k, width=70, anchor="e")
        for k, h, w in (("total", "Total", 60), ("minutes", "Minutes", 64), ("with", "Most often with", 220)):
            ovt.heading(k, text=h)
            ovt.column(k, width=w, anchor="e" if k != "with" else "w")
        ovt.delete(*ovt.get_children())
        for c in codes:
            partners = sorted(((n, b) for (a, b), n in co.items() if a == c), reverse=True)[:3]
            ovt.insert("", tk.END, iid=c, values=[name_of(c)] + [ov["counts"][c].get(k, "") or "" for k, _h in ov["columns"]]
                       + [ov["totals"][c], f"{sum(ov['seconds'][c].values()) / 60:.1f}",
                          ", ".join(f"{name_of(b)} ({n})" for n, b in partners)])
        ovt.insert("", tk.END, iid="__total", values=["Total"] + [ov["col_totals"][k] for k, _h in ov["columns"]]
                   + [sum(ov["totals"].values()), "", ""])
        self["ov"] = ov
        self["count"].config(text=f"{sum(ov['totals'].values())} coding(s) of {len(codes)} code(s) in "
                                  f"{len({r['path'] for r in rows})} transcript(s) — click a number to list those passages")

    def ov_click(self, event):
        row, col = self.ovt.identify_row(event.y), self.ovt.identify_column(event.x)
        if not row or row == "__total" or not col:
            return None
        k = int(col.lstrip("#")) - 2  # (#1 is the code)
        cols = self["ov"]["columns"]
        if not (0 <= k < len(cols)):
            return None
        return self.open_cell(row, cols[k][0])

    def open_cell(self, code_id, key) -> int:
        self["view"].set("passages")
        self.pick_codes([code_id])
        self["subcodes"].set(False)
        self["column"] = (self["by"].get(), key)
        self.show()
        return len(self["shown"])

    def sort_by(self, k):
        key, rev = self["sort"]
        self["sort"] = (k, not rev if key == k else False)
        self.show()

    # ----- the row chosen -----
    def current(self) -> Optional[Dict]:
        sel = self.tree.selection()
        return self["shown"][int(sel[0])] if sel else self.get("current")

    def choose(self, _e=None, r: Optional[Dict] = None):
        r = r or self.current()
        self["current"] = r
        if r is None:
            return
        self["detail"].config(text=f"{self.name_of(r['code'])} · {' · '.join(str(v) for _n, v in r['levels'])} · "
                                   f"{r['name']} · {rt.hms(r['start'])}–{rt.hms(r['end'])}"
                                   + (f" · {r['speakers']}" if r["speakers"] else "")
                                   + (f" · {r['section']}" if r["section"] else "")
                                   + (f" · {r['episode']}" if r["episode"] else "")
                                   + (f"\n“{r['passage']}”" if r["passage"] else ""))
        self["memo"].delete("1.0", tk.END)
        self["memo"].insert("1.0", r["memo"])

    def open_it(self, r) -> bool:
        app = self.app
        same = lambda: app.active_doc is not None and str(Path(app.active_doc.path).resolve()) == str(Path(r["path"]).resolve())
        if not same():
            app.editor.open_at(r["path"])
        return same()

    def go_there(self, r: Optional[Dict] = None):
        r = r or self.current()
        if r is None or not self.open_it(r):
            return None
        self.app.timeline.jump(r["start"])
        with logged("Selecting the coding in Code mode"):
            self.app.code_mode.select_coding(r["id"])
        return r["id"]

    def play(self, r: Optional[Dict] = None):
        r = r or self.current()
        if r is None or not self.open_it(r):
            return None
        self.app._player_start(r["start"], max(1.0, r["end"] - r["start"]))
        return r["id"]

    def save_memo(self, r: Optional[Dict] = None) -> bool:
        r = r or self.current()
        if r is None or not self.open_it(r):
            return False
        from condense.core import coding as cod
        doc = self.app.active_doc
        if not cod.update_coding(doc, r["id"], memo=self["memo"].get("1.0", "end-1c")):
            return False
        self.app.code_mode.commit("Memo changed (from Coded passages)")
        r["memo"] = cod.get_coding(doc, r["id"]).get("memo", "")
        self.show()
        return True

    def to_report(self, layout: str = "workbook"):
        """Export ▾ ▸ Report…, opened with the codes, transcripts and filters chosen here."""
        text, speaker, column = self["text"].get(), self["speaker"].get(), self["column"]
        narrowed = [x for x in (f"containing “{text.strip()}”" if text.strip() else "",
                                f"speaker “{speaker.strip()}”" if speaker.strip() else "",
                                f"in {column[1] if column[0] != 'transcript' else 'one transcript'}" if column else "") if x]
        only = (lambda rows: rt.filter_rows(rows, None, text, speaker, column), ", ".join(narrowed)) if narrowed else None
        preset = {"layout": layout, "codes": self.chosen_codes(), "scope": self["scope"].get(),
                  "filters": {lv: {val: var.get() for val, var in vals.items()} for lv, vals in self["filters"].items()},
                  "only": only}
        return self.app._report_dialog(preset)
