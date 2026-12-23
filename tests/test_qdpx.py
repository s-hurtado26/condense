"""Tests for REFI-QDA (.qdpx) project export (core/qdpx.py and gui/qdpx_ui.py)."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import stub_tk2  # noqa: E402,F401

from condense.core import attributes as attrlib  # noqa: E402
from condense.core import coding as cod  # noqa: E402
from condense.core import project as proj  # noqa: E402
from condense.core import qdpx as qdpxlib  # noqa: E402
from condense.core.transcript import TranscriptDocument  # noqa: E402

NS = {"q": qdpxlib.QDA_NS}


def _make_doc(folder: Path, name: str, segments, attributes=None, cuts=None) -> TranscriptDocument:
    folder.mkdir(parents=True, exist_ok=True)
    doc = TranscriptDocument.create(
        folder,
        name,
        {"segments": segments},
        "small",
        {},
        {},
        {},
        {"inputs": []},
    )
    if attributes:
        for k, v in attributes.items():
            attrlib.set_value(doc, k, v)
    if cuts:
        doc.set_cuts(cuts)
    doc.save()
    return doc


def _sample_project(tmp_path: Path):
    study = tmp_path / "Study"
    study.mkdir()
    proj.create_project(study, name="Clay Workshop", speakers=["Facilitator", "Robin", "Sam"])
    proj.update_project(
        study,
        levels=["Day", "Group"],
        attributes=[{"name": "Activity", "choices": ["Clay", "Drawing"]}],
        names=[
            {"name": "Robin", "pseudonym": "Child 1"},
            {"name": "Sam", "pseudonym": "Child 2"},
        ],
    )

    cb = cod.Codebook.for_project(study)
    c_collab = cb.add(
        "Collaboration",
        color="#34d399",
        definition="Working together on one artefact.",
        use_when="Participants share tools or ideas.",
        not_when="Parallel work without interaction.",
        example="Robin hands the clay to Sam.",
        memo="Watch for turn-taking.",
    )
    c_help = cb.add("Helping", parent=c_collab, color="#60a5fa", definition="Offering direct assistance.")
    c_gesture = cb.add("Gesture", color="#f87171")
    cb.save()

    s1_dir = study / "Day 1 2026-08-10" / "Group 1" / "Session_G1"
    doc1 = _make_doc(
        s1_dir,
        "Session_G1",
        [
            {
                "id": 0,
                "start": 0.0,
                "end": 3.0,
                "speaker": "Robin",
                "text": " Can Sam pass the clay please",
                "words": [
                    {"word": " Can", "start": 0.0, "end": 0.4, "probability": 0.95},
                    {"word": " Sam", "start": 0.4, "end": 0.8, "probability": 0.95},
                    {"word": " pass", "start": 0.8, "end": 1.2, "probability": 0.95},
                    {"word": " the", "start": 1.2, "end": 1.5, "probability": 0.95},
                    {"word": " clay", "start": 1.5, "end": 2.0, "probability": 0.95},
                    {"word": " please", "start": 2.0, "end": 2.8, "probability": 0.95},
                ],
            },
            {
                "id": 1,
                "start": 3.5,
                "end": 6.0,
                "speaker": "Sam",
                "text": " Sure Robin here you go",
                "words": [
                    {"word": " Sure", "start": 3.5, "end": 4.0, "probability": 0.95},
                    {"word": " Robin", "start": 4.0, "end": 4.5, "probability": 0.95},
                    {"word": " here", "start": 4.5, "end": 5.0, "probability": 0.95},
                    {"word": " you", "start": 5.0, "end": 5.4, "probability": 0.95},
                    {"word": " go", "start": 5.4, "end": 5.9, "probability": 0.95},
                ],
            },
            {
                "id": 2,
                "start": 6.5,
                "end": 8.0,
                "speaker": "Sam",
                "text": " This part is cut",
                "words": [
                    {"word": " This", "start": 6.5, "end": 6.9, "probability": 0.9},
                    {"word": " part", "start": 6.9, "end": 7.3, "probability": 0.9},
                    {"word": " is", "start": 7.3, "end": 7.6, "probability": 0.9},
                    {"word": " cut", "start": 7.6, "end": 8.0, "probability": 0.9},
                ],
            },
        ],
        attributes={"Activity": "Clay"},
        cuts=[(6.2, 8.2)],
    )
    w0 = doc1.segments[0]["words"]
    w1 = doc1.segments[1]["words"]

    # Word-attached coding with memo
    cod.add_coding(
        doc1,
        c_help,
        w0[2]["start"],
        w0[4]["end"],
        w0[2]["wid"],
        w0[4]["wid"],
        memo="Robin asks Sam politely.",
    )
    # Second code on overlapping span
    cod.add_coding(
        doc1,
        c_collab,
        w1[2]["start"],
        w1[4]["end"],
        w1[2]["wid"],
        w1[4]["wid"],
    )
    # Segment note (becomes a word-attached _comment)
    doc1.set_segment_note(1, "Sam smiles while handing it to Robin.")
    # Time-only coding (no speech)
    cod.add_coding(doc1, c_gesture, 10.0, 12.5, memo="Robin points at the clay model.")
    # Time-only comment
    cod.add_coding(doc1, cod.COMMENT, 15.0, 18.0, memo="Quiet focus moment.")
    doc1.save()

    return study, cb, doc1, {"collab": c_collab, "help": c_help, "gesture": c_gesture}


def test_qdpx_structure_hierarchy_offsets_memos_and_variables(tmp_path):
    study, cb, doc1, cids = _sample_project(tmp_path)
    out = tmp_path / "clay_export.qdpx"

    summary = qdpxlib.export_qdpx(
        [doc1.path],
        out,
        codebook=cb,
        project_name="Clay Workshop",
        project_dir=study,
        include_memos=True,
    )
    assert out.is_file()
    assert summary["sources"] == 1
    assert summary["codes"] == 3
    assert summary["codings"] == 3  # 2 word-attached + 1 time-only
    assert summary["notes"] == 4    # 1 coding memo + 1 segment note + 1 time-only coding note + 1 time-only comment
    assert summary["variables"] >= 4  # Activity, Day, Group, Type, Date

    with zipfile.ZipFile(out, "r") as zf:
        names = set(zf.namelist())
        assert "project.qde" in names
        qde_bytes = zf.read("project.qde")
        root = ET.fromstring(qde_bytes)

        # Namespace & root attributes
        assert root.tag == f"{{{qdpxlib.QDA_NS}}}Project"
        assert root.attrib["name"] == "Clay Workshop"
        assert root.attrib["origin"].startswith("Condense ")
        assert root.attrib["creatingUserGUID"]

        # XSD top-level element order: Users, CodeBook, Variables, Sources, Notes
        top_tags = [child.tag.split("}")[-1] for child in list(root)]
        assert top_tags == ["Users", "CodeBook", "Variables", "Sources", "Notes"]

        # Hierarchical codebook preservation
        codes_el = root.find("q:CodeBook/q:Codes", NS)
        top_codes = codes_el.findall("q:Code", NS)
        assert [c.attrib["name"] for c in top_codes] == ["Collaboration", "Gesture"]
        collab_el = top_codes[0]
        assert collab_el.attrib["color"] == "#34D399"
        assert collab_el.attrib["isCodable"] == "true"
        desc = collab_el.findtext("q:Description", namespaces=NS)
        assert "Working together on one artefact." in desc
        assert "When to use: Participants share tools or ideas." in desc
        assert "When not to use: Parallel work without interaction." in desc
        subcodes = collab_el.findall("q:Code", NS)
        assert [c.attrib["name"] for c in subcodes] == ["Helping"]
        assert subcodes[0].attrib["color"] == "#60A5FA"

        guid_to_code_name = {
            c.attrib["guid"]: c.attrib["name"]
            for c in root.findall(".//q:CodeBook//q:Code", NS)
        }

        # Sources & exact character-offset verification
        sources = root.findall("q:Sources/q:TextSource", NS)
        assert len(sources) == 1
        src = sources[0]
        assert src.attrib["name"] == "Session_G1"
        ptp = src.attrib["plainTextPath"]
        assert ptp.startswith("internal://")
        arc_path = "sources/" + ptp[len("internal://"):]
        assert arc_path in names
        source_text = zf.read(arc_path).decode("utf-8")

        # Cut segment should be excluded from plain text
        assert "This part is cut" not in source_text
        assert "Robin: Can Sam pass the clay please" in source_text
        assert "Sam: Sure Robin here you go" in source_text

        # Check XSD child sequence order inside TextSource: PlainTextSelection*, NoteRef*, VariableValue*
        src_child_tags = [c.tag.split("}")[-1] for c in list(src)]
        order_idx = {"PlainTextSelection": 0, "NoteRef": 1, "VariableValue": 2}
        ranks = [order_idx[t] for t in src_child_tags]
        assert ranks == sorted(ranks)

        # Verify every coded selection slices to exact coded words
        sliced_by_code = {}
        coding_note_refs = {}
        selection_note_refs = []
        for sel in src.findall("q:PlainTextSelection", NS):
            s0 = int(sel.attrib["startPosition"])
            s1 = int(sel.attrib["endPosition"])
            snippet = source_text[s0:s1]
            for coding_el in sel.findall("q:Coding", NS):
                cref = coding_el.find("q:CodeRef", NS).attrib["targetGUID"]
                cname = guid_to_code_name[cref]
                sliced_by_code[cname] = snippet
                nref = coding_el.find("q:NoteRef", NS)
                if nref is not None:
                    coding_note_refs[cname] = nref.attrib["targetGUID"]
            for nref in sel.findall("q:NoteRef", NS):
                selection_note_refs.append((snippet, nref.attrib["targetGUID"]))

        assert sliced_by_code["Helping"] == "pass the clay"
        assert sliced_by_code["Collaboration"] == "here you go"
        assert "Helping" in coding_note_refs

        # Notes map
        notes_by_guid = {}
        notes_el = root.find("q:Notes", NS)
        for n in notes_el.findall("q:Note", NS):
            notes_by_guid[n.attrib["guid"]] = {
                "name": n.attrib["name"],
                "text": n.findtext("q:PlainTextContent", namespaces=NS),
                "codings": [
                    guid_to_code_name[c.find("q:CodeRef", NS).attrib["targetGUID"]]
                    for c in n.findall("q:PlainTextSelection/q:Coding", NS)
                ],
            }

        assert notes_by_guid[coding_note_refs["Helping"]]["text"] == "Robin asks Sam politely."
        # Segment comment attached to Sam's turn words
        assert any(
            snippet == "Sure Robin here you go"
            and notes_by_guid[nguid]["text"] == "Sam smiles while handing it to Robin."
            for snippet, nguid in selection_note_refs
        )

        # Source-level NoteRefs: time-only Gesture coding (with CodeRef inside the Note) + time-only comment
        src_notes = [notes_by_guid[nr.attrib["targetGUID"]] for nr in src.findall("q:NoteRef", NS)]
        assert any("Gesture" in n["codings"] and "Robin points at the clay model." in n["text"] for n in src_notes)
        assert any(not n["codings"] and "Quiet focus moment." in n["text"] for n in src_notes)

        # Document variables & VariableValues
        var_names = {v.attrib["guid"]: v.attrib["name"] for v in root.findall("q:Variables/q:Variable", NS)}
        src_vars = {
            var_names[vv.find("q:VariableRef", NS).attrib["targetGUID"]]: vv.findtext("q:TextValue", namespaces=NS)
            for vv in src.findall("q:VariableValue", NS)
        }
        assert src_vars["Activity"] == "Clay"
        assert src_vars["Day"] == "Day 1 2026-08-10"
        assert src_vars["Group"] == "Group 1"
        assert src_vars["Date"] == "2026-08-10"


def test_qdpx_pseudonymisation_and_no_memos(tmp_path):
    study, cb, doc1, _cids = _sample_project(tmp_path)
    out = tmp_path / "pseudo.qdpx"
    repl = {"Robin": "Child 1", "Sam": "Child 2"}

    summary = qdpxlib.export_qdpx(
        [doc1],
        out,
        codebook=cb,
        project_name="Robin & Sam Study",
        project_dir=study,
        include_memos=False,
        repl=repl,
    )
    # With include_memos=False, only the time-only coding still needs a note carrier
    assert summary["notes"] == 1

    with zipfile.ZipFile(out, "r") as zf:
        qde = zf.read("project.qde").decode("utf-8")
        root = ET.fromstring(qde)
        assert root.attrib["name"] == "Child 1 & Child 2 Study"

        # Real names must not leak into XML or source text
        assert "Robin" not in qde
        assert "Sam" not in qde
        src = root.find("q:Sources/q:TextSource", NS)
        arc_path = "sources/" + src.attrib["plainTextPath"][len("internal://"):]
        source_text = zf.read(arc_path).decode("utf-8")
        assert "Robin" not in source_text
        assert "Sam" not in source_text
        assert "Child 1: Can Child 2 pass the clay please" in source_text
        assert "Child 2: Sure Child 1 here you go" in source_text

        # Offsets remain exact even after multi-word pseudonym substitution ("Sam" -> "Child 2")
        guid_to_name = {c.attrib["guid"]: c.attrib["name"] for c in root.findall(".//q:CodeBook//q:Code", NS)}
        sliced = {}
        for sel in src.findall("q:PlainTextSelection", NS):
            s0, s1 = int(sel.attrib["startPosition"]), int(sel.attrib["endPosition"])
            for c_el in sel.findall("q:Coding", NS):
                sliced[guid_to_name[c_el.find("q:CodeRef", NS).attrib["targetGUID"]]] = source_text[s0:s1]
        assert sliced["Helping"] == "pass the clay"
        assert sliced["Collaboration"] == "here you go"


def test_qdpx_same_span_multiple_codes_and_fallback_codebook(tmp_path):
    doc = _make_doc(
        tmp_path,
        "Standalone",
        [
            {
                "id": 0,
                "start": 0.0,
                "end": 2.0,
                "speaker": "Kim",
                "text": " Great teamwork today",
                "words": [
                    {"word": " Great", "start": 0.0, "end": 0.5, "probability": 0.9},
                    {"word": " teamwork", "start": 0.5, "end": 1.2, "probability": 0.9},
                    {"word": " today", "start": 1.2, "end": 1.9, "probability": 0.9},
                ],
            }
        ],
    )
    ws = doc.segments[0]["words"]
    cod.add_coding(doc, "c_alpha", ws[0]["start"], ws[1]["end"], ws[0]["wid"], ws[1]["wid"])
    cod.add_coding(doc, "c_beta", ws[0]["start"], ws[1]["end"], ws[0]["wid"], ws[1]["wid"])
    doc.save()

    out = tmp_path / "standalone.qdpx"
    summary = qdpxlib.export_qdpx([doc], out, codebook=None, project_name="Solo")
    assert summary["codes"] == 2
    assert summary["codings"] == 2

    with zipfile.ZipFile(out, "r") as zf:
        root = ET.fromstring(zf.read("project.qde"))
        code_guids = {c.attrib["guid"]: c.attrib["name"] for c in root.findall(".//q:CodeBook//q:Code", NS)}
        assert set(code_guids.values()) == {"c_alpha", "c_beta"}
        src = root.find("q:Sources/q:TextSource", NS)
        sels = src.findall("q:PlainTextSelection", NS)
        assert len(sels) == 1
        coded_names = {code_guids[c.find("q:CodeRef", NS).attrib["targetGUID"]] for c in sels[0].findall("q:Coding", NS)}
        assert coded_names == {"c_alpha", "c_beta"}
        src_text = zf.read("sources/" + src.attrib["plainTextPath"][len("internal://"):]).decode("utf-8")
        assert src_text[int(sels[0].attrib["startPosition"]):int(sels[0].attrib["endPosition"])] == "Great teamwork"


def test_qdpx_dialog_exports_via_controller(tmp_path, monkeypatch):
    from condense.gui import qdpx_ui
    from condense.gui.app import CondenseApp
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))

    study, _cb, doc1, _cids = _sample_project(tmp_path)
    app = CondenseApp()
    app._set_project(study, announce=False)
    app.editor.render_doc(doc1)

    st = app._qdpx_export_dialog()
    assert st is not None
    assert st["pseudonyms"].get() is True  # default on when pseudonyms exist
    assert st["include_memos"].get() is True

    out = tmp_path / "via_gui.qdpx"
    st["go"](target=out, wait=True)
    assert out.is_file()

    with zipfile.ZipFile(out, "r") as zf:
        qde = zf.read("project.qde").decode("utf-8")
        assert "Robin" not in qde
        assert "Child 1" in qde

    # Command palette includes REFI-QDA export
    from condense.gui.command_palette import collect_commands, fuzzy_filter

    cmds = collect_commands(app)
    hits = fuzzy_filter(cmds, "qdpx")
    assert hits and "REFI-QDA" in hits[0]["label"]
    assert qdpx_ui.open_qdpx_dialog is not None
