"""Canvas drawing, playhead updates, and video frame thumbnails for the coding timeline (part of Timeline)."""
import queue
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk

from condense.core import pictures as piclib
from condense.core import videolink
from condense.core.util import short_ts
from condense.media import ff
from condense.gui.theme import THEME
from condense.gui.timeline_geom import (
    COLLAPSED_H, FRAMES_H, LABEL_W, LANE_H, OVERVIEW_H, PICTURES_H, RULER_H, SECTIONS_H, SPEAKERS_H, THUMB_W_MAX,
    VIDEO_LANE_H,
)


class TimelineDrawPart:
    """Canvas rendering and asynchronous frame-strip thumbnails for Timeline."""

    # ================================================================== drawing
    def draw(self, request_frames: bool = False):
        cv = self.__dict__.get("canvas")
        if cv is None or self.__dict__.get("state") is None:
            return None
        cv.delete("all")
        items = self.items()
        self.state["frame_slots"] = {}  # t -> the placeholder drawn for its frame (a frame that arrives replaces only that)
        self.state["frame_want"] = [it[3] for it in items if it[0] == "frame"]
        rows = self.state.get("rows") or self._rows(0)
        height = rows["bottom"][1]
        try:
            if int(cv.cget("height")) != height:
                cv.configure(height=height)
        except tk.TclError:
            pass
        self._draw_items(cv, items, rows, height)
        self._draw_labels(cv, rows)
        T, f = THEME, self.app.f
        drag = self.state.get("drag") or {}
        if drag.get("mode") == "edge" and drag.get("t") is not None:
            x = self.x(drag["t"])
            cv.create_line(x, RULER_H, x, height, fill=T["fg_primary"], width=2)
        self.state["playhead"] = cv.create_line(0, 0, 0, height, fill="#f87171", width=2)
        self.state["hover_item"] = cv.create_text(0, RULER_H + 2, text="", anchor="nw", fill=T["fg_primary"], font=f["mono_small"])
        self.playhead()
        if height != self.state.get("fit_h"):  # more or fewer lanes: the timeline's height follows (a dragged one stays)
            self.state["fit_h"] = height
            self.app.after_idle(lambda h=height: self.fit_height(h))
        mode = self.state.get("lane_mode")
        self._lbl_hint.config(text="" if mode == "chosen" or not self.state.get("lanes") else "Lanes: codes used here")
        if request_frames:
            self._request_frames()
        self._draw_overview()
        return items

    def _draw_items(self, cv, items: List[Tuple], rows: Dict, height: int):
        """Each shape of _cdt_items on the canvas, in its row (folded rows: only their colours)."""
        T, f = THEME, self.app.f
        x0p, x1p = self.plot()
        last_thumb_x = -1e9
        for it in items:
            kind = it[0]
            if kind == "episode":
                approx = len(it) > 4 and it[4]
                cv.create_rectangle(it[1], RULER_H, it[2], height, fill=self._dim(it[3], 0.10 if approx else 0.16), outline="")
                cv.create_rectangle(it[1], RULER_H, it[2], RULER_H + 2, fill=self._dim(it[3], 0.6) if approx else it[3], outline="")
            elif kind == "section":
                y0, y1 = rows["sections"]
                _k, sx0, sx1, col, name, starts_here = it
                cv.create_rectangle(sx0, y0 + 1, sx1, y0 + 5, fill=col, outline="")
                if "sections" in rows["folded"]:
                    continue  # folded: only their colours
                if starts_here and sx0 > x0p + 1:  # a faint line through every lane where it starts
                    cv.create_line(sx0, RULER_H, sx0, height, fill=self._dim("#e6e9f0", 0.28))
                label, room = name, sx1 - sx0 - 6
                while label and len(label) * 6.2 > room:
                    label = label[:-2] + "…" if len(label) > 3 else ""
                if label:
                    cv.create_text(sx0 + 3, y0 + 6, anchor="nw", text=label, fill=self._dim(col, 0.85), font=f["small"])
            elif kind == "picture":
                y0, y1 = rows["pictures"]
                _k, px0, px1, pid, stretch = it
                if stretch:
                    cv.create_rectangle(px0, y0 + 1, px1, y0 + 4, fill="#f59e0b", outline="")
                cv.create_line(px0, y0, px0, y1, fill="#f59e0b")
                if "pictures" in rows["folded"]:
                    continue
                p = piclib.get(self.app.active_doc, pid)
                img = self.app._picture_thumb(p) if p is not None else None
                if img and px0 + 2 >= last_thumb_x:  # (zoomed out, a picture over the one before shows as its line)
                    cv.create_image(px0 + 2, y0 + 5, image=img, anchor="nw")
                    last_thumb_x = px0 + 2 + int(img.width()) + 2
                elif img is None and px0 + 2 >= last_thumb_x:
                    cv.create_rectangle(px0 + 2, y0 + 5, px0 + 30, y1 - 1, fill=T["bg_text"], outline=T["border"])
                    last_thumb_x = px0 + 32
            elif kind == "videohead":
                y0, y1 = rows["videos_head"]
                cv.create_rectangle(it[1], y0 + 3, it[2], y1 - 3, outline="", fill=self._dim("#60a5fa", 0.7))
            elif kind == "video":
                y0 = rows["videos"][0] + it[1] * VIDEO_LANE_H
                cv.create_rectangle(it[2], y0 + 2, it[3], y0 + VIDEO_LANE_H - 2, outline="",
                                    fill="#60a5fa" if it[4] else self._dim("#60a5fa", 0.45))
            elif kind == "cut":
                cv.create_rectangle(it[1], RULER_H, it[2], height, fill="#000000", stipple="gray50", outline="#f59e0b")
            elif kind == "checked":
                y0, y1 = rows["checked"]
                cv.create_rectangle(it[1], y0, it[2], y1, fill=T["ok"], outline="")
            elif kind == "tick":
                cv.create_line(it[1], RULER_H - 5, it[1], height, fill=T["border"])
                cv.create_text(it[1] + 3, 2, anchor="nw", text=it[2], fill=T["fg_dim"], font=f["mono_small"])
            elif kind == "frame":
                y0, y1 = rows["frames"]
                img = self.state["thumbs"].get(it[3])
                if isinstance(img, tk.PhotoImage):
                    cv.create_image((it[1] + it[2]) / 2, (y0 + y1) / 2, image=img)
                else:
                    ph = cv.create_rectangle(it[1] + 1, y0, it[2] - 1, y1, fill=T["bg_text"], outline=T["border"])
                    self.state["frame_slots"][it[3]] = (ph, (it[1] + it[2]) / 2, (y0 + y1) / 2)
            elif kind == "speaker":
                y0, y1 = rows["speakers"]
                cv.create_rectangle(it[1], y0, it[2], y1, fill=self._dim(it[3]), outline="")
            elif kind == "lane":
                cv.create_line(0, it[1], x1p + 8, it[1], fill=T["border"])
                cv.create_text(6, (it[1] + it[2]) / 2, anchor="w", text=it[4][:18], fill=it[5], font=f["small"])
            elif kind == "bar":
                _, bx0, bx1, y0, y1, col, bkind, _kid, sel = it
                if bkind == "time":
                    cv.create_rectangle(bx0, y0, bx1, y1, fill=self._dim(col, 0.45), outline=T["fg_primary"] if sel else col, width=2 if sel else 1)
                else:
                    cv.create_rectangle(bx0, y0 + 2, bx1, y1 - 2, fill=col, outline=T["fg_primary"] if sel else col, width=2 if sel else 1)
            elif kind == "live":
                cv.create_rectangle(it[1], it[3], it[2], it[4], fill=self._dim(it[5], 0.45), outline=it[5], dash=(3, 2))
            elif kind == "mark":
                cv.create_rectangle(it[1], RULER_H, it[2], height - 1, outline=T["fg_primary"], dash=(4, 2), width=1)
            elif kind == "in":
                cv.create_line(it[1], RULER_H, it[1], height, fill=T["fg_primary"], dash=(4, 2))

    def _draw_labels(self, cv, rows: Dict):
        """The rows' names on the left (▸ folded, ▾ open), the videos' names, and a hint while no code has a lane."""
        T, f = THEME, self.app.f
        lanes_y = rows["lanes"]
        if not self.state.get("lanes"):
            cv.create_text(LABEL_W + 6, (lanes_y[0] + lanes_y[1]) / 2, anchor="w", fill=T["fg_dim"], font=f["small"],
                           text="Drag here to mark a range, then press ↩ or 1–9 to code it")
        cv.create_text(6, 2, anchor="nw", text="", fill=T["fg_dim"])
        fold = lambda key: "▸ " if key in rows["folded"] else "▾ "
        if "frames" in rows:
            cv.create_text(6, (rows["frames"][0] + rows["frames"][1]) / 2, anchor="w", text=fold("frames") + "Video",
                           fill=T["fg_dim"], font=f["small"])
        cv.create_text(6, (rows["speakers"][0] + rows["speakers"][1]) / 2, anchor="w", text="Speakers", fill=T["fg_dim"], font=f["small"])
        if "sections" in rows:
            cv.create_text(6, (rows["sections"][0] + rows["sections"][1]) / 2, anchor="w", text=fold("sections") + "Sections",
                           fill=T["fg_dim"], font=f["small"])
        if "codes_head" in rows:
            cv.create_text(6, (rows["codes_head"][0] + rows["codes_head"][1]) / 2, anchor="w",
                           text=fold("codes") + f"Codes ({len(self.state.get('lanes') or [])})", fill=T["fg_dim"], font=f["small"])
        if "pictures" in rows:
            cv.create_text(6, (rows["pictures"][0] + rows["pictures"][1]) / 2, anchor="w",
                           text=fold("pictures") + f"Pictures ({self.state.get('n_pictures', 0)})", fill=T["fg_dim"], font=f["small"])
        if "videos_head" in rows:
            nv = len(self.state.get("video_lanes") or [])
            cv.create_text(6, (rows["videos_head"][0] + rows["videos_head"][1]) / 2, anchor="w",
                           text=fold("videos") + f"Videos ({nv})", fill=T["fg_dim"], font=f["small"])
        for k, (_vid, label, _spans, on) in enumerate(self.state.get("video_lanes") if "videos" in rows else []):
            y0 = rows["videos"][0] + k * VIDEO_LANE_H
            cv.create_text(6, y0 + VIDEO_LANE_H / 2, anchor="w", text=("▶ " if on else "   ") + label[:16],
                           fill=T["fg_primary"] if on else T["fg_dim"], font=f["small"])

    def keep(self) -> int:
        """Height the Transcript tab keeps above the timeline: toolbars, player and a few lines of text — in Edit mode
        also the segment editor. On a short screen the timeline gets the rest (at least 110 px: ruler, frames, speakers)."""
        return 500 if self.app.__dict__.get("tx_mode", "edit") == "edit" else 300

    def fit_height(self, height: int):
        """Make room for every lane: the line between the tab and the timeline moves up (to half the tab at most, and
        never so far that the tab's text loses its room — Edit mode needs more, for the segment editor)."""
        area, frame = self.app.__dict__.get("right_area"), self.app.__dict__.get("tl_frame")
        if area is None or frame is None or not self.app.__dict__.get("tl_shown"):
            return None
        try:
            area_h = int(area.winfo_height())
            if area_h < 200:
                return None
            bar_h = int(self._bar.winfo_reqheight())
            # the tab keeps room for its toolbars and the text — in Edit mode also the segment editor
            want = max(110, min(height + bar_h + 16, area_h // 2, area_h - self.keep()))  # 110: ruler, frames, speakers
            have = int(frame.winfo_height())
            if want > have or want < have - 40:
                area.sash_place(0, 0, max(300, area_h - want))
                return want
        except Exception:
            return None
        return None

    def playhead(self, pos: Optional[float] = None):
        cv, ph = self.__dict__.get("canvas"), (self.__dict__.get("state") or {}).get("playhead")
        if cv is None or ph is None or self.__dict__.get("scrub_target") is not None:
            return  # (being dragged: the playhead is under the mouse)
        pos = self.app._current_pos() if pos is None else pos
        a, b = self.view()
        x = self.x(pos) if a <= pos <= b else -10
        h = (self.state.get("rows") or {}).get("bottom", (0, 60))[1]
        cv.coords(ph, x, 0, x, h)
        oph = self.state.get("ov_playhead")
        if oph and self.state.get("overview_shown"):
            item, x0, x1, dur = oph
            ox = x0 + (x1 - x0) * max(0.0, min(dur, pos)) / max(dur, 1e-6)
            try:
                self.overview.coords(item, ox, 0, ox, OVERVIEW_H)
            except tk.TclError:  # noqa: BLE001
                pass

    def tick(self, pos: float):
        """While playing: the playhead, a zoomed view that follows it, running codings, the loop."""
        if self.__dict__.get("state") is None or not self.app._tl_visible():
            return
        if not self.app.__dict__.get("playing"):
            self.playhead(pos)
            return
        loop = self.state.get("loop")
        if loop and pos >= loop[1] - 0.05:
            self.app._player_start(loop[0])
            return
        a, b = self.view()
        if self.state.get("view") and not (a <= pos <= b) and not self.state.get("drag"):
            span = b - a
            self.set_view(pos - span * 0.1, pos + span * 0.9)  # page along with the playback
            return
        if self.state.get("live"):
            self.draw()
        else:
            self.playhead(pos)

    def _resized(self, event):
        """A new size: drawn again once the resize rests (a 2-hour session is thousands of shapes; not for every
        pixel of a drag). The first time at once."""
        size = (int(event.width), int(event.height))
        last = self.__dict__.get("_size")
        if size == last:
            return
        self._size = size
        job = self.__dict__.get("_resize_job")
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass

        def settle():
            self._resize_job = None
            self.draw(request_frames=True)
        self._resize_job = self.app.after(160 if last else 1, settle)

    # ================================================================== frames
    def _request_frames(self):
        """Small frames for the visible part, grabbed one by one in the background (a quick seek each)."""
        if self.__dict__.get("state") is None or not self._has_video():
            return []
        want = [it[3] for it in self.items() if it[0] == "frame"]
        missing = [t for t in want if t not in self.state["thumbs"]]
        self.state["thumb_gen"] += 1
        gen = self.state["thumb_gen"]
        if not missing or not ff.available():
            return missing
        media = self.app.video.media()
        mapped = [(t, videolink.to_video_time(self.app.video.pieces(), t)[0]) for t in missing]  # (the main video's pictures)
        q = self.state["thumb_q"]

        def work():
            for t, vt in mapped:
                if self.state.get("thumb_gen") != gen:
                    return
                data = None
                if vt is not None:
                    data = ff.frame(media, vt, ff.height(FRAMES_H), "ppm", timeout=20)
                q.put((gen, t, data))

        self.app._background(work, what="The timeline’s video frames")
        self.app.after(150, self._frames_drain)
        return missing

    def _frames_drain(self):
        got = False
        try:
            while True:
                gen, t, data = self.state["thumb_q"].get_nowait()
                if data:
                    try:
                        self.state["thumbs"][t] = tk.PhotoImage(data=data, format="ppm")
                        got = True
                    except Exception:
                        self.state["thumbs"][t] = None
                else:
                    self.state["thumbs"][t] = None
        except queue.Empty:
            pass
        thumbs = self.state["thumbs"]
        while len(thumbs) > 240:  # oldest first
            thumbs.pop(next(iter(thumbs)))
        if got:
            # only the frames that arrived are drawn, where their placeholder was (the whole timeline — thousands
            # of shapes and the codings worked out again — was drawn for every one of them)
            cv = self.__dict__.get("canvas")
            slots = self.state.get("frame_slots") or {}
            for t in [t for t in slots if isinstance(thumbs.get(t), tk.PhotoImage)]:
                ph, x, y = slots.pop(t)
                try:
                    img = cv.create_image(x, y, image=thumbs[t])
                    cv.tag_raise(img, ph)  # where the placeholder was in the drawing order (the playhead stays above)
                    cv.delete(ph)
                except tk.TclError:
                    pass
        want = self.state.get("frame_want") or []
        if any(t not in thumbs for t in want):
            self.app.after(200, self._frames_drain)

