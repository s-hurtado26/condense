"""Workshop sections: the agenda of a workshop day (Welcome, Dioramas, Break, Risks intro …), set once for the day and
followed by each of that day's session recordings — shifted for one whose recording started later or earlier, or with
its own times. Separate from episodes (an interview, a moment): sections are the structure of the whole session.

Kept in the project file:

    "sections": {
      "days": {"Day 2": [{"name": "Welcome", "start": 0, "end": 900}, …]},
      "transcripts": {"Day 2/Group 2/G2D2.transcript.json": {"mode": "shift", "shift": 240},
                      "Day 2/Group 3/G3D2.transcript.json": {"mode": "own", "own": […]},
                      "Day 2/Group 1/Interviews/G1D2_I1.transcript.json": {"mode": "day"}},
      "colors": {"Welcome": "#38bdf8", …}
    }

Times are seconds from the start of the recording. Transcripts follow their day unless set otherwise; interview
clips have no sections unless set (a clip is not on the workshop's clock). The day is the project's level
called "Day" (or its first level).
"""
from pathlib import Path
from typing import Dict, List, Optional, Sequence

PALETTE = ["#38bdf8", "#a3e635", "#fbbf24", "#f472b6", "#a78bfa", "#2dd4bf", "#fb923c", "#94a3b8", "#f87171", "#facc15"]
MODES = ("day", "shift", "own", "none")


def normalized(rows: Sequence[Dict]) -> List[Dict]:
    """Named sections with an end after their start, by start."""
    out = []
    for r in rows or []:
        name = " ".join(str(r.get("name", "")).split())
        try:
            a, b = float(r.get("start")), float(r.get("end"))
        except (TypeError, ValueError):
            continue
        if name and b > a >= 0:
            out.append({"name": name, "start": round(a, 2), "end": round(b, 2)})
    return sorted(out, key=lambda r: (r["start"], r["end"]))


def agenda_level(level_names: Sequence[str]) -> str:
    for n in level_names:
        if str(n).lower() == "day":
            return n
    return level_names[0] if level_names else ""


def load(project: Path) -> Dict:
    """The project's sections: {"level", "days", "transcripts", "colors"}."""
    from condense.core import project as proj
    data = proj.load_project(Path(project) / proj.PROJECT_FILE)
    raw = dict(data.get("sections") or {})
    try:
        levels = proj.project_settings(project)["levels"]
    except Exception:  # noqa: BLE001
        levels = list(data.get("levels") or [])
    out = {"level": agenda_level(levels),
           "days": {str(k): normalized(v) for k, v in (raw.get("days") or {}).items()},
           "transcripts": {}, "colors": {str(k): str(v) for k, v in (raw.get("colors") or {}).items()}}
    for key, t in (raw.get("transcripts") or {}).items():
        if isinstance(t, dict) and t.get("mode") in MODES:
            out["transcripts"][str(key)] = {"mode": t["mode"], "shift": float(t.get("shift") or 0.0),
                                            "own": normalized(t.get("own") or [])}
    return out


def save(project: Path, data: Dict) -> Path:
    from condense.core import project as proj
    days = {d: normalized(v) for d, v in (data.get("days") or {}).items() if normalized(v)}
    transcripts = {}
    for key, t in (data.get("transcripts") or {}).items():
        mode = t.get("mode", "day")
        if mode == "shift":
            transcripts[key] = {"mode": "shift", "shift": round(float(t.get("shift") or 0.0), 2)}
        elif mode == "own":
            transcripts[key] = {"mode": "own", "own": normalized(t.get("own") or [])}
        elif mode in ("day", "none"):
            transcripts[key] = {"mode": mode}
    names = {r["name"] for v in days.values() for r in v} | {r["name"] for t in transcripts.values() for r in t.get("own") or []}
    colors = {n: c for n, c in (data.get("colors") or {}).items() if n in names}
    return proj.update_project(project, sections={"days": days, "transcripts": transcripts, "colors": colors})


def key_of(project: Path, path: Path) -> str:
    """A transcript's key: its path inside the project (so the same name in two groups stays apart)."""
    try:
        return Path(path).resolve().relative_to(Path(project).resolve()).as_posix()
    except ValueError:
        return Path(path).name


def color_for(data: Dict, name: str) -> str:
    """A section's colour: the one chosen for it, else the next free one of PALETTE, kept from then on — the same on
    every day and in every group."""
    colors = data.setdefault("colors", {})
    if name not in colors:
        used = set(colors.values())
        colors[name] = next((c for c in PALETTE if c not in used), PALETTE[len(colors) % len(PALETTE)])
    return colors[name]


def peek_colors(data: Dict, names: Sequence[str]) -> Dict[str, str]:
    """The colours names have or would get, in order, without giving them any (while they are being typed)."""
    colors = dict(data.get("colors") or {})
    for name in names:
        if name and name not in colors:
            used = set(colors.values())
            colors[name] = next((c for c in PALETTE if c not in used), PALETTE[len(colors) % len(PALETTE)])
    return colors


def _default_mode(role: Optional[str]) -> str:
    """Interview clips are not on the workshop's clock: none unless set. Everything else follows its day."""
    return "none" if (role or "").lower() == "interview" else "day"


def setting_for(project: Path, path: Path, data: Dict, role: Optional[str] = None) -> Dict:
    """How a transcript gets its sections: {"mode": day | shift | own | none, "shift", "own"}."""
    t = (data.get("transcripts") or {}).get(key_of(project, path))
    if t:
        return {"mode": t.get("mode", "day"), "shift": float(t.get("shift") or 0.0), "own": list(t.get("own") or [])}
    return {"mode": _default_mode(role), "shift": 0.0, "own": []}


def day_of(project: Path, path: Path, data: Dict) -> str:
    from condense.core import project as proj
    try:
        levels = proj.project_settings(project)["levels"]
        return dict(proj.level_path(project, Path(path), levels) or []).get(data.get("level") or agenda_level(levels), "")
    except Exception:  # noqa: BLE001
        return ""


def for_transcript(project: Path, path: Path, data: Optional[Dict] = None, role: Optional[str] = None) -> List[Dict]:
    """The sections of one transcript: [{"name", "start", "end", "color"}] — its day's, shifted, or its own."""
    data = data if data is not None else load(project)
    cur = setting_for(project, path, data, role)
    mode = cur["mode"]
    if mode == "none":
        return []
    if mode == "own":
        rows = normalized(cur["own"])
    else:
        rows = list((data.get("days") or {}).get(day_of(project, path, data)) or [])
        shift = cur["shift"] if mode == "shift" else 0.0
        rows = [{"name": r["name"], "start": max(0.0, r["start"] + shift), "end": max(0.0, r["end"] + shift)} for r in rows]
        rows = [r for r in rows if r["end"] > r["start"]]
    colors = peek_colors(data, [r["name"] for r in rows])  # (looks up, never hands out: names being typed get none)
    return [dict(r, color=colors[r["name"]]) for r in rows]


def at(sections: Sequence[Dict], t: float) -> Optional[Dict]:
    """The section at time t (None if none)."""
    for r in sections:
        if r["start"] <= t < r["end"]:
            return r
    return None
