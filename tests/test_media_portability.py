"""Cross-OS media path portability: transcripts synced or moved between macOS, Linux and Windows keep video links."""
import shutil
from pathlib import Path

from condense.core import project as proj
from condense.core.transcript import TranscriptDocument


def _blank_doc(out_dir: Path, base: str = "P01", media=None, provenance=None) -> TranscriptDocument:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = TranscriptDocument.create(
        out_dir=out_dir,
        base_name=base,
        whisper_result={"segments": [{"id": 0, "start": 0.0, "end": 1.0, "text": "Hello.", "words": []}]},
        model_name="large-v3-turbo",
        export_formats={},
        thresholds={},
        media=media or {},
        provenance=provenance or {},
    )
    doc.save(backup=False)
    return doc


def test_parent_and_project_paths_stored_relative_and_survive_move(tmp_path):
    study_mac = tmp_path / "mac_home" / "Study"
    study_mac.mkdir(parents=True)
    proj.save_project(study_mac, ["Facilitator", "Robin"], name="Study")
    session_dir = study_mac / "Day 1" / "Group 1" / "Session Recordings"
    ipad_dir = study_mac / "Day 1" / "Group 1" / "iPad"
    session_dir.mkdir(parents=True)
    ipad_dir.mkdir(parents=True)

    main_vid = session_dir / "P01.mp4"
    main_vid.write_bytes(b"mp4")
    ipad_vid = ipad_dir / "screen.mp4"
    ipad_vid.write_bytes(b"ipad")

    out_dir = session_dir / "P01"
    doc = _blank_doc(out_dir, "P01", media={"video": str(main_vid)})
    doc.add_video(str(ipad_vid), "iPad", {"pieces": [[0.0, 0.0, 1.0]], "method": "by hand"})
    doc.save(backup=False)

    assert doc.data["media"]["video"] == "../P01.mp4"
    assert doc.data["videos"][0]["file"] == "../../iPad/screen.mp4"
    assert doc.find_video() == main_vid.resolve()
    assert doc.video_file(doc.videos()[0]) == ipad_vid.resolve()

    # Sync / move the whole study folder to a different root (simulating macOS -> Linux)
    study_linux = tmp_path / "linux_home" / "Study"
    shutil.move(str(study_mac), str(study_linux))
    moved = TranscriptDocument.load(study_linux / "Day 1" / "Group 1" / "Session Recordings" / "P01" / "P01.transcript.json")
    assert moved.find_video() == (study_linux / "Day 1" / "Group 1" / "Session Recordings" / "P01.mp4").resolve()
    assert moved.video_file(moved.videos()[0]) == (study_linux / "Day 1" / "Group 1" / "iPad" / "screen.mp4").resolve()


def test_legacy_foreign_absolute_paths_resolve_after_sync(tmp_path):
    study = tmp_path / "linux_home" / "Study"
    study.mkdir(parents=True)
    proj.save_project(study, ["Robin"], name="Study")
    session_dir = study / "Day 2" / "Group 3" / "Session Recordings"
    cam2_dir = study / "Day 2" / "Group 3" / "Cam2"
    session_dir.mkdir(parents=True)
    cam2_dir.mkdir(parents=True)

    main_vid = session_dir / "G3D2.mp4"
    main_vid.write_bytes(b"mp4")
    cam2_vid = cam2_dir / "angle2.mov"
    cam2_vid.write_bytes(b"mov")

    out_dir = session_dir / "G3D2"
    doc = _blank_doc(
        out_dir,
        "G3D2",
        provenance={"inputs": [{"path": "/Users/researcher/Study/Day 2/Group 3/Session Recordings/G3D2.mp4"}]},
    )
    # Simulate an older transcript saved with macOS / Windows absolute paths
    doc.data["media"]["video"] = "/Users/researcher/Study/Day 2/Group 3/Session Recordings/G3D2.mp4"
    doc.data["videos"] = [{"id": "abc12345", "label": "Cam 2",
                           "file": r"C:\Users\researcher\Study\Day 2\Group 3\Cam2\angle2.mov",
                           "pieces": [[0.0, 0.0, 1.0]], "method": "by hand"}]
    doc.save(backup=False)

    loaded = TranscriptDocument.load(doc.path)
    assert loaded.find_video() == main_vid.resolve()
    assert loaded.original_recording() == main_vid.resolve()
    assert loaded.video_file(loaded.videos()[0]) == cam2_vid.resolve()


def test_external_file_outside_study_stays_absolute(tmp_path):
    outside = tmp_path / "elsewhere" / "clip.mp4"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"mp4")

    study = tmp_path / "Study"
    study.mkdir(parents=True)
    proj.save_project(study, [], name="Study")
    doc = _blank_doc(study / "P01", "P01", media={"video": str(outside)})
    assert Path(doc.data["media"]["video"]).is_absolute()
    assert doc.find_video() == outside.resolve()
