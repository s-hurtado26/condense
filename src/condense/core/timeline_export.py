"""The timeline overview: the whole project on one sheet — a column per time slot (5 minutes by default), and for each
day a row with its workshop sections, then a row per group with its episodes (the interviews), labelled with their
times — "I4: (00:10:56 - 00:13:20)". Optionally a row under each group with how many comments each slot has.

Written as Excel (the sections' and episodes' colours fill their cells, a name in the cell where it starts and running
over the next ones) or as CSV (the same text in the same cells, without colours).
"""
import math
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from condense.core import sections as seclib
from condense.core.log import logged

SLOT_CHOICES = (60, 120, 300, 600, 900)


def _hms(t: float) -> str:
    s = int(round(max(0.0, float(t))))
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def slot_label(k: int, slot_s: int) -> str:
    t = k * slot_s
    return f"{t // 3600}:{t // 60 % 60:02d}"


def episode_text(ep: Dict) -> str:
    """'I4: (00:10:56 - 00:13:20)': its label (the part after the last _ of a long one like G1D2_I4), and its times."""
    label = str(ep.get("label") or "").strip()
    if "_" in label:
        label = label.rsplit("_", 1)[-1] or label
    label = label or str(ep.get("type") or "Episode")
    return f"{label}: ({_hms(ep['start'])} - {_hms(ep['end'])})"


def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def build(project: Path, rows: Sequence[Dict], slot_s: int = 300, episode_types: Optional[Iterable[str]] = None,
          comments: bool = False, days: Optional[Iterable[str]] = None, groups: Optional[Iterable[str]] = None,
          load=None) -> Dict:
    """The grid. rows: project.overview's rows (path, levels, role). load(path) gives a transcript (for its episodes
    and comments; default TranscriptDocument.load). Returns {"slots", "slot_s", "rows": [{"kind", "label",
    "cells": {slot: (text, colour)}}]} — kind "day", "group" or "comments"."""
    from condense.core import coding as cod
    from condense.core import episodes as eplib
    from condense.core import project as proj
    if load is None:
        from condense.core.transcript import TranscriptDocument
        load = TranscriptDocument.load
    level_names = proj.project_settings(project)["levels"]
    data = seclib.load(project)
    day_level = data.get("level") or seclib.agenda_level(level_names)
    group_level = next((n for n in reversed(level_names) if n != day_level), "")
    by_day_group: Dict[Tuple[str, str], List[Dict]] = {}
    all_days, all_groups = set(data.get("days") or {}), set()
    for r in rows:
        if "error" in r or r.get("role") == "interview":
            continue  # interview clips: their episodes are in the session they come from
        lv = dict(r.get("levels") or [])
        d, g = str(lv.get(day_level, "")), str(lv.get(group_level, "")) if group_level else str(r.get("name", ""))
        all_days.add(d)
        all_groups.add(g)
        by_day_group.setdefault((d, g), []).append(r)
    with logged("Reading the project's groups for the overview"):
        all_groups |= set(proj.groups_in(project)) if group_level else set()
    want_days = set(days) if days is not None else None
    want_groups = set(groups) if groups is not None else None
    day_list = sorted((d for d in all_days if d and (want_days is None or d in want_days)), key=_natural)
    group_list = sorted((g for g in all_groups if g and (want_groups is None or g in want_groups)), key=_natural)
    types = set(episode_types) if episode_types is not None else None
    colors = seclib.peek_colors(data, [s["name"] for v in data.get("days", {}).values() for s in v])
    ep_colors = eplib.type_colors(proj.project_settings(project).get("episode_types") or [])
    out_rows: List[Dict] = []
    end = 0.0
    for d in day_list:
        cells: Dict[int, Tuple[str, str]] = {}
        for s in data.get("days", {}).get(d) or []:
            _place(cells, s["start"], s["end"], s["name"], colors.get(s["name"], "#94a3b8"), slot_s)
            end = max(end, s["end"])
        out_rows.append({"kind": "day", "label": d, "cells": cells})
        for g in group_list:
            gcells: Dict[int, Tuple[str, str]] = {}
            ccells: Dict[int, Tuple[str, str]] = {}
            counts: Dict[int, int] = {}
            for r in by_day_group.get((d, g), []):
                try:
                    doc = load(Path(r["path"]))
                except Exception:  # noqa: BLE001
                    continue
                for ep in sorted(doc.episodes, key=lambda e: e["start"]):
                    if types is not None and ep.get("type") not in types:
                        continue
                    _place(gcells, float(ep["start"]), float(ep["end"]), episode_text(ep),
                           ep_colors.get(ep.get("type"), "#94a3b8"), slot_s)
                    end = max(end, float(ep["end"]))
                if comments:
                    for c in cod.resolve(doc):
                        if c.get("code") == cod.COMMENT:
                            t = float(c["start"])
                            counts[int(t // slot_s)] = counts.get(int(t // slot_s), 0) + 1
                            end = max(end, t)
            out_rows.append({"kind": "group", "label": g, "cells": gcells})
            if comments:
                for k, n in counts.items():
                    ccells[k] = (f"✎ {n}", "#e5e7eb")
                out_rows.append({"kind": "comments", "label": "  comments", "cells": ccells})
    slots = max(1, int(math.ceil(end / slot_s)))
    for r in out_rows:
        slots = max(slots, max(r["cells"], default=-1) + 1)
    return {"slots": slots, "slot_s": slot_s, "rows": out_rows}


def _place(cells: Dict[int, Tuple[str, str]], a: float, b: float, text: str, color: str, slot_s: int) -> None:
    """A stretch [a, b): its colour in every slot it touches, its text in the first one free of text."""
    k0 = int(max(0.0, a) // slot_s)
    k1 = max(k0, int(math.ceil(max(a, b) / slot_s)) - 1)
    placed = False
    for k in range(k0, k1 + 1):
        cur = cells.get(k)
        if not placed and (cur is None or not cur[0]):
            cells[k] = (text, color)
            placed = True
        else:
            cells[k] = (cur[0] if cur else "", color)
    if not placed:  # every slot of it already has a name: add to the first
        cur = cells.get(k0, ("", color))
        cells[k0] = ((cur[0] + " · " if cur[0] else "") + text, color)


def _tint(color: str, f: float) -> str:
    c = color.lstrip("#")
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{int(round(255 + (x - 255) * f)):02X}" for x in rgb)


def write(grid: Dict, path: Path, title: str = "") -> Path:
    path = Path(path)
    head = [""] + [slot_label(k, grid["slot_s"]) for k in range(grid["slots"])]
    if path.suffix.lower() == ".csv":
        import csv
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            for r in grid["rows"]:
                w.writerow([r["label"]] + [r["cells"].get(k, ("", ""))[0] for k in range(grid["slots"])])
        return path
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Timeline"
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, size=9)
        c.alignment = Alignment(horizontal="left")
    line = Side(style="thin", color="555555")
    fills: Dict[str, PatternFill] = {}
    for r in grid["rows"]:
        ws.append([r["label"]] + [r["cells"].get(k, ("", ""))[0] or None for k in range(grid["slots"])])
        row = ws.max_row
        first = ws.cell(row, 1)
        first.font = Font(bold=r["kind"] == "day", size=10, color="666666" if r["kind"] == "comments" else "000000")
        for k, (text, color) in r["cells"].items():
            strength = 0.35 if r["kind"] == "day" else 0.18 if r["kind"] == "group" else 0.12
            key = f"{color}{strength}"
            if key not in fills:
                fills[key] = PatternFill("solid", fgColor=_tint(color, strength))
            cell = ws.cell(row, k + 2)
            cell.fill = fills[key]
            cell.font = Font(size=9)
            cell.alignment = Alignment(horizontal="left", wrap_text=False)
        if r["kind"] == "day":  # a line above each day, as between the days of a printed schedule
            for col in range(1, grid["slots"] + 2):
                ws.cell(row, col).border = Border(top=line)
    ws.column_dimensions["A"].width = 16
    for k in range(grid["slots"]):
        ws.column_dimensions[get_column_letter(k + 2)].width = 7
    ws.freeze_panes = "B2"
    if title:
        wb.properties.title = title
    tmp = path.with_name(path.name + ".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(path)
    return path
