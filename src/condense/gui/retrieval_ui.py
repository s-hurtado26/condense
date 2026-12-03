"""Project ▸ Coded Passages… (and right-click a code ▸ Its Passages…): every coding of the chosen codes in the chosen
transcripts as a table to sort and filter — hundreds of them for one workshop — with the passage, the memo, who speaks,
where (Day, Group, the transcript, the time, the section, the episode). The row chosen: its passage and memo below
(the memo can be changed), ▶ Play it, Go there in its transcript.

The Overview: how often each code is used per transcript, Group or Day (and how many minutes), and which codes
overlap; a click on a number lists those passages. Both as a workbook (.xlsx) for writing up.
"""
from typing import Sequence

from condense.core import retrieval as rt
from condense.gui._common import *  # noqa: F401,F403

COLS = (("code", "Code", 150), ("where", "Where", 140), ("name", "Transcript", 140), ("time", "Time", 70),
        ("dur", "Length", 56), ("speakers", "Speakers", 110), ("section", "Section", 100), ("text", "Passage / memo", 360))


class RetrievalMixin:
    def _retrieval_window(self, codes: Optional[Sequence[str]] = None):
        cb = self._cd_codebook()
        project = self._cd_project()
        if cb is None:
            self.lbl_status.config(text="Coded passages come from a project's codebook: open a project (or a transcript in one).")
            return None
        T = THEME
        bg = T["bg_panel"]
        win = tk.Toplevel(self)
        self._tie(win)
        win.title("Coded passages")
        win.configure(bg=bg, padx=12, pady=10)
        win.geometry("1100x720")
        st: Dict = {"win": win, "rows": [], "shown": [], "column": None, "sort": ("time", False)}
        cache = self.__dict__.setdefault("_retrieval_cache", rt.RowsCache())
        # ----- top: which transcripts, which codes, filters
        top = tk.Frame(win, bg=bg)
        top.pack(fill=tk.X)
        left = tk.Frame(top, bg=bg)
        left.pack(side=tk.LEFT, fill=tk.X, expand=True, anchor="n")
        st.update(self._transcript_picker(left, bg))
        if project is not None:
            st["scope"].set("project")
        right = tk.Frame(top, bg=bg)
        right.pack(side=tk.LEFT, fill=tk.Y, padx=(16, 0), anchor="n")
        self._label(right, "Codes", font="small", bg=bg).pack(anchor="w")
        code_list = tk.Listbox(right, selectmode="extended", height=8, width=34, exportselection=False, bg=T["bg_input"],
                               fg=T["fg_primary"], selectbackground=T["accent"], selectforeground="#ffffff",
                               font=self.f["small"], relief=tk.FLAT, highlightthickness=0)
        code_list.pack(anchor="w")
        ordered = [(d, c) for d, c in cb.ordered()]
        for d, c in ordered:
            code_list.insert(tk.END, ("   " * d) + c["name"])
        st["code_ids"] = [c["id"] for _d, c in ordered]
        st["code_list"] = code_list
        st["subcodes"] = tk.BooleanVar(value=True)
        self._check(right, "with their subcodes", st["subcodes"], bg=bg, font="small").pack(anchor="w")
        frow = tk.Frame(win, bg=bg)
        frow.pack(fill=tk.X, pady=(8, 4))
        st["text"], st["speaker"] = tk.StringVar(value=""), tk.StringVar(value="")
        self._label(frow, "Containing", font="small", bg=bg).pack(side=tk.LEFT)
        self._entry(frow, st["text"], width=24).pack(side=tk.LEFT, padx=(4, 12))
        self._label(frow, "Speaker", font="small", bg=bg).pack(side=tk.LEFT)
        self._entry(frow, st["speaker"], width=14).pack(side=tk.LEFT, padx=(4, 12))
        st["view"] = tk.StringVar(value="passages")
        self._radio(frow, "Passages", st["view"], "passages").pack(side=tk.LEFT, padx=(8, 0))
        self._radio(frow, "Overview", st["view"], "overview").pack(side=tk.LEFT, padx=(8, 0))
        st["by"] = tk.StringVar(value="transcript")
        levels = st["levels"]
        self._label(frow, "  by", font="small", bg=bg).pack(side=tk.LEFT)
        for key in ["transcript"] + list(levels):
            self._radio(frow, "Transcript" if key == "transcript" else key, st["by"], key).pack(side=tk.LEFT, padx=(4, 0))
        self._tool(frow, "Workbook (.xlsx)…", lambda: workbook()).pack(side=tk.RIGHT)
        self._tool(frow, "Report (Word)…", lambda: to_report()).pack(side=tk.RIGHT, padx=4)
        self._tool(frow, "↻ Read again", lambda: load(), tip="Read the transcripts ticked above again").pack(side=tk.RIGHT, padx=4)
        st["count"] = self._label(win, "", font="small", fg=T["fg_secondary"], bg=bg, anchor="w")
        st["count"].pack(fill=tk.X)
        # ----- middle: the table (passages) or the overview
        mid = tk.Frame(win, bg=bg)
        mid.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(mid, columns=[k for k, _h, _w in COLS], show="headings", selectmode="browse")
        for k, h, w in COLS:
            tree.heading(k, text=h, command=lambda k=k: sort_by(k))
            tree.column(k, width=w, anchor="w", stretch=k == "text")
        sb = ttk.Scrollbar(mid, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        ovt = ttk.Treeview(mid, show="headings", selectmode="none")
        st["tree"], st["overview_tree"], st["sb"] = tree, ovt, sb
        # ----- bottom: the row chosen
        bottom = tk.Frame(win, bg=bg)
        bottom.pack(fill=tk.X, pady=(6, 0))
        st["detail"] = self._label(bottom, "", font="small", fg=T["fg_secondary"], bg=bg, anchor="w", wraplength=1040,
                                   justify=tk.LEFT)
        st["detail"].pack(fill=tk.X)
        st["memo"] = tk.Text(bottom, height=3, wrap=tk.WORD, bg=T["bg_card"], fg=T["fg_primary"],
                             insertbackground=T["fg_primary"], relief=tk.FLAT, font=self.f["body"])
        st["memo"].pack(fill=tk.X, pady=(4, 0))
        brow = tk.Frame(bottom, bg=bg)
        brow.pack(fill=tk.X, pady=(4, 0))
        self._tool(brow, "▶ Play", lambda: play()).pack(side=tk.LEFT)
        self._tool(brow, "Go there", lambda: go_there()).pack(side=tk.LEFT, padx=4)
        self._tool(brow, "Save the memo", lambda: save_memo()).pack(side=tk.LEFT)
        self._tool(brow, "Close", win.destroy).pack(side=tk.RIGHT)

        def chosen_codes() -> List[str]:
            sel = [st["code_ids"][int(i)] for i in code_list.curselection()]
            if len(st.get("picked") or []) > len(sel):  # (several picked at once, as from a code's right-click)
                sel = list(st["picked"])
            if not sel:
                sel = list(st["code_ids"])  # none picked: all
            return rt.with_subcodes(cb, sel) if st["subcodes"].get() else sel

        def load(column=None):
            sessions = st["chosen"]()

            def progress(k, n):
                if k % 4 == 0 and n > 4:
                    st["count"].config(text=f"Reading the transcripts… {k} of {n}")
                    try:
                        win.update_idletasks()
                    except tk.TclError:
                        pass
            st["rows"] = rt.collect(sessions, project, cache, progress)
            st["column"] = column
            show()

        def name_of(cid):
            c = cb.get(cid)
            return c["name"] if c else "?"

        def show():
            if st["view"].get() == "overview":
                return show_overview()
            ovt.pack_forget()
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            sb.pack(side=tk.LEFT, fill=tk.Y)
            rows = rt.filter_rows(st["rows"], chosen_codes(), st["text"].get(), st["speaker"].get(), st["column"])
            key, rev = st["sort"]
            keyf = {"code": lambda r: [c["id"] for _d, c in ordered].index(r["code"]) if cb.get(r["code"]) else 1e9,
                    "where": lambda r: [str(v) for _n, v in r["levels"]], "name": lambda r: r["name"].lower(),
                    "time": lambda r: ([str(v) for _n, v in r["levels"]], r["name"], r["start"]),
                    "dur": lambda r: r["end"] - r["start"], "speakers": lambda r: r["speakers"].lower(),
                    "section": lambda r: r["section"].lower(), "text": lambda r: (r["passage"] or r["memo"]).lower()}[key]
            rows = sorted(rows, key=keyf, reverse=rev)
            st["shown"] = rows
            tree.delete(*tree.get_children())
            for i, r in enumerate(rows):
                text = (r["passage"] or "") + (f"  — {r['memo']}" if r["memo"] else "")
                if r["kind"] == "time" and not r["passage"]:
                    text = ("▣ " if r.get("picture") else "◆ ") + (r["memo"] or "(by time)")
                tree.insert("", tk.END, iid=str(i), values=(
                    name_of(r["code"]), " · ".join(str(v) for _n, v in r["levels"]), r["name"], rt.hms(r["start"]),
                    f"{max(0.0, r['end'] - r['start']):.0f} s", r["speakers"], r["section"], text.replace("\n", " ")[:300]))
            n_tr = len({r["path"] for r in rows})
            where = f" · in {st['column'][1] if st['column'][0] != 'transcript' else next((r['name'] for r in rows), '')}" \
                if st["column"] else ""
            st["count"].config(text=f"{len(rows)} passage(s) in {n_tr} transcript(s){where}"
                                    + (" — click a column's name to sort" if rows else ""))

        def show_overview():
            tree.pack_forget()
            sb.pack_forget()
            ovt.pack(fill=tk.BOTH, expand=True)
            codes = chosen_codes()
            rows = rt.filter_rows(st["rows"], codes, st["text"].get(), st["speaker"].get())
            ov = rt.overview(rows, codes, st["by"].get())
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
            st["ov"] = ov
            st["count"].config(text=f"{sum(ov['totals'].values())} coding(s) of {len(codes)} code(s) in "
                                    f"{len({r['path'] for r in rows})} transcript(s) — click a number to list those passages")

        def ov_click(event):
            row, col = ovt.identify_row(event.y), ovt.identify_column(event.x)
            if not row or row == "__total" or not col:
                return None
            k = int(col.lstrip("#")) - 2  # (#1 is the code)
            cols = st["ov"]["columns"]
            if not (0 <= k < len(cols)):
                return None
            return open_cell(row, cols[k][0])

        def open_cell(code_id, key):
            st["view"].set("passages")
            pick_codes([code_id])
            st["subcodes"].set(False)
            st["column"] = (st["by"].get(), key)
            show()
            return len(st["shown"])

        def current() -> Optional[Dict]:
            sel = tree.selection()
            return st["shown"][int(sel[0])] if sel else st.get("current")

        def choose(_e=None, r: Optional[Dict] = None):
            r = r or current()
            st["current"] = r
            if r is None:
                return
            st["detail"].config(text=f"{name_of(r['code'])} · {' · '.join(str(v) for _n, v in r['levels'])} · {r['name']} · "
                                     f"{rt.hms(r['start'])}–{rt.hms(r['end'])}" + (f" · {r['speakers']}" if r["speakers"] else "")
                                     + (f" · {r['section']}" if r["section"] else "") + (f" · {r['episode']}" if r["episode"] else "")
                                     + (f"\n“{r['passage']}”" if r["passage"] else ""))
            st["memo"].delete("1.0", tk.END)
            st["memo"].insert("1.0", r["memo"])

        def open_it(r) -> bool:
            if self.active_doc is None or str(Path(self.active_doc.path).resolve()) != str(Path(r["path"]).resolve()):
                self._open_at(r["path"])
            return self.active_doc is not None and str(Path(self.active_doc.path).resolve()) == str(Path(r["path"]).resolve())

        def go_there(r: Optional[Dict] = None):
            r = r or current()
            if r is None or not open_it(r):
                return None
            self._cdt_jump(r["start"])
            try:
                self._cd_select_coding(r["id"])
            except Exception:  # noqa: BLE001
                pass
            return r["id"]

        def play(r: Optional[Dict] = None):
            r = r or current()
            if r is None or not open_it(r):
                return None
            self._player_start(r["start"], max(1.0, r["end"] - r["start"]))
            return r["id"]

        def save_memo(r: Optional[Dict] = None):
            r = r or current()
            if r is None or not open_it(r):
                return False
            from condense.core import coding as cod
            text = st["memo"].get("1.0", "end-1c")
            if not cod.update_coding(self.active_doc, r["id"], memo=text):
                return False
            self._cd_commit("Memo changed (from Coded passages)")
            r["memo"] = cod.get_coding(self.active_doc, r["id"]).get("memo", "")
            show()
            return True

        def sort_by(k):
            key, rev = st["sort"]
            st["sort"] = (k, not rev if key == k else False)
            show()

        def workbook(target: Optional[str] = None):
            if not st["rows"]:
                load()
            if target is None:
                target = filedialog.asksaveasfilename(parent=win, title="Codes workbook", initialdir=str(project or Path.home()),
                                                      initialfile=f"{(project.name if project else 'codes')}_codes.xlsx",
                                                      defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")])
                if not target:
                    return None
            codes = chosen_codes()
            rows = rt.filter_rows(st["rows"], codes, st["text"].get(), st["speaker"].get(), st["column"])
            path = rt.write_workbook(Path(target), rows, cb, codes, st["by"].get(), levels)
            st["count"].config(text=f"Wrote {Path(path).name}: {len(rows)} passages, the overview, co-occurrence and the codebook.")
            return path

        def to_report():
            rp = self._report_dialog()
            if rp is None:
                return None
            for cid, v in rp["codes"].items():
                v.set(cid in set(chosen_codes()))
            rp["include"]["coding"].set(True)
            rp["subcodes"].set(False)  # (chosen_codes has them already, if wanted)
            rp["layout"].set("code")
            return rp

        code_list.bind("<<ListboxSelect>>", lambda e: (st.update(picked=[]), st["column"] and st.update(column=None),
                                                        show() if st["rows"] else None))
        for var in (st["text"], st["speaker"], st["subcodes"]):
            var.trace_add("write", lambda *a: show() if st["rows"] else None)
        tree.bind("<<TreeviewSelect>>", choose)
        tree.bind("<Double-Button-1>", lambda e: go_there())
        ovt.bind("<Button-1>", ov_click)
        st["view"].trace_add("write", lambda *a: show() if st["rows"] else None)
        st["by"].trace_add("write", lambda *a: show() if st["rows"] and st["view"].get() == "overview" else None)
        def pick_codes(ids):
            code_list.selection_clear(0, tk.END)
            for cid in ids or []:
                if cid in st["code_ids"]:
                    code_list.selection_set(st["code_ids"].index(cid))
            st["picked"] = [c for c in (ids or []) if c in st["code_ids"]]

        pick_codes(codes)
        st.update(load=load, show=show, open_cell=open_cell, play=play, go_there=go_there, save_memo=save_memo,
                  sort_by=sort_by, workbook=workbook, pick_codes=pick_codes, chosen_codes=chosen_codes, choose=choose)
        load()
        self._retrieval_win = st
        return st
