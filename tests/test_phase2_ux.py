"""Tests for Phase 2 UX features: Command Palette (⌘K), customizable markers, and Light (Paper) theme."""
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import stub_tk2  # noqa: E402,F401


def _launch_app(tmp_path, monkeypatch):
    from condense.gui import app as app_mod
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))
    holder = {}
    monkeypatch.setattr(stub_tk2.tk.Tk, "mainloop", lambda self: holder.setdefault("app", self), raising=False)
    app_mod.launch_gui()
    return holder["app"]


def test_fuzzy_filter_and_command_palette(tmp_path, monkeypatch):
    from condense.core import coding as codelib
    from condense.core import project as proj
    from condense.core.transcript import TranscriptDocument
    from condense.gui import command_palette as cp

    app = _launch_app(tmp_path, monkeypatch)

    # Set up a mini project with one transcript and one code so palette picks them up
    study = tmp_path / "Study"
    study.mkdir()
    proj.save_project(study, ["Robin"], name="Study")
    cb = codelib.Codebook.for_project(study)
    cb.add("Collaboration")
    cb.save()
    out = study / "S1"
    out.mkdir()
    doc = TranscriptDocument.create(out, "S1", {"segments": []}, "m", {}, {}, {}, {"inputs": []})
    doc.save(backup=False)
    app._set_project(study, announce=False)

    st = app._open_command_palette()
    labels = [it["label"] for it in st["shown"]()]
    assert any("Customise Transcription Markers" in lbl for lbl in labels)
    assert any("S1" in lbl for lbl in labels)
    assert any("Collaboration" in lbl for lbl in labels)

    # Fuzzy filtering ranks matching items cleanly
    st["query"].set("ocean")
    st["refresh"]()
    top = st["shown"]()
    assert top and "Ocean (Dark Teal)" in top[0]["label"]

    st["query"].set("paper")
    st["refresh"]()
    top = st["shown"]()
    assert top and "Paper" in top[0]["label"]

    st["query"].set("collab")
    st["refresh"]()
    assert any(it["category"] == "Code" and it["label"] == "Collaboration" for it in st["shown"]())

    # Subsequence match ("pseud") finds Names & Pseudonyms
    assert cp.fuzzy_score("pseud", "Project Names & Pseudonyms…") is not None
    assert cp.fuzzy_score("zzzzz", "Settings Tab") is None


def test_customizable_markers_global_and_project(tmp_path, monkeypatch):
    from condense.core import markers as mlib
    from condense.core import project as proj

    # Normalization cleans whitespace, deduplicates shortcut keys, drops blanks
    cleaned = mlib.normalize_markers([
        ("  Overlap  ", "[overlap]", "o"),
        ("Second O", "[o2]", "O"),
        ("", "[ignored]", "X"),
        ("Spanish", "[Spanish]", "s"),
    ])
    assert cleaned == [("Overlap", "[overlap]", "O"), ("Second O", "[o2]", ""), ("Spanish", "[Spanish]", "S")]

    app = _launch_app(tmp_path, monkeypatch)
    assert app._active_markers() == mlib.DEFAULT_MARKERS

    # Save custom global markers via dialog
    st = app._markers_dialog()
    st["label"].set("Spanish")
    st["text"].set("[Spanish]")
    st["key"].set("S")
    st["add_or_update"]()
    st["save"]()
    assert any(m == ("Spanish", "[Spanish]", "S") for m in app._active_markers())
    assert any("Spanish" in lbl for lbl in app.editor.seg_markers_menu.labels())

    # Project override takes precedence when project is open
    study = tmp_path / "Study"
    study.mkdir()
    proj.save_project(study, [], name="Study")
    proj.update_project(study, markers=[["Whispering", "[whispers]", "W"]])
    app._set_project(study, announce=False)
    assert app._active_markers() == [("Whispering", "[whispers]", "W")]
    assert any("Whispering" in lbl for lbl in app.editor.seg_markers_menu.labels())

    # Closing project falls back to global markers
    app._set_project(None, announce=False)
    assert any(m[0] == "Spanish" for m in app._active_markers())


def test_light_and_dark_theme_switching(tmp_path, monkeypatch):
    from condense.gui import theme
    from condense.settings import SettingsStore

    try:
        app = _launch_app(tmp_path, monkeypatch)
        assert theme.current_theme_name() == "dark"
        assert theme.THEME["bg_text"] == theme.DARK_THEME["bg_text"]

        # Decline restart: preference persists and every palette updates THEME in-place
        monkeypatch.setattr(app, "_confirm", lambda *a, **k: False)
        for key, _label, is_light in theme.THEME_META:
            app._set_appearance(key)
            assert theme.current_theme_name() == key
            assert theme.THEME["bg_text"] == theme.THEMES[key]["bg_text"]
            assert theme.SPEAKER_COLORS == (theme.SPEAKER_COLORS_LIGHT if is_light else theme.SPEAKER_COLORS_DARK)
            assert SettingsStore.load().get("appearance") == key

        # Legacy "light" setting alias resolves cleanly to "paper"
        assert theme.apply_theme("light") == "paper"
        assert theme.THEME["bg_text"] == theme.PAPER_THEME["bg_text"]

        # Switching back to dark restores dark palette
        app._set_appearance("dark")
        assert theme.current_theme_name() == "dark"
        assert theme.THEME["bg_root"] == theme.DARK_THEME["bg_root"]
        assert theme.SPEAKER_COLORS == theme.SPEAKER_COLORS_DARK
    finally:
        theme.apply_theme("dark")
