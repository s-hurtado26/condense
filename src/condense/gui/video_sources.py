"""More videos of one session: another camera, an iPad's screen recording, a phone's interview — shown with the
transcript, each lined up on its timeline.

The transcript's own video (find_video, video_link) stays "the main video": exports, trimming and subtitles use it.
Other videos are kept in the transcript (doc.videos()), each with pieces like a linked video's. The preview shows the
one chosen in the bar above the picture; the coding timeline shows a lane per video where it has a picture.

Lining up: by sound (core/videolink.find_extra_link — a single offset, then checked again every 10 minutes for the
devices' clocks drifting apart), or by hand when there is no sound to compare (an iPad recording without its
microphone): pick the moment in the other video that matches where the transcript is, then nudge in 0.1 s steps.
"""
import logging
from types import SimpleNamespace

from condense.core import cliplink as cl
from condense.core import videolink
from condense.core.log import logged
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import tkinter as tk
from tkinter import simpledialog
from condense.core.util import now_iso, short_ts
from condense.gui.theme import MEDIA_FILETYPES
from condense.platform import APP_SUPPORT_DIR
from condense.media import ff
from condense.media import trim as trimlib

NUDGE_S = 0.1
NUDGE_SAVE_MS = 900
HAND_SYNC_APART_S = 120.0  # two moments set by hand at least this far apart: together they correct the drift  # nudges in a row are saved (and undone) as one change


class SourcesPart:
    """Part of the VideoArea (app.video): more videos of one session — adding, choosing the sound, lining up by sound or by hand, nudging."""
    # ----- which video the preview shows -----
    def main_video_label(self) -> str:
        doc = self.app.active_doc
        main = doc.find_video() if doc is not None else None
        return (doc.data.get("video_label") if doc is not None else None) or (main.stem if main else "Main video")

    def selected_video(self) -> Optional[Dict]:
        """The other video the preview shows, or None for the transcript's own."""
        sel = self.__dict__.get("_sel")
        doc = self.app.active_doc
        if not sel or doc is None or sel[0] is not doc:
            return None
        return next((v for v in doc.videos() if v["id"] == sel[1]), None)

    def select_video(self, vid: Optional[str]):
        """Show another video (vid) or the transcript's own (None)."""
        self._sel = (self.app.active_doc, vid) if vid else None
        self.update_source_bars(force=True)
        self.refresh()
        v = self.selected_video()
        if v is not None and not v.get("pieces"):
            self.app.lbl_status.config(text=f"{v['label']} isn't lined up with the transcript yet: click “not synced” under it, or its "
                                        "⋯ ▸ Sync by hand.")

    def _preview_pieces(self) -> Optional[List[List[float]]]:
        """How the shown video's time relates to the transcript's ([] = it has no picture for any of it)."""
        v = self.selected_video()
        return (v.get("pieces") or []) if v is not None else self.pieces()

    def _selected_video_file(self) -> Optional[Path]:
        v = self.selected_video()
        if v is None:
            return None
        p = self.app.active_doc.video_file(v)
        return p if p is not None and p.exists() else None

    # ----- the sound: the transcript's audio, or a video's (an iPad's or a phone's is sometimes clearer) -----
    def sound_choice(self) -> str:
        """"" the transcript's own audio · "shown" the video shown · a video's id (kept with the transcript)."""
        doc = self.app.active_doc
        return str((doc.data.get("sound_from") if doc is not None else "") or "")

    def set_sound_choice(self, choice: str):
        doc = self.app.active_doc
        if doc is None or choice == self.sound_choice():
            return
        if choice:
            doc.data["sound_from"] = choice
        else:
            doc.data.pop("sound_from", None)
        what = self._sound_label(choice)
        self.app._commit(f"Sound from {what}.")
        self.app.lbl_status.config(text=f"Sound from {what} — where it has no sound for the moment, the transcript's audio plays.")
        if self.app.playing:
            self.app._player_start(self.app._current_pos())
        self.update_source_bars(force=True)

    def _sound_label(self, choice: str) -> str:
        doc = self.app.active_doc
        if not choice:
            return "the transcript's audio"
        if choice == "shown":
            return "the video shown"
        v = next((x for x in (doc.videos() if doc else []) if x["id"] == choice), None)
        return v["label"] if v else "a removed video"

    def sound_source(self, pos: float) -> Tuple[Optional[Path], float, Optional[float]]:
        """(file to play, where in it, transcript time where the source changes or None) for transcript time pos."""
        own = self.app._media()
        doc = self.app.active_doc
        choice = self.sound_choice()
        if doc is None or not choice:
            return own, pos, None
        v = self.selected_video() if choice == "shown" else next((x for x in doc.videos() if x["id"] == choice), None)
        if v is None or not v.get("pieces"):
            return own, pos, None
        f = doc.video_file(v)
        if f is None or not f.exists():
            return own, pos, None
        vt, change_at = videolink.to_video_time(v["pieces"], pos)
        if vt is None:  # outside its stretch: the transcript's audio until the video's next stretch begins
            nxt = min((float(p[0]) for p in v["pieces"] if float(p[0]) > pos), default=None)
            return own, pos, nxt
        return f, vt, change_at

    def _sound_menu_items(self) -> List[Tuple]:
        doc = self.app.active_doc
        cur = self.sound_choice()
        mark = lambda c: "● " if c == cur else "    "
        items = [(mark("") + "The transcript's audio", lambda: self.set_sound_choice(""))]
        if doc is not None and doc.videos():
            items.append((mark("shown") + "The video shown big (it follows)", lambda: self.set_sound_choice("shown")))
            items += [(mark(v["id"]) + v["label"], lambda vid=v["id"]: self.set_sound_choice(vid))
                      for v in doc.videos() if v.get("pieces")]
        return items

    def sound_menu_popup(self):
        menu = self.app._make_menu(self._sound_menu_items())
        menu.popup_at_pointer()
        return menu

    def _source_menu(self, btn=None, vid: Optional[str] = "big", at=None):
        """A video's own menu (its name on the big picture, ⋯ on a small one): show it big, its sound, its episode,
        sync, rename, remove. vid: "" / None the transcript's own video, an id, or "big" (the one shown big)."""
        doc = self.app.active_doc
        if vid == "big":
            v = self.selected_video()
        else:
            v = next((x for x in (doc.videos() if doc else []) if x["id"] == vid), None) if vid else None
        key = v["id"] if v is not None else ""
        items: List[Tuple] = []
        if self.stage_big() != key:
            items.append(("Show it big", lambda: self.select_video(key or None)))
        if self.layout() == "side" and self.beside_now() == key:
            items.append(("Back to small (one big)", lambda: self.set_video_layout("big")))
        elif len(self._stage_sources()) > 1:
            items.append((f"Show it big beside {self._source_label(self.stage_big())}" if self.stage_big() != key
                          else "Show another video big beside it", lambda: self.show_beside(key)))
        items.append(("Its sound plays ✓ (click: the transcript's audio)" if key and self.sound_is(key) else
                      ("Play its sound" if key else "The transcript's audio"), lambda: self.toggle_sound_of(key)))
        if v is not None:
            ep = self.app._episode_of_video(v["id"])
            items += [("-",),
                      (f"Open its episode's transcript ({ep['type']} {ep.get('label') or ''})", lambda: self.app._open_episode_transcript(ep["id"]))
                      if ep is not None else (f"Make {v['label']} an episode…", lambda: self.app._video_episode_dialog(v["id"])),
                      (f"Sync {v['label']} by its sound again", lambda: self.resync_video(v["id"])),
                      (f"Sync {v['label']} by hand…", lambda: self.sync_by_hand_dialog(v["id"])),
                      (f"Rename {v['label']}…", lambda: self.rename_video(v["id"])),
                      (f"Remove {v['label']} from this transcript", lambda: self.remove_video(v["id"]))]
        else:
            items += [("-",), ("Rename the main video…", lambda: self.rename_video(None))]
        menu = self.app._make_menu(items)
        anchor = at or btn
        if anchor is not None:
            menu.popup_below(anchor)
        return menu

    # ----- adding one, lining it up by sound -----
    def _busy(self) -> bool:
        """A line-up is running: say so, and offer to stop it (True = still busy, do nothing)."""
        if not self.linking:
            return False
        run = self.__dict__.get("_link_run") or {}
        done = run.get("progress")
        name = run.get("video").name if run.get("video") else "a video"
        if not self.app._confirm("Add a video", f"Still lining up {name} with the transcript by its sound"
                                   f"{f' ({done:.0%} read)' if done else ''}.\n\nStop it?", parent=self.app):
            return True
        if run.get("stop") is not None:
            run["stop"].set()
        self.linking = False
        self.app.lbl_status.config(text="Lining up stopped.")
        return False

    def add_session_videos(self, paths: List[str], wait: bool = False, then=None):
        """Several videos, lined up one after another (each by its sound, or by hand when it asks)."""
        rest = list(paths)

        def next_one():
            if not rest:
                if then is not None:
                    then()
                return
            self.add_video_dialog(rest.pop(0), wait=wait, then=next_one)
        next_one()

    def add_video_dialog(self, path: Optional[str] = None, wait: bool = False, label: Optional[str] = None, then=None):
        """Another video of this session (an iPad's screen recording, a phone, a second camera): lined up by its sound,
        or by hand when there is none to compare. The file is not changed or copied."""
        doc = self.app.active_doc
        if doc is None:
            self.app.lbl_status.config(text="Open a transcript first.")
            return
        if self._busy():
            return
        if path is None:
            path = self.app._ask_open_file("Another video of this session", self._link_video_start_dir(), MEDIA_FILETYPES)
            if not path:
                return
        video = Path(path)
        if any(doc.video_file(v) is not None and doc.video_file(v).resolve() == video.resolve() for v in doc.videos()):
            self.app.lbl_status.config(text=f"{video.name} is already one of this transcript's videos.")
            return
        info = self._probe_video(video)
        if info is None:
            return
        vid = doc.add_video(str(video), label or video.stem, {"pieces": [], "method": "not synced yet"})
        self._line_up_by_sound(vid, video, info["duration"], wait=wait, added=True, then=then)

    def _probe_video(self, video: Path) -> Optional[Dict]:
        try:
            info = trimlib.probe(video)
        except Exception:
            info = {"video": False, "duration": 0.0}
        if not info["video"]:
            self.app._report_error("Add a video", f"{video.name} has no picture, or could not be read.", parent=self.app)
            return None
        return info

    def resync_video(self, vid: str, wait: bool = False):
        doc = self.app.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None or self._busy():
            return
        path = doc.video_file(v)
        if path is None or not path.exists():
            self.app._report_error("Sync by sound", f"{v['label']}: the file was moved or deleted.", parent=self.app)
            return
        info = self._probe_video(path)
        if info is not None:
            self._line_up_by_sound(vid, path, info["duration"], wait=wait, added=False)

    def _line_up_by_sound(self, vid: str, video: Path, video_dur: float, wait: bool, added: bool, then=None):
        doc = self.app.active_doc
        audio = self.app._media()
        transcript_dur = self.app._duration()
        with logged("Reading the recording's length (the transcript's is used)", logging.INFO):
            if audio is not None:
                transcript_dur = trimlib.probe(audio)["duration"] or transcript_dur
        def job(stop, on_progress):
            if audio is None:
                raise RuntimeError("the transcript's own audio was not found")
            return videolink.find_extra_link(audio, video, transcript_dur, video_dur, stop=stop,
                                             cache_dir=APP_SUPPORT_DIR / "cache" / "audio", on_progress=on_progress)

        def done(result):
            if self.app.active_doc is not doc:
                return
            name = next((v["label"] for v in doc.videos() if v["id"] == vid), video.stem)
            link = result.get("link")
            if link is not None and link["confident"] and link["pieces"]:
                doc.update_video(vid, pieces=link["pieces"], method="matched by sound", score=round(link["score"], 3),
                                 linked_at=now_iso(), drift_checks=link.get("drift_checks") or [], anchors=[])
                how = self._describe_extra(doc, vid)
                if self.app._commit(f"{'Added' if added else 'Synced'} the video {name} ({how}).") is None:
                    return
                self.app._append_log(f"{video} lined up with {doc.path.name} by sound ({how}; match {link['score']:.0%}). "
                                 "The video was not changed.", "SUCCESS")
                self._sel = (doc, vid)
                self.update_source_bars(force=True)
                self.refresh()
                return
            if "stopped" in result and not added:
                return
            why = (f"the sound could not be compared ({result['error']})" if "error" in result else
                   "lining up was stopped" if "stopped" in result else
                   f"its sound doesn't match the transcript's (best {max(0.0, link['score']):.0%}) — no microphone, or "
                   "recorded somewhere else")
            if added:
                self.app._commit(f"Added the video {name} (not synced yet).")
            self._sel = (doc, vid)
            self.update_source_bars(force=True)
            self.refresh()
            if self.app._confirm("Sync by hand", f"{name}: {why}.\n\nSync it by hand? You pick the moment in it that "
                                   "matches where the transcript is now (a clap, a tap on the screen, someone speaking).",
                                   parent=self.app):
                self.sync_by_hand_dialog(vid)

        self._lineup(video, job, done, wait=wait, then=then)

    def _lineup(self, video: Path, job, done, wait: bool = False, then=None):
        """Lining a video up by its sound, in the background (or now, with wait): job(stop, on_progress) → the link;
        done(result) on the main thread, result {"link"} or {"error"} or {"stopped"}; then() after it. One at a time:
        _video_busy says so and offers to stop it. The status line shows how far it has got."""
        run = self._link_run = {"video": video, "stop": threading.Event(), "progress": None}

        def work() -> Dict:
            result: Dict = {}
            try:
                result["link"] = job(run["stop"], lambda f: run.__setitem__("progress", f))
            except InterruptedError:
                result["stopped"] = True
            except Exception as exc:  # noqa: BLE001  (said in done: the sound couldn't be matched, and why)
                result["error"] = str(exc) or type(exc).__name__
            return result

        def finish(result: Dict):
            run["done"] = True
            if self.__dict__.get("_link_run") is not run:
                return  # stopped (another video is being lined up now)
            self.linking = False
            try:
                done(result)
            finally:
                if then is not None:
                    then() if wait else self.app.after(10, then)

        def progress():
            if run.get("done") or self.__dict__.get("_link_run") is not run:
                return
            f = run.get("progress")
            if f:
                self.app.lbl_status.config(text=f"Lining up {video.name} with the transcript by its sound… {f:.0%}")
            self.app.after(200, progress)

        self.linking = True
        self.app.lbl_status.config(text=f"Lining up {video.name} with the transcript by its sound — long videos take a minute or more…")
        self.app._background(work, finish, what=f"Lining up {video.name}", wait=wait)
        if not wait:
            self.app.after(200, progress)

    def _describe_extra(self, doc, vid: str) -> str:
        v = next((x for x in doc.videos() if x["id"] == vid), None)
        pieces = (v or {}).get("pieces") or []
        if not pieces:
            return "not synced yet"
        first, last = pieces[0], pieces[-1]
        off = first[1] - first[0]
        span = f"{short_ts(first[0])[:-2]}–{short_ts(last[0] + last[2])[:-2]} of the transcript"
        when = "together with the transcript" if abs(off) < 0.05 else \
            f"{short_ts(abs(off))[:-2]} {'before' if off > 0 else 'after'} the transcript"
        drift = abs((last[1] - last[0]) - off)
        return f"started {when}; shows {span}" + (f"; its clock drifts {drift:.1f} s over that" if drift >= 0.08 else "")

    # ----- by hand -----
    def apply_hand_sync(self, vid: str, video_time: float, transcript_time: float, video_dur: Optional[float] = None,
                         only: bool = False) -> bool:
        """video_time in the video shows what happens at transcript_time. A second moment set later, more than two
        minutes from the first, corrects the drift between them (only: forget the earlier one)."""
        doc = self.app.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return False
        if video_dur is None:
            try:
                video_dur = trimlib.probe(doc.video_file(v))["duration"]
            except Exception:
                video_dur = 0.0
        # with an earlier moment set by hand far from this one, the two together correct the clock's drift
        apart = float(self.app.__dict__.get("HAND_SYNC_APART_S", HAND_SYNC_APART_S))
        anchors = [] if only else [a for a in (v.get("anchors") or []) if abs(a[0] - transcript_time) > apart]
        anchors = (anchors[:1] + [[round(transcript_time, 3), round(video_time, 3)]])
        anchors.sort()
        if len(anchors) == 2:
            (t1, v1), (t2, v2) = anchors
            pieces = videolink.two_point_pieces(t1, v1, t2, v2, self.app._duration(), video_dur or 0.0)
        else:
            pieces = videolink.offset_pieces(video_time - transcript_time, self.app._duration(), video_dur or 0.0)
        if not pieces:
            self.app._report_error("Sync by hand", f"With that moment, {v['label']} would not overlap the transcript at all.",
                                 parent=self.app)
            return False
        doc.update_video(vid, pieces=pieces, method="synced by hand" + (" at two moments" if len(anchors) == 2 else ""),
                         linked_at=now_iso(), anchors=anchors)
        doc.update_video(vid, score=None) if "score" in v else None
        if self.app._commit(f"Synced the video {v['label']} by hand ({self._describe_extra(doc, vid)}).") is None:
            return False
        self._sel = (doc, vid)
        self.update_source_bars(force=True)
        self.refresh()
        return True

    def sync_by_hand_dialog(self, vid: str):
        """Sync a video by hand (gui/hand_sync.py): returns the window's state, or None when the video can't be read."""
        from condense.gui.hand_sync import HandSync
        doc = self.app.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return None
        path = doc.video_file(v)
        info = self._probe_video(path) if path is not None and path.exists() else None
        if info is None:
            return None
        self.app._player_pause()
        apart = float(self.app.__dict__.get("HAND_SYNC_APART_S", HAND_SYNC_APART_S))
        self.hand_sync = HandSync(self.app, doc, v, path, info, apart)
        return self.hand_sync

    def hand_sync_quiet(self, st: Dict):
        for proc in st.get("procs") or []:
            try:
                proc.terminate()
            except OSError:  # noqa: BLE001
                pass
        st["procs"] = []

    @staticmethod
    def snippet_extract_cmd(jobs: List[Tuple[Path, float]], seconds: float, out: Path) -> List[str]:
        """ffmpeg cutting exactly `seconds` of sound from each (file, moment) — -ss before -i decodes up to the
        moment, to the sample (a player's own seek jumps to the nearest keyframe, seconds off) — mixed into one file
        when there are two: they then start at the same instant."""
        cmd = ff.ffmpeg(overwrite=True)
        for media, t in jobs:
            cmd += ["-ss", f"{max(0.0, float(t)):.3f}", "-t", f"{seconds:.3f}", "-i", str(media)]
        if len(jobs) == 1:
            return cmd + ["-map", "0:a:0", "-vn", "-ac", "2", "-ar", "48000", str(out)]
        n = len(jobs)
        graph = "".join(f"[{k}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{k}];" for k in range(n))
        graph += "".join(f"[a{k}]" for k in range(n)) + f"amix=inputs={n}:duration=longest:dropout_transition=0[mix]"
        return cmd + ["-filter_complex", graph, "-map", "[mix]", "-ac", "2", "-ar", "48000", str(out)]

    @staticmethod
    def snippet_player(wav: Path) -> Optional[List[str]]:
        if shutil.which("afplay"):
            return ["afplay", str(wav)]
        if shutil.which("ffplay"):
            return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(wav)]
        return None

    def hand_sync_listen(self, st: Dict, which: str, seconds: float = 4.0):
        """Sync by hand: listen to one side from its moment, or to both at once (in step: one sound; not: an echo).
        The sound is cut first, to the sample, so a step of 0.1 s is heard as 0.1 s."""
        self.app._player_pause()
        self.hand_sync_quiet(st)
        doc = self.app.active_doc
        v = next((x for x in doc.videos() if x["id"] == st.get("vid")), None) if doc is not None else None
        jobs = []
        if which in ("left", "both"):
            own = self.app._media()
            if own is not None:
                jobs.append((own, st["t"]))
        if which in ("right", "both") and v is not None and st.get("has_audio"):
            f = doc.video_file(v)
            if f is not None:
                jobs.append((f, st["vt"]))
        if not jobs:
            return []
        fd, name = tempfile.mkstemp(prefix="condense_listen_", suffix=".wav")
        os.close(fd)
        wav = Path(name)
        st.setdefault("wavs", []).append(wav)
        try:
            res = subprocess.run(self.snippet_extract_cmd(jobs, seconds, wav), capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:  # noqa: BLE001
            self.app.lbl_status.config(text=f"Could not cut the sound: {exc}")
            return []
        if res.returncode != 0 or not wav.exists() or wav.stat().st_size < 1000:
            err = (res.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            self.app.lbl_status.config(text=f"Could not cut the sound: {err[-1] if err else 'ffmpeg failed'}")
            return []
        player = self.snippet_player(wav)
        if player is None:
            self.app.lbl_status.config(text="Listening needs afplay (on a Mac) or ffplay (with ffmpeg).")
            return []
        try:
            st["procs"].append(subprocess.Popen(player, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        except OSError as exc:  # noqa: BLE001
            self.app.lbl_status.config(text=f"Could not play the sound: {exc}")
            return []
        st["listened"] = [(str(m), round(t, 2)) for m, t in jobs]
        st["wav"] = wav
        return [player]

    def nudge_video(self, delta: float):
        """The shown video's picture delta seconds later (+) or earlier (−) against the sound; saved once you stop."""
        v = self.selected_video()
        doc = self.app.active_doc
        if v is None or not v.get("pieces"):
            return
        doc.update_video(v["id"], pieces=videolink.shift_pieces(v["pieces"], delta),
                         anchors=[[a[0], round(a[1] - delta, 3)] for a in v.get("anchors") or []])
        tot = self.__dict__.get("_nudge_total", 0.0) + delta
        self._nudge_total = tot
        self.app.lbl_status.config(text=f"{v['label']}: picture {abs(tot):.1f} s {'later' if tot > 0 else 'earlier'} than before.")
        self.refresh()
        job = self.__dict__.get("_nudge_job")
        if job is not None:
            try:
                self.app.after_cancel(job)
            except tk.TclError:
                pass

        def save():
            self._nudge_job = None
            total, self._nudge_total = self.__dict__.get("_nudge_total", 0.0), 0.0
            if abs(total) >= 1e-6 and self.app.active_doc is doc:
                self.app._commit(f"Nudged the video {v['label']}: picture {abs(total):.1f} s {'later' if total > 0 else 'earlier'}.")
        self._nudge_job = self.app.after(NUDGE_SAVE_MS, save)
        return save

    def rename_video(self, vid: Optional[str]):
        doc = self.app.active_doc
        if doc is None:
            return
        old = self.main_video_label() if vid is None else next((v["label"] for v in doc.videos() if v["id"] == vid), "")
        new = simpledialog.askstring("Rename the video", "A short name (iPad screen, Phone, Room camera…):",
                                     initialvalue=old, parent=self.app)
        if not new or not new.strip() or new.strip() == old:
            return
        if vid is None:
            doc.data["video_label"] = new.strip()
        else:
            doc.update_video(vid, label=new.strip())
        if self.app._commit(f"Renamed the video {old} to {new.strip()}.") is not None:
            self.update_source_bars(force=True)
            self._cdt_draw_soon()

    def remove_video(self, vid: str):
        doc = self.app.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return
        doc.remove_video(vid)
        if self.app._commit(f"Removed the video {v['label']} from the transcript (the file is not deleted).") is not None:
            self._sel = None
            self.update_source_bars(force=True)
            self.refresh()

    def _cdt_draw_soon(self):
        with logged("Redrawing the timeline"):
            self.app.timeline.redraw_soon()
