"""Pictures on the timeline (see core/pictures.py): a frame of the shown video at the playhead (or over the stretch
marked on the coding timeline), photos placed by hand, a window for each picture (its title and note), the coding
timeline's Pictures lane, and the export as a Word document with the images.
"""
from typing import Sequence

from condense.core import pictures as piclib
from condense.gui._common import *  # noqa: F401,F403

PHOTO_FILETYPES = [("Photos", " ".join(f"*{e} *{e.upper()}" for e in piclib.PHOTO_TYPES)), ("All Files", "*.*")]
THUMB_H = 30
VIEW_W, VIEW_H = 900, 600


class PicturesMixin:
    # ----- adding -----
    def _marked_stretch(self) -> Optional[Tuple[float, float]]:
        cdt = self.__dict__.get("cdt") or {}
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
        v = self._selected_video()
        probe = {"kind": "frame", "start": start, "video": v["id"] if v else None}
        if piclib.frame_source(doc, probe)[0] is None:
            self.lbl_status.config(text=f"{v['label'] if v else 'The video'} has no picture for {short_ts(start)[:-2]}.")
            return None
        pid = piclib.add_frame(doc, start, end, video=probe["video"], title=title)
        where = piclib.when(piclib.get(doc, pid))
        if self._commit(f"Picture at {where} ({piclib.source_label(doc, piclib.get(doc, pid), self._main_video_label())}).") is None:
            return None
        self.lbl_status.config(text=f"Picture at {where} — on the timeline's Pictures lane; click it for its title and note.")
        self._timeline_redraw()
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
        win = tk.Toplevel(self)
        self._tie(win)
        win.title("Photos to place — " + doc.base_name)
        win.configure(bg=THEME["bg_panel"])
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
            if same and messagebox.askyesno(
                    "Place the others too?", f"{len(same)} more photo(s) from {p.get('camera') or 'the same camera'} aren't "
                    "placed yet. Place them by their own times, relative to this one? (Its clock may be wrong, but the time "
                    "between its photos is right.)", parent=win):
                n = len(piclib.place_like(doc, p["id"], self._duration()))
                msg = f"Placed the photo {p.get('title')} at {piclib.when(p)}, and {n} more from the same camera by their times."
            if self._commit(msg) is not None:
                self.lbl_status.config(text=msg)
                self._timeline_redraw()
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
        p = piclib.get(doc, pid) if doc is not None else None
        if p is None:
            return None
        win = tk.Toplevel(self)
        self._tie(win)
        win.condense_free = True
        win.title(f"Picture — {p.get('title') or piclib.when(p)}")
        win.configure(bg=THEME["bg_panel"])
        st = {"win": win, "pid": pid, "img": None, "doc": doc}
        pic = tk.Label(win, bg="#000000", text="…", fg=THEME["fg_dim"])
        pic.pack(fill=tk.BOTH, expand=True)
        info = self._label(win, "", font="small", fg=THEME["fg_dim"])
        info.pack(fill=tk.X, padx=12, pady=(6, 2))
        st["title"] = tk.StringVar(value=p.get("title") or "")
        row = tk.Frame(win, bg=THEME["bg_panel"])
        row.pack(fill=tk.X, padx=12)
        self._label(row, "Title", font="small").pack(side=tk.LEFT)
        self._entry(row, st["title"], width=50).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
        codes_row = tk.Frame(win, bg=THEME["bg_panel"])
        codes_row.pack(fill=tk.X, padx=12, pady=(6, 0))
        st["codes_row"] = codes_row
        note = tk.Text(win, height=4, wrap=tk.WORD, bg=THEME["bg_card"], fg=THEME["fg_primary"], insertbackground=THEME["fg_primary"],
                       relief=tk.FLAT, font=self.f["body"])
        note.insert("1.0", p.get("note") or "")
        note.pack(fill=tk.X, padx=12, pady=6)
        st["note"] = note
        btns = tk.Frame(win, bg=THEME["bg_panel"])
        btns.pack(fill=tk.X, padx=12, pady=(0, 10))

        def show():
            q = piclib.get(doc, pid)
            if q is None:
                return
            sec = self._section_name_at(q["start"]) if q.get("start") is not None else ""
            info.configure(text=" · ".join(x for x in (piclib.when(q), sec, piclib.source_label(doc, q, self._main_video_label())) if x))
            data = piclib.image_bytes(doc, q, VIEW_W, VIEW_H, fmt="ppm")
            if data:
                st["img"] = tk.PhotoImage(data=data, format="ppm")
                pic.configure(image=st["img"], text="")
            else:
                pic.configure(image="", text="No image: the video or photo was not found here.")

        def fill_codes():
            for c in codes_row.winfo_children():
                c.destroy()
            self._label(codes_row, "Codes", font="small").pack(side=tk.LEFT, padx=(0, 6))
            cb = self._cd_codebook()
            st["code_chips"] = []
            for c in piclib.codes_of(doc, pid):
                code = cb.get(c["code"]) if cb else None
                chip = tk.Frame(codes_row, bg=THEME["bg_card"], highlightthickness=1,
                                highlightbackground=(code or {}).get("color", THEME["border"]))
                chip.pack(side=tk.LEFT, padx=(0, 4))
                tk.Label(chip, text=(code or {}).get("name", "?"), font=self.f["small"], bg=THEME["bg_card"],
                         fg=(code or {}).get("color", THEME["fg_dim"]), padx=6).pack(side=tk.LEFT)
                x = tk.Label(chip, text="×", font=self.f["small"], bg=THEME["bg_card"], fg=THEME["fg_dim"], cursor="hand2", padx=3)
                x.pack(side=tk.LEFT)
                x.bind("<Button-1>", lambda e, k=c["code"]: uncode(k))
                st["code_chips"].append(c["code"])
            if piclib.get(doc, pid).get("start") is None:
                self._label(codes_row, "(place it on the timeline to code it)", font="small", fg=THEME["fg_dim"]).pack(side=tk.LEFT)
                return
            if cb is None:
                self._label(codes_row, "(codes come from the project's codebook: open the transcript in a project)",
                            font="small", fg=THEME["fg_dim"]).pack(side=tk.LEFT)
                return
            add = self._tool(codes_row, "+ Code ▾", lambda: None)
            add.configure(command=lambda b=add: code_menu(b))
            add.pack(side=tk.LEFT)

        def code_menu(btn=None):
            items = [(name, lambda k=cid: code(k)) for cid, name in self._cd_code_choices()]
            items += [("-",), ("New code…", lambda: code(self._cd_new_code()))]
            menu = self._make_menu(items)
            if btn is not None:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            return menu

        def code(cid: Optional[str]):
            cb = self._cd_codebook()
            if not cid or cb is None or cb.get(cid) is None:
                return None
            before = len(piclib.codes_of(doc, pid))
            kid = piclib.code_picture(doc, pid, cid)
            if kid and len(piclib.codes_of(doc, pid)) > before:
                q = piclib.get(doc, pid)
                self._cd_commit(f"Coded the picture {q.get('title') or piclib.when(q)}: “{cb.get(cid)['name']}”")
                self._cd_count(cid, +1)
                self._cd_use_recent(cid)
                self._after_picture_codes()
            fill_codes()
            return kid

        def uncode(cid: str):
            if piclib.uncode_picture(doc, pid, cid):
                cb = self._cd_codebook()
                self._cd_commit(f"Removed the code “{(cb.get(cid) or {}).get('name', cid) if cb else cid}” from the picture")
                self._cd_count(cid, -1)
                self._after_picture_codes()
            fill_codes()

        def save(close: bool = False):
            q = piclib.get(doc, pid)
            if q is None or self.active_doc is not doc:
                if close:
                    win.destroy()
                return
            title, text = st["title"].get().strip(), note.get("1.0", "end-1c").strip()
            if title != (q.get("title") or "") or text != (q.get("note") or ""):
                piclib.update(doc, pid, title=title, note=text)
                self._commit(f"Edited the picture at {piclib.when(q)}.")
                self._timeline_redraw()
            if close:
                win.destroy()

        def go():
            q = piclib.get(doc, pid)
            if q and q.get("start") is not None:
                self._cdt_jump(q["start"])
                v = q.get("video")
                if q.get("kind") == "frame":
                    self._select_video(v)

        def move_here():
            q = piclib.get(doc, pid)
            stretch = self._marked_stretch()
            start, end = stretch if stretch else (self._current_pos(), None)
            if q.get("kind") == "frame" and end is None and q.get("end") is not None and q.get("start") is not None:
                end = start + (q["end"] - q["start"])  # (a stretch keeps its length)
            piclib.update(doc, pid, start=start, end=end if end is not None else start)
            if self._commit(f"Moved the picture {q.get('title') or ''} to {piclib.when(piclib.get(doc, pid))}.") is not None:
                self._timeline_redraw()
                show()

        def save_as():
            q = piclib.get(doc, pid)
            data = piclib.image_bytes(doc, q, fmt="jpeg")
            if not data:
                return None
            name = f"{piclib.when(q).replace(':', '-').replace(' ', '')} {q.get('title') or doc.base_name}".strip()
            path = filedialog.asksaveasfilename(parent=win, title="Save the picture", initialfile=f"{name}.jpg",
                                                defaultextension=".jpg", filetypes=[("JPEG", "*.jpg")])
            if path:
                Path(path).write_bytes(data)
                self.lbl_status.config(text=f"Saved {Path(path).name} (full size).")
            return path

        def delete():
            q = piclib.get(doc, pid)
            piclib.remove(doc, pid)
            if self._commit(f"Removed the picture at {piclib.when(q)} (the photo file is not deleted).") is not None:
                self._timeline_redraw()
            win.destroy()

        self._tool(btns, "Go there", go).pack(side=tk.LEFT)
        self._tool(btns, "Move to the playhead", move_here).pack(side=tk.LEFT, padx=4)
        self._tool(btns, "Save image as…", save_as).pack(side=tk.LEFT)
        self._tool(btns, "Remove", delete).pack(side=tk.LEFT, padx=4)
        self._tool(btns, "Close", lambda: save(close=True), primary=True).pack(side=tk.RIGHT)
        win.protocol("WM_DELETE_WINDOW", lambda: save(close=True))
        st.update(show=show, save=save, go=go, move_here=move_here, save_as=save_as, delete=delete, code=code, uncode=uncode,
                  code_menu=code_menu, fill_codes=fill_codes)
        show()
        fill_codes()
        self._picture_win = st
        return st

    def _after_picture_codes(self):
        """A picture's codes changed: the Code mode's list and text, the codebook's counts, the timeline."""
        doc = self.active_doc
        try:
            if self._cd_visible():
                self._cd_render(doc)
            self._cd_fill_codebook()
        except Exception:  # noqa: BLE001
            pass
        self._timeline_redraw()

    def _section_name_at(self, t: float) -> str:
        try:
            s = next((x for x in self._cdt_sections() if x["start"] <= t < x["end"]), None)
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
        q = self.__dict__.setdefault("_pic_thumb_q", queue.Queue())

        def work():
            for pid, (sig, p) in jobs:
                q.put((pid, sig, piclib.image_bytes(doc, p, max_h=THUMB_H, max_w=THUMB_H * 2, fmt="ppm") if doc else None))
            q.put(None)
        threading.Thread(target=work, daemon=True).start()
        self.after(120, self._pic_thumb_poll)

    def _pic_thumb_poll(self):
        q = self.__dict__.get("_pic_thumb_q")
        done = False
        try:
            while True:
                item = q.get_nowait()
                if item is None:
                    done = True
                    break
                pid, sig, data = item
                self.__dict__.get("_pic_thumb_want", {}).pop(pid, None)
                img = None
                if data:
                    try:
                        img = tk.PhotoImage(data=data, format="ppm")
                    except Exception:  # noqa: BLE001
                        img = None
                self._pic_thumbs[pid] = (sig, img if img is not None else False)
        except queue.Empty:
            pass
        if done:
            self._pic_thumb_busy = False
            self._timeline_redraw()
            if self.__dict__.get("_pic_thumb_want"):
                self._pic_thumb_work()
        else:
            self.after(120, self._pic_thumb_poll)

    # ----- export -----
    def _pictures_export_dialog(self, target: Optional[str] = None, wait: bool = False):
        doc = self.active_doc
        if doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        n = len(piclib.placed(doc))
        if not n:
            messagebox.showinfo("Pictures", "This transcript has no pictures on its timeline yet.\n\nAdd one with Picture "
                                "(under the video) or Playback ▾ ▸ Add photos…", parent=self)
            return None
        if target is None:
            target = filedialog.asksaveasfilename(parent=self, title="Pictures of the session (Word)",
                                                  initialdir=str(doc.out_dir), initialfile=f"{doc.base_name}_pictures.docx",
                                                  defaultextension=".docx", filetypes=[("Word", "*.docx")])
            if not target:
                return None
        target = Path(target)
        images = target.with_name(target.stem + "_images")
        out: Dict = {}
        stop = threading.Event()
        cb = self._cd_codebook()
        names = {c["id"]: c["name"] for _d, c in cb.ordered()} if cb else {}

        def work():
            try:
                out["res"] = piclib.export(doc, target, images, section_at=self._section_name_at,
                                           progress=lambda f: out.__setitem__("progress", f), stop=stop, code_names=names)
            except Exception as exc:  # noqa: BLE001
                out["error"] = str(exc) or type(exc).__name__

        def finish():
            if "error" in out:
                messagebox.showerror("Pictures", f"Could not write {target.name}:\n\n{out['error']}", parent=self)
                return
            r = out["res"]
            self.lbl_status.config(text=f"Wrote {target.name} with {r['pictures']} picture(s), and the images in "
                                        f"{images.name}" + (f" ({r['missing']} not found)" if r["missing"] else "") + ".")
            self._append_log(f"Pictures of {doc.base_name}: {target} and {images}", "SUCCESS")

        self.lbl_status.config(text=f"Writing {n} picture(s) to {target.name}…")
        if wait:
            work()
            finish()
            return out.get("res")

        def poll():
            if "res" in out or "error" in out:
                finish()
                return
            f = out.get("progress")
            if f:
                self.lbl_status.config(text=f"Writing the pictures to {target.name}… {f:.0%}")
            self.after(200, poll)
        threading.Thread(target=work, daemon=True).start()
        self.after(200, poll)
        return None
