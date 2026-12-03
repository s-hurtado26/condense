"""The comment report: every comment (and, if chosen, coding memo and segment note) of one transcript or of a project
as a Word document — one entry each, with its time range, one to three video frames, the text you wrote, the codes in
that stretch and the passage it is about — and, beside it, the same entries as a spreadsheet to sort and filter.

Comments of any length: a few seconds or half an hour, not blocks (that is commentary.py). For a project the entries
come under headings of its levels (Day, then Group, then the transcript — or in the order chosen), in time order.
With pseudonyms (the project's list) the names in speakers, passages and your texts are replaced.
"""
import re
import shutil
import subprocess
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
KIND_NAMES = {"comment": "Comment", "memo": "Coding memo", "note": "Note", "coding": "Coding", "picture": "Picture",
              "episode": "Episode"}
SHOTS_DEFAULT = {"frames": 2, "all_videos": False, "photos": True, "filmstrip": 0, "context": True}
GREY, BAR, SHADE = "#6b7280", "#94a3b8", "#f3f4f6"
COLUMNS = ["No.", "Kind", "Start", "End", "Duration", "Section", "Episode", "Code", "Codes here", "Speakers", "Text", "Passage"]


def duration_text(seconds: float) -> str:
    s = max(0, int(round(float(seconds))))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {s // 60 % 60:02d} min"


def _key(path) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def copy_of(doc) -> Optional[str]:
    """The session transcript a linked episode transcript is kept in step with (core/cliplink.py), if it is one."""
    src = (doc.data.get("linked_session") or {}).get("transcript")
    return _key(src) if src else None


def _replace_names(text: str, repl: Dict[str, str]) -> str:
    for name in sorted(repl, key=len, reverse=True):
        text = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])", repl[name], text)
    return text


def entries(doc, cb: Optional["cod.Codebook"] = None, include: Iterable[str] = ("comment",),
            repl: Optional[Dict[str, str]] = None, codes: Optional[Iterable[str]] = None) -> List[Dict]:
    """What the report shows of one transcript, by time: comments, coding memos, codings of the codes chosen (codes:
    their ids, subcodes included by the caller), pictures and episodes. doc may be a pseudonymised copy (then repl also
    replaces names in your own texts)."""
    from condense.core import pictures as piclib
    include = set(include)
    repl = repl or {}
    chosen = set(codes or ())
    resolved = cod.resolve(doc)
    out: List[Dict] = []
    for r in resolved:
        is_comment = r["code"] == cod.COMMENT
        if is_comment:
            if "comment" not in include:
                continue
            kind = "comment"
        elif "coding" in include and r["code"] in chosen:
            kind = "coding"
        elif "memo" in include and r.get("memo"):
            kind = "memo"
        else:
            continue
        out.append({"kind": kind, "start": float(r["start"]), "end": float(r["end"]),
                    "code": "" if is_comment else _code_name(cb, r["code"]), "code_color": "" if is_comment else _code_color(cb, r["code"]),
                    "code_id": None if is_comment else r["code"],
                    "text": _replace_names(r.get("memo") or "", repl), "speakers": ", ".join(cod.speakers_of(doc, r)),
                    "by_time": r.get("kind") == "time", "id": r.get("id"), "picture": r.get("picture")})
    if "picture" in include:
        for p in piclib.placed(doc):
            if any(e.get("picture") == p["id"] for e in out):
                continue  # (already there as its coding)
            out.append({"kind": "picture", "start": float(p["start"]), "end": float(p.get("end") or p["start"]),
                        "code": "", "code_color": "", "text": _replace_names(
                            "\n\n".join(x for x in (p.get("title") or "", p.get("note") or "") if x), repl),
                        "speakers": "", "by_time": True, "id": None, "picture": p["id"]})
    if "episode" in include:
        for ep in doc.episodes:
            out.append({"kind": "episode", "start": float(ep["start"]), "end": float(ep["end"]), "code": "", "code_color": "",
                        "text": _replace_names("\n\n".join(x for x in (f"{ep['type']} {ep.get('label') or ''}".strip(),
                                                                       ep.get("note") or "") if x), repl),
                        "speakers": "", "by_time": True, "id": None, "picture": None})
    # (segment notes are comments on their segment's words since 0.38: they come with the comments above)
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
        e["turns"] = _turns(doc, a, b) if e["kind"] != "episode" else []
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
           progress: Optional[Callable[[str], None]] = None, stop=None, project: Optional[Path] = None,
           shots: Optional[Dict] = None, codes: Optional[Iterable[str]] = None, group_by: str = "transcript") -> Dict:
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
    shots = dict(SHOTS_DEFAULT, **({"frames": frames} if shots is None else {}), **(shots or {}))
    codes = list(codes or ())
    stats = {"entries": 0, "frames": 0, "sessions": 0, "path": Path(target), "spreadsheet": spreadsheet}
    level_names: List[str] = []
    for s in sessions:
        for n, _v in s.get("levels") or []:
            if n not in level_names:
                level_names.append(n)
    order = [n for n in (order or level_names) if n in level_names]
    sec_data = seclib.load(project) if project is not None else None
    loaded = []
    chosen = {_key(s.get("path") or s["doc"].path) for s in sessions}
    for k, s in enumerate(sessions):
        if stop is not None and stop.is_set():
            break
        doc = s.get("doc") or TranscriptDocument.load(Path(s["path"]))
        if copy_of(doc) in chosen:  # an episode's own transcript, its session in the report too: there already
            continue
        if progress:
            progress(f"Reading {k + 1}/{len(sessions)}: {s.get('name') or doc.base_name}")
        shown = nameslib.pseudonymised(doc, repl) if repl else doc
        es = entries(shown, cb, include, repl, codes)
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
        from condense.core import pictures as piclib
        info = {"length": _length(doc, secs), "speakers": _speakers(shown), "sections": secs,
                "episodes": [(float(ep["start"]), float(ep["end"])) for ep in doc.episodes],
                "codes": [(float(c["start"]), float(c["end"]), _code_color(cb, c["code"]) or "#94a3b8")
                          for c in cod.codings(doc) if c.get("code") != cod.COMMENT],
                "pictures": [float(p["start"]) for p in piclib.placed(doc)]}
        loaded.append((tuple(lv.get(n, "") for n in order), dict(s, name=s.get("name") or doc.base_name), doc, es, info))
    loaded.sort(key=lambda x: (x[0], str(x[1]["name"]).lower()))
    total = sum(len(x[3]) for x in loaded)
    if group_by == "code":
        return _export_by_code(loaded, target, cb, include, shots, passage, repl, order, spreadsheet, attributes, title,
                               progress, stop, stats, total)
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
            stats["frames"] += _entry(book, no, e, doc, shots, passage, info)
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


def _entry(book, no: int, e: Dict, doc, shots, passage: str, info: Dict, source: str = "") -> int:
    if not isinstance(shots, dict):
        shots = dict(SHOTS_DEFAULT, frames=int(shots))
    point = e["end"] - e["start"] < 1
    span = f"({cm.hms(e['start'])})" if point else f"({cm.hms(e['start'])} – {cm.hms(e['end'])}; {duration_text(e['end'] - e['start'])})"
    head: List = [(str(no), {"bold": True, "size": 13})]
    if e["kind"] == "coding":
        head.append((f"  {e['code']}", {"color": e.get("code_color") or GREY, "bold": True, "size": 10.5}))
    elif e["kind"] != "comment":
        head.append((f"  {KIND_NAMES[e['kind']].lower()}", {"color": GREY, "size": 10}))
    if source:
        head.append((f"  {source}", {"color": GREY, "size": 9.5}))
    head.append((f"  {span}", {"color": GREY, "size": 9.5}))
    if e.get("section"):
        head.append((f"  · {e['section']}", {"color": GREY, "size": 9.5}))
    book.paragraph(head, before=8, after=2, keep_next=True)
    ctx = shots.get("context", True)
    png, aspect = timeline_img.entry(info["length"], info["sections"], e["start"], e["end"], info["episodes"],
                                     codes=info.get("codes", []) if ctx else (), pictures=info.get("pictures", []) if ctx else ())
    book.picture(png, aspect, after=4, keep_next=True)
    meta = []
    if e.get("code") and e["kind"] != "coding":
        meta.append((e["code"], {"color": e.get("code_color") or GREY, "bold": True, "size": 9.5}))
    if e.get("episode"):
        meta.append(((" · " if meta else "") + f"Episode: {e['episode']}", {"color": GREY, "size": 9.5}))
    if meta:
        book.paragraph(meta, after=4, keep_next=True)
    n_pics = 0
    for row in entry_pictures(doc, e, shots):
        if len(row) == 1 and e["kind"] == "picture" and n_pics == 0:  # the picture itself: large (a portrait: lower)
            data, aspect, cap = row[0]
            book.pictures(row, width_cm=min(docx.TEXT_W_CM * 0.8, 13.0 / max(0.1, aspect)))
        else:
            book.pictures(row, width_cm=docx.TEXT_W_CM if len(row) > 1 else docx.TEXT_W_CM * 0.5)
        n_pics += len(row)
    pics = [None] * n_pics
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


# ----- more screenshots: every video of the session, the photos placed there, a filmstrip -------------------------
def _sources_at(doc, t: float) -> List[Tuple[str, Path, float]]:
    """(label, file, position in it) of every video with a picture at transcript time t: the main one first."""
    from condense.core import videolink
    out = []
    main = doc.find_video()
    if main is not None and Path(main).exists():
        vt, _ = videolink.to_video_time(doc.video_pieces() if doc.media_path("video") else None, t)
        if vt is not None:
            out.append((doc.data.get("video_label") or Path(main).stem, Path(main), vt))
    for v in doc.videos():
        f = doc.video_file(v)
        if f is None or not f.exists() or not v.get("pieces"):
            continue
        vt, _ = videolink.to_video_time(v["pieces"], t)
        if vt is not None:
            out.append((v["label"], f, vt))
    return out


def _grab(media: Path, vt: float, w: int, h: int) -> Optional[bytes]:
    if not shutil.which("ffmpeg"):
        return None
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    try:
        res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{vt:.2f}", "-i", str(media),
                              "-an", "-sn", "-frames:v", "1", "-vf", vf, "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                             capture_output=True, timeout=30)
    except Exception:  # noqa: BLE001
        return None
    return res.stdout or None


def entry_pictures(doc, e: Dict, shots: Dict) -> List[List[Tuple[bytes, float, str]]]:
    """The rows of pictures of an entry: [(jpeg, height/width, caption)] per row. A picture entry: its own image. Then
    the frames (1–3, or every video side by side at each time), the photos placed in its stretch, and a filmstrip."""
    from condense.core import pictures as piclib
    rows: List[List[Tuple[bytes, float, str]]] = []
    if e.get("kind") == "picture" and e.get("picture"):
        p = piclib.get(doc, e["picture"])
        data = piclib.image_bytes(doc, p, 1600, 1200, fmt="jpeg") if p else None
        if data:
            w, h = piclib.image_size(data)
            rows.append([(data, h / max(1, w), f"{cm.hms(e['start'])} · {piclib.source_label(doc, p)}")])
    times = frame_times(e, shots.get("frames", 2)) if e.get("kind") != "picture" else []
    if shots.get("all_videos"):
        for which, t in times:
            srcs = _sources_at(doc, t)
            w, h = FRAME_PX[min(3, max(1, len(srcs)))] if srcs else FRAME_PX[2]
            row = [(j, h / w, f"{cm.hms(t)} · {label}") for label, f, vt in srcs for j in [_grab(f, vt, w, h)] if j]
            if row:
                rows.append(row)
    else:
        w, h = FRAME_PX.get(len(times), FRAME_PX[2])
        row = [(j, h / w, f"{cm.hms(t)} ({which})") for which, t in times for j in [cm.frame_jpeg(doc, t, w, h)] if j]
        if row:
            rows.append(row)
    if shots.get("photos") and e.get("kind") != "picture":
        a, b = e["start"], max(e["end"], e["start"] + 0.01)
        photos = [p for p in piclib.placed(doc) if p["id"] != e.get("picture") and p["start"] <= b and (p.get("end") or p["start"]) >= a]
        row = []
        for p in photos[:3]:
            data = piclib.image_bytes(doc, p, 800, 600, fmt="jpeg")
            if data:
                w, h = piclib.image_size(data)
                row.append((data, h / max(1, w), f"{cm.hms(p['start'])} · {p.get('title') or piclib.source_label(doc, p)}"))
        if row:
            rows.append(row)
    n = int(shots.get("filmstrip") or 0)
    if n and e["end"] - e["start"] >= n * 2:
        step = (e["end"] - e["start"]) / n
        row = [(j, 9 / 16, cm.hms(t)) for t in (e["start"] + step * (k + 0.5) for k in range(n))
               for j in [cm.frame_jpeg(doc, t, 320, 180)] if j]
        if row:
            rows.append(row)
    return rows


def _export_by_code(loaded, target, cb, include, shots, passage, repl, order, spreadsheet, attributes, title, progress, stop,
                    stats, total) -> Dict:
    """The code report: a heading per code, its codings from every transcript chosen under it (with where each is
    from), then the comments and the rest (if chosen) by transcript after them."""
    book = docx.Document(title or "Codes")
    book.heading(title or "Codes", 0)
    by: Dict[str, List] = {}
    rest: List = []
    for key, s, doc, es, info in loaded:
        for e in es:
            (by.setdefault(e["code_id"], []) if e["kind"] == "coding" else rest).append((key, s, doc, e, info))
    order_ids = [c["id"] for _d, c in cb.ordered()] if cb is not None else sorted(by)
    n_codings = sum(len(v) for v in by.values())
    book.paragraph([(f"{n_codings} coding(s) of {len(by)} code(s) from {len(loaded)} transcript(s) · made with Condense on "
                     f"{date.today().isoformat()}" + (" · with pseudonyms" if repl else ""), {"color": GREY, "size": 9.5})],
                   after=10)
    rows: List[List] = []
    no = 0
    for cid in [c for c in order_ids if c in by] + [c for c in by if c not in order_ids]:
        items = by[cid]
        code = cb.get(cid) if cb is not None else None
        book.heading(f"{(code or {}).get('name', cid)}  ({len(items)})", 1)
        if code and code.get("definition"):
            book.paragraph([(code["definition"], {"color": GREY, "size": 9.5})], after=6)
        for key, s, doc, e, info in items:
            if stop is not None and stop.is_set():
                break
            no += 1
            if progress:
                progress(f"{(code or {}).get('name', cid)}: {no} of {total}")
            where = " · ".join(str(v) for v in key if v) or ""
            src = " · ".join(x for x in (where, str(s["name"])) if x)
            stats["frames"] += _entry(book, no, e, doc, shots, passage, info, source=src)
            rows.append(_row(no, s, key, e, attributes))
            stats["entries"] += 1
    if rest:
        book.heading("Comments and notes", 1)
        for key, s, doc, e, info in rest:
            no += 1
            src = " · ".join(x for x in (" · ".join(str(v) for v in key if v), str(s["name"])) if x)
            stats["frames"] += _entry(book, no, e, doc, shots, passage, info, source=src)
            rows.append(_row(no, s, key, e, attributes))
            stats["entries"] += 1
    stats["sessions"] = len(loaded)
    if not loaded:
        book.paragraph([("Nothing to report in the chosen transcripts.", {"color": GREY})])
    book.save(Path(target))
    if spreadsheet is not None:
        _sheet(Path(spreadsheet), order, attributes, rows)
    return stats
