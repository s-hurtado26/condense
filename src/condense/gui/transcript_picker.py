"""Which transcripts a dialog works on — the open one, or the project's narrowed by its folder levels (Day, Group …)
and Type — shared by the report, export and video dialogs, so each chooses the same way."""
from typing import Dict, List, Optional
import tkinter as tk
from condense.gui.theme import THEME
from condense.gui.widgets import FlowFrame


class TranscriptPickerMixin:
    def _transcript_picker(self, win, bg: str, order_key: Optional[str] = None, intro: str = "") -> Dict:
        """Radio buttons (this transcript / the project) and, for the project, a row of boxes per level and Type.
        Returns {"scope", "filters", "levels", "order", "sessions", "chosen": () → the sessions ticked}. A session is
        {"path", "type", "levels", "attributes", "date", "doc"?} (see _commentary_sessions)."""
        doc = self.active_doc
        project = self.code_mode.project()
        T = THEME
        st: Dict = {"scope": tk.StringVar(value="doc" if doc is not None else "project"), "filters": {}, "levels": []}
        box = tk.Frame(win, bg=bg)
        box.pack(fill=tk.X, pady=(10, 0))
        if intro:
            self._label(box, intro, font="small", fg=T["fg_secondary"], bg=bg, anchor="w").pack(anchor="w")
        rb1 = self._radio(box, f"This transcript ({doc.base_name})" if doc is not None else "This transcript", st["scope"], "doc")
        rb1.pack(anchor="w")
        rb2 = self._radio(box, f"The project ({project.name}), the transcripts ticked below" if project
                          else "The project (open a project first)", st["scope"], "project")
        rb2.pack(anchor="w")
        if doc is None:
            rb1.configure(state=tk.DISABLED)
        if project is None:
            rb2.configure(state=tk.DISABLED)
        sessions, attrs = self._commentary_sessions("project") if project is not None else ([], [])
        st["sessions"], st["attributes"] = sessions, attrs
        levels: List[str] = []
        values: Dict[str, List[str]] = {}
        for sess in sessions:
            for n, v in sess.get("levels") or []:
                if n not in levels:
                    levels.append(n)
                values.setdefault(n, [])
                if v not in values[n]:
                    values[n].append(v)
            values.setdefault("Type", [])
            if sess.get("type") and sess["type"] not in values["Type"]:
                values["Type"].append(sess["type"])
        st["filter_box"] = tk.Frame(win, bg=bg)
        if project is not None:
            st["filter_box"].pack(fill=tk.X, pady=(4, 0), padx=(22, 0))
        for name in levels + (["Type"] if values.get("Type") else []):
            row = tk.Frame(st["filter_box"], bg=bg)
            row.pack(fill=tk.X, pady=(2, 0))
            self._label(row, name, font="small", fg=T["fg_secondary"], bg=bg, width=7, anchor="w").pack(side=tk.LEFT, anchor="n")
            flow = FlowFrame(row, padx=6, pady=2, bg=bg)
            flow.pack(side=tk.LEFT, fill=tk.X, expand=True)
            st["filters"][name] = {}
            for v in sorted(values.get(name) or [], key=lambda x: (len(str(x)), str(x))):
                var = tk.BooleanVar(value=True)
                st["filters"][name][v] = var
                flow.add(self._check(flow, str(v) or "(none)", var, bg=bg, font="small"))
        st["order"] = tk.StringVar(value=(self.settings.get(order_key) if order_key else None) or "project")
        if len(levels) > 1 and order_key:
            orow = tk.Frame(st["filter_box"], bg=bg)
            orow.pack(fill=tk.X, pady=(4, 0))
            self._label(orow, "Headings", font="small", fg=T["fg_secondary"], bg=bg, width=7, anchor="w").pack(side=tk.LEFT)
            self._radio(orow, " ▸ ".join(levels), st["order"], "project").pack(side=tk.LEFT)
            self._radio(orow, " ▸ ".join(reversed(levels)), st["order"], "reversed").pack(side=tk.LEFT, padx=(10, 0))
        st["levels"] = levels

        def chosen() -> List[Dict]:
            if st["scope"].get() == "doc":
                return self._commentary_sessions("doc")[0]
            out = []
            for sess in sessions:
                lv = dict(sess.get("levels") or [])
                ok = all(st["filters"].get(n, {}).get(lv.get(n), tk.BooleanVar(value=True)).get() for n in levels)
                if ok and "Type" in st["filters"] and sess.get("type"):
                    ok = st["filters"]["Type"].get(sess["type"], tk.BooleanVar(value=True)).get()
                if ok:
                    out.append(sess)
            return out
        st["chosen"] = chosen
        return st
