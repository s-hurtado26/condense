"""The master record of one transcript (<name>.transcript.json)."""
import json
import uuid
import math
import os
import platform
import plistlib
import queue
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from condense.core import cuts as cutlib
from condense.core import episodes as eplib
from condense.core.exports import RTFConfidenceWriter
from condense.core.log import logged
from condense.core.util import drop_empty_segments, is_blank_text, is_within, now_iso, sync_text_with_words


def _dumps_part(v, indent: str, depth: int) -> str:
    """A part of the master file: a long list one entry per line (each with json's fast C encoder — indented JSON goes
    through its pure-Python one: ~1.5 s per change for a 5-hour session on Python 3.12), an object with long lists in
    it one key per line, anything small on one line."""
    if isinstance(v, list) and len(v) > 8:
        inner = indent + "  "
        return "[\n" + ",\n".join(inner + json.dumps(x, ensure_ascii=False) for x in v) + "\n" + indent + "]"
    if isinstance(v, dict) and v and depth < 3 and any(isinstance(x, (list, dict)) for x in v.values()):
        inner = indent + "  "
        return "{\n" + ",\n".join(f"{inner}{json.dumps(k, ensure_ascii=False)}: {_dumps_part(x, inner, depth + 1)}"
                                   for k, x in v.items()) + "\n" + indent + "}"
    return json.dumps(v, ensure_ascii=False)


def dumps_document(data: Dict) -> str:
    """The master file's text: readable JSON, one segment per line (with its words) instead of one line per word —
    and the edit history and codings one entry per line —, so saving and the backups of a 5-hour session take much
    less time and space. Any JSON reader loads it as before."""
    return _dumps_part(data, "", 0) + "\n"


class TranscriptDocument:
    """One transcript = one '<base>.transcript.json'. It holds the full Whisper result (word timings,
    probabilities, speakers), the export settings, how the transcript was produced (provenance) and an
    edit history. Every export (SRT/VTT/TXT/RTF) is regenerated from this file, so they never drift apart."""

    SCHEMA_VERSION = 1
    SUFFIX = ".transcript.json"
    DEFAULT_FORMATS = {"srt": True, "vtt": False, "txt": True, "rtf": True, "para_rtf": True, "para_txt": False}
    DEFAULT_THRESHOLDS = {"high": 0.85, "medium": 0.60, "poor": 0.40}

    def __init__(self, path: Path, data: Dict):
        self.path = Path(path)
        self.data = data
        if isinstance(data.get("whisper_result"), dict):
            self.ensure_word_ids()
            self._notes_to_comments()

    # ----- construction / IO -----
    @classmethod
    def create(
        cls,
        out_dir: Path,
        base_name: str,
        whisper_result: Dict,
        model_name: str,
        export_formats: Dict[str, bool],
        thresholds: Dict[str, float],
        media: Dict[str, Optional[str]],
        provenance: Dict,
    ) -> "TranscriptDocument":
        path = Path(out_dir) / f"{base_name}{cls.SUFFIX}"
        doc = cls(
            path,
            {
                "schema": cls.SCHEMA_VERSION,
                "base_name": base_name,
                "created": now_iso(),
                "updated": now_iso(),
                "model": model_name,
                "export_formats": dict(cls.DEFAULT_FORMATS, **export_formats),
                "confidence_thresholds": dict(cls.DEFAULT_THRESHOLDS, **thresholds),
                "media": {},
                "provenance": provenance,
                "edit_history": [],
                "whisper_result": whisper_result,
            },
        )
        for key, value in media.items():
            doc.set_media(key, value)
        return doc

    @classmethod
    def load(cls, path: Path) -> "TranscriptDocument":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if "whisper_result" not in data:
            raise ValueError(f"{path.name} is not a pipeline transcript file.")
        if int(data.get("schema", 1)) > cls.SCHEMA_VERSION:
            raise ValueError(f"{path.name} was written by a newer version of the pipeline.")
        return cls(path, data)

    BACKUP_EVERY_S = 300  # at most one backup per 5 minutes of editing
    BACKUPS_KEPT = 30

    @property
    def backup_dir(self) -> Path:
        return self.out_dir / "_backups"

    def list_backups(self) -> List[Path]:
        if not self.backup_dir.exists():
            return []
        return sorted(self.backup_dir.glob(f"{self.base_name}.*{self.SUFFIX}"), key=lambda p: p.stat().st_mtime, reverse=True)

    def _maybe_backup(self) -> Optional[Path]:
        """Copy the file as it is on disk (before this save) into _backups/, throttled and pruned."""
        if not self.path.exists():
            return None
        existing = self.list_backups()
        if existing and time.time() - existing[0].stat().st_mtime < self.BACKUP_EVERY_S:
            return None
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dst = self.backup_dir / f"{self.base_name}.{datetime.now().strftime('%Y%m%d-%H%M%S')}{self.SUFFIX}"
        shutil.copy2(self.path, dst)
        for old in self.list_backups()[self.BACKUPS_KEPT:]:
            try:
                old.unlink()
            except OSError:
                pass
        return dst

    def save(self, backup: bool = False) -> None:
        if backup:
            with logged(f"The backup of {self.base_name}"):  # (a failed backup must never block saving the work)
                self._maybe_backup()
        self.ensure_word_ids()
        self.data["updated"] = now_iso()
        tmp = self.path.with_name(self.path.name + ".tmp")
        text = dumps_document(self.data)
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)  # atomic: a crash never leaves a half-written master file
        try:
            st = self.path.stat()
            self._saved = (st.st_mtime_ns, st.st_size, text)
        except OSError:
            self._saved = None

    def saved_text(self) -> str:
        """The file as it is on disk — from memory when this object wrote it last (an undo step for a 5-hour session
        no longer reads megabytes back from the drive before every change)."""
        saved = self.__dict__.get("_saved")
        if saved is not None:
            try:
                st = self.path.stat()
                if (st.st_mtime_ns, st.st_size) == saved[:2]:
                    return saved[2]
            except OSError:
                pass
        return self.path.read_text(encoding="utf-8")

    # ----- word IDs -----
    # Every word has a permanent id ("wid"). Codings and anything else that points into the text refer to word ids
    # (plus times, as a fallback), so they stay on the right words when the text is corrected, segments are split or
    # merged, or other passages are re-transcribed. Unchanged words keep their id through every edit; new or retyped
    # words get new ones. Ids are handed out from a counter stored in the file, so they are never reused.
    def ensure_word_ids(self) -> int:
        """Give every word without an id (or with a duplicate) a new one. Deterministic for a given file."""
        n = int(self.data.get("next_wid") or 0)
        seen, added = set(), 0
        for seg in self.segments:
            for w in seg.get("words") or []:
                wid = w.get("wid")
                if not wid or wid in seen:
                    w["wid"] = f"w{n:x}"
                    n += 1
                    added += 1
                seen.add(w["wid"])
        if added or "next_wid" not in self.data:
            self.data["next_wid"] = n
        return added

    def word_positions(self) -> Dict[str, Tuple[int, int]]:
        """wid -> (segment index, word index)."""
        self.ensure_word_ids()
        return {w["wid"]: (i, k) for i, seg in enumerate(self.segments) for k, w in enumerate(seg.get("words") or [])}

    def resolve_span(self, start_wid: Optional[str], end_wid: Optional[str], start: float, end: float,
                     positions: Optional[Dict[str, Tuple[int, int]]] = None) -> Optional[Tuple[Tuple[int, int], Tuple[int, int]]]:
        """Where a stretch of words is now: by its first and last word ids; if one of them was deleted or retyped, the
        nearest surviving word by time. None if no word is left in [start, end]."""
        pos = positions if positions is not None else self.word_positions()
        a, b = pos.get(start_wid or ""), pos.get(end_wid or "")
        if a is not None and b is not None and a <= b:
            return a, b
        flat = [((i, k), float(w.get("start", 0)), float(w.get("end", 0)))
                for i, seg in enumerate(self.segments) for k, w in enumerate(seg.get("words") or [])]
        inside = [f for f in flat if start - 1e-3 <= (f[1] + f[2]) / 2 <= end + 1e-3]  # words whose middle lies in the stretch
        if not inside:
            return None
        first = a if a is not None and a <= inside[-1][0] else inside[0][0]
        last = b if b is not None and b >= first else inside[-1][0]
        return (first, last) if first <= last else None

    # ----- accessors -----
    @property
    def base_name(self) -> str:
        return self.data.get("base_name") or self.path.name[: -len(self.SUFFIX)]

    @property
    def out_dir(self) -> Path:
        return self.path.parent

    @property
    def result(self) -> Dict:
        return self.data["whisper_result"]

    @property
    def segments(self) -> List[Dict]:
        return self.result.setdefault("segments", [])

    @property
    def thresholds(self) -> Dict[str, float]:
        return dict(self.DEFAULT_THRESHOLDS, **(self.data.get("confidence_thresholds") or {}))

    def _portable_root(self) -> Path:
        """The study folder that moves as one unit between machines (the project root if inside one, else the parent
        of the transcript's subfolder, e.g. Interviews/ for Interviews/P01/)."""
        from condense.core.project import find_project_file
        pf = find_project_file(self.out_dir)
        return pf.parent if pf is not None else self.out_dir.parent

    @staticmethod
    def _is_foreign_abs(value: str) -> bool:
        """True for absolute paths from another OS (e.g. C:\\... on POSIX, or /Users/... on Windows)."""
        return bool(re.match(r"^[A-Za-z]:[\\/]", value)) or value.startswith(("/", "\\\\"))

    @staticmethod
    def _split_any_path(value: str) -> List[str]:
        """Split a POSIX or Windows path into its non-empty path segments (dropping drive/root)."""
        s = re.sub(r"^[A-Za-z]:", "", value).replace("\\", "/")
        return [part for part in s.split("/") if part and part != "."]

    def _encode_media_path(self, value: str) -> str:
        """Store media paths relative to the transcript folder (with POSIX '/') when inside the transcript's folder
        or its project (`condense-project.json`), so syncing a study between macOS, Linux and Windows keeps links."""
        from condense.core.project import find_project_file
        p = Path(value)
        try:
            rp = p.resolve()
            base = self.out_dir.resolve()
            pf = find_project_file(self.out_dir)
            if is_within(rp, base) or (pf is not None and is_within(rp, pf.parent)):
                return os.path.relpath(rp, base).replace("\\", "/")
        except (OSError, ValueError):
            pass
        return str(p.resolve())

    def _resolve_foreign_or_moved(self, value: str) -> Optional[Path]:
        """When an older transcript holds an absolute path from another machine (e.g. /Users/me/Study/Day 1/P01.mp4
        opened on /home/me/Study/Day 1/P01.mp4), look for the same relative tail inside this project or parent folder."""
        parts = self._split_any_path(value)
        if not parts:
            return None
        root = self._portable_root()
        # Try longest matching tail inside the project/parent root first (avoids picking a same-named file elsewhere)
        for i in range(len(parts)):
            cand = root.joinpath(*parts[i:])
            if cand.is_file():
                return cand
        # Also check directly inside the transcript's own folder (e.g. moved out of a project)
        direct = self.out_dir / parts[-1]
        if direct.is_file():
            return direct
        return None

    def _decode_media_path(self, value: Optional[str]) -> Optional[Path]:
        if not value:
            return None
        s = str(value)
        p = Path(s)
        if p.is_absolute() or self._is_foreign_abs(s):
            if p.exists():
                return p
            relocated = self._resolve_foreign_or_moved(s)
            return relocated if relocated is not None else p
        parts = [part for part in s.replace("\\", "/").split("/") if part]
        return Path(os.path.normpath(str(self.out_dir.joinpath(*parts))))

    def set_media(self, key: str, value: Optional[str]) -> None:
        """Store media paths relative to the transcript folder when possible, so the folder can be moved or synced."""
        if not value:
            self.data["media"][key] = None
            return
        self.data["media"][key] = self._encode_media_path(value)

    def media_path(self, key: str) -> Optional[Path]:
        value = (self.data.get("media") or {}).get(key)
        return self._decode_media_path(value)

    def link_video(self, path: Optional[str], link: Optional[Dict] = None) -> None:
        """Set the video shown with this transcript. link: {"pieces": [[transcript_start, video_start, length], …],
        "method", "score"} when the video is not on the transcript's timeline (see core/videolink.py); None when it is."""
        self.set_media("video", path)
        if path and link and link.get("pieces"):
            self.data["video_link"] = dict(link, file=Path(path).name, linked_at=now_iso())
        else:
            self.data.pop("video_link", None)

    def find_video(self) -> Optional[Path]:
        """The video to show with the transcript: the one recorded at transcription time (or linked later), else (older
        transcripts) the compressed/merged output next to it, else the original if no LosslessCut cuts were applied."""
        p = self.media_path("video")
        if p and p.exists():
            return p
        if "video" in (self.data.get("media") or {}):
            return None  # recorded as "no video on this timeline" (or moved since)
        for ext in (".mkv", ".mp4", ".mov"):
            for name in (f"{self.base_name}_compressed{ext}", f"{self.base_name}{ext}"):
                cand = self.out_dir / name
                if cand.exists():
                    return cand
        prov = self.data.get("provenance") or {}
        proc = prov.get("processing") or {}
        inputs = prov.get("inputs") or []
        if len(inputs) == 1 and not proc.get("losslesscut") and not proc.get("merge"):
            cand = self._decode_media_path(inputs[0].get("path", ""))
            if cand and cand.exists():
                return cand
        return None

    def original_recording(self) -> Optional[Path]:
        """The recording the transcript was made from, if it is on the transcript's timeline: one input, neither trimmed
        in LosslessCut nor merged (compressing keeps the timeline)."""
        prov = self.data.get("provenance") or {}
        proc = prov.get("processing") or {}
        inputs = prov.get("inputs") or []
        if len(inputs) != 1 or proc.get("losslesscut") or proc.get("merge") or proc.get("episode_clip"):
            return None
        cand = self._decode_media_path(inputs[0].get("path", ""))
        return cand if cand and cand.is_file() else None

    def video_on_timeline(self) -> Optional[Path]:
        """find_video, but only if its time is the transcript's time (what may be cut or subtitled with its times)."""
        v = self.find_video()
        return v if v is not None and not self.video_pieces() else None

    # ----- more videos of the session (another camera, an iPad's screen, a phone) -----
    def videos(self) -> List[Dict]:
        """The other videos shown with this transcript, besides its own (find_video): each
        {"id", "label", "file", "pieces", "method", "score"?, "linked_at"} — pieces as in video_link (always given)."""
        return [dict(v) for v in (self.data.get("videos") or []) if isinstance(v, dict) and v.get("id")]

    def video_file(self, v: Dict) -> Optional[Path]:
        """Where one of videos() is on disk (stored relative to the transcript folder when portable)."""
        return self._decode_media_path(v.get("file"))

    def add_video(self, path: str, label: str, link: Dict) -> str:
        """Another video of the session; returns its id."""
        import uuid
        p = Path(path)
        vid = uuid.uuid4().hex[:8]
        entry = {"id": vid, "label": label or p.stem,
                 "file": self._encode_media_path(path),
                 "pieces": [list(map(float, x)) for x in (link.get("pieces") or [])],
                 "method": link.get("method") or "", "linked_at": now_iso()}
        if link.get("score") is not None:
            entry["score"] = round(float(link["score"]), 3)
        self.data.setdefault("videos", []).append(entry)
        return vid

    def update_video(self, vid: str, **changes) -> bool:
        for v in self.data.get("videos") or []:
            if isinstance(v, dict) and v.get("id") == vid:
                v.update(changes)
                return True
        return False

    def remove_video(self, vid: str) -> bool:
        vids = self.data.get("videos") or []
        keep = [v for v in vids if not (isinstance(v, dict) and v.get("id") == vid)]
        if len(keep) == len(vids):
            return False
        if keep:
            self.data["videos"] = keep
        else:
            self.data.pop("videos", None)
        return True

    def video_pieces(self) -> Optional[List[List[float]]]:
        """How the video's time relates to the transcript's (None = the same)."""
        return (self.data.get("video_link") or {}).get("pieces") or None

    def roster(self) -> List[str]:
        """All speakers of this transcript, in a stable order: the saved list (including speakers you added
        who have no segments yet), then any others in order of first appearance."""
        names = [n for n in (self.data.get("speakers") or []) if n]
        for seg in self.segments:
            spk = seg.get("speaker")
            if spk and spk not in names:
                names.append(spk)
        return names

    def add_speaker(self, name: str) -> bool:
        name = name.strip()
        roster = self.roster()
        if not name or name in roster:
            return False
        self.data["speakers"] = roster + [name]
        self.log_edit("add_speaker", name=name)
        return True

    def remove_speaker(self, name: str) -> bool:
        """Only speakers without segments can be removed (reassign their segments first)."""
        if name in self.speakers():
            return False
        roster = self.roster()
        if name not in roster:
            return False
        self.data["speakers"] = [n for n in roster if n != name]
        self.log_edit("remove_speaker", name=name)
        return True

    def speakers(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for seg in self.segments:
            spk = seg.get("speaker")
            if spk:
                counts[spk] = counts.get(spk, 0) + 1
        return counts

    def export_paths(self) -> Dict[str, Path]:
        b, d = self.base_name, self.out_dir
        return {
            "srt": d / f"{b}.srt",
            "vtt": d / f"{b}.vtt",
            "txt": d / f"{b}.txt",
            "rtf": d / f"{b}_confidence.rtf",
            "para_rtf": d / f"{b}_paragraphs.rtf",
            "para_txt": d / f"{b}_paragraphs.txt",
        }

    # ----- edits -----
    def log_edit(self, action: str, **details) -> None:
        self.data.setdefault("edit_history", []).append({"at": now_iso(), "action": action, **details})

    def rename_speaker(self, old: str, new: str) -> int:
        count = 0
        for seg in self.segments:
            if seg.get("speaker") == old:
                seg["speaker"] = new
                count += 1
        if count:
            self.log_edit("rename_speaker", old=old, new=new, segments=count)
        return count

    def rename_speakers(self, mapping: Dict[str, str]) -> int:
        """Apply several renames at once (so swaps like A->B, B->A work). Returns segments changed."""
        mapping = {o: n for o, n in mapping.items() if n and n != o}
        if not mapping:
            return 0
        count = 0
        for seg in self.segments:
            spk = seg.get("speaker")
            if spk in mapping:
                seg["speaker"] = mapping[spk]
                count += 1
        roster = self.roster()
        new_roster: List[str] = []
        for n in roster:
            n = mapping.get(n, n)
            if n not in new_roster:
                new_roster.append(n)
        renamed_unused = any(o in roster and o not in self.speakers() for o in mapping)
        self.data["speakers"] = new_roster
        if count or renamed_unused:
            self.log_edit("rename_speakers", mapping=mapping, segments=count)
        return count or (1 if renamed_unused else 0)

    @staticmethod
    def _rebuild_text(seg: Dict) -> None:
        words = seg.get("words") or []
        if words:
            seg["text"] = "".join(str(w.get("word", "")) for w in words)
            seg["start"] = float(words[0].get("start", seg.get("start", 0.0)))
            seg["end"] = float(words[-1].get("end", seg.get("end", 0.0)))

    def edit_segment_text(self, index: int, new_text: str) -> bool:
        """Replace a segment's text. Words that are unchanged keep their Whisper timing and probability;
        changed/inserted words get timings interpolated inside the span they replace, probability 1.0
        (checked by a person) and "edited": true. Returns False when nothing changed."""
        import difflib

        seg = self.segments[index]
        old_text = (seg.get("text") or "").strip()
        tokens = re.findall(r"\S+", new_text)
        if " ".join(tokens) == " ".join(old_text.split()):
            return False
        old_words = seg.get("words") or []
        if not old_words:
            seg["text"] = " " + " ".join(tokens)
            seg["edited"] = True
            self.log_edit("edit_text", segment=index, old=old_text, new=" ".join(tokens))
            return True

        old_tokens = [str(w.get("word", "")).strip() for w in old_words]
        seg_start, seg_end = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        new_words: List[Dict] = []
        matcher = difflib.SequenceMatcher(a=old_tokens, b=tokens, autojunk=False)
        for op, i1, i2, j1, j2 in matcher.get_opcodes():
            if op == "equal":
                new_words.extend(dict(old_words[i1 + k]) for k in range(i2 - i1))
                continue
            if j2 == j1:  # pure deletion
                continue
            if i2 > i1:
                t0, t1 = float(old_words[i1]["start"]), float(old_words[i2 - 1]["end"])
            else:  # pure insertion: fit between neighbours
                t0 = float(new_words[-1]["end"]) if new_words else seg_start
                t1 = float(old_words[i1]["start"]) if i1 < len(old_words) else seg_end
                if t1 < t0:
                    t1 = t0
            n = j2 - j1
            for k in range(n):
                new_words.append({
                    "word": " " + tokens[j1 + k],
                    "start": round(t0 + (t1 - t0) * k / n, 3),
                    "end": round(t0 + (t1 - t0) * (k + 1) / n, 3),
                    "probability": 1.0,
                    "edited": True,
                })
        if not new_words:
            return False
        seg["words"] = new_words
        self._rebuild_text(seg)
        seg["edited"] = True
        self.log_edit("edit_text", segment=index, old=old_text, new=seg["text"].strip())
        return True

    def split_segment(self, index: int, word_index: int) -> bool:
        """Split before word `word_index`: words[:k] stay, words[k:] become a new segment (same speaker)."""
        seg = self.segments[index]
        words = seg.get("words") or []
        if not (0 < word_index < len(words)):
            return False
        second = {k: v for k, v in seg.items() if k not in ("words", "text", "id")}
        second["words"] = [dict(w) for w in words[word_index:]]
        seg["words"] = words[:word_index]
        self._rebuild_text(seg)
        self._rebuild_text(second)
        self.segments.insert(index + 1, second)
        self.log_edit("split_segment", segment=index, at=second["start"])
        return True

    def insert_segment(self, start: float, end: float, text: str, speaker: Optional[str] = None) -> int:
        """Add speech the transcription missed. Words are spread evenly over [start, end], marked as typed by a
        person (probability 1.0, edited). Inserted in time order; returns the new segment's index."""
        tokens = re.findall(r"\S+", text or "")
        if not tokens:
            raise ValueError("The new segment needs some text.")
        start = max(0.0, float(start))
        end = max(start + 0.1, float(end))
        n = len(tokens)
        words = [{"word": " " + t, "start": round(start + (end - start) * k / n, 3), "end": round(start + (end - start) * (k + 1) / n, 3),
                  "probability": 1.0, "edited": True} for k, t in enumerate(tokens)]
        seg: Dict = {"start": round(start, 3), "end": round(end, 3), "text": " " + " ".join(tokens), "words": words, "edited": True, "inserted": True}
        speaker = (speaker or "").strip()
        if speaker:
            seg["speaker"] = speaker
            seg["speaker_manual"] = True
            roster = self.roster()
            if speaker not in roster:
                self.data["speakers"] = roster + [speaker]
        idx = next((i for i, sg in enumerate(self.segments) if float(sg.get("start", 0.0)) > start), len(self.segments))
        self.segments.insert(idx, seg)
        self.log_edit("insert_segment", segment=idx, start=seg["start"], end=seg["end"], text=seg["text"].strip(), speaker=speaker or None)
        return idx

    def sync_text_with_words(self) -> int:
        changed = sync_text_with_words(self.segments)
        if changed:
            self.log_edit("sync_text_with_words", segments=changed,
                          note="segment text replaced by its timed words; Whisper's differing text kept as text_whisper")
        return changed

    def set_checked(self, index: int, checked: bool = True) -> bool:
        seg = self.segments[index]
        if bool(seg.get("checked")) == bool(checked):
            return False
        if checked:
            seg["checked"] = True
            seg["checked_at"] = now_iso()
        else:
            seg.pop("checked", None)
            seg.pop("checked_at", None)
        return True

    def set_all_checked(self, checked: bool = True) -> int:
        """Every segment that is not cut marked checked (or not checked). Returns how many changed."""
        n = sum(1 for i, seg in enumerate(self.segments)
                if not is_blank_text(seg.get("text")) and not self.is_segment_cut(i) and self.set_checked(i, checked))
        if n:
            self.log_edit("check_all" if checked else "uncheck_all", segments=n)
        return n

    # ----- cuts (parts left out of exports and of a trimmed video; never deleted) -----
    @property
    def cuts(self) -> List[Tuple[float, float]]:
        return cutlib.normalize(self.data.get("cuts") or [])

    def set_cuts(self, ranges) -> None:
        self.data["cuts"] = [[round(a, 3), round(b, 3)] for a, b in cutlib.normalize(ranges)]

    def is_segment_cut(self, index: int) -> bool:
        return 0 <= index < len(self.segments) and cutlib.segment_is_cut(self.segments[index], self.cuts)

    def kept_segments(self) -> List[Dict]:
        cuts = self.cuts
        return [seg for seg in self.segments if not cutlib.segment_is_cut(seg, cuts)] if cuts else list(self.segments)

    @staticmethod
    def _runs(indices) -> List[Tuple[int, int]]:
        """[3, 4, 5, 9] -> [(3, 5), (9, 9)]: consecutive segments are cut as one range (with the pauses between them)."""
        runs: List[Tuple[int, int]] = []
        for i in sorted(set(indices)):
            if runs and i == runs[-1][1] + 1:
                runs[-1] = (runs[-1][0], i)
            else:
                runs.append((i, i))
        return runs

    def cut_segments(self, indices) -> int:
        """Cut these segments (consecutive ones together with the pauses between them). Returns how many were newly cut."""
        segs = self.segments
        valid = [i for i in indices if 0 <= i < len(segs)]
        before = sum(1 for i in valid if self.is_segment_cut(i))
        ranges = list(self.cuts)
        for a, b in self._runs(valid):
            ranges.append((float(segs[a].get("start", 0.0)), float(segs[b].get("end", 0.0))))
        self.set_cuts(ranges)
        n = sum(1 for i in valid if self.is_segment_cut(i)) - before
        if n:
            self.log_edit("cut", segments=[i + 1 for i in valid], cuts=self.data["cuts"])
        return n

    def restore_segments(self, indices) -> int:
        segs = self.segments
        valid = [i for i in indices if 0 <= i < len(segs)]
        before = sum(1 for i in valid if self.is_segment_cut(i))
        ranges = self.cuts
        for a, b in self._runs(valid):
            ranges = cutlib.subtract(ranges, float(segs[a].get("start", 0.0)), float(segs[b].get("end", 0.0)))
        self.set_cuts(ranges)
        n = before - sum(1 for i in valid if self.is_segment_cut(i))
        if n:
            self.log_edit("restore_cut", segments=[i + 1 for i in valid], cuts=self.data["cuts"])
        return n

    def cut_range(self, start: float, end: float) -> None:
        self.set_cuts(self.cuts + [(start, end)])
        self.log_edit("cut_range", start=round(start, 3), end=round(end, 3))

    # ----- episodes (interviews, activity phases …): labelled stretches, nothing removed -----
    @property
    def episodes(self) -> List[Dict]:
        return sorted((eplib.normalize(e) for e in self.data.get("episodes") or []), key=lambda e: (e["start"], -e["end"]))

    def _set_episodes(self, eps: List[Dict]) -> None:
        self.data["episodes"] = [eplib.normalize(e) for e in sorted(eps, key=lambda e: (float(e["start"]), -float(e["end"])))]

    def add_episode(self, type_: str, label: str, start: float, end: float, approx: bool = False,
                    source: Optional[Dict] = None, note: str = "") -> str:
        ep = eplib.normalize({"type": type_, "label": label.strip(), "start": start, "end": end, "approx": bool(approx),
                              "note": note})
        if source:
            ep["source"] = source
        self._set_episodes(self.episodes + [ep])
        self.log_edit("add_episode", id=ep["id"], type=ep["type"], label=ep["label"], start=ep["start"], end=ep["end"])
        return ep["id"]

    def get_episode(self, ep_id: str) -> Optional[Dict]:
        return next((e for e in self.episodes if e["id"] == ep_id), None)

    def update_episode(self, ep_id: str, **fields) -> bool:
        eps = self.episodes
        for e in eps:
            if e["id"] == ep_id:
                e.update({k: v for k, v in fields.items() if k in ("type", "label", "start", "end", "approx", "note", "source")})
                self._set_episodes(eps)
                if "start" in fields or "end" in fields:  # its codes follow it
                    for c in self.data.get("codings") or []:
                        if c.get("episode") == ep_id:
                            c["start"], c["end"] = round(float(e["start"]), 3), round(float(e["end"]), 3)
                self.log_edit("update_episode", id=ep_id, **{k: v for k, v in fields.items() if k != "source"})
                return True
        return False

    def episode_codes(self, ep_id: str) -> List[Dict]:
        """The codings of an episode: time codings over it, moving and going with it (like a picture's)."""
        return [c for c in self.data.get("codings") or [] if c.get("episode") == ep_id]

    def code_episode(self, ep_id: str, code: str) -> Optional[str]:
        from condense.core import coding as cod
        e = self.get_episode(ep_id)
        if e is None:
            return None
        for c in self.episode_codes(ep_id):
            if c["code"] == code:
                return c["id"]
        kid = cod.add_coding(self, code, e["start"], e["end"], memo=f"▶ {e['type']} {e.get('label') or ''}".strip())
        cod.get_coding(self, kid)["episode"] = ep_id
        return kid

    def uncode_episode(self, ep_id: str, code: str) -> bool:
        from condense.core import coding as cod
        hit = [c["id"] for c in self.episode_codes(ep_id) if c["code"] == code]
        return any([cod.remove_coding(self, k) for k in hit])

    def remove_episode(self, ep_id: str) -> bool:
        eps = self.episodes
        keep = [e for e in eps if e["id"] != ep_id]
        if len(keep) == len(eps):
            return False
        self._set_episodes(keep)
        if any(c.get("episode") == ep_id for c in self.data.get("codings") or []):  # and its codes
            self.data["codings"] = [c for c in self.data.get("codings") or [] if c.get("episode") != ep_id]
        self.log_edit("remove_episode", id=ep_id)
        return True

    NEAR_PAD = 900.0  # s: no segment is longer (a search starts this much earlier)

    def segment_starts(self) -> List[float]:
        """The segments' start times, in order — kept until the segments change (count, first start or last end)."""
        segs = self.segments
        sig = (id(segs), len(segs), segs[0].get("start") if segs else None, segs[-1].get("end") if segs else None)
        hit = self.__dict__.get("_starts")
        if hit is None or hit[0] != sig:
            starts = [float(s.get("start", 0.0)) for s in segs]
            ordered = all(starts[i] <= starts[i + 1] for i in range(len(starts) - 1))
            hit = self._starts = (sig, starts, ordered)
        return hit[1] if hit[2] else []

    def segments_near(self, a: float, b: float) -> range:
        """The indices of the segments that may overlap [a, b]: found by binary search, not by going through all."""
        import bisect
        starts = self.segment_starts()
        if not starts and self.segments:
            return range(len(self.segments))  # (not in time order: all of them)
        lo = bisect.bisect_left(starts, a - self.NEAR_PAD)
        hi = bisect.bisect_right(starts, b)
        return range(lo, hi)

    def episode_segments(self, ep: Dict) -> List[int]:
        segs = self.segments
        return [i for i in self.segments_near(ep["start"], ep["end"]) if eplib.segment_in(segs[i], ep)]

    def checked_fraction(self) -> float:
        """Share of speech (by duration) in segments marked as checked; cut parts do not count."""
        total = done = 0.0
        for seg in self.kept_segments():
            dur = max(0.1, float(seg.get("end", 0.0)) - float(seg.get("start", 0.0)))
            total += dur
            if seg.get("checked"):
                done += dur
        return done / total if total else 0.0

    def replace_range(self, start: float, end: float, new_segments: List[Dict], info: Dict) -> Tuple[int, int]:
        """Replace the segments whose midpoint lies in [start, end] by new_segments (already on this timeline).
        New segments take the speaker they overlap most among the replaced ones (unless info['speaker'] forces one)."""
        mid = lambda sg: (float(sg.get("start", 0.0)) + float(sg.get("end", 0.0))) / 2
        idx = [i for i, sg in enumerate(self.segments) if start <= mid(sg) <= end]
        old = [self.segments[i] for i in idx]
        forced = (info.get("speaker") or "").strip()
        for sg in new_segments:
            if forced:
                sg["speaker"], sg["speaker_manual"] = forced, True
            elif old:
                def overlap(o):
                    return min(float(o["end"]), float(sg["end"])) - max(float(o["start"]), float(sg["start"]))
                best = max(old, key=overlap)
                if best.get("speaker"):
                    sg["speaker"] = best["speaker"]
                    if best.get("speaker_manual"):
                        sg["speaker_manual"] = True
            sg["retranscribed"] = {k: info.get(k) for k in ("model", "language", "task", "backend")}
            sg["retranscribed"]["at"] = now_iso()
        at = idx[0] if idx else next((i for i, sg in enumerate(self.segments) if float(sg.get("start", 0.0)) > start), len(self.segments))
        for i in reversed(idx):
            del self.segments[i]
        self.segments[at:at] = new_segments
        if forced and forced not in self.roster():
            self.data["speakers"] = self.roster() + [forced]
        self.log_edit("retranscribe", start=round(start, 3), end=round(end, 3), **{k: info.get(k) for k in ("model", "language", "task", "backend")},
                      old_text=[(o.get("text") or "").strip() for o in old], new_text=[(n.get("text") or "").strip() for n in new_segments])
        return len(old), len(new_segments)

    def apply_speaker_labels(self, labels: List[Optional[str]], keep_manual: bool, info: Dict) -> Dict[str, int]:
        """Apply new speaker labels (one per segment, same order). New labels are mapped onto the names already in
        use wherever they overlap most, so 'Robin' stays 'Robin'; hand-assigned speakers are kept if asked."""
        from collections import defaultdict

        overlap: Dict[Tuple[str, str], float] = defaultdict(float)
        for seg, lab in zip(self.segments, labels):
            if lab and seg.get("speaker"):
                overlap[(lab, seg["speaker"])] += max(0.1, float(seg.get("end", 0)) - float(seg.get("start", 0)))
        mapping: Dict[str, str] = {}
        used = set()
        for (lab, name), _w in sorted(overlap.items(), key=lambda kv: -kv[1]):
            if lab not in mapping and name not in used:
                mapping[lab] = name
                used.add(name)
        taken = set(self.roster()) | used
        for lab in sorted({l for l in labels if l}):
            if lab not in mapping:
                name, k = lab, 2
                while name in taken:
                    name, k = f"{lab}_{k}", k + 1
                mapping[lab] = name
                taken.add(name)
        changed = kept = 0
        for seg, lab in zip(self.segments, labels):
            if not lab:
                continue
            if keep_manual and seg.get("speaker_manual"):
                kept += 1
                continue
            name = mapping[lab]
            if seg.get("speaker") != name:
                seg["speaker"] = name
                seg.pop("speaker_manual", None)
                changed += 1
        roster = self.roster()
        self.data["speakers"] = roster
        self.log_edit("rerun_speaker_detection", method=info.get("method"), num_speakers=info.get("num_speakers"), changed=changed,
                      kept_manual=kept, mapping=mapping)
        return {"changed": changed, "kept": kept, "speakers": len(set(mapping.values()))}

    def remove_empty_segments(self) -> int:
        kept, removed = drop_empty_segments(self.segments)
        if removed:
            self.result["segments"] = kept
            self.log_edit("remove_empty_segments", count=removed)
        return removed

    def delete_segment(self, index: int) -> bool:
        if not (0 <= index < len(self.segments)):
            return False
        seg = self.segments.pop(index)
        self.log_edit("delete_segment", segment=index, start=seg.get("start"), text=(seg.get("text") or "").strip(), speaker=seg.get("speaker"))
        return True

    def merge_with_next(self, index: int) -> bool:
        if not (0 <= index < len(self.segments) - 1):
            return False
        a, b = self.segments[index], self.segments[index + 1]
        if (a.get("words") or []) and (b.get("words") or []):
            a["words"] = list(a["words"]) + list(b["words"])
            self._rebuild_text(a)
        else:
            a["text"] = " " + " ".join(x for x in ((a.get("text") or "").strip(), (b.get("text") or "").strip()) if x)
            a["end"] = b.get("end", a.get("end"))
        if a.get("speaker") != b.get("speaker"):
            a["speaker_merged_from"] = b.get("speaker")
        del self.segments[index + 1]
        self.log_edit("merge_segments", segment=index, merged_speaker=b.get("speaker"))
        return True

    # ----- notes on a segment: comments on its words (segment notes were retired in 0.38) -----
    def _notes_to_comments(self) -> int:
        """Segment notes of older files become comments on their segment's words ("segment": True), as Condense
        handles them now; saved with the next change. Returns how many."""
        n = 0
        for i, seg in enumerate(self.segments):
            note = seg.pop("note", None)
            if note:
                self._put_segment_comment(i, str(note))
                n += 1
        return n

    def _segment_comment(self, index: int, pos: Optional[Dict] = None) -> Optional[Dict]:
        words = [w for w in self.segments[index].get("words") or [] if w.get("wid")]
        first = words[0]["wid"] if words else None
        for c in self.data.get("codings") or []:
            if c.get("segment") and c.get("code") == "_comment":
                if first is not None and c.get("start_wid") == first:
                    return c
                if first is None and c.get("kind") == "time" and \
                        abs(float(c["start"]) - float(self.segments[index].get("start", 0.0))) < 1e-3:
                    return c
        return None

    def _put_segment_comment(self, index: int, text: str) -> None:
        seg = self.segments[index]
        words = [w for w in seg.get("words") or [] if w.get("wid")]
        c = {"id": "k" + uuid.uuid4().hex[:10], "code": "_comment", "memo": text, "segment": True, "created": now_iso(),
             "start": round(float(words[0]["start"] if words else seg.get("start", 0.0)), 3),
             "end": round(float(words[-1]["end"] if words else seg.get("end", 0.0)), 3)}
        if words:
            c["start_wid"], c["end_wid"] = words[0]["wid"], words[-1]["wid"]
        else:
            c["kind"] = "time"
        self.data.setdefault("codings", []).append(c)

    def segment_notes(self) -> Dict[int, str]:
        """{segment index: its note} — the comments made on whole segments (the ✎ box under a segment)."""
        out: Dict[int, str] = {}
        cs = [c for c in self.data.get("codings") or [] if c.get("segment") and c.get("code") == "_comment" and c.get("memo")]
        if not cs:
            return out
        pos = self.word_positions()
        starts = [float(s.get("start", 0.0)) for s in self.segments]
        for c in cs:
            p = pos.get(c.get("start_wid")) if c.get("start_wid") else None
            if p is not None:
                out[p[0]] = c["memo"]
            elif c.get("kind") == "time":
                i = next((k for k, s0 in enumerate(starts) if abs(s0 - float(c["start"])) < 1e-3), None)
                if i is not None:
                    out[i] = c["memo"]
        return out

    def segment_note(self, index: int) -> str:
        if not (0 <= index < len(self.segments)):
            return ""
        c = self._segment_comment(index)
        return (c or {}).get("memo") or ""

    def set_segment_note(self, index: int, note: str) -> bool:
        """A note on a segment: a comment on its words (shown with ✎, exported as [Note: …] in TXT and paragraphs)."""
        if not (0 <= index < len(self.segments)):
            return False
        note = " ".join(str(note or "").split())
        c = self._segment_comment(index)
        if note == ((c or {}).get("memo") or ""):
            return False
        if c is not None and note:
            c["memo"] = note
        elif c is not None:
            self.data["codings"] = [x for x in self.data.get("codings") or [] if x is not c]
        else:
            self._put_segment_comment(index, note)
        self.log_edit("note", segment=index + 1, note=note)
        return True

    def set_segment_speaker(self, index: int, speaker: str) -> bool:
        seg = self.segments[index]
        speaker = speaker.strip()
        if not speaker or seg.get("speaker") == speaker:
            return False
        self.log_edit("set_speaker", segment=index, old=seg.get("speaker"), new=speaker)
        roster = self.roster()  # keep the speaker being replaced in the list, even if it now has no segments
        seg["speaker"] = speaker
        seg["speaker_manual"] = True
        if speaker not in roster:
            roster.append(speaker)
        self.data["speakers"] = roster
        return True

    def paragraphs(self, segments: Optional[List[Dict]] = None, cuts=None, include_cut: bool = False) -> List[Dict]:
        """Speaker turns: consecutive segments by the same speaker joined into one paragraph. A cut always starts a new
        paragraph (the text around it was not said in one go). Cut segments are left out, or with include_cut (the
        editor) kept as paragraphs of their own, marked "cut"."""
        cuts = self.cuts if cuts is None else cuts
        source = self.segments if segments is None else segments
        bounds = eplib.boundaries(self.episodes) if segments is None else []
        notes = self.segment_notes() if segments is None else {k: x["note"] for k, x in enumerate(source) if x.get("note")}
        out: List[Dict] = []
        for i, seg in enumerate(source):
            text = (seg.get("text") or "").strip()
            if is_blank_text(text):
                continue
            is_cut = bool(cuts) and cutlib.segment_is_cut(seg, cuts)
            if is_cut and not include_cut:
                continue
            spk = seg.get("speaker")
            start = float(seg.get("start", 0.0))
            joined = bool(out) and out[-1]["speaker"] == spk and out[-1]["cut"] == is_cut
            if joined and not is_cut and cuts and cutlib.cut_between(cuts, out[-1]["end"], start):
                joined = False
            if joined and bounds and any(out[-1]["end"] - 0.01 < t <= start + 0.01 for t in bounds):
                joined = False  # an interview or phase starts or ends here
            if joined:
                out[-1]["text"] += " " + text
                out[-1]["end"] = float(seg.get("end", out[-1]["end"]))
                out[-1]["segments"].append(i)
            else:
                out.append({"speaker": spk, "start": start, "end": float(seg.get("end", 0.0)), "text": text, "segments": [i],
                            "cut": is_cut, "notes": []})
            if notes.get(i):
                out[-1]["notes"].append(notes[i])
        return out

    # ----- exports -----
    def confidence_report(self, all_segments: bool = False) -> Dict:
        """Word confidence of the kept segments (exports), or of all segments in order (the editor needs the indices)."""
        t = self.thresholds
        segs = self.segments if all_segments else self.kept_segments()
        return RTFConfidenceWriter.analyze_confidence(dict(self.result, segments=segs), t["high"], t["medium"], t["poor"])

    def export_all(self) -> Dict[str, Path]:
        """All exports on the original recording's timeline (cut parts left out)."""
        return self._write_exports(self.export_segments(), self.export_paths(), self.base_name, self.paragraphs())

    def export_segments(self) -> List[Dict]:
        """The kept segments for writing files: copies, with each one's note ("note") from its segment comment."""
        notes = self.segment_notes()
        if not notes:
            return self.kept_segments()
        index = {id(s): i for i, s in enumerate(self.segments)}
        return [dict(s, note=notes[index[id(s)]]) if notes.get(index[id(s)]) else s for s in self.kept_segments()]

    def _episode_cuts(self, ep: Dict) -> List:
        """Everything outside the episode, plus what is cut inside it."""
        last = max((float(s.get("end", 0)) for s in self.segments), default=0)
        outside = [(0.0, ep["start"]), (ep["end"], max(ep["end"] + 1.0, last + 1))]
        return cutlib.normalize(list(self.cuts) + outside)

    def export_episode(self, ep: Dict, kept_actual, base_name: str, out_dir: Path) -> Dict[str, Path]:
        """Exports for one episode as its own recording: only what lies inside it (and is not cut), timed from its start."""
        return self.export_trimmed(kept_actual, base_name, out_dir, cuts=self._episode_cuts(ep))

    def episode_document(self, ep: Dict, kept_actual, base_name: str, out_dir: Path, clip: Path) -> "TranscriptDocument":
        """The episode as a transcript of its own clip, like one made by transcribing the clip: <out_dir>/<base_name>
        .transcript.json with what lies inside the episode (and is not cut), timed from the clip's start. Speakers,
        corrections, checked marks and notes come along; the provenance names the session transcript and the episode.
        Not saved yet. kept_actual: the interval of the source really written to the clip."""
        segs = cutlib.retime_segments(self.segments, self._episode_cuts(ep), cutlib.TimeMap(kept_actual))
        result = {k: v for k, v in self.result.items() if k != "segments"}
        result["segments"] = segs
        source_prov = self.data.get("provenance") or {}
        provenance = {
            "inputs": [{"path": str(clip)}],
            "episode_of": {"transcript": str(self.path), "episode": dict(ep), "kept_as_written": [list(k) for k in kept_actual],
                           "note": "Times in 'episode' are on the session recording; this transcript is timed to the clip."},
            "processing": {"episode_clip": {"file": Path(clip).name}},
            "whisper": source_prov.get("whisper"),
            "session_inputs": source_prov.get("inputs"),
        }
        doc = TranscriptDocument.create(out_dir, base_name, result, self.data.get("model", ""), self.data.get("export_formats") or {},
                                        self.data.get("confidence_thresholds") or {}, {"playback": str(clip), "video": str(clip)},
                                        provenance)
        roster = [n for n in self.roster() if any(sg.get("speaker") == n for sg in segs)]
        if roster:
            doc.data["speakers"] = roster
        if "next_wid" in self.data:
            doc.data["next_wid"] = self.data["next_wid"]  # word ids stay unique when words are added later
        doc.log_edit("from_episode", transcript=self.path.name, episode=ep.get("id"), label=ep.get("label"))
        return doc

    def backup_now(self) -> Optional[Path]:
        """A backup of the file as it is on disk, regardless of when the last one was made."""
        if not self.path.exists():
            return None
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dst = self.backup_dir / f"{self.base_name}.{datetime.now().strftime('%Y%m%d-%H%M%S')}{self.SUFFIX}"
        shutil.copy2(self.path, dst)
        return dst

    def export_trimmed(self, kept_actual, base_name: str, out_dir: Optional[Path] = None, cuts=None) -> Dict[str, Path]:
        """Exports for a trimmed recording: cut parts left out and every time moved onto the trimmed timeline.
        kept_actual: the intervals really written to the trimmed file (lossless cuts start at keyframes)."""
        tmap = cutlib.TimeMap(kept_actual)
        retimed = cutlib.retime_segments(self.segments, self.cuts if cuts is None else cuts, tmap)
        d = Path(out_dir) if out_dir else self.out_dir
        paths = {k: d / p.name.replace(self.base_name, base_name, 1) for k, p in self.export_paths().items()}
        return self._write_exports(retimed, paths, base_name, self.paragraphs(retimed, cuts=[]))

    def _write_exports(self, segs: List[Dict], paths: Dict[str, Path], title: str, paras: List[Dict]) -> Dict[str, Path]:
        formats = dict(self.DEFAULT_FORMATS, **(self.data.get("export_formats") or {}))
        created: Dict[str, Path] = {}
        if formats.get("srt"):
            RTFConfidenceWriter.write_srt(segs, paths["srt"])
            created["srt"] = paths["srt"]
        if formats.get("vtt"):
            RTFConfidenceWriter.write_vtt(segs, paths["vtt"])
            created["vtt"] = paths["vtt"]
        if formats.get("txt"):
            RTFConfidenceWriter.write_txt(segs, paths["txt"])
            created["txt"] = paths["txt"]
        if formats.get("rtf"):
            t = self.thresholds
            sources = (self.data.get("provenance") or {}).get("inputs") or []
            source_name = Path(sources[0]["path"]).name if sources else self.base_name
            RTFConfidenceWriter.write_rtf_with_confidence(
                dict(self.result, segments=segs), paths["rtf"], source_name, self.data.get("model", ""), t["high"], t["medium"], t["poor"]
            )
            created["rtf"] = paths["rtf"]
        if formats.get("para_rtf") or formats.get("para_txt"):
            if formats.get("para_rtf"):
                RTFConfidenceWriter.write_paragraphs_rtf(paras, paths["para_rtf"], title)
                created["para_rtf"] = paths["para_rtf"]
            if formats.get("para_txt"):
                RTFConfidenceWriter.write_paragraphs_txt(paras, paths["para_txt"])
                created["para_txt"] = paths["para_txt"]
        return created
