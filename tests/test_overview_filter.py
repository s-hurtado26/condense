"""Project ▸ Overview's filter and sort, without Tk (gui/overview_ui.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import stub_tk2  # noqa: E402,F401  (GUI modules import tkinter)

from condense.gui.overview_ui import overview_cell, overview_matches, overview_sort_key  # noqa: E402

COLS = ["name", "a:Day", "a:Group", "a:Type", "length", "checked", "codings", "speakers"]


def row(name, day, group, typ="Session", length=3600.0, checked=50, codings=0):
    return {"name": name, "auto": {"Day": day, "Group": group, "Type": typ}, "length_s": length, "checked_pct": checked,
            "codings": codings, "speaker_names": ["Ana", "Speaker 2"]}


def test_cells():
    r = row("G3D1", "Day 1", "Group 3", length=3725.0, codings=4)
    assert overview_cell(r, "length") == "1:02:05"
    assert overview_cell(r, "checked") == "50%"
    assert overview_cell(r, "codings") == "4" and overview_cell(row("x", "", ""), "codings") == ""
    assert overview_cell(r, "speakers") == "Ana"  # (generic speakers left out)


def test_a_word_and_its_number_go_together():
    g3, g1 = row("a", "Day 1", "Group 3"), row("b", "Day 1", "Group 1", length=13 * 60)
    assert overview_matches(g3, ["group", "3"], COLS)
    assert not overview_matches(g1, ["group", "3"], COLS)  # not "Group 1" of a 13-minute session
    assert not overview_matches(row("c", "Day 1", "Group 31"), ["group", "3"], COLS)
    assert overview_matches(g3, ["gro", "day"], COLS) and overview_matches(g3, [], COLS)
    assert not overview_matches(g3, ["roup"], COLS)  # words start a word of the row


def test_sorted_naturally_numbers_first():
    rows = [row("x", "Day 1", "Group 10"), row("y", "Day 1", "Group 2"), row("z", "Day 2", "Group 1")]
    assert [r["name"] for r in sorted(rows, key=lambda r: overview_sort_key(r, "a:Group"))] == ["z", "y", "x"]
    assert [r["name"] for r in sorted(rows, key=lambda r: overview_sort_key(r, "a:Day"))] == ["y", "x", "z"]
