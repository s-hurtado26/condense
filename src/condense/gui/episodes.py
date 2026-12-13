"""Episodes in the open transcript (interviews, activity phases): list and edit them, mark them from a selection, export
one as its own clip with a transcript timed to it, and find cut-out interview clips in the recording by their sound."""
import json
import threading

from condense import __version__
from condense.core import align
from condense.core import cliplink as cl
from condense.core import videolink
from condense.core import episodes as eplib
from condense.core import project as proj
from condense.core.util import is_system_junk
import queue
import time
from pathlib import Path
from typing import Dict, List, Optional
import tkinter as tk
from tkinter import ttk
from condense.core.transcript import TranscriptDocument
from condense.core.util import now_iso, short_ts
from condense.gui.theme import THEME
from condense.gui.widgets import IS_MAC, later
from condense.platform import APP_SUPPORT_DIR
from condense.media import trim as trimlib

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".m2ts", ".webm", ".m4a", ".wav", ".mp3", ".aac", ".flac"}


class EpisodesMixin:
    # ================================================================== types and colours
    def _episode_types(self) -> List[str]:
        doc = self.active_doc
        types: List[str] = []
        # the project's types: looked up at most every few seconds (it walks up the folders and reads the project
        # file — on an external drive, for every episode of every redraw, that was slow)
        key = str(doc.path) if doc is not None else ""
        cache = self.__dict__.get("_ep_types_cache")
        if cache is not None and cache[0] == key and time.monotonic() - cache[1] < 5.0:
            base = cache[2]
        else:
            f = proj.find_project_file(Path(doc.path).parent) if doc is not None else None
            base = list(proj.project_settings(f.parent)["episode_types"]) if f else list(eplib.DEFAULT_TYPES)
            self._ep_types_cache = (key, time.monotonic(), base)
        types += base
        for ep in ((doc.data.get("episodes") or []) if doc is not None else []):  # (the raw list: no sorting, no copies)
            t = ep.get("type") or eplib.DEFAULT_TYPES[0]
            if t not in types:
                types.append(t)
        return types

    def _structure_ctx(self):
        """(project folder, Structure) for the open transcript, or (None, None)."""
        doc = self.active_doc
        f = proj.find_project_file(Path(doc.path).parent) if doc is not None else None
        st = proj.project_settings(f.parent)["structure"] if f else None
        return (f.parent, st) if st is not None else (None, None)

    def _name_structure(self, type_: str):
        """(project, Structure) whose name pattern names episodes of this type: Interview uses the interview clips'
        pattern, other types the one set for them in Project Settings (Episode names). (None, None) if there is none."""
        project, st = self._structure_ctx()
        if st is None:
            return None, None
        if type_ == "Interview":
            return (project, st) if st.name_alts else (None, None)
        pattern = (proj.project_settings(project).get("episode_names") or {}).get(type_)
        if not pattern:
            return None, None
        named = st.for_names(pattern)
        return (project, named) if named.name_alts and not named.problems() else (None, None)

    def _next_episode_name(self, type_: str, with_number: bool = False):
        """The next free name for an episode of this type in this group ("G4D3_I14"), or None. with_number: also where
        the number is in it, (name, start, end)."""
        project, st = self._name_structure(type_)
        if st is None or self.active_doc is None:
            return None
        vals = st.values_for(project, self.active_doc.path)
        if st.levels and not vals:
            return None
        labels = [e.get("label") or "" for e in self.active_doc.episodes if e["type"] == type_]
        labels = [st.complete_name(vals, lb) or lb for lb in labels]  # "I9" takes number 9 too
        used = st.used_numbers(project, vals, labels)
        named = st.name_with_number(vals, (max(used) + 1) if used else 1)
        return named if with_number else named[0]

    def _next_interview_name(self) -> Optional[str]:
        return self._next_episode_name("Interview")

    def _complete_episode_label(self, type_: str, label: str) -> Optional[str]:
        """ "14" or "I14" → "G4D3_I14" for this type's name pattern (None if nothing to complete)."""
        project, st = self._name_structure(type_)
        if st is None or self.active_doc is None:
            return None
        return st.complete_name(st.values_for(project, self.active_doc.path), label)

    def _episode_tag(self, type_: str) -> str:
        types = self._episode_types()
        return f"EPC{(types.index(type_) if type_ in types else len(types)) % len(eplib.PALETTE)}"

    def _episode_color(self, type_: str) -> str:
        return eplib.PALETTE[int(self._episode_tag(type_)[3:])]

    # ================================================================== list / edit
    def _mark_episode(self):
        """E in the transcript: the selected segments (or the open one) become a new episode."""
        if self.active_doc is None:
            return None
        segs = self.editor.selected_segments()
        if not segs:
            self.lbl_status.config(text="Select the segments of the interview or phase first (drag, or ⇧↓), then press E.")
            return None
        doc = self.active_doc
        start = min(float(doc.segments[i]["start"]) for i in segs)
        end = max(float(doc.segments[i]["end"]) for i in segs)
        type_ = self._episode_types()[0]
        return self._episodes_dialog(preset={"type": type_, "label": "", "start": start, "end": end})

    def _episodes_dialog(self, preset: Optional[Dict] = None):
        if self.active_doc is None:
            self.lbl_status.config(text="Open a transcript first.")
            return None
        st = EpisodesWindow(self, preset)
        return st.win, st

    # ================================================================== export one episode as a clip
    def _episode_default_dir(self, ep: Dict) -> Path:
        """Interviews go next to the other cut-out interviews of this group (a folder named like '…Interview…'), else
        next to the transcript."""
        doc = self.active_doc
        project, st = self._structure_ctx()
        if st is not None and ep["type"] == "Interview":
            target = st.role_folder(project, "interviews", st.values_for(project, doc.path))
            if target is not None:
                return target
        saved = (self.settings.get("episode_dirs") or {}).get(ep["type"])
        f = proj.find_project_file(Path(doc.path).parent)
        group = proj.level_folder(f.parent, doc.path, proj.project_settings(f.parent)["levels"]) if f else None
        if saved and group is not None and Path(saved).is_dir():
            # the same kind of folder in this group, e.g. Day 2/Group 3/Semi-structured Interviews
            twin = group / Path(saved).name
            if twin.is_dir():
                return twin
        if group is not None:
            for d in sorted(group.iterdir()):
                if d.is_dir() and ep["type"].lower() in d.name.lower() and "unsorted" not in d.name.lower():
                    return d
        return doc.out_dir

    def _export_episode_dialog(self, ep: Dict):
        doc = self.active_doc
        src = self._trim_source()
        if src is None:
            self._inform("Export clip", "The recording for this transcript was not found.", parent=self)
            return None
        T = THEME
        win = self._dialog("Export episode as a clip")
        self._label(win, eplib.describe(ep, short_ts), font="body_bold", bg=T["bg_panel"]).pack(anchor="w")
        self._label(win, "Writes the clip into the folder and, next to it, a folder of the same name with the clip's transcript "
                         "and its exports — the same layout as transcribing the clip (Interviews/G3D1_I1.mp4 → Interviews/G3D1_I1/). "
                         "The transcript keeps your corrections and speakers, and opens and codes like any other.", font="small",
                    fg=T["fg_secondary"], bg=T["bg_panel"], wraplength=520, justify=tk.LEFT).pack(anchor="w", pady=(4, 8))
        named_st = self._name_structure(ep["type"])[1]
        if named_st is not None and not named_st.parse_clip_name(ep.get("label") or ""):
            default_name = (self._complete_episode_label(ep["type"], ep.get("label") or "")  # "I14" → "G4D3_I14"
                            or self._next_episode_name(ep["type"]) or f"{doc.base_name}_{ep['type']}")
        else:
            default_name = ep.get("label") or f"{doc.base_name}_{ep['type']}"
        v_name = tk.StringVar(value=default_name)
        v_dir = tk.StringVar(value=str(self._episode_default_dir(ep)))
        v_mode = tk.StringVar(value=self.settings.get("episode_mode"))
        grid = tk.Frame(win, bg=T["bg_panel"])
        grid.pack(fill=tk.X)
        self._label(grid, "Name", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=0, column=0, sticky="w")
        self._entry(grid, v_name, font="small", width=40).grid(row=0, column=1, sticky="we", padx=6, pady=2)
        self._label(grid, "Folder", font="small", fg=T["fg_secondary"], bg=T["bg_panel"]).grid(row=1, column=0, sticky="w")
        self._entry(grid, v_dir, font="small", width=40).grid(row=1, column=1, sticky="we", padx=6, pady=2)
        self._tool(grid, "Choose…", lambda: v_dir.set(self._ask_directory("Save the clip in", v_dir.get()) or v_dir.get())
                   ).grid(row=1, column=2)
        for value, text in (("exact", "Exact — an H.264 MP4 that MAXQDA opens, starting and ending exactly there (re-encodes; "
                                      "a few seconds for an interview)"),
                            ("lossless", "Lossless — no re-encoding, keeps the recording's format (from an AV1 copy: AV1, which "
                                         "MAXQDA may not play); starts at the keyframe before")):
            tk.Radiobutton(win, text=text, variable=v_mode, value=value, bg=T["bg_panel"], fg=T["fg_primary"], selectcolor=T["bg_input"],
                           activebackground=T["bg_panel"], font=self.f["small"], anchor="w").pack(anchor="w", fill=tk.X)
        lbl = self._label(win, "", font="small", fg=T["warn"], bg=T["bg_panel"])
        lbl.pack(anchor="w")

        def go():
            name = "".join(c for c in v_name.get().strip() if c not in '/\\:*?"<>|') or default_name
            out = Path(v_dir.get()).expanduser()
            target = trimlib.output_path(src, out, name, v_mode.get(), True)
            if target.resolve() == Path(src).resolve():
                lbl.config(text="That would overwrite the recording itself. Choose another name or folder.")
                return None
            old_transcript = out / name / f"{name}{TranscriptDocument.SUFFIX}"
            if (target.exists() or old_transcript.exists()) and not self._confirm(
                    "Export clip", f"{name} was exported before. Replace the clip and its transcript?\n\nChanges made to that "
                    "transcript since are replaced too (a backup of it is kept in its _backups folder).", parent=win, danger=True):
                return None
            self.settings["episode_mode"] = v_mode.get()
            self.settings.setdefault("episode_dirs", {})[ep["type"]] = str(out)
            win.destroy()
            return self._start_episode_export(src, ep, name, out, v_mode.get())

        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.pack(fill=tk.X, pady=(12, 0))
        self._tool(bar, "Export", go, primary=True).pack(side=tk.RIGHT)
        self._tool(bar, "Cancel", win.destroy).pack(side=tk.RIGHT, padx=(0, 6))
        return win, {"name": v_name, "dir": v_dir, "mode": v_mode, "go": go}

    def _start_episode_export(self, src: Path, ep: Dict, name: str, out_dir: Path, mode: str, wait: bool = False):
        doc_path = str(self.active_doc.path)
        self._append_log(f"=== Exporting {ep['type']} {ep.get('label') or ''} as {name} ({mode}) ===", "STAGE")

        def work():
            try:
                info = trimlib.probe(src)
                end = min(ep["end"], info["duration"] or ep["end"])
                dst = trimlib.output_path(src, out_dir, name, mode, info["video"])
                res = trimlib.write_trimmed(src, dst, [(ep["start"], end)], mode)
                self.msg_queue.put({"type": "episode", "event": "done", "dst": str(dst), "kept": res["kept"], "ep": ep, "name": name,
                                    "out_dir": str(out_dir), "src": str(src), "mode": mode, "doc": doc_path})
            except Exception as exc:
                self.msg_queue.put({"type": "episode", "event": "failed", "error": str(exc)})

        self._background(work, what="Exporting a clip", wait=wait)
        return None

    def _on_episode_msg(self, msg: Dict):
        if msg["event"] == "failed":
            self._append_log(f"Clip export failed: {msg['error']}", "ERROR")
            self._report_error("Export clip", f"The export failed:\n\n{msg['error'][-600:]}", parent=self)
            return
        doc = self.active_doc
        if doc is None or str(doc.path) != msg["doc"]:
            doc = TranscriptDocument.load(Path(msg["doc"]))
        kept = [tuple(k) for k in msg["kept"]]
        clip = Path(msg["dst"])
        res_dir = Path(msg["out_dir"]) / msg["name"]  # like transcribing the clip: Interviews/G3D1_I1.mp4 → Interviews/G3D1_I1/
        res_dir.mkdir(parents=True, exist_ok=True)
        previous = res_dir / f"{msg['name']}{TranscriptDocument.SUFFIX}"
        if previous.exists():
            try:
                TranscriptDocument.load(previous).backup_now()
            except Exception as exc:
                self._append_log(f"Could not back up {previous.name} before replacing it: {exc}", "WARN")
        clip_doc = doc.episode_document(msg["ep"], kept, msg["name"], res_dir, clip)
        clip_doc.save()
        created = clip_doc.export_all()
        record = {"created": now_iso(), "app": {"name": "Condense", "version": __version__}, "source": msg["src"],
                  "transcript": msg["doc"], "episode": msg["ep"], "mode": msg["mode"], "kept_as_written": [list(k) for k in kept],
                  "note": "Times in 'episode' are on the source recording; the clip's transcript starts at 0."}
        (res_dir / f"{msg['name']}.episode.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        doc.log_edit("export_episode", id=msg["ep"]["id"], output=Path(msg["dst"]).name, mode=msg["mode"])
        # the episode knows its clip and its transcript, kept in step with the session from now on (core/cliplink.py)
        source = {"clip": msg["dst"], "exported": now_iso(), "transcript": str(clip_doc.path),
                  "offset": round(float(kept[0][0]), 3), "length": round(float(kept[-1][1]) - float(kept[0][0]), 3),
                  "linked": now_iso()}
        named = msg["ep"]["type"] == "Interview" or self._name_structure(msg["ep"]["type"])[1] is not None
        doc.update_episode(msg["ep"]["id"], source=source, **({"label": msg["name"]} if named else {}))
        try:
            cl.push(doc, doc.get_episode(msg["ep"]["id"]), backup=False)  # (just written: its old one is backed up above)
        except Exception as exc:  # noqa: BLE001
            self._append_log(f"Could not link {clip_doc.path.name} to the session: {exc}", "WARN")
        doc.save()
        if self.active_doc is not None and str(self.active_doc.path) == msg["doc"]:
            self.active_doc = doc
            self.editor.rerender()
        line = f"Clip: {msg['dst']} — transcript and exports in {res_dir}: {clip_doc.path.name}, " \
               f"{', '.join(p.name for p in created.values())}"
        self._append_log(line, "SUCCESS")
        self.lbl_status.config(text=f"Exported {clip.name}; its transcript is in the folder {res_dir.name} next to it.")
        self._forget_project_cache()

    # ================================================================== an episode of a video from another device
    def _video_episode_dialog(self, vid: str):
        """A video of the session (a phone filming an interview) as an episode: the Episodes dialog, filled in with the
        stretch it shows; once added, it gets its own transcript, kept in step with the session."""
        doc = self.active_doc
        v = next((x for x in doc.videos() if x["id"] == vid), None) if doc is not None else None
        if v is None:
            return None
        linked = self._episode_of_video(vid)
        if linked is not None:
            return self._open_episode_transcript(linked["id"])
        spans = videolink.covered(v.get("pieces"), self._duration()) if v.get("pieces") else []
        if not spans:
            self.lbl_status.config(text=f"Sync {v['label']} with the transcript first (by its sound or by hand).")
            return None
        types = self._episode_types()
        return self._episodes_dialog(preset={"type": "Interview" if "Interview" in types else types[0], "label": v["label"],
                                             "start": spans[0][0], "end": spans[-1][1], "source": {"video": vid}})

    def _episode_of_video(self, vid: str) -> Optional[Dict]:
        doc = self.active_doc
        return next((e for e in doc.episodes if (e.get("source") or {}).get("video") == vid), None) if doc else None

    def _link_episode_video(self, ep_id: str, vid: str, use: Optional[str] = None) -> Optional[str]:
        """The episode is of this video: its own transcript, next to the video, kept in step with the session. If the video
        has a Condense transcript already (transcribed on its own): use: "theirs" — its text replaces the session's in
        the episode (undo in the session) — or "session" — the session's text is written into it (a backup is kept);
        asked when None. Returns the transcript's path."""
        doc = self.active_doc
        ep = doc.get_episode(ep_id) if doc is not None else None
        v = next((x for x in doc.videos() if x["id"] == vid), None) if ep is not None else None
        f = doc.video_file(v) if v is not None else None
        if f is None:
            return None
        self.editor.autosave_edit(rerender=False)
        for other in doc.episodes:  # one episode per video
            if other["id"] != ep_id and (other.get("source") or {}).get("video") == vid:
                doc.update_episode(other["id"], source={})
        existing = cl.clip_transcript_for(f)
        if existing is not None and Path(existing).resolve() == Path(doc.path).resolve():
            existing = None
        path = Path(existing) if existing is not None else cl.transcript_path_for(f)
        source = {"video": vid, "transcript": str(path), "linked": now_iso()}
        if existing is not None:
            other = TranscriptDocument.load(path)
            already = (other.data.get("linked_session") or {}).get("transcript")
            if not (already and Path(already).resolve() == Path(doc.path).resolve()):
                if use is None:
                    ans = self._confirm(
                        "Its own transcript", f"{f.name} has a transcript of its own ({path.name}).\n\nYes: use its text "
                        f"in the session, for the episode (it replaces the session's text there; "
                        f"{'⌘' if IS_MAC else 'Ctrl+'}Z undoes it).\nNo: write the session's text into it (a backup of it "
                        "is kept).\n\nEither way, corrections in the session go into it from then on.", parent=self, cancel=True)
                    if ans is None:
                        return None
                    use = "theirs" if ans else "session"
                if use == "theirs":
                    doc.update_episode(ep_id, source=source)
                    a, b, _to_clip, to_session = cl.clock(doc, doc.get_episode(ep_id))
                    res = cl.adopt(doc, other, a, b - a, ep_id, to_session)
                    self._commit(f"{v['label']}: its own transcript used for the episode ({res['added']} segment(s))")
                    self.editor.rerender()
                    return str(path)
                other.backup_now()
        doc.update_episode(ep_id, source=source)
        if existing is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            cl.make_linked(doc, doc.get_episode(ep_id), path, f)
        else:
            cl.push(doc, doc.get_episode(ep_id), force=True)
        self.__dict__.get("_clip_sync_cache", {}).pop((str(doc.path), ep_id), None)
        self._commit(f"{v['label']} is the episode's video: its transcript {path.name}, kept in step with this one")
        self.editor.rerender()
        self.lbl_status.config(text=f"The episode's transcript is {path.parent.name}/{path.name}, next to {f.name}: corrections "
                                    "here go into it, on the video's own clock.")
        return str(path)

    def _unlink_episode_video(self, ep_id: str):
        doc = self.active_doc
        if doc is None or doc.get_episode(ep_id) is None:
            return
        doc.update_episode(ep_id, source={})
        self._commit("The episode is no longer of its video (its transcript stays, no longer kept in step)")
        self.editor.rerender()

    def _push_episode(self, ep_id: str) -> bool:
        """This transcript's stretch written into the episode's own transcript, though it was changed on its own."""
        doc = self.active_doc
        ep = doc.get_episode(ep_id) if doc is not None else None
        if ep is None or not (ep.get("source") or {}).get("transcript"):
            return False
        self.editor.autosave_edit(rerender=False)
        state = cl.push(doc, ep, force=True)
        self.__dict__.get("_clip_sync_cache", {}).pop((str(doc.path), ep_id), None)
        self.lbl_status.config(text=f"Written into {Path(ep['source']['transcript']).name} (a backup of it is kept)."
                               if state == "written" else f"Nothing written ({state}).")
        return state == "written"

    def _open_episode_transcript(self, ep_id: str) -> Optional[str]:
        """Open the episode's own transcript (its clip's, or its video's) — e.g. to export only it."""
        doc = self.active_doc
        ep = doc.get_episode(ep_id) if doc is not None else None
        path = (ep.get("source") or {}).get("transcript") if ep else None
        if not path or not Path(path).exists():
            self.lbl_status.config(text="This episode has no transcript of its own (yet).")
            return None
        self._sync_linked_clips(doc)
        self.editor.open_at(path)
        return path

    # ================================================================== find cut-out clips in the recording
    def _sync_linked_clips(self, doc=None):
        """After a change of the session (or undo): its stretch written into each linked clip that differs (see
        core/cliplink.py). A clip changed on its own is left alone, and the status line says so."""
        doc = doc or self.active_doc
        if doc is None:
            return 0
        eps = cl.linked_episodes(doc)
        if not eps:
            return 0
        cache = self.__dict__.setdefault("_clip_sync_cache", {})
        from condense.core import coding as codlib
        resolved = codlib.resolve(doc)
        written, changed = 0, []
        for ep in eps:
            key = (str(doc.path), ep["id"])
            try:
                h = cl.session_hash(doc, ep, resolved)
                if cache.get(key) == h:
                    continue
                state = cl.push(doc, ep, resolved=resolved)
            except Exception as exc:
                self._append_log(f"Could not update the clip of {ep.get('label')}: {exc}", "WARN")
                continue
            if state in ("written", "same"):
                cache[key] = h
                written += state == "written"
            elif state == "clip changed":
                changed.append(ep.get("label") or "a clip")
        if changed:
            self.lbl_status.config(text=f"⚠ {', '.join(changed)}: changed on its own, so the session's corrections were not "
                                        "written into it (Episodes ▸ Find Interview Clips… to take it over again, or to "
                                        "write the session into it).")
        elif written:
            self._append_log(f"Corrections written into {written} linked clip(s).", "INFO")
        return written

    def _candidate_clips(self) -> List[Path]:
        """Videos in this group's interview folders (…Interview…), when the transcript is in a project with levels."""
        doc = self.active_doc
        media = self._media()
        project, st = self._structure_ctx()
        if st is not None:
            folder = st.role_folder(project, "interviews", st.values_for(project, doc.path))
            if folder is None or not folder.is_dir():
                return []
            return [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES
                    and not p.name.startswith(".") and (media is None or p.resolve() != Path(media).resolve())]
        f = proj.find_project_file(Path(doc.path).parent)
        if f is None:
            return []
        group = proj.level_folder(f.parent, doc.path, proj.project_settings(f.parent)["levels"])
        if group is None:
            return []
        media = self._media()
        out = []
        for d in sorted(p for p in group.iterdir() if p.is_dir() and "interview" in p.name.lower() and "unsorted" not in p.name.lower()):
            for p in sorted(d.rglob("*")):
                if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES and not is_system_junk(p.name) and not p.name.startswith(".") \
                        and (media is None or p.resolve() != Path(media).resolve()):
                    out.append(p)
        return out

    def _link_clips_dialog(self, on_done=None):
        if self.active_doc is None:
            self.lbl_status.config(text="Open the session transcript first.")
            return None
        media = self._media()
        if media is None:
            self._inform("Find interview clips", "The recording for this transcript was not found.", parent=self)
            return None
        st = ClipsWindow(self, media, on_done)
        return st.win, st


class ClipsWindow(dict):
    """Find interview clips in this recording: interviews cut out of it earlier, found again by their sound, marked as
    episodes, and their transcripts brought into the session (then linked). The window's state as a dict (what the tests
    read: "clips", "results", "find", …), its parts as methods."""

    def __init__(self, app, media, on_done=None):
        super().__init__(clips=[], results={}, stop=threading.Event(), busy=False)
        self.app, self.media, self.on_done = app, media, on_done
        T = THEME
        doc = app.active_doc
        win = self.win = app._dialog(f"Find interview clips in {doc.base_name}", pad=(14, 12))
        app._label(win, "Interviews you cut out of this recording earlier are found again by their sound and marked as "
                        "Interview episodes at the right place. Clips with a checked transcript can bring it into the "
                        "session (Use the clips' transcripts here); from then on, corrections in the session are written "
                        "into the clip too.", font="small", fg=T["fg_secondary"], bg=T["bg_panel"],
                   wraplength=760, justify=tk.LEFT).pack(anchor="w")
        cols = ("found", "score", "status", "transcript")
        tree = self.tree = ttk.Treeview(win, columns=cols, show="tree headings", height=8, style="Queue.Treeview")
        tree.heading("#0", text="Clip")
        tree.column("#0", width=260)
        for c, w, title in (("found", 170, "Found at"), ("score", 70, "Match"), ("status", 200, ""),
                            ("transcript", 230, "Transcript")):
            tree.heading(c, text=title)
            tree.column(c, width=w, anchor="center" if c != "status" else "w")
        tree.pack(fill=tk.BOTH, expand=True, pady=8)
        self.lbl = app._label(win, "", font="small", fg=T["fg_secondary"], bg=T["bg_panel"])
        self.lbl.pack(anchor="w")
        self.linked = {str(Path((e.get("source") or {}).get("clip", "")).resolve()) for e in doc.episodes
                       if (e.get("source") or {}).get("clip")}
        bar = tk.Frame(win, bg=T["bg_panel"])
        bar.pack(fill=tk.X, pady=(10, 0))
        app._tool(bar, "Add clips…", self.add_clips).pack(side=tk.LEFT)
        app._tool(bar, "Find in recording", self.find, primary=True).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Add found as episodes", self.add_episodes).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Use the clips' transcripts here", lambda: self.take_over()).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Write the session into the clips", self.write_session).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Close", self.close).pack(side=tk.RIGHT)
        win.protocol("WM_DELETE_WINDOW", self.close)  # (Escape too: it closes as the close button does)
        self["clips"] = app._candidate_clips()
        self.show()
        self.update(tree=tree, lbl=self.lbl, find=self.find, add=self.add_episodes, add_clips=self.add_clips,
                    show=self.show, close=self.close, take_over=self.take_over, write_session=self.write_session)

    @property
    def doc(self):
        return self.app.active_doc

    def _done(self):
        if self.on_done:
            self.on_done()

    def clip_episode(self, p: Path) -> Optional[Dict]:
        d = self.doc
        return next((e for e in d.episodes if (e.get("source") or {}).get("clip")
                     and Path(e["source"]["clip"]).resolve() == p.resolve()), None) if d is not None else None

    def transcript_note(self, p: Path) -> str:
        ep = self.clip_episode(p)
        if ep is not None and (ep.get("source") or {}).get("linked"):
            return {"in step": "✓ linked, in step", "clip changed": "⚠ linked, the clip was changed on its own",
                    "missing": "⚠ linked, its transcript is gone"}[cl.clip_state(ep)]
        t = cl.clip_transcript_for(p)
        return f"{t.name[: -len('.transcript.json')]} (not taken over yet)" if t is not None else "no transcript"

    def show(self):
        tree, clips, results = self.tree, self["clips"], self["results"]
        for item in tree.get_children():
            tree.delete(item)
        for i, p in enumerate(clips):
            r = results.get(str(p))
            if r is None:
                vals = ("", "", "already an episode" if str(p.resolve()) in self.linked else "")
            elif "error" in r:
                vals = ("", "", f"⚠ {r['error'][:60]}")
            else:
                vals = (f"{short_ts(r['start'])[:-2]} – {short_ts(r['end'])[:-2]}", f"{r['score'] * 100:.0f}%",
                        "✓ found" if r["confident"] else "? unsure — check by listening")
            tree.insert("", tk.END, iid=str(i), text=p.name, values=vals + (self.transcript_note(p),))
        found = sum(1 for r in results.values() if r.get("confident"))
        if results:
            self.lbl.config(text=f"{found} of {len(clips)} clip(s) found.")
        elif not clips:
            self.lbl.config(text="No clips yet: Add clips… (or keep them in this group's '…Interviews' folder in a project).")
        else:
            self.lbl.config(text=f"{len(clips)} clip(s). Find them in {Path(self.media).name}.")

    def add_clips(self):
        clips = self["clips"]
        start = str(clips[-1].parent) if clips else str(Path(self.media).parent)
        files = self.app._ask_open_files("Interview clips cut from this recording", start,
                                         [("Video or audio", " ".join(f"*{s}" for s in sorted(VIDEO_SUFFIXES)))])
        for f in files:
            p = Path(f)
            if p not in clips and not is_system_junk(p.name):
                clips.append(p)
        self.show()

    # ----- finding them by their sound -----
    def find(self, wait: bool = False):
        if self["busy"] or not self["clips"]:
            return None
        self["busy"] = True
        clips = [p for p in self["clips"] if str(p) not in self["results"]]
        media, stop = Path(self.media), self["stop"]
        q = self["q"] = queue.Queue()
        duration = self.app._duration()

        def work():
            try:
                q.put(("status", f"Reading the sound of {media.name} (once; a few seconds per hour of recording)…"))
                session = align.SessionAudio(media, cache_dir=APP_SUPPORT_DIR / "cache" / "audio", stop=stop,
                                             duration=duration)
                for p in clips:
                    q.put(("status", f"Looking for {p.name}…"))
                    try:
                        q.put(("result", str(p), align.find_clip(session, p, stop=stop)))
                    except InterruptedError:
                        raise
                    except Exception as exc:  # noqa: BLE001  (shown on that clip's row; the others go on)
                        q.put(("result", str(p), {"error": str(exc)}))
            except InterruptedError:
                pass
            except Exception as exc:  # noqa: BLE001  (shown under the list)
                q.put(("status", f"⚠ {exc}"))
            q.put(("done",))

        if wait:
            work()
            self._drain(q)
            return None

        def poll():
            if not self.win.winfo_exists():
                stop.set()
                return
            if not self._drain(q):
                later(self.win, 150, poll)
        self.app._background(work, what="Finding interview clips")
        later(self.win, 150, poll)
        return None

    def _drain(self, q) -> bool:
        """What the search said so far: True once it is done."""
        while True:
            try:
                item = q.get_nowait()
            except queue.Empty:
                return False
            if item[0] == "status":
                self.lbl.config(text=item[1])
            elif item[0] == "result":
                self["results"][item[1]] = item[2]
                self.show()
            elif item[0] == "done":
                self["busy"] = False
                self.show()
                return True

    def _found(self, include_unsure: bool):
        """(clip, result) for each clip found (for sure, or also the unsure ones)."""
        for p in self["clips"]:
            r = self["results"].get(str(p))
            if r and "error" not in r and (r["confident"] or include_unsure):
                yield p, r

    # ----- what to do with them -----
    def add_episodes(self, include_unsure: bool = False):
        d = self.doc
        added = updated = 0
        by_clip = {str(Path((e.get("source") or {}).get("clip", "")).resolve()): e for e in d.episodes
                   if (e.get("source") or {}).get("clip")}
        for p, r in self._found(include_unsure):
            source = {"clip": str(p), "match": r["score"], "found": now_iso()}
            old = by_clip.get(str(p.resolve()))
            if old is not None:
                d.update_episode(old["id"], start=r["start"], end=r["end"], source=source)
                updated += 1
            else:
                d.add_episode("Interview", p.stem, r["start"], r["end"], source=source)
                added += 1
        if added or updated:
            self.app._commit(f"Interview clips placed: {added} new, {updated} updated")
            self.app.editor.rerender()
        self.lbl.config(text=f"{added} episode(s) added, {updated} updated.")
        self._done()
        return added, updated

    def take_over(self, wait: bool = False, include_unsure: bool = False):
        """The clips' transcripts into the session, each at the place found (one undo step), then linked."""
        app, d = self.app, self.doc
        todo = [(p, r, t) for p, r in self._found(include_unsure) for t in [cl.clip_transcript_for(p)] if t is not None]
        if not todo:
            self.lbl.config(text="Nothing to take over: find the clips first (only clips found for sure, with a transcript).")
            return None
        checked = sum(1 for _p, r, _t in todo for s in d.segments
                      if s.get("checked") and r["start"] <= (float(s["start"]) + float(s["end"])) / 2 < r["end"])
        if not wait and not app._confirm(
                "Use the clips' transcripts", f"Replace the session's text in {len(todo)} interview(s) by the clips' "
                f"transcripts (speakers, checked marks, notes, codings and comments)?"
                + (f"\n\n{checked} checked segment(s) of the session in those stretches are replaced." if checked else "")
                + f"\n\n{'⌘' if IS_MAC else 'Ctrl+'}Z undoes it in the session. From then on, corrections in the session "
                  "are written into the clips too.", parent=self.win, danger=True):
            return None
        app.editor.autosave_edit(rerender=False)
        n_seg = n_cod = 0
        for p, r, t in todo:
            clip_doc = TranscriptDocument.load(t)
            length = float(r.get("end", r["start"])) - float(r["start"])
            source = {"clip": str(p), "match": r["score"], "found": now_iso(), "transcript": str(t),
                      "offset": round(float(r["start"]), 3), "length": round(length, 3), "linked": now_iso()}
            ep = self.clip_episode(p)
            if ep is not None:
                d.update_episode(ep["id"], start=r["start"], end=r["end"], source=source)
                ep_id = ep["id"]
            else:
                ep_id = d.add_episode("Interview", p.stem, r["start"], r["end"], source=source)
            res = cl.adopt(d, clip_doc, float(r["start"]), length, ep_id)
            n_seg += res["added"]
            n_cod += res["codings"]
        if app._commit(f"Interview transcripts taken over: {len(todo)} clip(s), {n_seg} segment(s), {n_cod} "
                       f"coding(s)/comment(s)") is None:
            return None
        app.editor.rerender()
        self.lbl.config(text=f"{len(todo)} clip transcript(s) taken over and linked: {n_seg} segment(s), {n_cod} "
                             f"coding(s) and comment(s).")
        self.show()
        self._done()
        return {"clips": len(todo), "segments": n_seg, "codings": n_cod}

    def write_session(self) -> int:
        """Linked clips that were changed on their own: the session's text written into them anyway."""
        from condense.core import coding as codlib
        d = self.doc
        resolved = codlib.resolve(d)
        n = sum(1 for ep in cl.linked_episodes(d) if cl.push(d, ep, force=True, resolved=resolved) == "written")
        self.app._clip_sync_cache = {}
        self.lbl.config(text=f"The session's text written into {n} clip(s).")
        self.show()
        return n

    def close(self):
        self["stop"].set()
        self.win.destroy()


class EpisodesWindow(dict):
    """Episodes of the open transcript: the list, the form of the one chosen (or a new one), and its buttons. The
    window's state as a dict (what the tests read: "id", "type", "apply", …), its parts as methods."""

    def __init__(self, app, preset: Optional[Dict] = None):
        super().__init__(id=None, auto="")
        self.app, self.preset = app, preset
        T = THEME
        bg = self.bg = T["bg_panel"]
        win = self.win = app._dialog(f"Episodes — {app.active_doc.base_name}", pad=(14, 12))
        app._label(win, "Episodes: interviews, activity phases … in this recording. Nothing is removed; they label time, "
                        "start new paragraphs, show as bands on the timeline, and can be exported as clips.", font="small",
                   fg=T["fg_secondary"], bg=bg, wraplength=620, justify=tk.LEFT).pack(anchor="w")
        cols = ("type", "label", "start", "end", "length", "source")
        tree = self.tree = ttk.Treeview(win, columns=cols, show="headings", height=9, style="Queue.Treeview")
        for c, w, title in (("type", 90, "Type"), ("label", 150, "Label"), ("start", 85, "Start"), ("end", 85, "End"),
                            ("length", 70, "Length"), ("source", 170, "From")):
            tree.heading(c, text=title)
            tree.column(c, width=w, anchor="w" if c in ("type", "label", "source") else "center")
        tree.pack(fill=tk.BOTH, expand=True, pady=(8, 8))
        self._build_form()
        self._build_buttons()
        tree.bind("<<TreeviewSelect>>", self.on_select)
        tree.bind("<Double-Button-1>", lambda e: self.goto())
        self.v_label.trace_add("write", self.show_full)
        self.v_type.trace_add("write", self.suggest)
        self.cmb.bind("<<ComboboxSelected>>", self.suggest, add="+")
        self.fill()
        self.load(preset)
        self.update(tree=tree, type=self.v_type, label=self.v_label, start=self.v_start, end=self.v_end,
                    approx=self.v_approx, note=self.v_note, apply=self.apply, delete=self.delete, load=self.load,
                    select=lambda i: (tree.selection_set(i), self.on_select()), from_selection=self.from_selection,
                    export=self.export, goto=self.goto, msg=self.lbl_msg, fill=self.fill, suggest=self.suggest,
                    full=self.lbl_full, fix=self.lbl_fix, complete_all=self.complete_all, completable=self.completable,
                    entry=self.ent_label)

    @property
    def doc(self):
        return self.app.active_doc

    def _small(self, parent, text: str, fg: str = "fg_secondary"):
        return self.app._label(parent, text, font="small", fg=THEME[fg], bg=self.bg)

    def _build_form(self):
        """Type · Label (→ its full name) · From … to … · approximate; Note; the message line; Complete names."""
        app, bg = self.app, self.bg
        form = tk.Frame(self.win, bg=bg)
        form.pack(fill=tk.X)
        self.v_type, self.v_label, self.v_start, self.v_end, self.v_note = (tk.StringVar(value="") for _ in range(5))
        self.v_approx = tk.BooleanVar(value=False)
        row1 = tk.Frame(form, bg=bg)
        row1.pack(fill=tk.X)
        self._small(row1, "Type").pack(side=tk.LEFT)
        self.cmb = ttk.Combobox(row1, textvariable=self.v_type, values=app._episode_types(), width=12, font=app.f["small"])
        self.cmb.pack(side=tk.LEFT, padx=(4, 10))
        self._small(row1, "Label").pack(side=tk.LEFT)
        self.ent_label = app._entry(row1, self.v_label, font="small", width=16)
        self.ent_label.pack(side=tk.LEFT, padx=(4, 2))
        self.lbl_full = self._small(row1, "", "fg_dim")  # "→ G4D3_I14" while typing 14
        self.lbl_full.pack(side=tk.LEFT, padx=(0, 10))
        self._small(row1, "From").pack(side=tk.LEFT)
        app._entry(row1, self.v_start, font="small", width=10).pack(side=tk.LEFT, padx=(4, 4))
        self._small(row1, "to").pack(side=tk.LEFT)
        app._entry(row1, self.v_end, font="small", width=10).pack(side=tk.LEFT, padx=(4, 10))
        app._check(row1, "approximate", self.v_approx, bg=bg, font="small").pack(side=tk.LEFT)
        row2 = tk.Frame(form, bg=bg)
        row2.pack(fill=tk.X, pady=(4, 0))
        self._small(row2, "Note").pack(side=tk.LEFT)
        app._entry(row2, self.v_note, font="small", width=60).pack(side=tk.LEFT, padx=(4, 0), fill=tk.X, expand=True)
        self.lbl_msg = self._small(self.win, "", "warn")
        self.lbl_msg.pack(anchor="w", pady=(4, 0))
        self.fix_row = tk.Frame(self.win, bg=bg)  # shown when labels like "I14" can be completed
        self.lbl_fix = self._small(self.fix_row, "")
        self.lbl_fix.pack(side=tk.LEFT)
        app._tool(self.fix_row, "Complete", self.complete_all).pack(side=tk.LEFT, padx=(8, 0))

    def _build_buttons(self):
        app = self.app
        bar = tk.Frame(self.win, bg=self.bg)
        bar.pack(fill=tk.X, pady=(10, 0))
        app._tool(bar, "New from selection", self.from_selection).pack(side=tk.LEFT)
        self.btn_apply = app._tool(bar, "Add episode", self.apply, primary=True)
        self.btn_apply.pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Delete", self.delete).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Go to", self.goto).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Export clip…", self.export).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Find interview clips…", lambda: app._link_clips_dialog(on_done=self.fill)).pack(side=tk.LEFT, padx=(6, 0))
        app._tool(bar, "Close", self.win.destroy).pack(side=tk.RIGHT)

    # ----- names completed from the project's pattern ("I14" → "G4D3_I14")
    def completable(self):
        out = []
        for ep in self.doc.episodes:
            full = self.app._complete_episode_label(ep["type"], ep.get("label") or "")
            if full and full != ep.get("label"):
                out.append((ep, full))
        return out

    def complete_all(self) -> int:
        todo = self.completable()
        if not todo:
            return 0
        for ep, full in todo:
            self.doc.update_episode(ep["id"], label=full)
        self.app._commit(f"Completed {len(todo)} episode name(s): "
                         + ", ".join(f"{ep.get('label')} → {full}" for ep, full in todo[:4]) + (" …" if len(todo) > 4 else ""))
        self.app.editor.rerender()
        self.fill()
        if self["id"]:
            self.load(self.doc.get_episode(self["id"]))
        return len(todo)

    def show_fixes(self):
        todo = self.completable()
        if todo:
            self.lbl_fix.config(text=f"{len(todo)} name(s) can be completed from the project's pattern: "
                                     + ", ".join(f"{ep.get('label')} → {full}" for ep, full in todo[:3])
                                     + (" …" if len(todo) > 3 else ""))
            if not self.fix_row.winfo_ismapped():
                self.fix_row.pack(anchor="w", pady=(4, 0), before=self.lbl_msg)
        else:
            self.fix_row.pack_forget()

    def show_full(self, *_):
        full = self.app._complete_episode_label(self.v_type.get().strip(), self.v_label.get())
        self.lbl_full.config(text=f"→ {full}" if full else "")

    def suggest(self, *_):
        """A new episode: the next name of its type, with the number selected — type 14 to replace it."""
        if self["id"] or (self.v_label.get().strip() and self.v_label.get() != self["auto"]):
            return None  # an existing episode, or a label typed by hand
        named = self.app._next_episode_name(self.v_type.get().strip(), with_number=True)
        name = named[0] if named else ""
        self.v_label.set(name)
        self["auto"] = name
        if named:
            try:
                self.ent_label.select_range(named[1], named[2])
                self.ent_label.icursor(named[2])
                self.ent_label.focus_set()
            except tk.TclError:
                pass
        self.show_full()
        return name

    # ----- the list and the form -----
    def fill(self):
        tree = self.tree
        for item in tree.get_children():
            tree.delete(item)
        for ep in self.doc.episodes:
            src = (ep.get("source") or {}).get("clip")
            approx = "≈ " if ep.get("approx") else ""
            tree.insert("", tk.END, iid=ep["id"], values=(
                ep["type"], ep.get("label") or "", approx + short_ts(ep["start"])[:-2], approx + short_ts(ep["end"])[:-2],
                short_ts(ep["end"] - ep["start"])[:-2], f"clip {Path(src).name}" if src else ""))
        self.show_fixes()

    def load(self, ep: Optional[Dict]):
        e = ep or {}
        self["id"] = e.get("id")
        self.v_type.set(e.get("type") or self.app._episode_types()[0])
        self.v_label.set(e.get("label") or "")
        self.v_start.set(short_ts(e.get("start", 0.0)) if ep else "")
        self.v_end.set(short_ts(e.get("end", 0.0)) if ep else "")
        self.v_approx.set(bool(e.get("approx")))
        self.v_note.set(e.get("note") or "")
        self.btn_apply.config(text="Save changes" if self["id"] else "Add episode")
        self.lbl_msg.config(text="")
        self["auto"] = ""
        if not self["id"]:
            self.suggest()
        self.show_full()

    def on_select(self, event=None):
        sel = self.tree.selection()
        if sel:
            self.load(self.doc.get_episode(sel[0]))

    def from_selection(self):
        segs = self.app.editor.selected_segments()
        if not segs:
            self.lbl_msg.config(text="Select segments in the transcript first (drag, ⇧-click or ⇧↓).")
            return
        d = self.doc
        self.load({"type": self.v_type.get() or self.app._episode_types()[0], "label": "",
                   "start": min(float(d.segments[i]["start"]) for i in segs),
                   "end": max(float(d.segments[i]["end"]) for i in segs)})

    def apply(self):
        app, d, preset = self.app, self.doc, self.preset or {}
        a, b = eplib.parse_time(self.v_start.get()), eplib.parse_time(self.v_end.get())
        if a is None or b is None or b <= a:
            self.lbl_msg.config(text="Start and end as h:mm:ss (or seconds); the end after the start.")
            return None
        if not self.v_type.get().strip():
            self.lbl_msg.config(text="Give the episode a type (e.g. Interview).")
            return None
        full = app._complete_episode_label(self.v_type.get().strip(), self.v_label.get())
        if full:  # "14" or "I14" → "G4D3_I14"
            self.v_label.set(full)
        elif not self.v_label.get().strip() and not self["id"]:
            self.v_label.set(app._next_episode_name(self.v_type.get().strip()) or "")
        fields = dict(type=self.v_type.get().strip(), label=self.v_label.get().strip(), start=a, end=b,
                      approx=bool(self.v_approx.get()), note=self.v_note.get().strip())
        if self["id"]:
            d.update_episode(self["id"], **fields)
            msg = f"Episode changed: {fields['type']} {fields['label']}"
        else:
            self["id"] = d.add_episode(fields["type"], fields["label"], a, b, fields["approx"], note=fields["note"],
                                       source=dict(preset.get("source") or {}) or None)
            msg = f"Episode added: {fields['type']} {fields['label']} ({short_ts(a)[:-2]} – {short_ts(b)[:-2]})"
        app._commit(msg)
        if preset.get("source", {}).get("video") and not (d.get_episode(self["id"]).get("source") or {}).get("linked"):
            app._link_episode_video(self["id"], preset["source"]["video"])
        app.editor.rerender()
        self.fill()
        self.tree.selection_set(self["id"])
        self.show_full()
        return self["id"]

    def delete(self):
        if not self["id"]:
            return
        ep = self.doc.get_episode(self["id"])
        self.doc.remove_episode(self["id"])
        self.app._commit(f"Episode removed: {ep['type']} {ep.get('label') or ''}")
        self.app.editor.rerender()
        self.fill()
        self.load(None)

    def _chosen(self) -> Optional[Dict]:
        return self.doc.get_episode(self["id"]) if self["id"] else None

    def goto(self):
        ep = self._chosen()
        if ep is None:
            return
        idx = self.doc.episode_segments(ep)
        if idx:
            self.app.editor.goto_segment(idx[0])
        self.app.notebook.select(self.app.tab_preview)

    def export(self):
        ep = self._chosen()
        if ep is None:
            self.lbl_msg.config(text="Choose an episode in the list first.")
            return None
        return self.app._export_episode_dialog(ep)

