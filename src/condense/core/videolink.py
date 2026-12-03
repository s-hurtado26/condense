"""Link a video to a transcript afterwards, without re-encoding anything.

For when the editor has no video on the transcript's timeline: the recording was trimmed in LosslessCut and
transcribed without the Compress step (older versions did not keep the trimmed file), the video was moved or
renamed, or the picture comes from a separate camera that started earlier or later than the audio.

A link is a list of pieces [transcript_start, video_start, length]: inside a piece, transcript time t shows the video
at video_start + (t - transcript_start); transcript time outside every piece has no picture. The pieces are found by
matching the transcript's sound against the video's (see core/align.py), so the video file itself is never touched.
"""
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from condense.core import align

RATE = align.RATE
PROBE_S = 8.0        # seconds of sound compared at each anchor of a LosslessCut piece
SEARCH_S = 8.0       # how far (±) around the expected place an anchor is looked for (keyframe snapping, drift)
WHOLE_PROBE_S = 120.0
GOOD_ANCHOR = 0.6    # sample correlation of an anchor that counts as found


# ----- using a link -----------------------------------------------------------------------------------------------
def to_video_time(pieces: Optional[Sequence[Sequence[float]]], t: float) -> Tuple[Optional[float], Optional[float]]:
    """(video position for transcript time t, or None where the video has no picture for it;
    transcript time at which that answer changes: the end of t's piece, or the start of the next piece when t is in a
    gap; None = never). No pieces = the video is on the transcript's timeline."""
    if not pieces:
        return max(0.0, t), None
    for ts, vs, ln in sorted(pieces, key=lambda p: p[0]):
        if t < ts:
            return None, ts
        if t < ts + ln:
            return vs + (t - ts), ts + ln
    return None, None


def is_same_timeline(pieces: Optional[Sequence[Sequence[float]]], tolerance: float = 0.05) -> bool:
    """True if transcript time and video time are the same (no link, or one piece starting at 0 in both)."""
    if not pieces:
        return True
    return len(pieces) == 1 and abs(pieces[0][0]) <= tolerance and abs(pieces[0][1]) <= tolerance


# ----- finding a link ---------------------------------------------------------------------------------------------
def _locate(long_path: Path, short: np.ndarray, guess: float, window: float, stop=None) -> Tuple[float, float]:
    """Where the samples `short` start in long_path, searched within guess ± window. Returns (seconds, score -1..1)."""
    start = max(0.0, guess - window)
    seg = align._decode(long_path, start=start, duration=len(short) / RATE + (guess - start) + window, stop=stop)
    ncc = align._ncc(seg, short)
    if len(ncc) == 0:
        return guess, 0.0
    i = int(np.argmax(ncc))
    return start + i / RATE, float(ncc[i])


def match_losslesscut(transcript_audio: Path, video: Path, segments: Sequence[Sequence[float]], transcript_dur: float,
                      stop=None) -> Dict:
    """The transcript was made from these LosslessCut segments of `video`, joined. One piece per segment; where each
    one really starts is checked by its sound (stream-copy cuts start at the keyframe before the cut, so the trimmed
    file the transcript was made from was a little longer than the segments say)."""
    pieces: List[List[float]] = []
    scores: List[float] = []
    bound = 0.0          # where this segment starts on the transcript's timeline
    offset = 0.0         # video time - transcript time of the previous segment
    for s, e in segments:
        s, e = float(s), float(e)
        if e - s <= 0.05:
            continue
        nominal = s - bound  # video time - transcript time, if the trimmed file had started exactly at s
        offset = nominal
        probe_len = min(PROBE_S, e - s - 1.0)
        if probe_len >= 2.0:
            lead = min(0.5, (e - s - probe_len) / 2)
            sample = align._decode(video, start=s + lead, duration=probe_len, stop=stop)
            if len(sample) >= RATE:
                pos, score = _locate(transcript_audio, sample, (s + lead) - nominal, SEARCH_S, stop)
                scores.append(score)
                if score >= GOOD_ANCHOR:
                    offset = (s + lead) - pos
        pieces.append([round(bound, 3), round(bound + offset, 3), 0.0])
        bound = max(bound, e - offset)
    for i, p in enumerate(pieces):
        end = pieces[i + 1][0] if i + 1 < len(pieces) else max(transcript_dur, p[0])
        p[2] = round(max(0.0, end - p[0]), 3)
    found = [sc for sc in scores if sc >= GOOD_ANCHOR]
    return {"pieces": [p for p in pieces if p[2] > 0], "method": "losslesscut segments, checked by sound",
            "score": round(float(np.mean(scores)) if scores else 0.0, 3),
            "confident": bool(scores) and len(found) * 2 >= len(scores) and len(found) >= 1}


def _whole(session_path: Path, clip_path: Path, clip_len: float, stop=None, cache_dir=None, session_dur=None,
           on_progress=None) -> Dict:
    """Where clip_path starts inside session_path (envelope search on the first two minutes, then sample-exact)."""
    session = align.SessionAudio(session_path, cache_dir=cache_dir, stop=stop, duration=session_dur, on_progress=on_progress)
    head = align._decode(clip_path, duration=WHOLE_PROBE_S, stop=stop)
    probe = align.envelope(head)
    if len(probe) < 300:
        raise ValueError(f"{Path(clip_path).name} has under 3 seconds of sound to compare.")
    ncc = align._ncc(session.env, probe)
    if len(ncc) == 0:
        raise ValueError("The two files' sound could not be compared.")
    best = int(np.argmax(ncc))
    score = float(ncc[best])
    guard = max(300, len(probe) // 4)
    masked = ncc.copy()
    masked[max(0, best - guard): best + guard] = -1
    second = float(masked.max()) if masked.size and masked.max() > -1 else 0.0
    start = align._refine(session_path, head, best * align.HOP / RATE, stop)
    return {"start": round(start, 3), "score": round(score, 3), "margin": round(score - second, 3),
            "confident": score >= 0.8 and score - second >= 0.15, "clip_length": clip_len}


def match_whole(transcript_audio: Path, video: Path, transcript_dur: float, video_dur: float, stop=None, cache_dir=None,
                on_progress=None) -> Dict:
    """One offset: the transcript's sound is part of the video (camera started earlier), the video is part of the
    transcript (camera started later), or both are the same recording."""
    if video_dur >= transcript_dur - 1.0:
        r = _whole(video, transcript_audio, transcript_dur, stop, cache_dir, video_dur, on_progress)
        pieces = [[0.0, r["start"], round(transcript_dur, 3)]]
    else:
        r = _whole(transcript_audio, video, video_dur, stop, cache_dir, transcript_dur, on_progress)
        pieces = [[r["start"], 0.0, round(video_dur, 3)]]
    return {"pieces": pieces, "method": "matched by sound", "score": r["score"], "margin": r["margin"],
            "confident": r["confident"]}


def losslesscut_segments(provenance: Optional[Dict]) -> Optional[List[List[float]]]:
    """The LosslessCut segments a single-recording transcript was cut from, if any (not for merged recordings)."""
    proc = (provenance or {}).get("processing") or {}
    rec = proc.get("losslesscut")
    if not isinstance(rec, dict) or proc.get("merge"):
        return None
    segs = rec.get("segments_s") or []
    return [[float(s), float(e)] for s, e in segs] or None


def find_link(transcript_audio: Path, video: Path, transcript_dur: float, video_dur: float, provenance: Optional[Dict] = None,
              stop=None, cache_dir=None, on_status: Optional[Callable[[str], None]] = None,
              on_progress: Optional[Callable[[float], None]] = None) -> Dict:
    """How `video` lines up with the transcript. Returns {"pieces", "method", "score", "confident"}; pieces is None when
    the video is on the transcript's timeline already."""
    status = on_status or (lambda s: None)
    segs = losslesscut_segments(provenance)
    if segs and video_dur > transcript_dur + 0.5:
        status(f"Lining up the {len(segs)} LosslessCut segment(s) with {Path(video).name}…")
        r = match_losslesscut(transcript_audio, video, segs, transcript_dur, stop)
        if r["confident"]:
            return r
    status(f"Comparing the sound of {Path(video).name} with the transcript's…")
    r = match_whole(transcript_audio, video, transcript_dur, video_dur, stop, cache_dir, on_progress)
    if r["confident"] and is_same_timeline(r["pieces"], tolerance=0.1):
        r = dict(r, pieces=None, method="same timeline (checked by sound)")
    return r


# ----- more videos of the same session (another camera, an iPad's screen recording, a phone) ----------------------
DRIFT_STEP_S = 600.0   # how often a long video's sync is checked again (two devices' clocks drift apart)
DRIFT_SEARCH_S = 3.0   # ± around the expected place
DRIFT_PROBE_S = 20.0   # seconds of sound compared there (their loudness: a stretched clock blurs the samples themselves)


def _locate_envelope(long_path: Path, short: np.ndarray, guess: float, window: float, stop=None) -> Tuple[float, float]:
    """Like _locate, by the loudness every 10 ms instead of the samples: still found when one device's clock runs
    a little slow or fast (the samples no longer line up over a few seconds; the loudness does)."""
    start = max(0.0, guess - window)
    seg = align._decode(long_path, start=start, duration=len(short) / RATE + (guess - start) + window, stop=stop)
    ncc = align._ncc(align.envelope(seg), align.envelope(short))
    if len(ncc) == 0:
        return guess, 0.0
    i = int(np.argmax(ncc))
    return start + i * align.HOP / RATE, float(ncc[i])


def offset_pieces(offset: float, transcript_dur: float, video_dur: float) -> List[List[float]]:
    """One piece for a video whose time is transcript time + offset (offset > 0: the video started earlier). Only the
    stretch both cover; [] when they don't overlap."""
    t0 = max(0.0, -offset)
    t1 = min(transcript_dur, video_dur - offset) if video_dur > 0 else transcript_dur
    if t1 - t0 <= 0.05:
        return []
    return [[round(t0, 3), round(t0 + offset, 3), round(t1 - t0, 3)]]


def offset_at(pieces: Optional[Sequence[Sequence[float]]], t: float) -> float:
    """video time - transcript time at transcript time t (the nearest piece's, outside the pieces)."""
    if not pieces:
        return 0.0
    best = min(pieces, key=lambda p: 0.0 if p[0] <= t <= p[0] + p[2] else min(abs(t - p[0]), abs(t - p[0] - p[2])))
    return float(best[1]) - float(best[0])


def shift_pieces(pieces: Sequence[Sequence[float]], delta: float) -> List[List[float]]:
    """The video shown delta seconds later (delta > 0: what was at transcript time t is now at t + delta). Pieces keep
    their transcript stretch; a piece that would start before the video's own start is shortened."""
    out: List[List[float]] = []
    for ts, vs, ln in pieces:
        vs2 = float(vs) - delta
        ts2, ln2 = float(ts), float(ln)
        if vs2 < 0:
            ts2, ln2, vs2 = ts2 - vs2, ln2 + vs2, 0.0
        if ln2 > 0.05:
            out.append([round(ts2, 3), round(vs2, 3), round(ln2, 3)])
    return out


def covered(pieces: Optional[Sequence[Sequence[float]]], transcript_dur: float) -> List[Tuple[float, float]]:
    """The stretches of transcript time this video has a picture for (merged, in order)."""
    if not pieces:
        return [(0.0, transcript_dur)]
    spans = sorted((float(p[0]), float(p[0]) + float(p[2])) for p in pieces)
    out: List[Tuple[float, float]] = []
    for a, b in spans:
        if out and a <= out[-1][1] + 0.5:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def follow_drift(transcript_audio: Path, video: Path, pieces: List[List[float]], stop=None,
                 step: float = DRIFT_STEP_S, on_progress: Optional[Callable[[float], None]] = None) -> Tuple[List[List[float]], List[Dict]]:
    """A long single-piece link checked again every `step` seconds by the sound; where the devices' clocks drifted apart,
    the piece is split so each part has its own offset. Returns (pieces, the checks made). Unchanged when the sound
    can't be found again (an iPad without its microphone, say)."""
    if len(pieces) != 1 or pieces[0][2] < 2 * step:
        return pieces, []
    ts, vs, ln = pieces[0]
    base = vs - ts
    anchors = [ts + k * step for k in range(1, int(ln // step))]
    checks: List[Dict] = []
    offsets = [(ts, base)]
    for n, t in enumerate(anchors):
        if stop is not None and stop.is_set():
            raise InterruptedError("Cancelled.")
        if on_progress:
            on_progress((n + 1) / (len(anchors) + 1))
        probe = align._decode(transcript_audio, start=t, duration=DRIFT_PROBE_S, stop=stop)
        if len(probe) < RATE * 4:
            continue
        expect = t + offsets[-1][1]
        found, score = _locate_envelope(video, probe, expect, DRIFT_SEARCH_S, stop)
        checks.append({"t": round(t, 3), "offset": round(found - t, 3), "score": round(score, 3)})
        if score >= GOOD_ANCHOR:
            offsets.append((t, found - t))
    if len(offsets) < 2 or max(abs(o - base) for _, o in offsets) < 0.08:
        return pieces, checks  # no drift worth splitting for (under ~2 frames)
    out: List[List[float]] = []
    for i, (t, off) in enumerate(offsets):  # each anchor's offset holds from halfway to the previous one
        a = ts if i == 0 else (offsets[i - 1][0] + t) / 2
        b = ts + ln if i == len(offsets) - 1 else (t + offsets[i + 1][0]) / 2
        out.append([round(a, 3), round(a + off, 3), round(b - a, 3)])
    return [p for p in out if p[1] >= 0 and p[2] > 0.05] or pieces, checks


def find_extra_link(transcript_audio: Path, video: Path, transcript_dur: float, video_dur: float, stop=None,
                    cache_dir=None, on_status: Optional[Callable[[str], None]] = None,
                    on_progress: Optional[Callable[[float], None]] = None) -> Dict:
    """Where another device's video of the session sits on the transcript's timeline, by sound: one offset (the video
    may start earlier or later, and cover only part), then checked again along the way for drift. Returns
    {"pieces", "method", "score", "confident", "drift_checks"} — pieces always given (never None)."""
    status = on_status or (lambda s: None)
    status(f"Comparing the sound of {Path(video).name} with the transcript's…")
    r = match_whole(transcript_audio, video, transcript_dur, video_dur, stop, cache_dir, on_progress)
    pieces = offset_pieces(r["pieces"][0][1] - r["pieces"][0][0], transcript_dur, video_dur)
    checks: List[Dict] = []
    if r["confident"] and pieces:
        status(f"Checking {Path(video).name} along the way (devices' clocks drift apart)…")
        pieces, checks = follow_drift(transcript_audio, video, pieces, stop)
    return dict(r, pieces=pieces, drift_checks=checks)



def two_point_pieces(t1: float, v1: float, t2: float, v2: float, transcript_dur: float, video_dur: float,
                     step: float = 30.0) -> List[List[float]]:
    """A video synced by hand at two moments far apart (transcript t1 ↔ video v1, t2 ↔ v2): its clock runs at its own
    speed between them (drift), so the offset changes along the way — as pieces of `step` seconds, each with the
    offset of its middle. Before t1 and after t2 the same speed goes on."""
    if abs(t2 - t1) < 1.0:
        return offset_pieces(v1 - t1, transcript_dur, video_dur)
    rate = (v2 - v1) / (t2 - t1)
    if abs(rate - 1.0) > 1e-9:  # pieces short enough that the picture is never more than ~0.02 s off within one
        step = min(step, max(1.0, 0.04 / abs(rate - 1.0)))

    def vt(t):
        return v1 + (t - t1) * rate
    ts = max(0.0, t1 - v1 / rate) if rate > 0 else 0.0            # where the video starts, in transcript time
    te = min(transcript_dur, t1 + (video_dur - v1) / rate) if rate > 0 and video_dur > 0 else transcript_dur
    out: List[List[float]] = []
    c = ts
    while c < te - 0.05:
        e = min(te, c + step)
        mid = (c + e) / 2
        off = vt(mid) - mid
        start_v = c + off
        if start_v >= 0:
            out.append([round(c, 3), round(start_v, 3), round(e - c, 3)])
        c = e
    return out
