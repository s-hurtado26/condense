"""The timeline overview: a column per slot; per day its sections, per group its episodes (labelled with their times),
optionally comment counts; Excel with colours, or CSV."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from condense.core import coding as cod  # noqa: E402
from condense.core import project as proj  # noqa: E402
from condense.core import sections as seclib  # noqa: E402
from condense.core import timeline_export as tx  # noqa: E402
from test_word_ids import make  # noqa: E402


def study(tmp_path):
    proj.save_project(tmp_path, ["Facilitator"], name="Study")
    proj.update_project(tmp_path, levels=["Day", "Group"])
    docs = {}
    for day in ("Day 1", "Day 2"):
        for g in ("Group 1", "Group 3", "Group 4"):
            f = tmp_path / day / g / "Session Recordings" / f"{g[-1]}{day[-1]}"
            f.mkdir(parents=True)
            docs[(day, g)] = make(f, n_segs=40)
    d = docs[("Day 2", "Group 1")]
    d.data["episodes"] = [{"start": 656.0, "end": 1000.0, "type": "Interview", "label": "G1D2_I4"},
                          {"start": 1886.0, "end": 2100.0, "type": "Interview", "label": "G1D2_I6"}]
    w = d.segments[3]["words"]
    cod.add_coding(d, cod.COMMENT, w[0]["start"], w[-1]["end"], w[0]["wid"], w[-1]["wid"], memo="a note")
    d.save()
    data = seclib.load(tmp_path)
    data["days"]["Day 1"] = [{"name": "Intro & Icebreaker", "start": 0, "end": 1500}, {"name": "Dioramas", "start": 1500, "end": 10800}]
    data["days"]["Day 2"] = [{"name": "Risks and SM features", "start": 0, "end": 4200}, {"name": "Risk prevention", "start": 4200, "end": 6000}]
    seclib.save(tmp_path, data)
    return docs


def test_grid(tmp_path):
    study(tmp_path)
    rows = proj.overview(tmp_path)
    grid = tx.build(tmp_path, rows, slot_s=300, comments=True)
    kinds = [(r["kind"], r["label"]) for r in grid["rows"]]
    assert kinds[:4] == [("day", "Day 1"), ("group", "Group 1"), ("comments", "  comments"), ("group", "Group 3")]
    day1 = grid["rows"][0]["cells"]
    assert day1[0][0] == "Intro & Icebreaker" and day1[5][0] == "Dioramas" and day1[4][0] == "" and day1[4][1] == day1[0][1]
    assert grid["slots"] == 36  # 3 hours of Day 1's agenda
    g1d2 = next(r for i, r in enumerate(grid["rows"]) if r["label"] == "Group 1" and grid["rows"][i - 0]["kind"] == "group"
                and any(x["label"] == "Day 2" for x in grid["rows"][:i]))
    assert g1d2["cells"][2][0] == "I4: (00:10:56 - 00:16:40)" and g1d2["cells"][6][0] == "I6: (00:31:26 - 00:35:00)"
    assert 3 in g1d2["cells"] and g1d2["cells"][3][0] == ""  # coloured on, no text
    com = grid["rows"][grid["rows"].index(g1d2) + 1]
    assert list(com["cells"].values())[0][0] == "✎ 1"
    only = tx.build(tmp_path, rows, slot_s=600, days=["Day 2"], groups=["Group 1"])
    assert [(r["kind"], r["label"]) for r in only["rows"]] == [("day", "Day 2"), ("group", "Group 1")]
    assert only["rows"][1]["cells"][1][0].startswith("I4")


def test_write(tmp_path):
    study(tmp_path)
    grid = tx.build(tmp_path, proj.overview(tmp_path))
    out = tx.write(grid, tmp_path / "timeline.xlsx", title="Study")
    from openpyxl import load_workbook
    ws = load_workbook(out).active
    assert ws.cell(1, 2).value == "0:00" and ws.cell(1, 3).value == "0:05" and ws.cell(2, 1).value == "Day 1"
    assert ws.cell(2, 2).value == "Intro & Icebreaker" and ws.cell(2, 2).fill.fgColor.rgb.endswith(ws.cell(2, 3).fill.fgColor.rgb[-6:])
    assert ws.freeze_panes == "B2"
    out = tx.write(grid, tmp_path / "timeline.csv")
    lines = list(csv.reader(open(out, encoding="utf-8-sig")))
    assert lines[0][:3] == ["", "0:00", "0:05"] and lines[1][:2] == ["Day 1", "Intro & Icebreaker"]
    assert len(lines) == 1 + 2 * 4  # header, 2 days × (day + 3 groups)


def test_episode_text():
    assert tx.episode_text({"label": "G4D2_I5", "start": 3779, "end": 4559}) == "I5: (01:02:59 - 01:15:59)"
    assert tx.episode_text({"label": "", "type": "Plenary", "start": 0, "end": 60}) == "Plenary: (00:00:00 - 00:01:00)"
