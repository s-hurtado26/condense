"""Pure, testable geometry and layout calculations for the coding timeline (part of Timeline)."""
import bisect
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from condense.core import coding as cod
from condense.core import pictures as piclib
from condense.core import videolink
from condense.core.log import logged
from condense.core.util import short_ts
from condense.gui.theme import SPEAKER_COLORS, THEME

LABEL_W = 128         # the lane names
RULER_H = 18
SECTIONS_H = 19       # the workshop sections: a thin band under the ruler, with their names
OVERVIEW_H = 12       # the whole session above the timeline (its sections, and the part shown)
FRAMES_H = 40
SPEAKERS_H = 12
LANE_H = 17
VIDEO_LANE_H = 11     # a session's videos (when it has more than one): where each has a picture
THUMB_W_MAX = 60      # a picture's thumbnail on the timeline: at most this wide
COLLAPSED_H = 12      # a row folded away by clicking its name: a thin strip (its colours, no names or pictures)
FOLDABLE = ("sections", "frames", "videos", "pictures", "codes")
PICTURES_H = 36       # photos and video frames placed on the timeline (see core/pictures.py)
MAX_LANES = 14
MIN_SPAN = 4.0        # seconds: the closest zoom
EDGE_PX = 5           # how near a bar's edge grabs it
FRAME_STEP = 0.04     # one frame at 25 fps
TICK_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200)


def tick_step(span: float, plot_w: float, min_px: float = 90.0) -> int:
    """Seconds between ruler ticks, so that they are at least min_px apart."""
    for step in TICK_STEPS:
        if step / max(span, 1e-6) * plot_w >= min_px:
            return step
    return TICK_STEPS[-1]


def tick_label(t: float, step: int) -> str:
    t = int(round(t))
    h, m, s = t // 3600, t // 60 % 60, t % 60
    if step >= 60:
        return f"{h}:{m:02d}" if h else f"0:{m:02d}"
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"



class TimelineGeomPart:
    """Layout, hit-testing geometry, and visible row/bar calculations for Timeline."""

    # ================================================================== geometry (pure: testable)
    def plot(self) -> Tuple[int, int]:
        w = max(LABEL_W + 60, int(self.canvas.winfo_width()))
        return LABEL_W, w - 8

    def x(self, t: float) -> float:
        a, b = self.view()
        x0, x1 = self.plot()
        return x0 + (t - a) / max(b - a, 1e-6) * (x1 - x0)

    def _xfun(self):
        """_cdt_x for many shapes at once: the view and the width looked up once."""
        a, b = self.view()
        x0, x1 = self.plot()
        k = (x1 - x0) / max(b - a, 1e-6)
        return lambda t: x0 + (t - a) * k

    def t(self, x: float) -> float:
        a, b = self.view()
        x0, x1 = self.plot()
        return a + max(0.0, min(1.0, (x - x0) / max(x1 - x0, 1))) * (b - a)

    def _has_video(self) -> bool:
        try:
            return self.app.video.media() is not None
        except Exception:
            return False

    def shown_codes(self) -> List[str]:
        """The codes chosen for the timeline in this project (right-click a code ▸ Show on timeline)."""
        project, cb = self.app.code_mode.project(), self.app.code_mode.codebook()
        if project is None or cb is None:
            return []
        ids = (self.app.settings.get("timeline_codes") or {}).get(str(project)) or []
        return [c["id"] for _d, c in cb.ordered() if c["id"] in ids]

    def set_shown(self, code_id: str, shown: bool):
        project = self.app.code_mode.project()
        if project is None or not code_id:
            return None
        allv = self.app.settings.setdefault("timeline_codes", {})
        ids = [i for i in allv.get(str(project)) or [] if i != code_id]
        if shown:
            ids.append(code_id)
        allv[str(project)] = ids
        self.app._save_settings()
        self.app.code_mode.fill_codebook()
        self.draw()
        return ids

    def lane_codes(self, resolved: List[Dict]) -> List[str]:
        """One lane per code shown on the timeline; while none are chosen, the codes used in view (codebook order)."""
        cb = self.app.code_mode.codebook()
        if cb is None:
            return []
        comments = [cod.COMMENT] if any(r["code"] == cod.COMMENT for r in resolved) else []  # always, while there are any
        shown = [c for c in self.shown_codes() if c != cod.COMMENT]
        if shown:
            self.state["lane_mode"] = "chosen"
            return (comments + shown)[:MAX_LANES]
        self.state["lane_mode"] = "used"
        a, b = self.view()
        used = {r["code"] for r in resolved if r["end"] >= a and r["start"] <= b and not r.get("orphan")}
        used |= set(self.state.get("live") or {})
        return (comments + [c["id"] for _d, c in cb.ordered() if c["id"] in used])[:MAX_LANES]

    def add_to_timeline_items(self) -> List[Tuple]:
        """What + Add ▾ offers, for what is selected (words), the marked range, or the playhead."""
        mark = self.mark()
        where = (f"{short_ts(mark[0])[:-2]}–{short_ts(mark[1])[:-2]}" if mark else
                 "the selection" if (self.app.code_mode.visible() and self.app.code_mode.selection_words()) or self.app.editor.selected_segments() else
                 f"the playhead ({short_ts(self.app._current_pos())[:-2]})")
        codes = [(name, lambda k=cid: self._add_code_here(k)) for cid, name in self.app.code_mode.code_choices()]
        items: List[Tuple] = [(f"Comment on {where}…", lambda: self.app._comment_dialog(target=self.app._comment_target()))]
        if codes:
            items.append(("cascade", f"Code {where} with", codes))
        items += [(f"Episode over {where}…" if mark or where == "the selection" else "Episode…", self._add_episode_here),
                  ("Picture of this moment (from the shown video)" if not mark else f"Picture over {where}",
                   self.app._picture_now),
                  ("Add photos to place on the timeline…", self.app._add_photos_dialog)]
        return items

    def code_picture_here(self, pid: str, code_id: str) -> Optional[str]:
        doc, cb = self.app.active_doc, self.app.code_mode.codebook()
        if doc is None or cb is None or cb.get(code_id) is None:
            return None
        before = len(piclib.codes_of(doc, pid))
        kid = piclib.code_picture(doc, pid, code_id)
        if kid and len(piclib.codes_of(doc, pid)) > before:
            p = piclib.get(doc, pid)
            self.app.code_mode.commit(f"Coded the picture {p.get('title') or piclib.when(p)}: “{cb.get(code_id)['name']}”")
            self.app.code_mode.count(code_id, +1)
            self.app.code_mode.use_recent(code_id)
            self.app._after_picture_codes()
        return kid

    def _uncode_picture_here(self, pid: str, code_id: str) -> bool:
        doc = self.app.active_doc
        if doc is None or not piclib.uncode_picture(doc, pid, code_id):
            return False
        self.app.code_mode.commit("Removed a code from the picture")
        self.app.code_mode.count(code_id, -1)
        self.app._after_picture_codes()
        return True

    def _move_picture_here(self, pid: str):
        doc = self.app.active_doc
        p = piclib.get(doc, pid)
        length = float(p.get("end") or p["start"]) - float(p["start"])
        t = self.app._current_pos()
        piclib.update(doc, pid, start=t, end=t + length)
        self.app.code_mode.commit(f"Moved the picture to {piclib.when(piclib.get(doc, pid))}.")
        self.app._after_picture_codes()

    def _remove_picture_here(self, pid: str):
        doc = self.app.active_doc
        p = piclib.get(doc, pid)
        piclib.remove(doc, pid)
        self.app.code_mode.commit(f"Removed the picture at {piclib.when(p)} (the photo file is not deleted).")
        self.app._after_picture_codes()

    def code_episode(self, ep_id: str, code_id: str) -> Optional[str]:
        doc = self.app.active_doc
        cb = self.app.code_mode.codebook()
        if doc is None or cb is None or cb.get(code_id) is None:
            return None
        before = len(doc.episode_codes(ep_id))
        kid = doc.code_episode(ep_id, code_id)
        if kid and len(doc.episode_codes(ep_id)) > before:
            e = doc.get_episode(ep_id)
            self.app.code_mode.commit(f"Coded the episode {e['type']} {e.get('label') or ''}: “{cb.get(code_id)['name']}”".replace("  ", " "))
            self.app.code_mode.count(code_id, +1)
            self.app.code_mode.use_recent(code_id)
            self.app._after_picture_codes()
        return kid

    def uncode_episode(self, ep_id: str, code_id: str) -> bool:
        doc = self.app.active_doc
        if doc is None or not doc.uncode_episode(ep_id, code_id):
            return False
        cb = self.app.code_mode.codebook()
        self.app.code_mode.commit(f"Removed the code “{(cb.get(code_id) or {}).get('name', code_id) if cb else code_id}” from the episode")
        self.app.code_mode.count(code_id, -1)
        self.app._after_picture_codes()
        return True

    def _add_to_timeline_menu(self, btn=None):
        menu = self.app._make_menu(self.add_to_timeline_items())
        if btn is not None:
            menu.popup_below(btn)
        return menu

    def _add_code_here(self, code_id: str):
        """Code the selected words (Code mode), else the marked range, by this code."""
        if self.app.code_mode.visible() and self.app.code_mode.selection_words():
            return self.app.code_mode.apply(code_id)
        if self.mark() is not None:
            return self.code_mark(code_id)
        self.app.lbl_status.config(text="Select the words to code, or mark a stretch on the timeline (drag on it), first.")
        return None

    def _add_episode_here(self):
        mark = self.mark()
        if mark is not None:
            return self.app._episodes_dialog(preset={"type": self.app._episode_types()[0], "label": "", "start": mark[0], "end": mark[1]})
        if self.app.editor.selected_segments():
            return self.app._mark_episode()
        return self.app._episodes_dialog()

    def _video_lanes(self, doc) -> List[Tuple]:
        """(video id or None for the main one, label, transcript stretches it has a picture for, shown now) — only when
        the transcript has more than one video."""
        extras = doc.videos()
        if not extras:
            return []
        dur = self.app._duration()
        sel = self.app.video.selected_video()
        out = []
        if doc.find_video() is not None:
            out.append((None, self.app.video.main_video_label(), videolink.covered(doc.video_pieces(), dur), sel is None))
        for v in extras:
            out.append((v["id"], v["label"], videolink.covered(v.get("pieces"), dur) if v.get("pieces") else [],
                        sel is not None and sel["id"] == v["id"]))
        return out

    def _folded(self) -> set:
        """The rows folded away (clicking a row's name folds it, or opens it again): kept between sessions."""
        return set(self.app.settings.get("timeline_folded") or [])

    def toggle_fold(self, key: str):
        folded = self._folded()
        folded ^= {key}
        self.app.settings["timeline_folded"] = sorted(folded)
        self.draw()
        if key == "frames" and key not in folded:
            with logged("Getting the timeline's frames"):
                self._request_frames()

    def _rows(self, n_lanes: int) -> Dict[str, Tuple[int, int]]:
        y = 0
        rows = {"ruler": (0, RULER_H)}
        y = RULER_H
        folded = self._folded()
        rows["folded"] = folded  # (not a row: which rows are folded)
        if self.state.get("has_sections"):
            h = COLLAPSED_H if "sections" in folded else SECTIONS_H
            rows["sections"] = (y, y + h)
            y += h
        if self._has_video():
            if "frames" in folded:
                rows["frames"] = (y + 1, y + COLLAPSED_H - 1)
                y += COLLAPSED_H
            else:
                rows["frames"] = (y + 2, y + 2 + FRAMES_H)
                y += FRAMES_H + 4
        if self.state.get("n_pictures"):
            h = COLLAPSED_H if "pictures" in folded else PICTURES_H
            rows["pictures"] = (y + 1, y + 1 + h)
            y += h + 3
        nv = len(self.state.get("video_lanes") or [])
        if nv:
            rows["videos_head"] = (y, y + COLLAPSED_H)
            y += COLLAPSED_H
            if "videos" not in folded:
                rows["videos"] = (y, y + nv * VIDEO_LANE_H)
                y += nv * VIDEO_LANE_H + 3
        rows["speakers"] = (y + 1, y + 1 + SPEAKERS_H)
        rows["checked"] = (y + SPEAKERS_H + 2, y + SPEAKERS_H + 5)
        y += SPEAKERS_H + 8
        if n_lanes:
            rows["codes_head"] = (y, y + COLLAPSED_H)
            y += COLLAPSED_H
            if "codes" in folded:  # all the codes' bars in the group's one line
                rows["lanes"] = rows["codes_head"]
                rows["bottom"] = (0, y + 4)
                return rows
        rows["lanes"] = (y, y + max(1, n_lanes) * LANE_H)
        rows["bottom"] = (0, y + max(1, n_lanes) * LANE_H + 4)
        return rows

    def items(self) -> List[Tuple]:
        """Everything to draw, as plain shapes (the tests check these):
        ('episode', x0, x1, colour) · ('tick', x, label) · ('speaker', x0, x1, colour) · ('lane', y0, y1, code, name, colour)
        · ('bar', x0, x1, y0, y1, colour, kind, coding_id, selected) · ('live', x0, x1, y0, y1, colour) · ('mark', x0, x1)
        · ('in', x) · ('frame', x0, x1, t)."""
        doc = self.app.active_doc
        if doc is None:
            self.state["hits"], self.state["lanes"] = [], []
            return []
        if self.state.get("path") != str(doc.path):  # another transcript: as you left it (zoom), nothing marked
            saved = (self.app.settings.get("timeline_views") or {}).get(str(doc.path)) or [None, None]
            self.state.update(view=tuple(saved[0]) if saved[0] else None, zoom=saved[1] if saved[0] else "whole",
                            live={}, loop=None, thumbs={}, path=str(doc.path))
            self.state["in"] = self.state["out"] = None
            self._show_mark()
        a, b = self.view()
        x0p, x1p = self.plot()
        X = self._xfun()
        cb = self.app.code_mode.codebook()
        cd = self.app.code_mode.__dict__.get("state") or {}
        if cd.get("doc") is doc and self.app.code_mode.visible() and cd.get("resolved") is not None:
            resolved = cd["resolved"]           # the Coding tab has just worked them out
        else:
            resolved = cod.resolve(doc)         # e.g. after editing in the Transcript tab: where they are now
        lanes = self.lane_codes(resolved)
        self.state["lanes"] = lanes
        secs = self.sections()
        self.state["has_sections"] = bool(secs)
        self.state["video_lanes"] = self._video_lanes(doc)
        pics = piclib.placed(doc)
        self.state["n_pictures"] = len(pics)
        rows = self._rows(len(lanes))
        self.state["rows"] = rows
        view = (a, b, x0p, x1p, X)
        items: List[Tuple] = []
        self._band_items(items, doc, view, secs, pics, rows)
        self._ruler_items(items, view, rows)
        items += self._speaker_items(doc, view)
        # (words Whisper was unsure of are no longer ticked here: in most sessions that was every sentence, and the
        # ticks hid the speakers. The transcript still marks them, and ◀ ▶ (← →) in the review bar go through them.)
        self.state["hits"] = self._code_items(items, view, resolved, lanes, cb, rows)
        mark = self.mark()
        if mark:
            items.append(("mark", max(x0p, X(mark[0])), min(x1p, X(mark[1]))))
        elif self.state.get("in") is not None:
            items.append(("in", X(self.state["in"])))
        return items

    def _band_items(self, items: List[Tuple], doc, view, secs, pics, rows):
        """Episodes, workshop sections, pictures, where each video has a picture, and the cut parts (their hit areas
        kept for clicks)."""
        a, b, x0p, x1p, X = view
        for ep in doc.episodes:
            if ep["end"] >= a and ep["start"] <= b:
                items.append(("episode", max(x0p, X(ep["start"])), min(x1p, max(X(ep["start"]) + 2, X(ep["end"]))),
                              self.app._episode_color(ep["type"]), bool(ep.get("approx"))))
        sec_hits = []
        for s in secs:                          # workshop sections: a band under the ruler, a line where each starts
            if s["end"] >= a and s["start"] <= b:
                sx0, sx1 = max(x0p, X(s["start"])), min(x1p, max(X(s["start"]) + 2, X(s["end"])))
                items.append(("section", sx0, sx1, s["color"], s["name"], s["start"] >= a))
                sec_hits.append((sx0, sx1, s))
        self.state["section_hits"] = sec_hits
        pic_hits = []
        for p in pics:                          # photos and frames placed on the timeline
            s0, s1 = p["start"], p.get("end") or p["start"]
            if s1 >= a and s0 <= b:
                px0, px1 = max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))
                items.append(("picture", px0, px1, p["id"], s1 - s0 >= 1.0))
                pic_hits.append((px0 - 3, px1 + (THUMB_W_MAX if "pictures" not in rows["folded"] else 3), p["id"]))
        self.state["picture_hits"] = pic_hits
        for k, (vid, _label, spans, on) in enumerate(self.state["video_lanes"]):  # where each video has a picture
            for s0, s1 in spans:
                if s1 >= a and s0 <= b:
                    if "videos" in rows:
                        items.append(("video", k, max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1))), on))
                    elif on:  # folded: only the shown one, in the group's line
                        items.append(("videohead", max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))))
        for s0, s1 in doc.cuts:                 # cut parts: hatched over everything
            if s1 >= a and s0 <= b:
                items.append(("cut", max(x0p, X(s0)), min(x1p, max(X(s0) + 2, X(s1)))))

    def _ruler_items(self, items: List[Tuple], view, rows):
        """The ruler's ticks, and the row of video frames under it."""
        a, b, x0p, x1p, X = view
        step = tick_step(b - a, x1p - x0p)
        t = (int(a) // step) * step
        while t <= b:
            if t >= a:
                items.append(("tick", X(t), tick_label(t, step)))
            t += step
        if "frames" in rows and "frames" not in rows["folded"]:
            n = max(1, int((x1p - x0p) // 72))
            w = (x1p - x0p) / n
            span = (b - a) / max(x1p - x0p, 1)
            for k in range(n):
                fx0 = x0p + k * w
                items.append(("frame", fx0, fx0 + w, round(a + (k * w + w / 2) * span, 1)))

    def _speaker_items(self, doc, view) -> List[Tuple]:
        """Who speaks (one rectangle per run of pixels with the same speaker), and the checked segments under them."""
        a, b, x0p, x1p, X = view
        roster = self.app._roster()
        colors = {spk: SPEAKER_COLORS[i % len(SPEAKER_COLORS)] for i, spk in enumerate(roster)}
        checks: List[List] = []                 # segments marked as checked: a green bar under the speakers
        cover: Dict[int, Dict[str, float]] = {}  # pixel column → speaker colour → how much of it they fill
        whole: set = set()  # columns holding a whole (short) segment: shown even if it fills little of them
        for seg in doc.segments:
            s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
            if s1 < a or s0 > b:
                continue
            sx0, sx1 = max(x0p, X(s0)), min(x1p, max(X(s0) + 1, X(s1)))
            col = colors.get(seg.get("speaker"), "#64748b")
            fx0, fx1 = max(float(x0p), X(s0)), min(float(x1p), X(s1))
            c0 = int(fx0)
            if int(fx1) == c0:  # within one column (zoomed out: most segments): it shows there, at least a little
                cell = cover.setdefault(c0, {})
                cell[col] = cell.get(col, 0.0) + max(fx1 - fx0, 1e-3)
                whole.add(c0)
            else:
                for c in range(c0, int(fx1) + 1):
                    part = min(fx1, c + 1) - max(fx0, c)
                    if part > 0:
                        cell = cover.setdefault(c, {})
                        cell[col] = cell.get(col, 0.0) + part
            if seg.get("checked"):
                if checks and sx0 <= checks[-1][2] + 1:
                    checks[-1][2] = max(checks[-1][2], sx1)
                else:
                    checks.append(["checked", sx0, sx1])
        # one rectangle per run of pixels with the same speaker (who speaks most there), not one per segment: at a
        # 5-hour view 2,000 segments of alternating speakers share ~900 pixels (thousands of canvas items to draw)
        merged: List[List] = []
        for c in sorted(cover):
            cell = cover[c]
            if c not in whole and sum(cell.values()) < 0.35:
                continue  # mostly a pause between turns
            col = max(cell, key=cell.get)
            if merged and merged[-1][3] == col and c <= merged[-1][2]:
                merged[-1][2] = c + 1
            else:
                merged.append(["speaker", c, c + 1, col])
        return [tuple(m) for m in merged] + [tuple(c) for c in checks]
        # (words Whisper was unsure of are no longer ticked here: in most sessions that was every sentence, and the
        # ticks hid the speakers. The transcript still marks them, and ◀ ▶ (← →) in the review bar go through them.)

    def _code_items(self, items: List[Tuple], view, resolved, lanes, cb, rows) -> List[Tuple]:
        """A lane per code with its bars (overlapping bars of one code drawn as one when zoomed out), and the codings
        being recorded live. Returns the bars' hit areas (each coding clickable on its own)."""
        a, b, x0p, x1p, X = view
        ly0 = rows["lanes"][0]
        hits = []
        lane_of = {cid: k for k, cid in enumerate(lanes)}
        codes_folded = "codes" in rows["folded"] and "codes_head" in rows
        lane_y = (lambda k: (rows["codes_head"][0] + 2, rows["codes_head"][1] - 2)) if codes_folded else \
            (lambda k: (ly0 + k * LANE_H + 3, ly0 + (k + 1) * LANE_H - 3))
        for k, cid in enumerate(lanes if not codes_folded else []):
            c = cb.get(cid) if cb else None
            items.append(("lane", ly0 + k * LANE_H, ly0 + (k + 1) * LANE_H, cid, c["name"] if c else "?", c["color"] if c else THEME["fg_dim"]))
        sel = self.app.code_mode.state.get("sel")
        bar_end: Dict[int, int] = {}  # lane → its last bar in items
        resolved = sorted(resolved, key=lambda r: r["start"])
        for r in resolved:
            k = lane_of.get(r["code"])
            if k is None or r.get("orphan") or r["end"] < a or r["start"] > b:
                continue
            c = cb.get(r["code"]) if cb else None
            col = c["color"] if c else THEME["fg_dim"]
            bx0, bx1 = max(x0p, X(r["start"])), min(x1p, max(X(r["start"]) + 3, X(r["end"])))
            y0, y1 = lane_y(k)
            kind = "time" if r.get("kind") == "time" else "words"
            last = bar_end.get(k)
            if last is not None and not (r["id"] == sel) and items[last][5] == col and items[last][6] == kind \
                    and not items[last][8] and bx0 <= items[last][2] + 1 and bx1 - bx0 < 8:
                it = items[last]  # overlapping bars of one code, zoomed out: drawn as one (each is still clicked on its own)
                items[last] = it[:2] + (max(it[2], bx1),) + it[3:]
            else:
                bar_end[k] = len(items)
                items.append(("bar", bx0, bx1, y0, y1, col, kind, r["id"], r["id"] == sel))
            hits.append((bx0, y0, bx1, y1, r["id"], kind))
        pos = self.app._current_pos()
        for cid, start in (self.state.get("live") or {}).items():
            k = lane_of.get(cid)
            c = cb.get(cid) if cb else None
            if k is None or c is None:
                continue
            items.append(("live", max(x0p, X(start)), min(x1p, max(X(start) + 2, X(max(pos, start)))), *lane_y(k), c["color"]))
        return hits

