"""REFI-QDA Project Exchange (.qdpx) export (urn:QDA-XML:project:1.0).

Packages a Condense project's codebook, coded transcript passages, memos/comments, and
document attributes into a standards-compliant `.qdpx` ZIP archive (`project.qde` +
`sources/<guid>.txt`) that imports cleanly into MAXQDA, ATLAS.ti, NVivo, and QualCoder.
"""
from __future__ import annotations

import os
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from condense import __version__
from condense.core import attributes as attrlib
from condense.core import coding as cod
from condense.core import names as nameslib
from condense.core import project as proj
from condense.core.exports import RTFConfidenceWriter
from condense.core.transcript import TranscriptDocument

QDA_NS = "urn:QDA-XML:project:1.0"
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _q(tag: str) -> str:
    return f"{{{QDA_NS}}}{tag}"


def _guid() -> str:
    return str(uuid.uuid4())


def _iso_utc(ts: Optional[str] = None) -> str:
    """Format an ISO timestamp (or now) as XSD dateTime in UTC (YYYY-MM-DDTHH:MM:SSZ)."""
    if ts:
        s = str(ts).strip()
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_color(color: Optional[str]) -> Optional[str]:
    if color and _HEX_COLOR_RE.match(str(color).strip()):
        return str(color).strip().upper()
    return None


def _replace_names(text: str, repl: Optional[Dict[str, str]]) -> str:
    """Swap-safe whole-word name replacement for memos, titles, and variable values."""
    if not text or not repl:
        return text
    clean = {o: n for o, n in repl.items() if o and n and o != n}
    if not clean:
        return text
    order = sorted(clean, key=len, reverse=True)
    holders = {o: f"\uE000{i}\uE001" for i, o in enumerate(order)}
    out = text
    for o in order:
        out = nameslib.name_rx(o).sub(holders[o], out)
    for o in order:
        out = out.replace(holders[o], clean[o])
    return out


def _code_description(code: Dict, repl: Optional[Dict[str, str]] = None) -> str:
    """Combine Condense codebook metadata fields into a single REFI-QDA <Description>."""
    parts: List[str] = []
    if code.get("definition"):
        parts.append(str(code["definition"]).strip())
    for key, label in (("use_when", "When to use"), ("not_when", "When not to use"),
                       ("example", "Example"), ("memo", "Memo")):
        val = str(code.get(key) or "").strip()
        if val:
            parts.append(f"{label}: {val}")
    return _replace_names("\n\n".join(parts), repl)


def _hms(seconds: float) -> str:
    return RTFConfidenceWriter._hms(seconds)


def render_transcript_text(
    doc: TranscriptDocument,
) -> Tuple[str, Dict[Tuple[int, int], Tuple[int, int]], Dict[int, Tuple[int, int]]]:
    """Render a transcript as clean speaker-turn paragraphs (`Speaker: text [hh:mm:ss]`)
    while recording exact 0-based character offsets for every word and segment.

    Returns ``(plain_text, word_spans, seg_spans)`` where:
    - ``word_spans[(seg_idx, word_idx)] = (start_char, end_char)``
    - ``seg_spans[seg_idx] = (start_char, end_char)``
    """
    paras = doc.paragraphs()
    chunks: List[str] = []
    pos = 0
    word_spans: Dict[Tuple[int, int], Tuple[int, int]] = {}
    seg_spans: Dict[int, Tuple[int, int]] = {}

    def emit(s: str) -> Tuple[int, int]:
        nonlocal pos
        start = pos
        chunks.append(s)
        pos += len(s)
        return start, pos

    for pi, p in enumerate(paras):
        if pi > 0:
            emit("\n\n")
        if p.get("speaker"):
            emit(f"{p['speaker']}: ")
        para_has_text = False
        for si in p["segments"]:
            seg = doc.segments[si]
            words = seg.get("words") or []
            seg_lo: Optional[int] = None
            seg_hi: Optional[int] = None
            emitted_word = False
            if words:
                for wi, w in enumerate(words):
                    tok = str(w.get("word", "")).strip()
                    if not tok:
                        continue
                    if para_has_text:
                        emit(" ")
                    lo, hi = emit(tok)
                    word_spans[(si, wi)] = (lo, hi)
                    if seg_lo is None:
                        seg_lo = lo
                    seg_hi = hi
                    para_has_text = True
                    emitted_word = True
            if not emitted_word:
                text = (seg.get("text") or "").strip()
                if text:
                    if para_has_text:
                        emit(" ")
                    lo, hi = emit(text)
                    seg_lo, seg_hi = lo, hi
                    para_has_text = True
            if seg_lo is not None and seg_hi is not None:
                seg_spans[si] = (seg_lo, seg_hi)
        emit(f" [{_hms(p['end'])}]")

    if chunks:
        emit("\n")
    return "".join(chunks), word_spans, seg_spans


def _span_for_coding(
    doc: TranscriptDocument,
    resolved: Dict,
    word_spans: Dict[Tuple[int, int], Tuple[int, int]],
    seg_spans: Dict[int, Tuple[int, int]],
) -> Optional[Tuple[int, int]]:
    """Map a resolved word-attached coding to `(startPosition, endPosition)` in plain text."""
    words_range = resolved.get("words")
    if not words_range:
        return None
    (si, wi), (sj, wj) = words_range
    lo: Optional[int] = None
    hi: Optional[int] = None
    for s_idx in range(si, sj + 1):
        ws = doc.segments[s_idx].get("words") or []
        if ws:
            w_start = wi if s_idx == si else 0
            w_end = wj if s_idx == sj else len(ws) - 1
            for w_idx in range(w_start, w_end + 1):
                span = word_spans.get((s_idx, w_idx))
                if span is not None:
                    if lo is None:
                        lo = span[0]
                    hi = span[1]
        elif s_idx in seg_spans:
            span = seg_spans[s_idx]
            if lo is None:
                lo = span[0]
            hi = span[1]
    if lo is None or hi is None or hi <= lo:
        return None
    return lo, hi


def _key(path) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def _normalise_sessions(sessions: Sequence) -> List[Dict]:
    """Accept picker session dicts, TranscriptDocument instances, or file paths."""
    out: List[Dict] = []
    for item in sessions:
        if isinstance(item, TranscriptDocument):
            out.append({"doc": item, "path": item.path, "levels": [], "type": "", "date": "",
                        "attributes": dict(item.data.get("attributes") or {})})
        elif isinstance(item, (str, Path)):
            out.append({"path": Path(item), "levels": [], "type": "", "date": "", "attributes": {}})
        else:
            out.append(dict(item))
    return out


def _session_variables(sess: Dict, doc: TranscriptDocument, project_dir: Optional[Path],
                       repl: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Collect document variables (folder levels, Type, Date, and custom attributes) for one transcript."""
    vals: Dict[str, str] = {}
    levels = sess.get("levels") or []
    if not levels and project_dir is not None:
        pf = Path(project_dir) / proj.PROJECT_FILE
        if pf.is_file():
            cfg = proj.project_settings(Path(project_dir))
            levels = proj.level_path(Path(project_dir), doc.path, cfg["levels"])
            role = "interview" if (doc.data.get("provenance") or {}).get("episode_of") else proj.role_for(
                Path(project_dir), doc.path, cfg)
            auto = attrlib.auto_values(Path(project_dir), doc.path, levels, role)
            for k, v in auto.items():
                if v:
                    vals[k] = _replace_names(str(v), repl)
    else:
        for lv, v in levels:
            if lv and v:
                vals[str(lv)] = _replace_names(str(v), repl)
        if sess.get("type"):
            vals["Type"] = _replace_names(str(sess["type"]), repl)
        if sess.get("date"):
            vals["Date"] = _replace_names(str(sess["date"]), repl)

    # Custom document attributes (live doc wins over cached overview row)
    merged_attrs = dict(sess.get("attributes") or {})
    merged_attrs.update(doc.data.get("attributes") or {})
    for k, v in merged_attrs.items():
        if k and v not in (None, ""):
            vals[str(k)] = _replace_names(str(v), repl)
    return vals


def _unique_name(base: str, used: set) -> str:
    if base not in used:
        used.add(base)
        return base
    k = 2
    while f"{base} ({k})" in used:
        k += 1
    name = f"{base} ({k})"
    used.add(name)
    return name


def export_qdpx(
    sessions: Sequence,
    target: Path,
    codebook: Optional[cod.Codebook] = None,
    project_name: str = "Condense Project",
    project_dir: Optional[Path] = None,
    include_memos: bool = True,
    repl: Optional[Dict[str, str]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> Dict:
    """Write a REFI-QDA 1.0 `.qdpx` archive to `target`.

    Returns a summary dict: ``{"path", "sources", "codes", "codings", "notes", "variables"}``.
    """
    target = Path(target)
    norm_sessions = _normalise_sessions(sessions)
    chosen_keys = {_key(s.get("path") or s["doc"].path) for s in norm_sessions if s.get("path") or s.get("doc") is not None}

    # Load documents & skip linked episode clips when their session is already included
    loaded: List[Tuple[Dict, TranscriptDocument]] = []
    for k, sess in enumerate(norm_sessions):
        if progress:
            progress(k, max(1, len(norm_sessions)))
        doc = sess.get("doc")
        if doc is None:
            doc = TranscriptDocument.load(Path(sess["path"]))
        link = (doc.data.get("linked_session") or {}).get("transcript")
        if link and _key(link) in chosen_keys:
            continue
        loaded.append((sess, doc))

    user_guid = _guid()
    now_str = _iso_utc()
    repl = {o: n for o, n in (repl or {}).items() if o and n and o != n}

    ET.register_namespace("", QDA_NS)
    root = ET.Element(
        _q("Project"),
        {
            "name": _replace_names(project_name or "Condense Project", repl),
            "origin": f"Condense {__version__}",
            "creatingUserGUID": user_guid,
            "creationDateTime": now_str,
            "modifyingUserGUID": user_guid,
            "modifiedDateTime": now_str,
        },
    )

    # 1. <Users>
    users_el = ET.SubElement(root, _q("Users"))
    ET.SubElement(users_el, _q("User"), {"guid": user_guid, "name": "Condense"})

    # 2. <CodeBook>
    code_guids: Dict[str, str] = {}
    codebook_el = ET.SubElement(root, _q("CodeBook"))
    codes_el = ET.SubElement(codebook_el, _q("Codes"))

    def add_code_tree(parent_el: ET.Element, parent_id: Optional[str]) -> None:
        if codebook is None:
            return
        for c in codebook.children(parent_id):
            cid = c["id"]
            cguid = _guid()
            code_guids[cid] = cguid
            attrs = {"guid": cguid, "name": _replace_names(c["name"], repl), "isCodable": "true"}
            col = _norm_color(c.get("color"))
            if col:
                attrs["color"] = col
            c_el = ET.SubElement(parent_el, _q("Code"), attrs)
            desc = _code_description(c, repl)
            if desc:
                d_el = ET.SubElement(c_el, _q("Description"))
                d_el.text = desc
            add_code_tree(c_el, cid)

    add_code_tree(codes_el, None)

    def ensure_code_guid(code_id: str) -> str:
        if code_id not in code_guids:
            cguid = _guid()
            code_guids[code_id] = cguid
            ET.SubElement(codes_el, _q("Code"), {"guid": cguid, "name": code_id, "isCodable": "true"})
        return code_guids[code_id]

    # Collect document variables across all transcripts (and project definitions)
    var_order: List[str] = []
    per_doc_vars: List[Dict[str, str]] = []
    if project_dir is not None:
        pf = Path(project_dir) / proj.PROJECT_FILE
        if pf.is_file():
            for d in attrlib.definitions(proj.load_project(pf)):
                if d["name"] not in var_order:
                    var_order.append(d["name"])

    for sess, doc in loaded:
        vmap = _session_variables(sess, doc, project_dir, repl)
        per_doc_vars.append(vmap)
        for k in vmap:
            if k not in var_order:
                var_order.append(k)

    # 3. <Variables> (strict XSD order: after CodeBook, before Sources)
    var_guids: Dict[str, str] = {}
    if var_order:
        vars_el = ET.SubElement(root, _q("Variables"))
        for vname in var_order:
            vguid = _guid()
            var_guids[vname] = vguid
            ET.SubElement(vars_el, _q("Variable"), {"guid": vguid, "name": vname, "typeOfVariable": "Text"})

    # 4. <Sources> & collect <Notes>
    sources_el = ET.SubElement(root, _q("Sources"))
    notes_records: List[Dict] = []
    source_files: List[Tuple[str, str]] = []
    used_source_names: set = set()
    total_codings = 0

    def add_note(name: str, text: str, created: Optional[str] = None,
                 code_guid: Optional[str] = None) -> str:
        nguid = _guid()
        notes_records.append({
            "guid": nguid,
            "name": name,
            "text": text,
            "created": _iso_utc(created),
            "code_guid": code_guid,
        })
        return nguid

    for (sess, doc), vmap in zip(loaded, per_doc_vars):
        shown = nameslib.pseudonymised(doc, repl) if repl else doc
        plain_text, word_spans, seg_spans = render_transcript_text(shown)
        src_guid = _guid()
        src_filename = f"{src_guid}.txt"
        source_files.append((f"sources/{src_filename}", plain_text))

        src_name = _unique_name(_replace_names(doc.base_name, repl), used_source_names)
        src_el = ET.SubElement(
            sources_el,
            _q("TextSource"),
            {
                "guid": src_guid,
                "name": src_name,
                "plainTextPath": f"internal://{src_filename}",
                "creatingUser": user_guid,
                "creationDateTime": _iso_utc(doc.data.get("created")),
                "modifyingUser": user_guid,
                "modifiedDateTime": _iso_utc(doc.data.get("updated")),
            },
        )

        # Group word-attached selections by (startPosition, endPosition)
        selections: Dict[Tuple[int, int], Dict] = {}
        source_note_refs: List[str] = []

        for r in cod.resolve(shown):
            if r.get("orphan"):
                continue
            is_comment = r["code"] == cod.COMMENT
            memo = _replace_names(str(r.get("memo") or "").strip(), repl)
            created = _iso_utc(r.get("created"))
            span = _span_for_coding(shown, r, word_spans, seg_spans)

            if span is not None:
                if is_comment:
                    if not include_memos or not memo:
                        continue
                    sel = selections.setdefault(span, {"codings": [], "notes": [], "desc": "", "created": created})
                    n_label = f"Comment [{_hms(r['start'])}]"
                    nguid = add_note(n_label, memo, r.get("created"))
                    sel["notes"].append(nguid)
                    if not sel["desc"]:
                        sel["desc"] = memo
                else:
                    cguid = ensure_code_guid(r["code"])
                    sel = selections.setdefault(span, {"codings": [], "notes": [], "desc": "", "created": created})
                    coding_note: Optional[str] = None
                    if include_memos and memo:
                        code_obj = codebook.get(r["code"]) if codebook is not None else None
                        cname = _replace_names(code_obj["name"], repl) if code_obj else r["code"]
                        coding_note = add_note(f"Memo: {cname} [{_hms(r['start'])}]", memo, r.get("created"))
                        if not sel["desc"]:
                            sel["desc"] = memo
                    sel["codings"].append({"guid": _guid(), "code_guid": cguid, "created": created, "note_guid": coding_note})
                    total_codings += 1
            else:
                # Time-only coding or comment (no speech words in the rendered text)
                stamp = f"[{_hms(r['start'])}–{_hms(r['end'])}]"
                if is_comment:
                    if not include_memos or not memo:
                        continue
                    nguid = add_note(f"Comment {stamp}", f"{stamp} {memo}", r.get("created"))
                    source_note_refs.append(nguid)
                else:
                    cguid = ensure_code_guid(r["code"])
                    code_obj = codebook.get(r["code"]) if codebook is not None else None
                    cname = _replace_names(code_obj["name"], repl) if code_obj else r["code"]
                    body = f"{stamp} {memo}" if (include_memos and memo) else f"{stamp} (time-only coding: {cname})"
                    nguid = add_note(f"{cname} {stamp}", body, r.get("created"), code_guid=cguid)
                    source_note_refs.append(nguid)
                    total_codings += 1

        # Emit <PlainTextSelection> in deterministic position order
        for (start_pos, end_pos), info in sorted(selections.items()):
            sel_el = ET.SubElement(
                src_el,
                _q("PlainTextSelection"),
                {
                    "guid": _guid(),
                    "startPosition": str(start_pos),
                    "endPosition": str(end_pos),
                    "creatingUser": user_guid,
                    "creationDateTime": info["created"],
                },
            )
            if info["desc"]:
                d_el = ET.SubElement(sel_el, _q("Description"))
                d_el.text = info["desc"]
            for citem in info["codings"]:
                cod_el = ET.SubElement(
                    sel_el,
                    _q("Coding"),
                    {
                        "guid": citem["guid"],
                        "creatingUser": user_guid,
                        "creationDateTime": citem["created"],
                    },
                )
                ET.SubElement(cod_el, _q("CodeRef"), {"targetGUID": citem["code_guid"]})
                if citem["note_guid"]:
                    ET.SubElement(cod_el, _q("NoteRef"), {"targetGUID": citem["note_guid"]})
            for nguid in info["notes"]:
                ET.SubElement(sel_el, _q("NoteRef"), {"targetGUID": nguid})

        # Emit source-level <NoteRef> (time-only codings & comments)
        for nguid in source_note_refs:
            ET.SubElement(src_el, _q("NoteRef"), {"targetGUID": nguid})

        # Emit <VariableValue> (strict XSD order: after PlainTextSelection and NoteRef)
        for vname in var_order:
            val = vmap.get(vname)
            if val:
                vv_el = ET.SubElement(src_el, _q("VariableValue"))
                ET.SubElement(vv_el, _q("VariableRef"), {"targetGUID": var_guids[vname]})
                tv_el = ET.SubElement(vv_el, _q("TextValue"))
                tv_el.text = val

    # 5. <Notes> (strict XSD order: after Sources)
    if notes_records:
        notes_el = ET.SubElement(root, _q("Notes"))
        for nr in notes_records:
            n_el = ET.SubElement(
                notes_el,
                _q("Note"),
                {
                    "guid": nr["guid"],
                    "name": nr["name"],
                    "creatingUser": user_guid,
                    "creationDateTime": nr["created"],
                },
            )
            pt_el = ET.SubElement(n_el, _q("PlainTextContent"))
            pt_el.text = nr["text"]
            if nr["code_guid"]:
                sel_el = ET.SubElement(
                    n_el,
                    _q("PlainTextSelection"),
                    {
                        "guid": _guid(),
                        "startPosition": "0",
                        "endPosition": str(len(nr["text"])),
                        "creatingUser": user_guid,
                        "creationDateTime": nr["created"],
                    },
                )
                cod_el = ET.SubElement(
                    sel_el,
                    _q("Coding"),
                    {
                        "guid": _guid(),
                        "creatingUser": user_guid,
                        "creationDateTime": nr["created"],
                    },
                )
                ET.SubElement(cod_el, _q("CodeRef"), {"targetGUID": nr["code_guid"]})

    ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.qde", xml_bytes)
            for arcname, content in source_files:
                zf.writestr(arcname, content.encode("utf-8"))
        os.replace(tmp, target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    return {
        "path": target,
        "sources": len(loaded),
        "codes": len(code_guids),
        "codings": total_codings,
        "notes": len(notes_records),
        "variables": len(var_guids),
    }
