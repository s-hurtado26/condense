"""Interview clips cut out of a session before Condense, transcribed and checked on their own: their transcripts taken
over into the session at the place found by sound (core/align.py), and kept in step from then on.

Taking a clip over: the session's words in the clip's stretch [a, a + length) are replaced by the clip's segments —
speakers, checked marks, notes — shifted to the session's timeline; a session segment that runs over an edge is cut
there, so speech just before and after the interview stays. The clip's codings and comments come along. The clip's
words get the session's word ids, and the clip is written again with them, so both share ids from then on.

Once linked, the session leads: after every change of the session (and undo), push() writes its stretch into the clip
(text, speakers, checked marks, notes, codings and comments of that stretch). If the clip was changed on its own since,
it is not overwritten: the episode says so, and the clip can be taken over again.

The link is kept in the episode's source ({"clip", "transcript", "offset", "length", "linked"}) and in the clip
({"linked_session": {"transcript", "episode", "offset", "session_hash", "written_hash"}}).

Three ways an episode gets a video and a transcript of its own, all linked the same way, the session leading:
- an interview clip cut out before Condense, found in the recording by its sound (Find Interview Clips): its clock is
  the session's, shifted (offset, length);
- an episode exported as a clip (Export clip): the same, from the stretch written;
- a video of the session from another device (a phone filming an interview) made an episode of (source "video": its
  id): its clock is that video's, as it is synced (pieces, drift included). Its transcript is made from the session's
  stretch (make_linked), or — if the video was transcribed on its own — taken over (adopt with its clock).
Cut parts of the stretch go along as cuts, so the clip's exports leave them out as the session's do.
"""
import copy
import hashlib
import json
import uuid
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from condense.core import coding as cod
from condense.core import videolink
from condense.core.transcript import TranscriptDocument, now_iso

SEG_KEEP = ("speaker", "speaker_manual", "checked", "note", "language")  # what a segment carries besides text and time


def clip_transcript_for(clip: Path) -> Optional[Path]:
    """The Condense transcript of a clip: in the results folder named like it, next to it (Condense's default), else
    next to it with its name."""
    clip = Path(clip)
    sub = clip.parent / clip.stem
    for folder in (sub, clip.parent):
        if folder.is_dir():
            exact = folder / f"{clip.stem}{TranscriptDocument.SUFFIX}"
            if exact.exists():
                return exact
            if folder == sub:
                found = sorted(p for p in folder.glob(f"*{TranscriptDocument.SUFFIX}") if not p.name.startswith("."))
                if found:
                    return found[0]
    return None


def _text(words: List[Dict]) -> str:
    return "".join(str(w.get("word", "")) for w in words)


def _cut_segment(seg: Dict, words: List[Dict]) -> Dict:
    out = {k: copy.deepcopy(v) for k, v in seg.items() if k not in ("words", "text", "start", "end")}
    out["words"] = words
    out["text"] = _text(words)
    out["start"], out["end"] = float(words[0]["start"]), float(words[-1]["end"])
    return out


def stretch(doc, a: float, b: float) -> List[Dict]:
    """The segments of doc in the stretch [a, b): those at least half inside — the episode's own rule (core/episodes.py),
    so a sentence across an edge is whole in the one it mostly belongs to. Copies; times as on doc's timeline."""
    from condense.core import episodes as eplib
    span = {"start": a, "end": b}
    return [copy.deepcopy(seg) for seg in doc.segments if eplib.segment_in(seg, span)]


def _moved(segs: List[Dict], f: Callable[[float], float]) -> List[Dict]:
    for seg in segs:
        seg["start"] = round(f(float(seg["start"])), 3)
        seg["end"] = round(f(float(seg["end"])), 3)
        for w in seg.get("words") or []:
            w["start"] = round(f(float(w["start"])), 3)
            w["end"] = round(f(float(w["end"])), 3)
    return segs


def _shift(segs: List[Dict], dt: float) -> List[Dict]:
    return _moved(segs, lambda t: t + dt)


def codings_within(doc, a: float, b: float, resolved: Optional[List[Dict]] = None) -> List[Dict]:
    """Codings and comments that lie inside [a, b] (as resolved now: where their words are)."""
    pos = {r["id"]: r for r in (resolved if resolved is not None else cod.resolve(doc))}
    out = []
    for c in cod.codings(doc):
        r = pos.get(c["id"], c)
        if float(r["start"]) >= a - 0.05 and float(r["end"]) <= b + 0.05:
            out.append(copy.deepcopy(c))
    return out


def content_hash(segs: List[Dict], codings: List[Dict], cuts: Optional[List] = None) -> str:
    """What a stretch holds, on its own timeline (starting at 0): equal in the session and the clip when in step."""
    def seg_key(s):
        return {"t": round(float(s["start"]), 2), "e": round(float(s["end"]), 2), "x": s.get("text", ""),
                **{k: s.get(k) for k in SEG_KEEP if s.get(k) not in (None, False, "")},
                "w": [(w.get("wid"), w.get("word"), round(float(w["start"]), 2)) for w in s.get("words") or []]}

    def cod_key(c):
        return {k: (round(float(v), 2) if k in ("start", "end") else v) for k, v in sorted(c.items())
                if k in ("id", "code", "start", "end", "start_wid", "end_wid", "memo", "kind")}
    data = {"s": [seg_key(s) for s in segs], "c": sorted((cod_key(c) for c in codings), key=lambda c: c["id"])}
    if cuts:  # (only when there are: links made before cuts went along keep their hash)
        data["k"] = [[round(float(a), 2), round(float(b), 2)] for a, b in cuts]
    blob = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _relative(doc, a: float, b: float, resolved=None, to_clip: Optional[Callable[[float], float]] = None
              ) -> Tuple[List[Dict], List[Dict], List[List[float]]]:
    """doc's stretch [a, b), its codings and its cut parts, on the clip's clock (default: moved to start at 0)."""
    f = to_clip or (lambda t: max(0.0, t - a))
    segs = _moved(stretch(doc, a, b), f)
    cods = codings_within(doc, a, b, resolved)
    for c in cods:
        c["start"] = round(f(float(c["start"])), 3)
        c["end"] = round(f(float(c["end"])), 3)
    cuts = [[round(f(max(a, float(x))), 3), round(f(min(b, float(y))), 3)] for x, y in (getattr(doc, "cuts", None) or [])
            if float(y) > a and float(x) < b]
    return segs, cods, cuts


def video_of(session, ep: Dict) -> Optional[Dict]:
    """The session's video (from another device) an episode is of, if it is."""
    vid = (ep.get("source") or {}).get("video")
    return next((v for v in session.videos() if v["id"] == vid), None) if vid and hasattr(session, "videos") else None


def from_video_time(pieces, v: float) -> float:
    """The transcript time shown at video time v (the nearest piece's offset where no piece has it)."""
    if not pieces:
        return v
    for ts, vs, ln in pieces:
        if float(vs) <= v < float(vs) + float(ln):
            return float(ts) + (v - float(vs))
    best = min(pieces, key=lambda p: min(abs(v - float(p[1])), abs(v - float(p[1]) - float(p[2]))))
    return v - (float(best[1]) - float(best[0]))


def clock(session, ep: Dict) -> Tuple[float, float, Callable[[float], float], Callable[[float], float]]:
    """(a, b, to_clip, to_session): the episode's stretch of the session and the clip's clock — its video's, as synced,
    for an episode of a video from another device; else the session's, from where the clip was found or written."""
    v = video_of(session, ep)
    if v is not None:
        pieces = [list(p) for p in v.get("pieces") or []]
        return (float(ep["start"]), float(ep["end"]), lambda t: max(0.0, t + videolink.offset_at(pieces, t)),
                lambda x: from_video_time(pieces, x))
    a, length = _place(ep)
    return a, a + length, lambda t: max(0.0, t - a), lambda x: x + a


def _new_wid(doc) -> str:
    n = int(doc.data.get("next_wid") or 0)
    doc.data["next_wid"] = n + 1
    return f"w{n:x}"


def adopt(session, clip_doc, a: float, length: float, episode_id: str,
          to_session: Optional[Callable[[float], float]] = None) -> Dict:
    """Replace the session's stretch [a, a + length) by the clip's transcript (see the module's docstring); to_session:
    the clip's clock to the session's (default: + a). Returns {"removed": words, "added": segments, "codings": n}."""
    f = to_session or (lambda x: x + a)
    b = a + float(length)
    session.ensure_word_ids()
    clip_doc.ensure_word_ids()
    removed = 0
    kept: List[Dict] = []
    at = None
    for seg in session.segments:
        s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        if s1 <= a or s0 >= b:
            if at is None and s0 >= b:
                at = len(kept)
            kept.append(seg)
            continue
        words = seg.get("words") or []
        if not words:
            if a <= (s0 + s1) / 2 < b:
                removed += 1
                continue
            kept.append(seg)
            continue
        before = [w for w in words if float(w["start"]) < a]
        after = [w for w in words if float(w["start"]) >= b]
        removed += len(words) - len(before) - len(after)
        if before:
            kept.append(_cut_segment(seg, before))
        if at is None:
            at = len(kept)
        if after:
            kept.append(_cut_segment(seg, after))
    if at is None:
        at = len(kept)
    # the clip's words with the session's ids (a map, for its codings)
    wid_map: Dict[str, str] = {}
    new_segs = _moved(copy.deepcopy(clip_doc.segments), f)
    for seg in new_segs:
        for w in seg.get("words") or []:
            old = w.get("wid")
            w["wid"] = _new_wid(session)
            if old:
                wid_map[old] = w["wid"]
        seg["from_clip"] = episode_id
    kept[at:at] = new_segs
    session.segments[:] = kept
    n_cod = 0
    for c in cod.codings(clip_doc):
        nc = copy.deepcopy(c)
        nc["id"] = "k" + uuid.uuid4().hex[:10]
        nc["start"] = round(f(float(nc["start"])), 3)
        nc["end"] = round(f(float(nc["end"])), 3)
        for k in ("start_wid", "end_wid"):
            if nc.get(k):
                nc[k] = wid_map.get(nc[k])
        cod.codings(session).append(nc)
        n_cod += 1
    for name in sorted({s.get("speaker") for s in new_segs if s.get("speaker")}):
        if name not in session.roster():
            session.add_speaker(name)
    session.log_edit("take_over_clip", episode=episode_id, clip=clip_doc.path.name, start=round(a, 3), end=round(b, 3),
                     words_replaced=removed, segments=len(new_segs))
    return {"removed": removed, "added": len(new_segs), "codings": n_cod}


def linked_episodes(doc) -> List[Dict]:
    """The episodes kept in step with a transcript of their own (one of a video no longer in the session: not)."""
    return [e for e in doc.episodes if (e.get("source") or {}).get("linked") and (e.get("source") or {}).get("transcript")
            and (not e["source"].get("video") or video_of(doc, e) is not None)]


def push(session, ep: Dict, force: bool = False, resolved=None, backup: bool = True) -> str:
    """Write the session's stretch of a linked episode into its clip. 'same' (nothing to do), 'written', 'missing'
    (the clip's transcript is gone) or 'clip changed' (edited on its own since: not overwritten unless force)."""
    src = ep.get("source") or {}
    path = Path(src["transcript"])
    if not path.exists():
        return "missing"
    a, b, to_clip, _back = clock(session, ep)
    segs, cods, cuts = _relative(session, a, b, resolved, to_clip)
    h_session = content_hash(segs, cods, cuts)
    clip = TranscriptDocument.load(path)
    link = clip.data.get("linked_session") or {}
    if link.get("session_hash") == h_session and not force:
        return "same"
    if link.get("written_hash") and not force:
        if _clip_hash(clip) != link["written_hash"]:
            return "clip changed"
    write_into(session, ep, clip, segs, cods, cuts, h_session, a)
    clip.save(backup=backup)
    try:
        clip.export_all()  # (its TXT, SRT … next to it stay as the transcript is)
    except Exception:  # noqa: BLE001
        pass
    return "written"


def _clip_hash(clip) -> str:
    return content_hash(clip.segments, cod.codings(clip), clip.data.get("cuts") or [])


def write_into(session, ep: Dict, clip, segs, cods, cuts, h_session: str, a: float) -> None:
    clip.segments[:] = segs
    clip.data["codings"] = cods
    clip.data["cuts"] = cuts
    clip.data["next_wid"] = max(int(clip.data.get("next_wid") or 0), int(session.data.get("next_wid") or 0))
    roster = list(clip.data.get("speakers") or [])
    for name in [x.get("speaker") for x in segs]:
        if name and name not in roster:
            roster.append(name)
    if roster:
        clip.data["speakers"] = roster
    clip.data["linked_session"] = {"transcript": str(session.path), "episode": ep["id"], "offset": round(a, 3),
                                   "session_hash": h_session, "written_hash": content_hash(segs, cods, cuts), "at": now_iso()}
    clip.log_edit("from_session", transcript=session.path.name, episode=ep["id"])


def make_linked(session, ep: Dict, path: Path, video: Path) -> "TranscriptDocument":
    """A new transcript of the episode's own video at path, from the session's stretch (on the video's clock), linked
    (the episode's source must already say "video" or where the clip lies). Saved, with its exports."""
    a, b, to_clip, _back = clock(session, ep)
    segs, cods, cuts = _relative(session, a, b, None, to_clip)
    result = {k: v for k, v in session.result.items() if k != "segments"} if hasattr(session, "result") else {}
    result["segments"] = []
    prov = session.data.get("provenance") or {}
    clip = TranscriptDocument.create(Path(path).parent, Path(path).name[: -len(TranscriptDocument.SUFFIX)], result,
                                     session.data.get("model", ""), session.data.get("export_formats") or {},
                                     session.data.get("confidence_thresholds") or {},
                                     {"playback": str(video), "video": str(video)},
                                     {"inputs": [{"path": str(video)}], "whisper": prov.get("whisper"),
                                      "episode_of": {"transcript": str(session.path), "episode": ep["id"],
                                                     "note": "Written from the session's transcript, on this video's clock; "
                                                             "kept in step with the session."}})
    clip.data["next_wid"] = int(session.data.get("next_wid") or 0)
    write_into(session, ep, clip, segs, cods, cuts, content_hash(segs, cods, cuts), a)
    clip.save()
    try:
        clip.export_all()
    except Exception:  # noqa: BLE001
        pass
    return clip


def transcript_path_for(video: Path) -> Path:
    """Where the transcript of a video goes: in the folder named like it, next to it (as when it is transcribed)."""
    video = Path(video)
    return video.parent / video.stem / f"{video.stem}{TranscriptDocument.SUFFIX}"


def session_hash(session, ep: Dict, resolved=None) -> str:
    a, b, to_clip, _back = clock(session, ep)
    return content_hash(*_relative(session, a, b, resolved, to_clip))


def _place(ep: Dict) -> Tuple[float, float]:
    """Where the clip lies in the session: as found by its sound when it was linked (moving the episode's edges later
    doesn't move the clip's sound)."""
    src = ep.get("source") or {}
    a = float(src["offset"]) if src.get("offset") is not None else float(ep["start"])
    length = float(src.get("length") or (float(ep["end"]) - a))
    return a, length


def clip_state(ep: Dict) -> str:
    """How a linked clip stands, without writing: 'in step', 'clip changed' (edited on its own), 'missing'."""
    src = ep.get("source") or {}
    path = Path(src.get("transcript") or "")
    if not src.get("transcript") or not path.exists():
        return "missing"
    try:
        clip = TranscriptDocument.load(path)
    except Exception:
        return "missing"
    link = clip.data.get("linked_session") or {}
    if link.get("written_hash") and _clip_hash(clip) != link["written_hash"]:
        return "clip changed"
    return "in step"
