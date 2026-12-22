"""Transcript rendering with coloured margin coding stripes and episode tints (part of CodeMode)."""
import bisect
from typing import Dict, List, Optional, Tuple
import tkinter as tk

from condense.core import coding as cod
from condense.core import episodes as eplib
from condense.core.util import short_ts
from condense.gui.editor import moments_key
from condense.gui.popup import PopupMenu
from condense.gui.theme import THEME

STRIPE_W, STRIPE_GAP, MAX_COLS = 3, 4, 8  # code lines in the margin: thin and rounded, like the check line in Edit mode
EP_LANE = 5  # an episode's line: next to the text, where its tint starts
SHOW_KINDS = ("episodes", "codes", "comments")  # what Code mode can show in and beside the text (Show ▾)


def _mix(color: str, base: str, f: float) -> str:
    """color laid over base at strength f (0–1)."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x * f + y * (1 - f)) for x, y in zip(a, b))


class CodingStripesPart:
    """Margin stripes, episode shading, and transcript click/hover handling for CodeMode."""

    # ================================================================== the transcript with stripes
    def render(self, doc):
        """Code mode's view of the one transcript: the editor has drawn the text (with the ◆ codings by time, hidden in
        Edit mode); here its words are mapped (line, columns → segment, word, word id) and Code mode's marks painted:
        the codings, the episodes' tints, the stripes, the list and the timeline. The view stays where it is."""
        if self.__dict__.get("_rendering"):  # (the editor's redraw below asks for this again)
            return
        self._rendering = True
        try:
            self._render(doc)
        finally:
            self._rendering = False

    def _render(self, doc):
        t = self.text
        self.state["doc"] = doc
        ed = self.app.editor
        moments = sorted((c for c in cod.codings(doc) if c.get("kind") == "time"),
                         key=lambda c: (float(c.get("start", 0.0)), float(c.get("end", 0.0))))
        if ed.__dict__.get("_render_cache_doc") is not doc or ed.__dict__.get("moments_drawn") != moments_key(moments):
            top = (ed.view_anchor() or {}).get("top") if self.state.get("rendered_for") == str(doc.path) else None
            ed.render_doc(doc, reset_editor=False)  # (the editor draws the text, ◆ lines included; the view stays)
            if top is not None:
                ed.place_word(*top)
        res = cod.resolve(doc)
        segs = doc.segments
        words: List[Tuple] = []  # (line, c0, c1, seg, wi, wid)
        line_words: Dict[int, List[int]] = {}
        for sp in ed.word_spans:
            si, wi = sp["seg"], sp["w"]
            try:
                wid = segs[si]["words"][wi].get("wid")
            except (IndexError, KeyError, TypeError):
                wid = None
            words.append((sp["line"], sp["c0"], sp["c1"], si, wi, wid))
            line_words.setdefault(sp["line"], []).append(len(words) - 1)
        ep_heads = list(ed.__dict__.get("ep_heads") or [])
        for tag in ("KSEL", "CODED"):  # painted again below where needed
            t.tag_remove(tag, "1.0", tk.END)
        self.state.update(words=words, line_words=line_words, resolved=res, rendered_for=str(doc.path), starts=None,
                        rendered_updated=doc.data.get("updated"))
        self.stale = False
        self.state["wid_index"] = {w[5]: n for n, w in enumerate(words) if w[5]}
        self.state["pos_index"] = {(w[3], w[4]): n for n, w in enumerate(words)}
        self.state["ep_heads"] = ep_heads
        self._paint_episodes()
        self._mark_coded()
        self._header(doc, res)
        self.fill_list()
        self._fill_recent()
        self.app.after_idle(self.draw_stripes)
        self._draw_timeline()

    def _header(self, doc, res: List[Dict]):
        moments = sum(1 for r in res if r.get("kind") == "time")
        n_orph = sum(1 for r in res if r.get("orphan"))
        self._lbl_doc.config(text=f"{doc.base_name} · {len(res)} coding(s)" + (f" · {moments} coded by time" if moments else "")
                               + (f" · ⚠ {n_orph} coding(s) whose words were deleted" if n_orph else ""))

    def refresh_codings(self, doc):
        """After a change to codings of words (the text is the same): only what shows codings — highlights, the list,
        the stripes, the timeline. A 5-hour transcript's 40,000 words are not laid out again. Codings by time are in the
        text (◆ lines), so a change to one of them redraws everything."""
        if self.state.get("doc") is not doc or self.state.get("rendered_for") != str(doc.path):
            return self.render(doc)
        res = cod.resolve(doc)
        self.state["resolved"] = res
        for tag in ("sel", "KSEL"):  # as after a full redraw: the selection is coded, so it goes
            self.text.tag_remove(tag, "1.0", tk.END)
        self._mark_coded()
        self._header(doc, res)
        self.fill_list()
        self._fill_recent()
        self.app.after_idle(self.draw_stripes)
        self._draw_timeline()
        return res

    # ---- Code mode around the one transcript ----
    EDIT_LOOK = ("HIGH", "MED", "LOW", "POOR", "EDITSEG", "CURRENT", "MULTISEL", "NOTE", "MARKER")  # Edit mode's marks
    LOOK_OPTS = ("foreground", "background", "underline", "lmargincolor", "rmargincolor")

    def show(self, on: bool):
        """Code mode around the one transcript (on) or Edit mode's (off). Nothing about the text itself changes — its
        options, its width: that would lay all of it out again — only what is beside and under it, how each mode's
        marks look (plain in the other mode) and the ◆ lines (Code mode's codings by time)."""
        ed, t = self.app.editor, self.text
        if on:
            try:
                self._edit_panel_h = int(ed.tx_edit_panel.winfo_height())
            except (tk.TclError, TypeError, ValueError):
                pass
            self.fit_list()
            ed.tx_edit_panel.grid_remove()
            self.list_panel.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(8, 0))
            ed.check_bar.pack_forget()
            self.stripes.pack(fill=tk.BOTH, expand=True)
        else:
            self.list_panel.grid_remove()
            ed.tx_edit_panel.grid()
            self.stripes.pack_forget()
            ed.check_bar.pack(side=tk.RIGHT, fill=tk.Y)
            for pen in self.__dict__.get("pens") or ():
                pen.place_forget()
        self._side_tab(on)
        self._looks(on)
        t.tag_config("MOMENT", elide=not on)  # (cut segments look the same in both: struck through)

    def fit_list(self, event=None):
        """The codings list as tall as the segment editor it replaces (the text keeps its height too) — but the text
        keeps at least 45 % of the column: on a small screen the list gives way (down to 110 px), as it did when Code
        mode had a text of its own."""
        if self.app.__dict__.get("tx_mode") != "code" and event is not None:
            return
        try:
            column = int(self.app.tx_text_frame.winfo_height())
        except (tk.TclError, TypeError, ValueError):
            return
        want = self.__dict__.get("_edit_panel_h") or 190
        if column > 1:
            want = min(want, int(column * 0.55))
        want = max(110, int(want))
        try:
            if int(self.list_panel.cget("height")) != want:
                self.list_panel.configure(height=want)
        except (tk.TclError, TypeError, ValueError):
            pass

    CONFIDENCE = ("HIGH", "MED", "LOW", "POOR")  # the words' confidence colours: Code mode shows them if asked

    def _looks(self, code: bool):
        """Each mode's marks keep their look in their mode and are plain in the other (colours only: no layout).
        The confidence colours are plain in Code mode unless Show ▾ ▸ Confidence colours is ticked."""
        t = self.text
        mine = [f"EPB{k}" for k in range(len(self.ep_tints))] + ["CODED", "KSEL"]
        if code:
            keep = self.CONFIDENCE if self.app.settings.get("code_confidence") else ()
            want = {tag for tag in self.EDIT_LOOK if tag not in keep}
        else:
            want = set(mine)
        saved = self.__dict__.setdefault("_saved_looks", {})
        blanked = self.__dict__.setdefault("_blanked", set())
        for tag in sorted(want - blanked):
            look = {}
            for opt in self.LOOK_OPTS:
                try:
                    look[opt] = t.tag_cget(tag, opt)
                except tk.TclError:
                    pass
            saved[tag] = look
            try:
                t.tag_config(tag, **{opt: ("" if opt != "underline" else False) for opt in look})
            except tk.TclError:
                pass
            blanked.add(tag)
        for tag in sorted(blanked - want):
            look = saved.get(tag) or {}
            try:
                t.tag_config(tag, **{k: (v if not (k == "underline" and v == "") else False) for k, v in look.items()})
            except tk.TclError:
                pass
            blanked.discard(tag)

    def confidence_changed(self):
        """Show ▾ ▸ Confidence colours: remembered; in Code mode the colours come or go at once."""
        self.app.settings["code_confidence"] = bool(self.var_confidence.get())
        if self.app.__dict__.get("tx_mode") == "code":
            self._looks(True)

    def _side_tab(self, on: bool):
        """Code mode brings up the side panel's Codes tab (unless the side panel is hidden); Edit mode goes back to the
        tab that was shown before."""
        app = self.app
        try:
            shown = str(app.left_tabs.select())
        except (tk.TclError, AttributeError):
            return
        if on:
            if shown != str(app.tab_codes):
                self._tab_before = shown
                app.left_tabs.select(app.tab_codes)
        elif shown == str(app.tab_codes) and self.__dict__.get("_tab_before"):
            try:
                app.left_tabs.select(self._tab_before)
            except tk.TclError:
                pass
            self._tab_before = None

    def moment_tag(self, r, cb) -> str:
        """The tag of a coding by time's ◆ line (the editor writes the line): its code's colour, and a click selects it
        (or opens its picture). Configured once, and when its colour changes: a tag_config on every redraw (200 of
        them in a 5-hour session) took ~1.8 s."""
        c = cb.get(r["code"]) if cb else None
        tag = f"MC{r['id']}"
        col = c["color"] if c else THEME["fg_dim"]
        known = self.__dict__.setdefault("_moment_tags", {})
        if known.get(tag) != col:
            self.text.tag_config(tag, foreground=col)
            if tag not in known:
                self.text.tag_bind(tag, "<Button-1>", lambda e, k=r["id"], pid=r.get("picture"):
                                      self.app._open_picture(pid) if pid else self.select_coding(k))
            known[tag] = col
        return tag

    def current(self):
        """The open transcript. If the Coding tab still shows an older copy of it (after undo or an edit in the
        Transcript tab), it is shown again first, so codings always go into the transcript as it is now."""
        doc = self.app.active_doc
        if doc is None:
            return None
        if self.state.get("doc") is not doc:
            self.render(doc)
        return doc

    def _word_index(self, r: Dict) -> Optional[Tuple[int, int]]:
        if not r.get("words"):
            return None
        a, b = r["words"]
        pi = self.state.get("pos_index") or {}
        ia, ib = pi.get(tuple(a)), pi.get(tuple(b))
        if ia is None or ib is None:  # an end word is cut or empty: the nearest shown words inside
            shown = [n for (seg, wi), n in pi.items() if tuple(a) <= (seg, wi) <= tuple(b)]
            if not shown:
                return None
            ia, ib = min(shown), max(shown)
        return ia, ib

    def _mark_coded(self):
        t = self.text
        t.tag_remove("CODED", "1.0", tk.END)
        words = self.state["words"]
        for r in self.state["resolved"]:
            span = self._word_index(r)
            if span:
                a, b = words[span[0]], words[span[1]]
                t.tag_add("CODED", f"{a[0]}.{a[1]}", f"{b[0]}.{b[2]}")

    # ------------------------------------------------------------------ episodes, codes and comments, as lines
    def _shown(self, kind: str) -> bool:
        v = (self.__dict__.get("var_show") or {}).get(kind)
        return True if v is None else bool(v.get())

    def show_changed(self, kind: str):
        self.app.settings[f"cd_show_{kind}"] = self._shown(kind)
        if kind == "episodes":
            self._paint_episodes()
        if kind == "codes":
            self.text.tag_config("CODED", underline=self._shown("codes"))
        self.draw_stripes()

    def _paint_episodes(self):
        """Each episode's text faintly in its colour, from its ▶ heading to its last words (its line is drawn in the
        margin with the codes'). Only the tags change: the text is not laid out again."""
        t = self.text
        t.tag_add("BODY", "1.0", tk.END)
        for k in range(len(eplib.PALETTE)):
            t.tag_remove(f"EPB{k}", "1.0", tk.END)
        spans: List[Tuple[int, int, str]] = []
        self.state["ep_spans"] = spans
        doc, words = self.state.get("doc"), self.state.get("words") or []
        if doc is None or not self._shown("episodes"):
            return spans
        last_line: Dict[int, int] = {}
        for w in words:
            last_line[w[3]] = w[0]
        for ep, head in self.state.get("ep_heads") or []:
            end = max([last_line[i] for i in doc.episode_segments(ep) if i in last_line] + [head])
            t.tag_add(f"EPB{self.app._episode_tag(ep['type'])[3:]}", f"{head}.0", f"{end}.end+1c")
            spans.append((head, end, self.app._episode_color(ep["type"])))
        return spans

    def _draw_stripes_soon(self):
        """Once, when Tk is next idle: a scroll or a switch sends the text's scroll position and size many times over
        (55 margins were drawn for two switches)."""
        if self.__dict__.get("_stripes_job") is None:
            self._stripes_job = self.app.after_idle(self._stripes_now)

    def _stripes_now(self):
        self._stripes_job = None
        self.draw_stripes()

    def draw_stripes(self):
        """The margin, for what is on screen: a line for each coding (in its code's colour, side by side where they
        overlap), each episode's line next to the text, and a ✎ at the end of each comment's line."""
        cv = self.__dict__.get("stripes")
        if cv is None or self.state.get("doc") is None:
            return
        cv.delete("all")
        t, words = self.text, self.state["words"]
        cb = self.codebook()
        try:
            h = int(t.winfo_height())
            top_line = int(str(t.index("@0,0")).split(".")[0])
            bot_line = int(str(t.index(f"@0,{h}")).split(".")[0])
        except Exception:
            return  # not on screen yet

        def y_of(index: str, bottom: bool) -> Optional[int]:
            info = t.dlineinfo(index)
            if not isinstance(info, tuple):
                return None
            return int(info[1] + info[3]) if bottom else int(info[1])

        def packed(items):  # [(y0, y1, …)] → [(column, item)]: side by side where they overlap
            cols: List[float] = []
            out = []
            for it in sorted(items, key=lambda x: (x[0], -x[1])):
                col = next((k for k, bottom in enumerate(cols) if bottom < it[0] - 1), None)
                if col is None:
                    col = len(cols)
                    cols.append(0)
                cols[col] = it[1]
                out.append((min(col, MAX_COLS - 1), it))
            return out, min(len(cols), MAX_COLS)

        codes, comments = [], []
        for r in self.state["resolved"]:
            is_comment = r.get("code") == cod.COMMENT
            if not self._shown("comments" if is_comment else "codes"):
                continue
            span = self._word_index(r)
            if not span:
                continue
            a, b = words[span[0]], words[span[1]]
            if b[0] < top_line or a[0] > bot_line:
                continue
            if is_comment:
                comments.append((b, r))
                continue
            y0 = y_of(f"{a[0]}.{a[1]}", False)
            y1 = y_of(f"{b[0]}.{b[1]}", True)
            codes.append((0 if y0 is None else y0, h if y1 is None else y1, r))
        eps = []
        for head, end, color in self.state.get("ep_spans") or []:
            if end < top_line or head > bot_line:
                continue
            y0 = y_of(f"{head}.0", False) if head >= top_line else None
            y1 = y_of(f"{end}.end", True) if end <= bot_line else None
            eps.append((0 if y0 is None else y0, h if y1 is None else y1, color))

        code_cols, n_code = packed(codes)
        ep_cols, n_ep = packed(eps)
        codes_w = 4 + n_code * (STRIPE_W + STRIPE_GAP)
        width = codes_w + max(1, n_ep) * EP_LANE
        # the margin only widens while the same view is shown: it sits beside the text, so a narrower margin rewraps
        # the text, which changes what is on screen — and that could make it wider again, back and forth for ever
        # (on Linux paging down in Code mode never returned). Another transcript or Show ▾ starts it afresh.
        view = (self.state.get("rendered_for"), tuple(self._shown(k) for k in ("codes", "comments", "episodes")))
        if self.state.get("stripes_view") != view:
            self.state["stripes_view"], self.state["stripes_w"] = view, 0
        width = max(width, self.state.get("stripes_w") or 0)
        self.state["stripes_w"] = width
        margin = self.app.editor.margin  # (shared with Edit's checked bar: one width for both modes)
        width = max(width, int(margin.cget("width")))
        self.state["stripe_hits"] = []
        for col, (y0, y1, r) in code_cols:
            x = 3 + col * (STRIPE_W + STRIPE_GAP) + STRIPE_W // 2
            c = cb.get(r["code"]) if cb else None
            sel = self.state.get("sel") == r["id"]
            cv.create_line(x, y0 + 3, x, max(y0 + 4, y1 - 3), fill=c["color"] if c else THEME["fg_dim"],
                           width=STRIPE_W + 2 if sel else STRIPE_W, capstyle="round")
            self.state["stripe_hits"].append((x - STRIPE_W, y0, x + STRIPE_W, y1, r["id"]))
        for col, (y0, y1, color) in ep_cols:  # the outermost next to the text, where its tint starts
            x = width - 2 - col * EP_LANE
            cv.create_line(x, y0 + 2, x, max(y0 + 3, y1 - 2), fill=color, width=3, capstyle="round")
        if int(margin.cget("width")) < width:  # more lanes than fit: wider (the text wraps again, as it did before)
            margin.configure(width=width)
        self._place_pens(comments)

    def _place_pens(self, comments):
        """A ✎ just after the last word's line of each comment on screen: click it to select the comment, rest the
        mouse on it to read it. Small labels laid on the text (kept and moved, not made anew on every scroll)."""
        t = self.text
        pens = self.__dict__.setdefault("pens", [])
        try:
            tw = int(t.winfo_width())
        except tk.TclError:
            tw = 0
        used = 0
        for b, r in comments:
            index = f"{b[0]}.{b[2]}"
            info = t.dlineinfo(index)
            if not isinstance(info, tuple):
                continue
            if used == len(pens):
                lbl = tk.Label(t, text="✎", font=self.app.f["small"], bd=0, padx=1, pady=0, cursor="hand2")
                lbl.bind("<Button-1>", lambda e, l=lbl: self.select_coding(l.condense_kid))
                self.app._tip(lbl, lambda l=lbl: l.condense_memo)
                pens.append(lbl)
            lbl = pens[used]
            used += 1
            lbl.condense_kid = r["id"]
            lbl.condense_memo = (r.get("memo") or "(a comment)").strip()
            try:
                tags = t.tag_names(index)
            except tk.TclError:
                tags = ()
            ep = next((int(n[3:]) for n in reversed(tuple(tags)) if str(n).startswith("EPB")), None)
            bg = self.ep_tints[ep] if ep is not None else THEME["bg_text"]
            fg = THEME["fg_primary"] if self.state.get("sel") == r["id"] else THEME["fg_secondary"]
            lbl.configure(bg=bg, fg=fg)
            x = int(info[0] + info[2]) + 2
            if tw:
                x = min(x, tw - 16)
            lbl.place(x=x, y=int(info[1]), height=int(info[3]))
        for lbl in pens[used:]:
            lbl.place_forget()
        self.state["pens_shown"] = used

    def _stripe_click(self, event):
        for x0, y0, x1, y1, kid in self.state.get("stripe_hits") or []:
            if x0 - 2 <= event.x <= x1 + 2 and y0 <= event.y <= y1:
                return self.select_coding(kid)
        return None

    def _draw_timeline(self):
        return self.app.timeline.redraw_soon()  # once things settle: a change asks for it too (one drawing for both)

    def video_size(self):
        """The video column: a third of the tab, or more than half of it (for watching closely)."""
        if not self.app.video.__dict__.get("panel_shown"):
            self.app.var_show_video.set(True)
            self.app.video.toggle_video_panel()
        try:
            panes = self.app.tx_paned.panes()
            width = int(self.app.tx_paned.winfo_width())
            big = not self.__dict__.get("_video_big")
            x = int(width * (0.42 if big else 0.67))
            self.app.tx_paned.sash_place(len(panes) - 2, x, 0)
            self._video_big = big
            self.app.after(120, lambda: self.app.video.resized(self.app.video.screen()))
        except Exception:
            return None
        return self._video_big

