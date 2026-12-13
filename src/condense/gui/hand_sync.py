"""Sync a video by hand: the transcript's video on the left, the other video on the right, each with its own slider,
steps and words; move both to the same moment (a tap on the screen, a hand, a clap), then Match. Then, for a long
recording, a second moment near its end corrects how its clock drifts.

HandSync is the window's state as a dict (what the listening helpers and the tests read: "t", "vt", "img", …) with
the window's parts as methods.
"""
from pathlib import Path
from typing import Dict, Optional
import time
import tkinter as tk
from tkinter import ttk

from condense.core import captions as caplib
from condense.core import cliplink as cl
from condense.core import videolink
from condense.core.transcript import TranscriptDocument
from condense.core.util import parse_time, precise_ts, short_ts
from condense.gui.theme import THEME
from condense.gui.video_decoder import Decoder
from condense.gui.widgets import later
from condense.media import trim as trimlib

SIZE = (480, 270)  # each side's picture
STEPS = ((-10, "−10 s"), (-1, "−1 s"), (-0.5, "−0.5 s"), (0.5, "+0.5 s"), (1, "+1 s"), (10, "+10 s"))


def fine_steps(frame: float):
    return ((-0.1, "−0.1 s"), (-frame, "−1 frame"), (frame, "+1 frame"), (0.1, "+0.1 s"))


class HandSync(dict):
    def __init__(self, app, doc, v: Dict, path: Path, info: Dict, apart: float):
        super().__init__()
        self.app, self.doc, self.v, self.vid, self.path = app, doc, v, v["id"], path
        self.apart = apart
        self.bg = THEME["bg_panel"]
        t_now = float(app.__dict__.get("play_pos", 0.0))
        self.vdur = vdur = float(info["duration"] or 0.0)
        self.tdur = max(1.0, app._duration())
        if v.get("pieces"):
            mapped, _ = videolink.to_video_time(v.get("pieces"), t_now)
        else:  # not synced: its start (the transcript's time may be past its end)
            mapped = t_now if t_now < vdur - 1.0 else 0.0
        self.main_media = app.video.media()
        self.main_pieces = app.video.pieces()
        self.first = next((a for a in (v.get("anchors") or []) if abs(a[0] - t_now) > apart), None)
        main_info = trimlib.probe(self.main_media) if self.main_media is not None and self.main_media.exists() else {}
        win = self.win = app._dialog(f"Sync {v['label']} by hand", bg=self.bg, pad=(14, 10))
        self.update(win=win, t=t_now, vt=max(0.0, min(max(0.0, vdur - 0.2), mapped if mapped is not None else 0.0)),
                    img=None, img_left=None, vdur=vdur, matched=0, dec_l=Decoder(), dec_r=Decoder(), procs=[],
                    has_audio=bool(info.get("audio", True)), vid=self.vid,
                    frame_l=1.0 / float(main_info.get("fps") or 25.0), frame_r=1.0 / float(info.get("fps") or 30.0))
        self._build()
        self.update(set_to=self.move_right, set_t=self.move_left, use=self.use, done=self.close, pump=self.pump,
                    find=self.words_find, pick=self.words_pick, go=self.words_go, transcribe=self.transcribe_right,
                    load_right=self.words_load_right, parse=parse_time)
        for seq, d in (("<Left>", -self["frame_r"]), ("<Right>", self["frame_r"]), ("<Shift-Left>", -0.1),
                       ("<Shift-Right>", 0.1)):
            win.bind(seq, lambda e, d=d: self.key_step(e, d))
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.set_steps()
        self.move_left(t_now)
        self.move_right(self["vt"])
        later(win, 60, self.pump)

    # ----- the window -----
    def _label(self, parent, text: str, **kw):
        kw.setdefault("font", "small")
        kw.setdefault("bg", self.bg)
        return self.app._label(parent, text, **kw)

    def _note(self, parent, text: str, fg=None):
        """A small wrapped line under one side's picture."""
        return self._label(parent, text, fg=fg or THEME["fg_secondary"], wraplength=470, justify=tk.LEFT)

    def _build(self):
        app, v, win, bg = self.app, self.v, self.win, self.bg
        self["steps"] = self._label(win, "", wraplength=980, justify=tk.LEFT)
        self["steps"].pack(fill=tk.X, pady=(0, 8))
        self.cols = tk.Frame(win, bg=bg)
        self.cols.pack()
        main_name = app.video.main_video_label() if self.main_media is not None else "The transcript"

        left = self.side(0, f"{main_name} (the transcript's)", self.tdur, self.move_left, fine_steps(self["frame_l"]))
        self["words"] = self._note(left, "")
        self["words"].pack(anchor="w", pady=(6, 0))
        if self.main_media is None:
            self["pic_l"].configure(text="The transcript has no video: find the moment by its words below.")
        self.words_panel(left, "left")

        right = self.right_box = self.side(1, v["label"], self.vdur, self.move_right, fine_steps(self["frame_r"]))
        self.words_panel(right, "right")
        self["words_box_right"].pack_forget()
        self["words_none_r"] = tk.Frame(right, bg=bg)
        self["words_none_r"].pack(fill=tk.X, pady=(6, 0))
        self["tdoc_r"] = None
        if not self.words_load_right() and self["has_audio"]:
            self._note(self["words_none_r"], f"{v['label']} has no transcript yet. With one, its words show here too: "
                                             "find the same sentence on both sides.").pack(anchor="w")
            app._tool(self["words_none_r"], "Transcribe it, to match by its words",
                      self.transcribe_right).pack(anchor="w", pady=(4, 0))
        if not self["has_audio"]:
            right.listen.state(["disabled"])
            self["note_r"].configure(text=f"{v['label']} has no sound: match it by what you see.", fg=THEME["fg_secondary"])

        self["result"] = self._label(win, "", fg=THEME["fg_secondary"])
        self["result"].pack(fill=tk.X, pady=(10, 4))
        self["btns"] = tk.Frame(win, bg=bg)
        self["btns"].pack(fill=tk.X)

    def side(self, col: int, title: str, to: float, on_move, fine):
        """One side: its title, picture, time (typed too), slider, steps, ▶ Listen and a note."""
        app, bg, which = self.app, self.bg, "l" if col == 0 else "r"
        box = tk.Frame(self.cols, bg=bg)
        box.grid(row=0, column=col, padx=(0, 16) if col == 0 else 0, sticky="n")
        self._label(box, title, font="body_bold").pack(anchor="w")
        holder = tk.Frame(box, bg="#000000", width=SIZE[0], height=SIZE[1])  # (pixels: a Label's width is in characters
        holder.pack_propagate(False)                                         #  until it has a picture)
        holder.pack(pady=(4, 0))
        pic = tk.Label(holder, bg="#000000", text="…", fg=THEME["fg_dim"], wraplength=440)
        pic.pack(fill=tk.BOTH, expand=True)
        trow = tk.Frame(box, bg=bg)
        trow.pack(pady=(4, 2))
        time_lbl = self._label(trow, "", font="mono_small")
        time_lbl.pack(side=tk.LEFT)
        tvar = tk.StringVar(value="")
        tent = app._entry(trow, tvar, width=11)
        tent.pack(side=tk.LEFT, padx=(8, 0))
        tent.bind("<Return>", lambda e: (on_move(parse_time(tvar.get()), False) if parse_time(tvar.get()) is not None
                                         else None, "break")[-1])  # (Enter goes to the time typed; it doesn't match)
        app._tip(tent, "Type a time (1:23.45, or 83.45) and press Return to go exactly there")
        var = tk.DoubleVar(value=0.0)
        ttk.Scale(box, from_=0.0, to=max(1.0, to), orient=tk.HORIZONTAL, variable=var, length=SIZE[0],
                  command=lambda x: on_move(float(x), True)).pack()
        for pady, steps in ((6, STEPS), (3, fine)):
            row = tk.Frame(box, bg=bg)
            row.pack(pady=(pady, 0))
            for d, txt in steps:
                app._tool(row, txt, lambda d=d: on_move(None, False, d)).pack(side=tk.LEFT, padx=1)
        box.listen = app._tool(row, "▶ Listen", lambda: app.video.hand_sync_listen(self, "left" if col == 0 else "right"),
                               tip="Its sound from here, 4 s")
        box.listen.pack(side=tk.LEFT, padx=(8, 0))
        note = self._note(box, "", fg=THEME["warn"])
        note.pack(anchor="w", pady=(4, 0))
        self.update({f"pic_{which}": pic, f"time_{which}": time_lbl, f"var_{which}": var, f"tvar_{which}": tvar,
                     f"note_{which}": note})
        return box

    def status(self):
        off = self["vt"] - self["t"]
        self["result"].configure(text=f"Matched like this, {self.v['label']} at {short_ts(self['vt'])[:-2]} shows what "
                                      f"happens at {short_ts(self['t'])[:-2]} of the transcript: it started "
                                      f"{precise_ts(abs(off))} {'before' if off >= 0 else 'after'} it.")

    def set_steps(self):
        app, label, first, btns = self.app, self.v["label"], self.first, self["btns"]
        if self["matched"] == 0 and not first:
            text = ("1. Find a moment you can see in both: a tap on the screen, a hand reaching for it, a new screen, a "
                    "clap.   2. Move the left picture to it (its slider and steps), then the right one to the same "
                    "moment.   3. Match.")
        elif self["matched"] == 0:
            text = (f"A moment at {short_ts(first[0])[:-2]} is matched already. Match a second one far from it (near the "
                    "end is best): together they correct how the recording's clock drifts.")
        else:
            text = (f"✓ Matched. {label} plays in step now. For a long recording, match a second moment near its "
                    "end: Condense then corrects how its clock drifts against the transcript's. Both pictures are "
                    "there now, as it is synced: adjust the right one, then Match again — or Done.")
        self["steps"].configure(text=text)
        for c in btns.winfo_children():
            c.destroy()
        app._tool(btns, "Match these two moments", lambda: self.use(), primary=True).pack(side=tk.RIGHT)
        both = app._tool(btns, "▶ Both together (4 s)", lambda: app.video.hand_sync_listen(self, "both"),
                         tip="The two sounds at once, from the two moments: one sound when they are in step, an echo "
                             "when not")
        both.pack(side=tk.LEFT)
        if not self["has_audio"]:
            both.state(["disabled"])
        if first and self["matched"] == 0:
            app._tool(btns, "Match only this one (forget the other)", lambda: self.use(True)).pack(side=tk.RIGHT, padx=4)
        app._tool(btns, "Done" if self["matched"] else "Cancel", lambda: self.close()).pack(side=tk.RIGHT, padx=4)

    # ----- moving each side -----
    def move_left(self, x: Optional[float], from_scale: bool = False, d: float = 0.0):
        self["t"] = t = max(0.0, min(self.tdur, (self["t"] + d) if x is None else x))
        if not from_scale:
            self["var_l"].set(t)
        cap = caplib.caption_at(self.doc, t, hold=1.5)
        self["time_l"].configure(text="the transcript at")
        self["tvar_l"].set(precise_ts(t))
        self["words"].configure(text=(f"{cap['speaker']}: " if cap and cap["speaker"] else "")
                                + (" ".join(cap["words"]) if cap else "(nobody speaks here)"))
        self.words_refresh("left")
        if self.main_media is not None:
            mt = videolink.to_video_time(self.main_pieces, t)[0] if self.main_pieces else t
            if mt is None:
                self["pic_l"].configure(image="", text="No picture of the transcript's video at this moment")
            else:
                self["dec_l"].still(self.main_media, mt, t, SIZE)
        self.status()

    def move_right(self, x: Optional[float], from_scale: bool = False, d: float = 0.0):
        self["vt"] = vt = max(0.0, min(self.vdur, (self["vt"] + d) if x is None else x))
        if not from_scale:
            self["var_r"].set(vt)
        self["time_r"].configure(text=f"{self.v['label']} at")
        self["tvar_r"].set(precise_ts(vt))
        self["dec_r"].still(self.path, vt, vt, SIZE)
        self.words_refresh("right")
        self.status()

    def key_step(self, e, d: float):
        if e.widget.winfo_class() in ("Entry", "TEntry", "Listbox"):  # (typing a time or words: the arrows are theirs)
            return None
        self.move_right(None, False, d)
        return "break"

    # ----- the words said around each moment: a few lines of each side's transcript (the other video's own, if it has
    # one), the one now chosen; click a line to go there; or find words — match the same sentence by hand
    def words_panel(self, box, which: str):
        app, bg, T = self.app, self.bg, THEME
        holder = tk.Frame(box, bg=bg)
        holder.pack(fill=tk.X, pady=(6, 0))
        row = tk.Frame(holder, bg=bg)
        row.pack(fill=tk.X)
        var = tk.StringVar(value="")
        ent = app._entry(row, var, width=28)
        ent.pack(side=tk.LEFT)
        ent.bind("<Return>", lambda e: (self.words_find(which), "break")[-1])
        app._tool(row, "Find", lambda: self.words_find(which),
                  tip="Words you hear: the next line that has them").pack(side=tk.LEFT, padx=4)
        lb = tk.Listbox(holder, height=7, width=70, activestyle="none", exportselection=False, bg=T["bg_input"],
                        fg=T["fg_primary"], selectbackground=T["accent"], selectforeground="#ffffff",
                        font=app.f["small"], relief=tk.FLAT, highlightthickness=0)
        lb.pack(fill=tk.X, pady=(4, 0))
        lb.bind("<<ListboxSelect>>", lambda e: self.words_pick(which))
        self.update({f"find_{which}": var, f"list_{which}": lb, f"words_box_{which}": holder, f"rows_{which}": []})

    def words_doc(self, which: str):
        return self.doc if which == "left" else self.get("tdoc_r")

    def _where(self, which: str) -> float:
        return self["t"] if which == "left" else self["vt"]

    def _starts(self, which: str, d):
        return self.setdefault(f"starts_{which}", [float(x.get("start", 0.0)) for x in d.segments])

    def words_refresh(self, which: str):
        d = self.words_doc(which)
        lb = self.get(f"list_{which}")
        if lb is None or d is None or not d.segments:
            return
        i, rows = caplib.around(self._starts(which, d), self._where(which))
        if rows != self[f"rows_{which}"]:
            self[f"rows_{which}"] = rows
            lb.delete(0, tk.END)
            for j in rows:
                sg = d.segments[j]
                lb.insert(tk.END, f"{short_ts(float(sg['start']))[:-2]}  " + (f"{sg.get('speaker')}: " if sg.get("speaker") else "")
                          + str(sg.get("text", "")).strip())
        lb.selection_clear(0, tk.END)
        if i in rows:
            lb.selection_set(rows.index(i))
            lb.see(rows.index(i))

    def words_go(self, which: str, j: int) -> float:
        t = float(self.words_doc(which).segments[j]["start"])
        (self.move_left if which == "left" else self.move_right)(t)
        return t

    def words_pick(self, which: str) -> Optional[float]:
        sel = self[f"list_{which}"].curselection()
        if not sel or int(sel[0]) >= len(self[f"rows_{which}"]):
            return None
        return self.words_go(which, self[f"rows_{which}"][int(sel[0])])

    def words_find(self, which: str) -> Optional[float]:
        d = self.words_doc(which)
        q = self[f"find_{which}"].get().strip().lower()
        if d is None or not q:
            return None
        j = caplib.find_after([x.get("text", "") for x in d.segments], self._starts(which, d), self._where(which), q)
        if j is not None:
            return self.words_go(which, j)
        self["note_l" if which == "left" else "note_r"].configure(text=f"“{q}” isn't in its transcript.", fg=THEME["warn"])
        return None

    def words_load_right(self) -> bool:
        """The other video's own transcript (transcribed in Condense), if it has one: its words, on its clock."""
        tp = cl.clip_transcript_for(self.path)
        if tp is None or Path(tp).resolve() == Path(self.doc.path).resolve():
            return False
        try:
            self["tdoc_r"] = TranscriptDocument.load(Path(tp))
        except (OSError, ValueError, KeyError, TypeError):  # (not readable as a transcript: no words then)
            return False
        self.pop("starts_right", None)
        self["rows_right"] = []
        self._clear_words_none()
        self["words_none_r"].pack_forget()
        self["words_box_right"].pack(fill=tk.X, pady=(6, 0))
        self.words_refresh("right")
        return True

    def _clear_words_none(self):
        for c in self["words_none_r"].winfo_children():
            c.destroy()

    def transcribe_right(self) -> bool:
        self.app.queue.enqueue_video_paths([str(self.path)])
        self["words_wait"] = True
        self._clear_words_none()
        self._note(self["words_none_r"], f"{self.v['label']} is in the queue: its words show here once it is transcribed "
                                         "(this window can stay open).").pack(anchor="w")
        return True

    # ----- matching, closing, the pictures coming in -----
    def use(self, only: bool = False) -> bool:
        app = self.app
        if not app.video.apply_hand_sync(self.vid, self["vt"], self["t"], self.vdur, only=only):
            return False
        self["matched"] += 1
        nv = next((x for x in app.active_doc.videos() if x["id"] == self.vid), None)
        if nv is None or len(nv.get("anchors") or []) >= 2 or self["matched"] >= 2:
            self.close()
            return True
        spans = videolink.covered(nv.get("pieces"), self.tdur)
        end = spans[-1][1] if spans else self.tdur
        t2 = max(0.0, end - 60.0)
        if abs(t2 - self["t"]) <= self.apart:  # (a short recording: nothing to correct)
            self.close()
            return True
        v2 = videolink.to_video_time(nv.get("pieces"), t2)[0]
        self.set_steps()
        self.move_left(t2)
        if v2 is not None:
            self.move_right(v2)
        return True

    def close(self):
        self["dec_l"].cancel_still()
        self["dec_r"].cancel_still()
        self.app.video.hand_sync_quiet(self)
        for wav in self.get("wavs") or []:
            try:
                wav.unlink()
            except OSError:
                pass
        if self.win.winfo_exists():
            self.win.destroy()

    def pump(self):
        win = self.win
        if not win.winfo_exists():
            return
        if self.get("words_wait") and time.monotonic() - self.get("words_checked", 0.0) > 2.0:
            self["words_checked"] = time.monotonic()
            if self.words_load_right():
                self["words_wait"] = False
        for key, dec, pic, note in (("img_left", self["dec_l"], self["pic_l"], self["note_l"]),
                                    ("img", self["dec_r"], self["pic_r"], self["note_r"])):
            got = dec.poll(0.0, False)
            err = dec.error or dec.still_error
            if got is not None:
                w, h, data = got[1]
                self[key] = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w, h) + data, format="ppm")
                pic.configure(image=self[key], text="")
            elif err:
                note.configure(text=f"No picture here (ffmpeg: {err[:160]})", fg=THEME["warn"])
                pic.configure(image="", text="No picture at this moment")
                self[key] = None
                dec.error = dec.still_error = ""
        later(win, 60, self.pump)
