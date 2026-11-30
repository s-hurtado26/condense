"""The comment report: every comment (and, if chosen, coding memo and segment note) of one transcript or of a project
as a Word document — one entry each, with its time range, one to three video frames, the text you wrote, the codes in
that stretch and the passage it is about — and, beside it, the same entries as a spreadsheet to sort and filter.

Comments of any length: a few seconds or half an hour, not blocks (that is commentary.py). For a project the entries
come under headings of its levels (Day, then Group, then the transcript — or in the order chosen), in time order.
With pseudonyms (the project's list) the names in speakers, passages and your texts are replaced.
"""
import re
from datetime import date
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from condense.core import coding as cod
from condense.core import commentary as cm
from condense.core import docx
from condense.core import timeline_img

FRAMES = {0: (), 1: ("middle",), 2: ("start", "end"), 3: ("start", "middle", "end")}
PASSAGES = ("none", "short", "full")
SHORT_TURNS = 3
KIND_NAMES = {"comment": "Comment", "memo": "Coding memo", "note": "Note"}
GREY, BAR, SHADE = "#6b7280", "#94a3b8", "#f3f4f6"
COLUMNS = ["No.", "Kind", "Start", "End", "Duration", "Section", "Episode", "Code", "Codes here", "Speakers", "Text", "Passage"]


def duration_text(seconds: float) -> str:
    s = max(0, int(round(float(seconds))))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {s // 60 % 60:02d} min"


def _replace_names(text: str, repl: Dict[str, str]) -> str:
    for name in sorted(repl, key=len, reverse=True):
        text = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])", repl[name], text)
    return text


def entries(doc, cb: Optional["cod.Codebook"] = None, include: Iterable[str] = ("comment",),
            repl: Optional[Dict[str, str]] = None) -> List[Dict]:
    """What the report shows of one transcript, by time. doc may be a pseudonymised copy (then repl also replaces names
    in your own texts)."""
    include = set(include)
    repl = repl or {}
    resolved = cod.resolve(doc)
    out: List[Dict] = []
    for r in resolved:
        is_comment = r["code"] == cod.COMMENT
        if is_comment and "comment" not in include:
            continue
        if not is_comment and ("memo" not in include or not r.get("memo")):
            continue
        out.append({"kind": "comment" if is_comment else "memo", "start": float(r["start"]), "end": float(r["end"]),
                    "code": "" if is_comment else _code_name(cb, r["code"]), "code_color": "" if is_comment else _code_color(cb, r["code"]),
                    "text": _replace_names(r.get("memo") or "", repl), "speakers": ", ".join(cod.speakers_of(doc, r)),
                    "by_time": r.get("kind") == "time", "id": r.get("id")})
    if "note" in include:
        for seg in doc.segments:
            if seg.get("note"):
                out.append({"kind": "note", "start": float(seg.get("start", 0.0)), "end": float(seg.get("end", 0.0)),
                            "code": "", "code_color": "", "text": _replace_names(str(seg["note"]), repl),
                            "speakers": seg.get("speaker") or "", "by_time": False, "id": None})
    codings = [r for r in resolved if r["code"] != cod.COMMENT]
    episodes = doc.episodes
    for e in out:
        a, b = e["start"], max(e["end"], e["start"] + 0.01)
        here: Dict[str, int] = {}
        for r in codings:
            if r.get("id") != e["id"] and float(r["start"]) < b and float(r["end"]) > a:
                here[r["code"]] = here.get(r["code"], 0) + 1
        e["codes_here"] = [(_code_name(cb, k), _code_color(cb, k), n) for k, n in here.items()]
        e["codes_here"].sort(key=lambda x: x[0].lower())
        eps = [ep for ep in episodes if float(ep["start"]) <= a + 0.01 < float(ep["end"]) + 0.01]
        e["episode"] = " / ".join(f"{ep['type']} {ep.get('label') or ''}".strip() for ep in eps)
        e["turns"] = _turns(doc, a, b)
    return sorted(out, key=lambda it: (it["start"], it["end"], it["kind"]))


def _code_name(cb, code_id) -> str:
    return cb.path_name(code_id) if cb is not None and cb.get(code_id) else str(code_id)


def _code_color(cb, code_id) -> str:
    c = cb.get(code_id) if cb is not None else None
    return (c or {}).get("color") or "#475569"


def _turns(doc, a: float, b: float) -> List[Dict]:
    """The speaker turns said in [a, b] (cut segments left out)."""
    segs = [s for s in doc.segments if float(s.get("start", 0.0)) < b and float(s.get("end", 0.0)) > a]
    return [{"speaker": p.get("speaker") or "", "start": float(p.get("start", 0.0)), "text": p.get("text", "")}
            for p in doc.paragraphs(segments=segs)]


def frame_times(e: Dict, n: int) -> List[Tuple[str, float]]:
    """Where to take the frames of an entry: just after its start, its middle, just before its end. A short one
    (under 20 s) gets one frame, from its middle."""
    a, b = e["start"], e["end"]
    which = FRAMES.get(int(n), FRAMES[2])
    if which and b - a < 20:
        which = ("middle",)
    at = {"start": min(a + 0.5, b), "middle": (a + b) / 2, "end": max(a, b - 0.5)}
    return [(w, at[w]) for w in which]


FRAME_PX = {1: (1280, 720), 2: (800, 450), 3: (640, 360)}


def export(sessions: Sequence[Dict], target: Path, cb=None, include: Iterable[str] = ("comment",), frames: int = 2,
           passage: str = "short", repl: Optional[Dict[str, str]] = None, order: Optional[Sequence[str]] = None,
           spreadsheet: Optional[Path] = None, attributes: Sequence[str] = (), title: str = "",
           progress: Optional[Callable[[str], None]] = None, stop=None, project: Optional[Path] = None) -> Dict:
    """Write the report of sessions to target (.docx) and, if given, the same entries to spreadsheet (.xlsx or .csv).
    A session as for commentary.export: {"path" or "doc", "name", "type", "levels": [(level, value)], "attributes"},
    optionally its workshop "sections" (else read from project, if given).
    order: the levels to group by, outermost first (default: the project's own order).
    Returns {"entries", "frames", "sessions", "path", "spreadsheet"}."""
    from condense.core import names as nameslib
    from condense.core import sections as seclib
    from condense.core.transcript import TranscriptDocument
    include = tuple(include)
    repl = dict(repl or {})
    stats = {"entries": 0, "frames": 0, "sessions": 0, "path": Path(target), "spreadsheet": spreadsheet}
    level_names: List[str] = []
    for s in sessions:
        for n, _v in s.get("levels") or []:
            if n not in level_names:
                level_names.append(n)
    order = [n for n in (order or level_names) if n in level_names]
    sec_data = seclib.load(project) if project is not None else None
    loaded = []
    for k, s in enumerate(sessions):
        if stop is not None and stop.is_set():
            break
        doc = s.get("doc") or TranscriptDocument.load(Path(s["path"]))
        if progress:
            progress(f"Reading {k + 1}/{len(sessions)}: {s.get('name') or doc.base_name}")
        shown = nameslib.pseudonymised(doc, repl) if repl else doc
        es = entries(shown, cb, include, repl)
        if not es:
            continue
        secs = s.get("sections")
        if secs is None and sec_data is not None and (s.get("path") or getattr(doc, "path", None)):
            try:
                secs = seclib.for_transcript(project, Path(s.get("path") or doc.path), sec_data,
                                             role=str(s.get("type") or "").lower() or None)
            except Exception:  # noqa: BLE001
                secs = []
        secs = list(secs or [])
        for e in es:
            sec = seclib.at(secs, e["start"])
            e["section"] = sec["name"] if sec else ""
        lv = dict(s.get("levels") or [])
        info = {"length": _length(doc, secs), "speakers": _speakers(shown), "sections": secs,
                "episodes": [(float(ep["start"]), float(ep["end"])) for ep in doc.episodes]}
        loaded.append((tuple(lv.get(n, "") for n in order), dict(s, name=s.get("name") or doc.base_name), doc, es, info))
    loaded.sort(key=lambda x: (x[0], str(x[1]["name"]).lower()))
    total = sum(len(x[3]) for x in loaded)
    book = docx.Document(title or "Comments")
    kinds = ", ".join(KIND_NAMES[k].lower() + "s" for k in include)
    book.heading(title or "Comments", 0)
    book.paragraph([(f"{total} entr{'y' if total == 1 else 'ies'} ({kinds}) from {len(loaded)} transcript(s) · made with "
                     f"Condense on {date.today().isoformat()}" + (" · with pseudonyms" if repl else ""),
                     {"color": GREY, "size": 9.5})], after=10)
    rows: List[List] = []
    shown_levels: Tuple = ()
    no = 0
    for key, s, doc, es, info in loaded:
        if stop is not None and stop.is_set():
            break
        # headings where a level changes (Day, then Group …); the last level shares its heading with the transcript
        outer = key[:-1] if key else ()
        for depth, value in enumerate(outer):
            if tuple(shown_levels[:depth + 1]) != tuple(key[:depth + 1]):
                book.heading(_level_title(order[depth], value), min(depth + 1, 2))
        shown_levels = key
        last = _level_title(order[-1], key[-1]) if key else ""
        book.heading(" · ".join(x for x in (last, str(s["name"])) if x), min(len(outer) + 1, 3))
        counts = [(sum(1 for e in es if e["kind"] == k), k) for k in ("comment", "memo", "note")]
        facts = [duration_text(info["length"])] + ([str(s["date"])] if s.get("date") else []) + ([", ".join(info["speakers"])] if info["speakers"] else []) + [
            f"{n} {KIND_NAMES[k].lower()}{'s' if n != 1 else ''}" for n, k in counts if n or k == "comment"]
        book.paragraph([(" · ".join(facts), {"color": GREY, "size": 9.5})], after=4, keep_next=True)
        numbers = list(range(no + 1, no + len(es) + 1))
        png, aspect = timeline_img.overview(info["length"], info["sections"],
                                            [(e["start"], e["end"], str(n)) for n, e in zip(numbers, es)], info["episodes"])
        book.picture(png, aspect, after=2, keep_next=bool(info["sections"]))
        if info["sections"]:
            runs: List = []
            for k, sec in enumerate(info["sections"]):
                runs.append(("■ ", {"color": sec["color"], "size": 9}))
                runs.append((f"{sec['name']} {cm.hms(sec['start'])}–{cm.hms(sec['end'])}" + ("     " if k < len(info["sections"]) - 1 else ""),
                             {"color": GREY, "size": 8.5}))
            book.paragraph(runs, after=6)
        book.paragraph([""], after=6, border_bottom="#e5e7eb")
        for e in es:
            no += 1
            if progress:
                progress(f"{s['name']}: {KIND_NAMES[e['kind']].lower()} {no} of {total}")
            stats["frames"] += _entry(book, no, e, doc, frames, passage, info)
            rows.append(_row(no, s, key, e, attributes))
            stats["entries"] += 1
        stats["sessions"] += 1
    if not loaded:
        book.paragraph([("Nothing to report: no " + kinds + " in the chosen transcripts.", {"color": GREY})])
    book.save(Path(target))
    if spreadsheet is not None:
        _sheet(Path(spreadsheet), order, attributes, rows)
    return stats


def _level_title(level: str, value) -> str:
    value = str(value or "")
    return value if value.lower().startswith(level.lower()) or not value else f"{level} {value}"


def _length(doc, secs: Sequence[Dict]) -> float:
    ends = [float(s.get("end", 0.0)) for s in doc.segments] + [float(x["end"]) for x in secs]
    return max(ends) if ends else 0.0


def _speakers(doc) -> List[str]:
    out: List[str] = []
    for seg in doc.segments:
        sp = seg.get("speaker")
        if sp and sp not in out:
            out.append(sp)
    return out


def _entry(book, no: int, e: Dict, doc, frames: int, passage: str, info: Dict) -> int:
    span = f"({cm.hms(e['start'])} – {cm.hms(e['end'])}; {duration_text(e['end'] - e['start'])})"
    head: List = [(str(no), {"bold": True, "size": 13})]
    if e["kind"] != "comment":
        head.append((f"  {KIND_NAMES[e['kind']].lower()}", {"color": GREY, "size": 10}))
    head.append((f"  {span}", {"color": GREY, "size": 9.5}))
    if e.get("section"):
        head.append((f"  · {e['section']}", {"color": GREY, "size": 9.5}))
    book.paragraph(head, before=8, after=2, keep_next=True)
    png, aspect = timeline_img.entry(info["length"], info["sections"], e["start"], e["end"], info["episodes"])
    book.picture(png, aspect, after=4, keep_next=True)
    meta = []
    if e.get("code"):
        meta.append((e["code"], {"color": e.get("code_color") or GREY, "bold": True, "size": 9.5}))
    if e.get("episode"):
        meta.append(((" · " if meta else "") + f"Episode: {e['episode']}", {"color": GREY, "size": 9.5}))
    if meta:
        book.paragraph(meta, after=4, keep_next=True)
    pics = []
    times = frame_times(e, frames)
    w, h = FRAME_PX.get(len(times), FRAME_PX[2])
    for which, t in times:
        jpeg = cm.frame_jpeg(doc, t, w, h)
        if jpeg:
            pics.append((jpeg, h / w, f"{cm.hms(t)} ({which})"))
    if pics:
        width = docx.TEXT_W_CM if len(pics) > 1 else docx.TEXT_W_CM * 0.5
        book.pictures(pics, width_cm=width)
    text = (e.get("text") or "").strip() or "(no text)"
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for k, para in enumerate(paras):
        book.paragraph([para], before=2 if k == 0 else 0, after=4 if k < len(paras) - 1 else 6, indent_cm=0.1,
                       border_left=BAR, keep_next=passage != "none" and k == len(paras) - 1 and bool(e["turns"]))
    if e.get("codes_here"):
        runs: List = [("Codes: ", {"color": GREY, "size": 9.5})]
        for k, (name, color, n) in enumerate(e["codes_here"]):
            runs.append(((" · " if k else "") + name + (f" ({n}×)" if n > 1 else ""), {"color": color, "size": 9.5}))
        book.paragraph(runs, after=4)
    turns = e.get("turns") or []
    if passage != "none" and turns:
        shown = turns if passage == "full" else turns[:SHORT_TURNS]
        for k, tr in enumerate(shown):
            last = k == len(shown) - 1 and len(shown) == len(turns)
            book.paragraph([(tr["speaker"] or "–", {"bold": True, "size": 9.5}), (f"  {cm.hms(tr['start'])}  ", {"color": GREY, "size": 8.5}),
                            (tr["text"], {"size": 9.5})], after=0 if not last else 8, shade=SHADE, indent_cm=0.15)
        if len(shown) < len(turns):
            rest = len(turns) - len(shown)
            book.paragraph([(f"… {rest} more turn{'s' if rest != 1 else ''} (in the transcript)", {"color": GREY, "size": 9})],
                           after=8, shade=SHADE, indent_cm=0.15)
    book.paragraph([""], after=4, border_bottom="#e5e7eb")
    return len(pics)


def _row(no: int, s: Dict, key: Tuple, e: Dict, attributes: Sequence[str]) -> List:
    turns = e.get("turns") or []
    passage = " / ".join(f"{t['speaker']}: {t['text']}" for t in turns)
    codes = "; ".join(name + (f" ({n}×)" if n > 1 else "") for name, _c, n in e.get("codes_here") or [])
    return list(key) + [s.get("type", ""), s["name"]] + [(s.get("attributes") or {}).get(a, "") for a in attributes] + [
        no, KIND_NAMES[e["kind"]], cm.hms(e["start"]), cm.hms(e["end"]), duration_text(e["end"] - e["start"]),
        e.get("section", ""), e.get("episode", ""), e.get("code", ""), codes, e.get("speakers", ""), e.get("text", ""), passage]


def _sheet(path: Path, order: Sequence[str], attributes: Sequence[str], rows: List[List]) -> None:
    head = list(order) + ["Type", "Transcript"] + list(attributes) + COLUMNS
    if path.suffix.lower() == ".csv":
        import csv
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            for r in rows:
                w.writerow([cm._safe_text(c) for c in r])
        return
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Comments"
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([cm._safe_text(c) for c in r])
    widths = {"Text": 60, "Passage": 60, "Codes here": 30, "Episode": 18, "Transcript": 22, "Speakers": 18, "Code": 22}
    from openpyxl.utils import get_column_letter
    for k, name in enumerate(head, 1):
        ws.column_dimensions[get_column_letter(k)].width = widths.get(name, 11)
        if name in ("Text", "Passage", "Codes here"):
            for row in ws.iter_rows(min_row=2, min_col=k, max_col=k):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    tmp = path.with_name(path.name + ".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(path)
