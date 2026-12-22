"""Settings tab progressive disclosure: inactive options stay hidden until chosen."""
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import stub_tk2  # noqa: E402,F401


def test_settings_progressive_visibility(tmp_path, monkeypatch):
    from condense.gui import app as app_mod
    from condense.media import compress as complib
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))

    holder = {}
    monkeypatch.setattr(stub_tk2.tk.Tk, "mainloop", lambda self: holder.setdefault("app", self), raising=False)
    app_mod.launch_gui()
    app = holder["app"]

    # Defaults: auto-subfolder on, AV1 preset goal, offline diarization, advanced audio collapsed
    assert app._settings_visible == {
        "output_dir": False,
        "video_target": True,
        "video_custom": False,
        "audio_advanced": False,
        "num_speakers": True,
        "hf_token": False,
    }

    # Turning auto-subfolder off reveals Output folder
    app.var_auto_subfolder.set(False)
    app._sync_settings_visibility()
    assert app._settings_visible["output_dir"] is True

    # Switching Video goal to Custom hides the target preset and reveals the 6 custom encoder controls
    app.var_hb_goal.set(complib.GOALS[2])
    app._sync_settings_visibility()
    assert app._settings_visible["video_custom"] is True
    assert app._settings_visible["video_target"] is False

    # Toggling Advanced audio & model options
    app._toggle_audio_advanced()
    assert app._settings_visible["audio_advanced"] is True
    app._toggle_audio_advanced()
    assert app._settings_visible["audio_advanced"] is False

    # Switching Diarization to Pyannote reveals HF token; Disabled hides both HF token and Speakers count
    app.var_diarize_mode.set("Pyannote.audio 3.1 Neural (Requires HF Token)")
    app._sync_settings_visibility()
    assert app._settings_visible["hf_token"] is True
    assert app._settings_visible["num_speakers"] is True

    app.var_diarize_mode.set("Disabled (No Speaker Labels)")
    app._sync_settings_visibility()
    assert app._settings_visible["hf_token"] is False
    assert app._settings_visible["num_speakers"] is False
