"""The placeholders of every name pattern in Condense — the study's folder template (core/structure.py) and naming
recordings (core/renaming.py) use the same ones, written the same way:

    {Day} {Group} …   a level's folder name (any folder at that place, e.g. "Day 1 2026-08-10")
    {day} {group} …   its number (the first number in the folder's name)
    {n}               the clip's number (interview 1, 2 …)
    {date}            2026.08.10 (from a date in the folder names, else when the video was recorded) — naming only
    {type}            Session, Interview — naming only
    {part}            _part1, _part2 … when a session has several recordings, else nothing — naming only
    {name}            the recording's current name — naming only
"""
import re
from typing import Dict, List, Tuple

TOKEN = re.compile(r"\{([A-Za-z][A-Za-z0-9_ ]*)\}")
OPTIONAL = ("part",)  # may be empty without making a name unusable
HELP = ("{group} {day} …: the folders' numbers  ·  {Group} {Day} …: their names  ·  {n}: the clip's number  ·  "
        "{date}: 2026.08.10  ·  {type}: Session / Interview  ·  {part}: _part1 … for a session in parts  ·  "
        "{name}: the current name")
HELP_FOLDERS = ("{Day}, {Group} … are any folder at that place; {day}, {group} … their numbers; {n} the clip's number "
                "(the same placeholders as Project ▸ Name Recordings by Pattern…)")


def tokens(pattern: str) -> List[str]:
    return TOKEN.findall(pattern or "")


def fill(pattern: str, values: Dict, keep_unknown: bool = False) -> Tuple[str, List[str]]:
    """The pattern with its placeholders filled; and those that had no value (OPTIONAL ones may be empty). With
    keep_unknown, a placeholder without a value stays as it is (a template still to be matched)."""
    missing: List[str] = []

    def one(m):
        key = m.group(1)
        v = values.get(key)
        if v is None or v == "":
            if keep_unknown:
                return m.group(0)
            if key not in OPTIONAL:
                missing.append(key)
            return ""
        return str(v)
    return TOKEN.sub(one, pattern or ""), missing
