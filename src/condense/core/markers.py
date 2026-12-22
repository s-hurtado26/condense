"""Customizable transcription markers (global defaults + optional per-project overrides)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

Marker = Tuple[str, str, str]  # (label, text with optional {t}, shortcut letter A-Z or "")

DEFAULT_MARKERS: List[Marker] = [
    ("Laughter", "[laughs]", "L"),
    ("Inaudible (with time)", "[inaudible {t}]", "I"),
    ("Unclear word", "[unclear: ]", "U"),
    ("Crosstalk", "[crosstalk]", "C"),
    ("Pause", "[pause]", "P"),
    ("German", "[German]", "G"),
    ("Non-verbal / gesture", "[gestures]", "N"),
]


def normalize_markers(raw: Optional[Iterable]) -> List[Marker]:
    """Validate and clean a raw marker list into `[(label, text, key), ...]`.

    Empty labels/texts are dropped; shortcut keys are uppercased to a single A-Z letter and deduplicated.
    """
    if not raw:
        return []
    out: List[Marker] = []
    used_keys = set()
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        label = " ".join(str(item[0]).split())
        text = str(item[1]).strip()
        if not label or not text:
            continue
        raw_key = str(item[2]).strip().upper() if len(item) >= 3 and item[2] is not None else ""
        key = raw_key[0] if raw_key and raw_key[0].isascii() and raw_key[0].isalpha() else ""
        if key and key in used_keys:
            key = ""
        if key:
            used_keys.add(key)
        out.append((label, text, key))
    return out


def serialize_markers(markers: Iterable[Marker]) -> List[List[str]]:
    return [[label, text, key] for label, text, key in normalize_markers(markers)]


def project_markers(project_dir: Optional[Path]) -> List[Marker]:
    """Return custom markers saved in `condense-project.json`, or [] if none are set."""
    if project_dir is None:
        return []
    from condense.core import project as proj
    pf = Path(project_dir) / proj.PROJECT_FILE
    if not pf.is_file():
        return []
    return normalize_markers(proj.load_project(pf).get("markers"))


def resolve_markers(settings: Dict, project_dir: Optional[Path] = None) -> List[Marker]:
    """Active markers: project override > global settings > DEFAULT_MARKERS."""
    pm = project_markers(project_dir)
    if pm:
        return pm
    gm = normalize_markers(settings.get("markers") if isinstance(settings, dict) else None)
    if gm:
        return gm
    return list(DEFAULT_MARKERS)
