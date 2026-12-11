"""Subtitles on the video: the words being said at a moment, as from the transcript — the segment's speaker and a
line or two of its words (a long segment is shown a part at a time, like an SRT's lines), with the word now.
"""
import bisect
from typing import Dict, List, Optional, Sequence, Tuple

MAX_CHARS = 84   # two lines of about 42, as in subtitles
HOLD_S = 0.6     # a line stays this long after its segment ends (short pauses don't blink)


def _chunks(words: List[str], max_chars: int) -> List[List[int]]:
    out: List[List[int]] = []
    cur: List[int] = []
    n = 0
    for i, w in enumerate(words):
        add = len(w) + (1 if cur else 0)
        if cur and n + add > max_chars:
            out.append(cur)
            cur, n = [], 0
            add = len(w)
        cur.append(i)
        n += add
    if cur:
        out.append(cur)
    return out


def caption_at(doc, pos: float, max_chars: int = MAX_CHARS, hold: float = HOLD_S) -> Optional[Dict]:
    """{"speaker", "words": [text], "cur": index of the word now in words (-1: between words), "key"} or None (nobody
    speaks here, or the segment is cut)."""
    segs = doc.segments
    if not segs:
        return None
    starts = doc.segment_starts() if hasattr(doc, "segment_starts") else [float(s.get("start", 0.0)) for s in segs]
    i = bisect.bisect_right(starts, pos) - 1
    if i < 0:
        return None
    seg = segs[i]
    if pos > float(seg.get("end", 0.0)) + hold:
        return None
    if hasattr(doc, "is_segment_cut") and doc.is_segment_cut(i):
        return None
    ws = [w for w in seg.get("words") or [] if str(w.get("word", "")).strip()]
    words = [str(w.get("word", "")).strip() for w in ws] if ws else str(seg.get("text", "")).split()
    if not words:
        return None
    cur = -1
    if ws:
        k = bisect.bisect_right([float(w.get("start", 0.0)) for w in ws], pos) - 1
        cur = k if k >= 0 and pos <= float(ws[k].get("end", ws[k].get("start", 0.0))) + 0.25 else -1
        anchor = max(0, k)
    else:
        span = max(1e-6, float(seg.get("end", 0.0)) - float(seg.get("start", 0.0)))
        anchor = min(len(words) - 1, int((pos - float(seg.get("start", 0.0))) / span * len(words)))
    parts = _chunks(words, max_chars)
    ci = next((n for n, c in enumerate(parts) if anchor in c), len(parts) - 1)
    part = parts[ci]
    return {"speaker": str(seg.get("speaker") or ""), "words": [words[j] for j in part],
            "cur": part.index(cur) if cur in part else -1, "key": (i, ci, cur)}


def around(starts: Sequence[float], at: float, n: int = 7) -> Tuple[int, List[int]]:
    """The segment said at `at` (by its start; a few hundredths early still counts) and the n segments to list around
    it, as many before as fit (sync by hand's words under each picture). starts: the segments' starts, in order."""
    if not starts:
        return 0, []
    i = max(0, bisect.bisect_right(starts, at + 0.05) - 1)
    lo = max(0, min(i - n // 2, len(starts) - n))
    return i, list(range(lo, min(len(starts), lo + n)))


def find_after(texts: Sequence[str], starts: Sequence[float], at: float, query: str) -> Optional[int]:
    """The first segment after `at` whose text has the words (case aside), going round to the start; None if none."""
    q = query.strip().lower()
    if not q or not texts:
        return None
    i = bisect.bisect_right(starts, at + 0.05)
    n = len(texts)
    return next(((i + k) % n for k in range(n) if q in str(texts[(i + k) % n]).lower()), None)
