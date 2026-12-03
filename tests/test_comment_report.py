"""The comment report (Word, with a spreadsheet beside it): one entry per comment of any length, in time order, under
headings of the project's levels; codes in the stretch, the episode, the passage; pseudonyms in texts and speakers;
frames chosen by length; a valid .docx that Word can open."""
import sys
import zipfile
from pathlib import Path
from xml.dom import minidom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from condense.core import coding as cod  # noqa: E402
from condense.core import comment_report as cr  # noqa: E402
from condense.core import docx  # noqa: E402
from test_word_ids import make  # noqa: E402


def setup(tmp_path, name="G1D1"):
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    doc = make(folder, n_segs=60)
    cb = cod.Codebook.for_project(tmp_path)
    making = cb.add("Making")
    w = doc.segments[2]["words"]
    doc.segments[2]["speaker"] = "Robin"
    cod.add_coding(doc, cod.COMMENT, w[0]["start"], w[-1]["end"], w[0]["wid"], w[-1]["wid"],
                   memo="Robin starts building.\n\nThe others watch.")
    cod.add_coding(doc, cod.COMMENT, 70.0, 130.0, memo="A long stretch, by time")
    w9 = doc.segments[9]["words"]
    cod.add_coding(doc, making, w9[0]["start"], w9[-1]["end"], w9[0]["wid"], w9[-1]["wid"], memo="the raft")
    cod.add_coding(doc, making, 75.0, 80.0)
    cod.add_coding(doc, making, 90.0, 95.0)
    doc.set_segment_note(20, "check this word")
    doc.data["episodes"] = [{"start": 60.0, "end": 200.0, "type": "Phase", "label": "Building"}]
    doc.save()
    return doc, cb


def test_entries(tmp_path):
    doc, cb = setup(tmp_path)
    es = cr.entries(doc, cb, ("comment",))
    assert [e["text"] for e in es] == ["Robin starts building.\n\nThe others watch.", "check this word",
                                       "A long stretch, by time"]  # (the segment's note: a comment since 0.38)
    long = es[2]
    assert long["episode"] == "Phase Building" and long["by_time"]
    assert ("Making", cb.get(cb.codes[0]["id"])["color"], 2) in long["codes_here"]  # two codings of Making in it
    assert long["turns"] and all(t["start"] < 130 for t in long["turns"])
    ents = cr.entries(doc, cb, ("comment", "memo"))
    kinds = [e["kind"] for e in ents]
    assert kinds.count("memo") == 1 and kinds.count("note") == 0  # a coding without a memo is no entry
    assert any(e["kind"] == "comment" and e["text"] == "check this word" for e in ents)  # the segment's note: a comment


def test_pseudonyms_in_texts_and_speakers(tmp_path):
    from condense.core import names as nameslib
    doc, cb = setup(tmp_path)
    twin = nameslib.pseudonymised(doc, {"Robin": "Child 3"})
    e = cr.entries(twin, cb, ("comment",), {"Robin": "Child 3"})[0]
    assert e["text"].startswith("Child 3 starts") and "Robin" not in e["speakers"] and "Child 3" in e["speakers"]


def test_frame_times():
    assert [w for w, _t in cr.frame_times({"start": 10.0, "end": 400.0}, 2)] == ["start", "end"]
    assert [w for w, _t in cr.frame_times({"start": 10.0, "end": 400.0}, 3)] == ["start", "middle", "end"]
    assert cr.frame_times({"start": 10.0, "end": 18.0}, 3) == [("middle", 14.0)]  # short: one frame
    assert cr.frame_times({"start": 10.0, "end": 400.0}, 0) == []
    assert cr.duration_text(45) == "45 s" and cr.duration_text(455) == "7 min 35 s" and cr.duration_text(3725) == "1 h 02 min"


def test_report_and_sheet(tmp_path):
    d1, cb = setup(tmp_path, "G1D1")
    d2, _ = setup(tmp_path, "G2D1")
    sessions = [{"doc": d2, "name": "G2D1", "type": "session", "levels": [("Day", "Day 1"), ("Group", "Group 2")]},
                {"doc": d1, "name": "G1D1", "type": "session", "levels": [("Day", "Day 1"), ("Group", "Group 1")]}]
    out = tmp_path / "report.docx"
    res = cr.export(sessions, out, cb, ("comment", "memo"), frames=2, passage="short", repl={"Robin": "Child 3"},
                    spreadsheet=tmp_path / "report.xlsx", title="Comments — test")
    assert res["entries"] == 8 and res["sessions"] == 2  # (with each transcript's segment note, a comment now)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert {"[Content_Types].xml", "word/document.xml", "word/styles.xml", "_rels/.rels"} <= set(names)
        xml = z.read("word/document.xml").decode("utf-8")
        for part in names:
            if part.endswith(".xml") or part.endswith(".rels"):
                minidom.parseString(z.read(part))  # every part is well-formed XML
    assert "Robin" not in xml and "Child 3 starts building" in xml
    assert xml.index("Group 1") < xml.index("Group 2")  # by the levels, not the order given
    assert xml.count(">Day 1<") == 1  # one heading for the day, both groups under it
    from openpyxl import load_workbook
    ws = load_workbook(tmp_path / "report.xlsx").active
    head = [c.value for c in ws[1]]
    assert head[:4] == ["Day", "Group", "Type", "Transcript"] and "Codes here" in head
    assert ws.max_row == 9 and ws.cell(2, head.index("No.") + 1).value == 1  # 8 entries (segment notes are comments)
    # Group first
    res = cr.export(sessions, out, cb, ("comment",), order=["Group", "Day"])
    xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
    assert xml.index("Group 1") < xml.index("Day 1") < xml.index("Group 2")


def test_docx_text_is_safe(tmp_path):
    book = docx.Document("t")
    book.paragraph(["a < b & c \x07 bell\nnext line\ttab"])
    book.pictures([(b"\xff\xd8fakejpeg\xff\xd9", 0.5625, "0:01:00 (start)")])
    path = book.save(tmp_path / "t.docx")
    with zipfile.ZipFile(path) as z:
        doc = minidom.parseString(z.read("word/document.xml"))
        assert "word/media/image1.jpeg" in z.namelist()
    assert doc.getElementsByTagName("w:br") and doc.getElementsByTagName("w:tab") and doc.getElementsByTagName("w:drawing")
