"""Workshop sections: a day's agenda for all its sessions; a shift or own times per transcript; interviews without
unless set; one colour per name; the section at a time."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from condense.core import project as proj  # noqa: E402
from condense.core import sections as seclib  # noqa: E402


def study(tmp_path):
    proj.save_project(tmp_path, ["Facilitator"], name="Study")
    proj.update_project(tmp_path, levels=["Day", "Group"])
    paths = {}
    for day in ("Day 1", "Day 2"):
        for g in ("Group 1", "Group 2"):
            f = tmp_path / day / g
            f.mkdir(parents=True)
            p = f / f"{g[-1]}{day[-1]}.transcript.json"
            p.write_text("{}")
            paths[(day, g)] = p
    return paths


AGENDA = [{"name": "Welcome", "start": 0, "end": 900}, {"name": "Dioramas", "start": 900, "end": 6000},
          {"name": "Break", "start": 6000, "end": 7200}]


def test_day_shift_own_none(tmp_path):
    paths = study(tmp_path)
    data = seclib.load(tmp_path)
    assert data["level"] == "Day" and data["days"] == {}
    data["days"]["Day 1"] = AGENDA + [{"name": "", "start": 0, "end": 5}, {"name": "Bad", "start": 50, "end": 10}]
    data["transcripts"][seclib.key_of(tmp_path, paths[("Day 1", "Group 2")])] = {"mode": "shift", "shift": 240}
    seclib.save(tmp_path, data)
    data = seclib.load(tmp_path)
    assert [r["name"] for r in data["days"]["Day 1"]] == ["Welcome", "Dioramas", "Break"]  # the incomplete ones left out
    g1 = seclib.for_transcript(tmp_path, paths[("Day 1", "Group 1")], data, role="session")
    g2 = seclib.for_transcript(tmp_path, paths[("Day 1", "Group 2")], data, role="session")
    assert [(r["name"], r["start"], r["end"]) for r in g1][:2] == [("Welcome", 0, 900), ("Dioramas", 900, 6000)]
    assert [(r["start"], r["end"]) for r in g2][:2] == [(240, 1140), (1140, 6240)]  # shifted 4 min
    assert seclib.for_transcript(tmp_path, paths[("Day 2", "Group 1")], data, role="session") == []  # Day 2: no agenda
    assert seclib.for_transcript(tmp_path, paths[("Day 1", "Group 1")], data, role="interview") == []  # interviews: none
    assert g1[0]["color"] == g2[0]["color"] and g1[0]["color"] != g1[1]["color"]  # one colour per name
    key = seclib.key_of(tmp_path, paths[("Day 1", "Group 1")])
    data["transcripts"][key] = {"mode": "own", "own": [{"name": "Dioramas", "start": 100, "end": 200}]}
    assert [(r["name"], r["start"]) for r in seclib.for_transcript(tmp_path, paths[("Day 1", "Group 1")], data)] == [("Dioramas", 100)]
    data["transcripts"][key] = {"mode": "none"}
    assert seclib.for_transcript(tmp_path, paths[("Day 1", "Group 1")], data) == []
    assert seclib.setting_for(tmp_path, paths[("Day 2", "Group 2")], data, "interview")["mode"] == "none"


def test_at_and_colors(tmp_path):
    secs = seclib.normalized(AGENDA)
    assert seclib.at(secs, 950)["name"] == "Dioramas" and seclib.at(secs, 9000) is None
    data = {"colors": {}}
    a, b = seclib.color_for(data, "Welcome"), seclib.color_for(data, "Dioramas")
    assert a != b and seclib.color_for(data, "Welcome") == a


def test_timeline_pictures():
    from condense.core import timeline_img
    secs = [dict(r, color="#38bdf8") for r in seclib.normalized(AGENDA)]
    png, aspect = timeline_img.overview(7200, secs, [(100, 400, "1"), (120, 130, "2"), (5000, 5100, "3")], [(3000, 3600)])
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and 0.02 < aspect < 0.1
    png, aspect = timeline_img.entry(7200, secs, 100, 400, [])
    assert png[:4] == b"\x89PNG" and aspect < 0.03
