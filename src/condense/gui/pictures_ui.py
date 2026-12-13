"""Pictures on the timeline (see core/pictures.py): a frame of the shown video at the playhead (or over the stretch
marked on the coding timeline), photos placed by hand, a window for each picture (its title and note), the coding
timeline's Pictures lane, and the export as a Word document with the images.
"""
from typing import Sequence

from condense.core import pictures as piclib
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple
import tkinter as tk
from condense.core.util import short_ts
from condense.gui.theme import THEME
from condense.core.log import logged

PHOTO_FILETYPES = [("Photos", " ".join(f"*{e} *{e.upper()}" for e in piclib.PHOTO_TYPES)), ("All Files", "*.*")]
THUMB_H = 30
VIEW_W, VIEW_H = 900, 600


class PicturesMixin:
    # ----- adding -----
    def _marked_stretch(self) -> Optional[Tuple[float, float]]:
        cdt = self.timeline.__dict__.get("state") or {}
        a, b = cdt.get("in"), cdt.get("out")
        if a is None or b is None or abs(b - a) < 0.5:
            return None
        return (min(a, b), max(a, b))

    def _picture_now(self, title: str = "") -> Optional[str]:
        """A picture of the shown video at the playhead — or over the stretch marked on the coding timeline. Only where
        it is is kept: the image comes from the video, full size, when you open or export it."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        stretch = self._marked_stretch()
        start, end = stretch if stretch else (self._current_pos(), None)
        v = self.video.selected_video()
        probe = {"kind": "frame", "start": start, "video": v["id"] if v else None}
        if piclib.frame_source(doc, probe)[0] is None:
            self.lbl_status.config(text=f"{v['label'] if v else 'The video'} has no picture for {short_ts(start)[:-2]}.")
            return None
        pid = piclib.add_frame(doc, start, end, video=probe["video"], title=title)
        where = piclib.when(piclib.get(doc, pid))
        if self._commit(f"Picture at {where} ({piclib.source_label(doc, piclib.get(doc, pid), self.video.main_video_label())}).") is None:
            return None
        self.lbl_status.config(text=f"Picture at {where} — on the timeline's Pictures lane; click it for its title and note.")
        self.timeline.redraw_soon()
        return pid

    def _add_photos_dialog(self, paths: Optional[Sequence[str]] = None):
        """Photos (a Leica, a phone): added to the transcript, then placed by hand in the window that opens."""
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        if paths is None:
            paths = self._ask_open_files("Photos of this session", str(doc.out_dir), PHOTO_FILETYPES)
            if not paths:
                return None
        ids = piclib.add_photos(doc, [Path(p) for p in paths])
        if ids and self._commit(f"Added {len(ids)} photo(s) to place on the timeline.") is None:
            return None
        if not ids:
            self.lbl_status.config(text="Those photos are already among this transcript's pictures.")
        return self._photos_to_place()

    # ----- placing photos by hand -----
    def _photos_to_place(self):
        """The photos not placed yet: pick one, see it, place it at the playhead (or over the marked stretch)."""
        doc = self.active_doc
        old = self.__dict__.get("_place_win")
        if old is not None:
            try:
                old["win"].destroy()
            except Exception:  # noqa: BLE001
                pass
        if doc is None:
            return None
        win = self._dialog("Photos to place — " + doc.base_name, pad=(0, 0))
        st = {"win": win, "sel": None, "img": None, "doc": doc}
        self._label(win, "Find the moment in the transcript or the video where a photo was taken, then place it there. "
                         "Mark a stretch on the coding timeline first to place it over the stretch.", font="small",
                    wraplength=560, justify=tk.LEFT).pack(fill=tk.X, padx=12, pady=(10, 6))
        body = tk.Frame(win, bg=THEME["bg_panel"])
        body.pack(fill=tk.BOTH, expand=True, padx=12)
        lst = tk.Listbox(body, width=34, height=14, activestyle="none", exportselection=False)
        lst.pack(side=tk.LEFT, fill=tk.Y)
        pic = tk.Label(body, bg="#000000", width=420, height=300, text="", fg=THEME["fg_dim"])
        pic.pack(side=tk.LEFT, padx=(8, 0), fill=tk.BOTH, expand=True)
        st["info"] = self._label(win, "", font="small", fg=THEME["fg_dim"])
        st["info"].pack(fill=tk.X, padx=12, pady=(4, 0))
        btns = tk.Frame(win, bg=THEME["bg_panel"])
        btns.pack(fill=tk.X, padx=12, pady=8)
        st["list"], st["pic"] = lst, pic

        def refresh():
            st["items"] = piclib.unplaced(doc)
            lst.delete(0, tk.END)
            for p in st["items"]:
                lst.insert(tk.END, f"{p.get('title') or '?'}   {p.get('camera') or ''}")
            if st["items"]:
                lst.selection_set(0)
                choose(0)
            else:
                st["sel"] = None
                pic.configure(image="", text="Every photo is placed.")
                st["info"].configure(text="")

        def choose(i):
            if not (0 <= i < len(st["items"])):
                return
            p = st["items"][i]
            st["sel"] = p["id"]
            taken = datetime.fromtimestamp(p["taken"]).strftime("%d.%m.%Y %H:%M:%S") if p.get("taken") else "unknown"
            st["info"].configure(text=f"{p.get('camera') or 'Camera unknown'} · its clock said {taken} (often wrong)")
            data = piclib.image_bytes(doc, p, 420, 300, fmt="ppm")
            if data:
                st["img"] = tk.PhotoImage(data=data, format="ppm")
                pic.configure(image=st["img"], text="")
            else:
                pic.configure(image="", text="This photo can't be shown (moved, or a format Condense can't read).")

        def place(over_stretch: bool = False):
            if st["sel"] is None:
                return None
            stretch = self._marked_stretch() if over_stretch else None
            start, end = stretch if stretch else (self._current_pos(), None)
            piclib.place(doc, st["sel"], start, end)
            p = piclib.get(doc, st["sel"])
            same = [q for q in piclib.unplaced(doc) if (q.get("camera") or "") == (p.get("camera") or "")
                    and q.get("taken") is not None] if p.get("taken") is not None else []
            msg = f"Placed the photo {p.get('title')} at {piclib.when(p)}."
            if same and self._confirm(
                    "Place the others too?", f"{len(same)} more photo(s) from {p.get('camera') or 'the same camera'} aren't "
                    "placed yet. Place them by their own times, relative to this one? (Its clock may be wrong, but the time "
                    "between its photos is right.)", parent=win):
                n = len(piclib.place_like(doc, p["id"], self._duration()))
                msg = f"Placed the photo {p.get('title')} at {piclib.when(p)}, and {n} more from the same camera by their times."
            if self._commit(msg) is not None:
                self.lbl_status.config(text=msg)
                self.timeline.redraw_soon()
            refresh()
            return p["id"]

        self._tool(btns, "Place at the playhead", lambda: place(False), primary=True).pack(side=tk.LEFT)
        self._tool(btns, "Place over the marked stretch", lambda: place(True)).pack(side=tk.LEFT, padx=4)
        self._tool(btns, "Add photos…", lambda: self._add_photos_dialog()).pack(side=tk.RIGHT)
        self._tool(btns, "Close", win.destroy).pack(side=tk.RIGHT, padx=4)
        lst.bind("<<ListboxSelect>>", lambda e: choose(lst.curselection()[0]) if lst.curselection() else None)
        st.update(refresh=refresh, choose=choose, place=place)
        refresh()
        self._place_win = st
        return st

    # ----- one picture -----
    def _open_picture(self, pid: str):
        """A picture large, with its title and note; go there, move it to the playhead, save the image, remove it."""
        doc = self.active_doc
        if doc is None or piclib.get(doc, pid) is None:
            return None
        st = self._picture_win = PictureWindow(self, doc, pid)
        return st

    def _after_picture_codes(self):
        """A picture's codes changed: the Code mode's list and text, the codebook's counts, the timeline."""
        doc = self.active_doc
        with logged("Showing the picture's codes in Code mode"):
            if self.code_mode.visible():
                self.code_mode.render(doc)
            self.code_mode.fill_codebook()
        self.timeline.redraw_soon()

    def _section_name_at(self, t: float) -> str:
        try:
            s = next((x for x in self.timeline.sections() if x["start"] <= t < x["end"]), None)
            return s["name"] if s else ""
        except Exception:  # noqa: BLE001
            return ""

    # ----- the coding timeline's lane: small pictures, made in the background -----
    def _picture_thumb(self, p: Dict):
        """A small image for the timeline (a PhotoImage), or None while it is being made."""
        cache = self.__dict__.setdefault("_pic_thumbs", {})
        sig = (p.get("kind"), p.get("start"), p.get("video"), p.get("file"))
        hit = cache.get(p["id"])
        if hit is not None and hit[0] == sig:
            return hit[1]
        want = self.__dict__.setdefault("_pic_thumb_want", {})
        if p["id"] not in want:
            want[p["id"]] = (sig, dict(p))
            self._pic_thumb_work()
        return None

    def _pic_thumb_work(self):
        if self.__dict__.get("_pic_thumb_busy"):
            return
        want = self.__dict__.get("_pic_thumb_want") or {}
        if not want:
            return
        self._pic_thumb_busy = True
        doc = self.active_doc
        jobs = list(want.items())

        def work():
            return [(pid, sig, piclib.image_bytes(doc, p, max_h=THUMB_H, max_w=THUMB_H * 2, fmt="ppm") if doc else None)
                    for pid, (sig, p) in jobs]

        def done(got):
            for pid, sig, data in got:
                self.__dict__.get("_pic_thumb_want", {}).pop(pid, None)
                img = None
                if data:
                    try:
                        img = tk.PhotoImage(data=data, format="ppm")
                    except tk.TclError:  # (not a picture Tk can read: drawn without its thumbnail)
                        img = None
                self._pic_thumbs[pid] = (sig, img if img is not None else False)
            finished()

        def finished(exc=None):
            if exc is not None:
                self._append_log(f"The pictures' thumbnails: {exc}", "WARN")
                for pid, _ in jobs:  # (not asked again and again: drawn without thumbnails)
                    self.__dict__.get("_pic_thumb_want", {}).pop(pid, None)
            self._pic_thumb_busy = False
            self.timeline.redraw_soon()
            if self.__dict__.get("_pic_thumb_want"):
                self._pic_thumb_work()

        self._background(work, done, finished, "The pictures' thumbnails")


class PictureWindow(dict):
    """A picture large: where and from what, its title, codes and note, and what to do with it. The window's state as
    a dict (what the tests read: "title", "note", "save", "code", …), its parts as methods."""

    def __init__(self, app, doc, pid: str):
        p = piclib.get(doc, pid)
        T = THEME
        win = app._dialog(f"Picture — {p.get('title') or piclib.when(p)}", pad=(0, 0))
        win.condense_free = True
        super().__init__(win=win, pid=pid, img=None, doc=doc)
        self.app, self.doc, self.pid, self.win = app, doc, pid, win
        self.pic = tk.Label(win, bg="#000000", text="…", fg=T["fg_dim"])
        self.pic.pack(fill=tk.BOTH, expand=True)
        self.info = app._label(win, "", font="small", fg=T["fg_dim"])
        self.info.pack(fill=tk.X, padx=12, pady=(6, 2))
        self["title"] = tk.StringVar(value=p.get("title") or "")
        row = tk.Frame(win, bg=T["bg_panel"])
        row.pack(fill=tk.X, padx=12)
        app._label(row, "Title", font="small").pack(side=tk.LEFT)
        app._entry(row, self["title"], width=50).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
        self.codes_row = self["codes_row"] = tk.Frame(win, bg=T["bg_panel"])
        self.codes_row.pack(fill=tk.X, padx=12, pady=(6, 0))
        note = self.note = self["note"] = tk.Text(win, height=4, wrap=tk.WORD, bg=T["bg_card"], fg=T["fg_primary"],
                                                  insertbackground=T["fg_primary"], relief=tk.FLAT, font=app.f["body"])
        note.insert("1.0", p.get("note") or "")
        note.pack(fill=tk.X, padx=12, pady=6)
        btns = tk.Frame(win, bg=T["bg_panel"])
        btns.pack(fill=tk.X, padx=12, pady=(0, 10))
        app._tool(btns, "Go there", self.go).pack(side=tk.LEFT)
        app._tool(btns, "Move to the playhead", self.move_here).pack(side=tk.LEFT, padx=4)
        app._tool(btns, "Save image as…", self.save_as).pack(side=tk.LEFT)
        app._tool(btns, "Remove", self.delete).pack(side=tk.LEFT, padx=4)
        app._tool(btns, "Close", lambda: self.save(close=True), primary=True).pack(side=tk.RIGHT)
        win.protocol("WM_DELETE_WINDOW", lambda: self.save(close=True))
        self.update(show=self.show, save=self.save, go=self.go, move_here=self.move_here, save_as=self.save_as,
                    delete=self.delete, code=self.code, uncode=self.uncode, code_menu=self.code_menu,
                    fill_codes=self.fill_codes)
        self.show()
        self.fill_codes()

    def _q(self) -> Optional[Dict]:
        return piclib.get(self.doc, self.pid)

    def show(self):
        app, doc, q = self.app, self.doc, self._q()
        if q is None:
            return
        sec = app._section_name_at(q["start"]) if q.get("start") is not None else ""
        self.info.configure(text=" · ".join(x for x in (piclib.when(q), sec,
                                                        piclib.source_label(doc, q, app.video.main_video_label())) if x))
        data = piclib.image_bytes(doc, q, VIEW_W, VIEW_H, fmt="ppm")
        if data:
            self["img"] = tk.PhotoImage(data=data, format="ppm")
            self.pic.configure(image=self["img"], text="")
        else:
            self.pic.configure(image="", text="No image: the video or photo was not found here.")

    # ----- its codes: a chip each (× takes it off), + Code ▾ -----
    def fill_codes(self):
        app, row, T = self.app, self.codes_row, THEME
        for c in row.winfo_children():
            c.destroy()
        app._label(row, "Codes", font="small").pack(side=tk.LEFT, padx=(0, 6))
        cb = app.code_mode.codebook()
        self["code_chips"] = []
        for c in piclib.codes_of(self.doc, self.pid):
            code = (cb.get(c["code"]) if cb else None) or {}
            chip = tk.Frame(row, bg=T["bg_card"], highlightthickness=1, highlightbackground=code.get("color", T["border"]))
            chip.pack(side=tk.LEFT, padx=(0, 4))
            tk.Label(chip, text=code.get("name", "?"), font=app.f["small"], bg=T["bg_card"],
                     fg=code.get("color", T["fg_dim"]), padx=6).pack(side=tk.LEFT)
            x = tk.Label(chip, text="×", font=app.f["small"], bg=T["bg_card"], fg=T["fg_dim"], cursor="hand2", padx=3)
            x.pack(side=tk.LEFT)
            x.bind("<Button-1>", lambda e, k=c["code"]: self.uncode(k))
            self["code_chips"].append(c["code"])
        if self._q().get("start") is None:
            app._label(row, "(place it on the timeline to code it)", font="small", fg=T["fg_dim"]).pack(side=tk.LEFT)
            return
        if cb is None:
            app._label(row, "(codes come from the project's codebook: open the transcript in a project)",
                       font="small", fg=T["fg_dim"]).pack(side=tk.LEFT)
            return
        add = app._tool(row, "+ Code ▾", lambda: None)
        add.configure(command=lambda b=add: self.code_menu(b))
        add.pack(side=tk.LEFT)

    def code_menu(self, btn=None):
        app = self.app
        items = [(name, lambda k=cid: self.code(k)) for cid, name in app.code_mode.code_choices()]
        items += [("-",), ("New code…", lambda: self.code(app.code_mode.new_code()))]
        menu = app._make_menu(items)
        if btn is not None:
            menu.popup_below(btn)
        return menu

    def code(self, cid: Optional[str]):
        app, doc, pid = self.app, self.doc, self.pid
        cb = app.code_mode.codebook()
        if not cid or cb is None or cb.get(cid) is None:
            return None
        before = len(piclib.codes_of(doc, pid))
        kid = piclib.code_picture(doc, pid, cid)
        if kid and len(piclib.codes_of(doc, pid)) > before:
            q = self._q()
            app.code_mode.commit(f"Coded the picture {q.get('title') or piclib.when(q)}: “{cb.get(cid)['name']}”")
            app.code_mode.count(cid, +1)
            app.code_mode.use_recent(cid)
            app._after_picture_codes()
        self.fill_codes()
        return kid

    def uncode(self, cid: str):
        app = self.app
        if piclib.uncode_picture(self.doc, self.pid, cid):
            cb = app.code_mode.codebook()
            app.code_mode.commit(f"Removed the code “{(cb.get(cid) or {}).get('name', cid) if cb else cid}” from the picture")
            app.code_mode.count(cid, -1)
            app._after_picture_codes()
        self.fill_codes()

    # ----- the buttons -----
    def save(self, close: bool = False):
        app, doc, q = self.app, self.doc, self._q()
        if q is not None and app.active_doc is doc:
            title, text = self["title"].get().strip(), self.note.get("1.0", "end-1c").strip()
            if title != (q.get("title") or "") or text != (q.get("note") or ""):
                piclib.update(doc, self.pid, title=title, note=text)
                app._commit(f"Edited the picture at {piclib.when(q)}.")
                app.timeline.redraw_soon()
        if close:
            self.win.destroy()

    def go(self):
        q = self._q()
        if q and q.get("start") is not None:
            self.app.timeline.jump(q["start"])
            if q.get("kind") == "frame":
                self.app.video.select_video(q.get("video"))

    def move_here(self):
        app, q = self.app, self._q()
        stretch = app._marked_stretch()
        start, end = stretch if stretch else (app._current_pos(), None)
        if q.get("kind") == "frame" and end is None and q.get("end") is not None and q.get("start") is not None:
            end = start + (q["end"] - q["start"])  # (a stretch keeps its length)
        piclib.update(self.doc, self.pid, start=start, end=end if end is not None else start)
        if app._commit(f"Moved the picture {q.get('title') or ''} to {piclib.when(self._q())}.") is not None:
            app.timeline.redraw_soon()
            self.show()

    def save_as(self):
        app, doc, q = self.app, self.doc, self._q()
        data = piclib.image_bytes(doc, q, fmt="jpeg")
        if not data:
            return None
        name = f"{piclib.when(q).replace(':', '-').replace(' ', '')} {q.get('title') or doc.base_name}".strip()
        path = app._ask_save_file("Save the picture", str(doc.out_dir), f"{name}.jpg", ".jpg", [("JPEG", "*.jpg")],
                                  parent=self.win)
        if path:
            Path(path).write_bytes(data)
            app.lbl_status.config(text=f"Saved {Path(path).name} (full size).")
        return path

    def delete(self):
        app, q = self.app, self._q()
        piclib.remove(self.doc, self.pid)
        if app._commit(f"Removed the picture at {piclib.when(q)} (the photo file is not deleted).") is not None:
            app.timeline.redraw_soon()
        self.win.destroy()

