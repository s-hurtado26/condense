"""Coded passages across a project: every coding of the chosen codes in the chosen transcripts, as rows of a table —
with where it is (Day, Group … from the folders, the transcript, the time, the workshop section, the episode), who
speaks in it, the passage and the memo — and the counts: how often each code is used per transcript, Group or Day
(and how long it lasts), and which codes overlap.

Reading a project's transcripts takes a while, so the rows of each transcript are kept by its file's size and time
(RowsCache): opening the view again, or after a change in one transcript, reads only what changed.
"""
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from condense.core import coding as cod

PASSAGE_CHARS = 400


def _rows_of(doc, path: Path, levels: Sequence[Tuple[str, str]], ttype: str, sections: Sequence[Dict]) -> List[Dict]:
    from condense.core import sections as seclib
    out = []
    episodes = doc.episodes
    for r in cod.resolve(doc):
        if r["code"] == cod.COMMENT or r.get("orphan"):
            continue
        a, b = float(r["start"]), float(r["end"])
        eps = [e for e in episodes if float(e["start"]) <= a + 0.01 < float(e["end"]) + 0.01]
        sec = seclib.at(list(sections), a) if sections else None
        passage = cod.coded_text(doc, r) if r.get("words") else ""
        out.append({"id": r["id"], "code": r["code"], "path": str(path), "name": doc.base_name, "levels": list(levels),
                    "type": ttype, "start": a, "end": b, "kind": r.get("kind") or "words",
                    "speakers": ", ".join(cod.speakers_of(doc, r)), "passage": passage[:PASSAGE_CHARS],
                    "memo": r.get("memo") or "", "episode": " / ".join(f"{e['type']} {e.get('label') or ''}".strip() for e in eps),
                    "section": sec["name"] if sec else "", "picture": r.get("picture"), "episode_id": r.get("episode")})
    return out


class RowsCache:
    """{path: (size, mtime, rows)} in memory (a project view opened again reads only the changed transcripts)."""

    def __init__(self):
        self.data: Dict[str, Tuple[int, float, List[Dict]]] = {}

    def get(self, path: Path) -> Optional[List[Dict]]:
        try:
            st = Path(path).stat()
        except OSError:
            return None
        hit = self.data.get(str(path))
        return hit[2] if hit and hit[0] == st.st_size and hit[1] == st.st_mtime else None

    def put(self, path: Path, rows: List[Dict]) -> None:
        try:
            st = Path(path).stat()
        except OSError:
            return
        self.data[str(path)] = (st.st_size, st.st_mtime, rows)


def collect(sessions: Sequence[Dict], project: Optional[Path] = None, cache: Optional[RowsCache] = None,
            progress: Optional[Callable[[int, int], None]] = None, stop=None) -> List[Dict]:
    """Every coding (comments left out) in the sessions — as from the shared transcript picker: {"path" or "doc",
    "levels", "type"}; the open document ("doc") as it is now."""
    from condense.core import sections as seclib
    from condense.core.transcript import TranscriptDocument
    sec_data = seclib.load(project) if project is not None else None
    out: List[Dict] = []
    for k, s in enumerate(sessions):
        if stop is not None and stop.is_set():
            break
        if progress:
            progress(k, len(sessions))
        path = Path(s.get("path") or s["doc"].path)
        live = s.get("doc")
        rows = None if live is not None or cache is None else cache.get(path)
        if rows is None:
            try:
                doc = live or TranscriptDocument.load(path)
            except Exception:  # noqa: BLE001
                continue
            secs = []
            if sec_data is not None:
                try:
                    secs = seclib.for_transcript(project, path, sec_data, role=str(s.get("type") or "").lower() or None)
                except Exception:  # noqa: BLE001
                    secs = []
            rows = _rows_of(doc, path, s.get("levels") or [], s.get("type") or "", secs)
            link = (doc.data.get("linked_session") or {}).get("transcript")
            for r in rows:
                r["copy_of"] = _key(link) if link else None
            if cache is not None and live is None:
                cache.put(path, rows)
        out.extend(rows)
    # an episode's own transcript (kept in step with its session) is left out when its session is here too
    chosen = {_key(s.get("path") or s["doc"].path) for s in sessions}
    return [r for r in out if not r.get("copy_of") or r["copy_of"] not in chosen]


def _key(path) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def with_subcodes(cb, ids: Iterable[str]) -> List[str]:
    """The codes and all codes under them, in the codebook's order."""
    chosen = set(ids)
    parent = {c["id"]: c.get("parent") for c in cb.codes}
    changed = True
    while changed:
        changed = False
        for cid, p in parent.items():
            if p in chosen and cid not in chosen:
                chosen.add(cid)
                changed = True
    return [c["id"] for _d, c in cb.ordered() if c["id"] in chosen]


def filter_rows(rows: Sequence[Dict], codes: Optional[Iterable[str]] = None, text: str = "", speaker: str = "",
                column: Optional[Tuple[str, str]] = None) -> List[Dict]:
    """The rows of these codes, whose passage, memo, section or episode contains text, where speaker speaks, and in
    column (an overview column: ("transcript", path) or (level, value))."""
    want = set(codes) if codes is not None else None
    t = text.strip().lower()
    sp = speaker.strip().lower()
    out = []
    for r in rows:
        if want is not None and r["code"] not in want:
            continue
        if t and t not in " ".join((r["passage"], r["memo"], r["section"], r["episode"], r["name"])).lower():
            continue
        if sp and sp not in r["speakers"].lower():
            continue
        if column is not None and column_of(r, column[0]) != column[1]:
            continue
        out.append(r)
    return out


def column_of(r: Dict, by: str) -> str:
    if by == "transcript":
        return r["path"]
    return str(dict(r["levels"]).get(by, ""))


def columns(rows: Sequence[Dict], by: str) -> List[Tuple[str, str]]:
    """The overview's columns: (key, heading), in the folders' order."""
    from condense.core.project import natural_key
    seen: Dict[str, Tuple] = {}
    for r in rows:
        key = column_of(r, by)
        if key in seen:
            continue
        if by == "transcript":
            seen[key] = (([natural_key(str(v)) for _n, v in r["levels"]], natural_key(r["name"])), r["name"])
        else:
            seen[key] = ((natural_key(key or "~"),), key or "(none)")
    return [(k, v[1]) for k, v in sorted(seen.items(), key=lambda kv: kv[1][0])]


def overview(rows: Sequence[Dict], codes: Sequence[str], by: str = "transcript") -> Dict:
    """{"columns": [(key, heading)], "counts": {code: {key: n}}, "seconds": {code: {key: s}}, "totals": {code: n},
    "col_totals": {key: n}} — how often each code is used per column, and for how long."""
    cols = columns(rows, by)
    counts: Dict[str, Counter] = defaultdict(Counter)
    secs: Dict[str, Counter] = defaultdict(Counter)
    want = set(codes)
    for r in rows:
        if r["code"] in want:
            key = column_of(r, by)
            counts[r["code"]][key] += 1
            secs[r["code"]][key] += max(0.0, r["end"] - r["start"])
    return {"columns": cols, "counts": {c: dict(counts[c]) for c in codes}, "seconds": {c: dict(secs[c]) for c in codes},
            "totals": {c: sum(counts[c].values()) for c in codes},
            "col_totals": {k: sum(counts[c].get(k, 0) for c in codes) for k, _h in cols}}


def cooccurrence(rows: Sequence[Dict], codes: Sequence[str], slack: float = 0.0) -> Dict[Tuple[str, str], int]:
    """{(code a, code b): how many codings of a overlap a coding of b in the same transcript} (a ≠ b; both orders)."""
    want = set(codes)
    by_path: Dict[str, List[Dict]] = defaultdict(list)
    for r in rows:
        if r["code"] in want:
            by_path[r["path"]].append(r)
    out: Counter = Counter()
    for items in by_path.values():
        items = sorted(items, key=lambda r: r["start"])
        for i, x in enumerate(items):
            hit = set()
            for y in items:
                if y["code"] != x["code"] and y["code"] not in hit and y["start"] <= x["end"] + slack and y["end"] >= x["start"] - slack:
                    hit.add(y["code"])
            for c in hit:
                out[(x["code"], c)] += 1
    return dict(out)


def hms(t: float) -> str:
    t = max(0, int(round(float(t))))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}"


def pseudonymised(rows: Sequence[Dict], repl: Dict[str, str]) -> List[Dict]:
    """The rows with the project's pseudonyms in the speakers, the passage, the memo and the transcript's name."""
    if not repl:
        return list(rows)
    from condense.core.comment_report import _replace_names
    return [dict(r, **{k: _replace_names(r[k], repl) for k in ("speakers", "passage", "memo", "name", "episode")})
            for r in rows]


def write_workbook(path: Path, rows: Sequence[Dict], cb, codes: Sequence[str], level_names: Sequence[str] = (),
                   repl: Optional[Dict[str, str]] = None) -> Path:
    """The codes workbook (.xlsx): Passages (one row each); Counts by transcript and by each level (Day, Group …: code ×
    column, the total and the minutes); Co-occurrence (code × code); Codebook (names, definitions, counts)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    rows = pseudonymised(rows, repl or {})
    name = {c["id"]: c["name"] for _d, c in cb.ordered()} if cb is not None else {}
    wb = Workbook()
    ws = wb.active
    ws.title = "Passages"
    ws.append(["Code"] + list(level_names) + ["Transcript", "Start", "End", "Seconds", "Speakers", "Section", "Episode",
                                              "Passage", "Memo"])
    for r in rows:
        lv = dict(r["levels"])
        ws.append([name.get(r["code"], r["code"])] + [lv.get(n, "") for n in level_names]
                  + [r["name"], hms(r["start"]), hms(r["end"]), round(r["end"] - r["start"], 1), r["speakers"],
                     r["section"], r["episode"], _safe(r["passage"]), _safe(r["memo"])])
    totals: Dict[str, int] = {}
    for by in ["transcript"] + list(level_names):
        ov = overview(rows, codes, by)
        totals = ov["totals"]
        w2 = wb.create_sheet(f"Counts by {by}"[:31])
        w2.append(["Code"] + [h for _k, h in ov["columns"]] + ["Total", "Minutes"])
        for c in codes:
            w2.append([name.get(c, c)] + [ov["counts"][c].get(k, 0) for k, _h in ov["columns"]]
                      + [ov["totals"][c], round(sum(ov["seconds"][c].values()) / 60, 1)])
        w2.append(["Total"] + [ov["col_totals"][k] for k, _h in ov["columns"]] + [sum(ov["totals"].values()), ""])
    co = cooccurrence(rows, codes)
    w3 = wb.create_sheet("Co-occurrence")
    w3.append([""] + [name.get(c, c) for c in codes])
    for a in codes:
        w3.append([name.get(a, a)] + [co.get((a, b), "") if a != b else "—" for b in codes])
    w4 = wb.create_sheet("Codebook")
    w4.append(["Code", "Parent", "Definition", "Use when", "Not when", "Codings"])
    for _d, c in (cb.ordered() if cb is not None else []):
        if c["id"] in totals:
            w4.append([c["name"], name.get(c.get("parent"), ""), c.get("definition", ""), c.get("use_when", ""),
                       c.get("not_when", ""), totals[c["id"]]])
    for sheet in wb.worksheets:
        for cell in sheet[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="F1F5F9")
    wb.save(path)
    return Path(path)


def _safe(v: str) -> str:
    """Text that a spreadsheet would read as a formula (=, +, -, @ first) gets a ' in front."""
    return ("'" + v) if v and v[0] in "=+-@" else v
