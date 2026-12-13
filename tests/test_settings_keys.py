"""condense/settings.py: one place for every setting — its default, its type — and the file read against it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from condense.settings import KEYS, Settings, SettingsStore, declared  # noqa: E402


def test_defaults_come_from_keys():
    s = Settings({"skip_step": 5})
    assert s.get("skip_step") == 5 and s.get("commentary_minutes") == 5 and s.get("video_popout_geometry") == "1280x800"
    assert s.get("cd_show_codes") is True  # (a key made from a name: its prefix's default)
    assert s.get("pp_folded") is None  # (None stays None: some code stores a fresh list then)
    assert s.get("not_a_setting") is None and s.get("not_a_setting", 3) == 3
    assert declared("cd_show_comments").kind is bool


def test_a_default_list_or_dict_is_a_copy():
    KEYS["_test_list"] = KEYS["recent_projects"]._replace(default=[])
    try:
        s = Settings()
        s.get("_test_list").append("x")
        assert s.get("_test_list") == [] and KEYS["_test_list"].default == []
    finally:
        del KEYS["_test_list"]


def test_every_key_is_described_and_its_default_fits():
    from condense.settings import fits
    for key, s in KEYS.items():
        assert s.what and fits(s, s.default), key


def test_a_value_of_the_wrong_type_falls_back_to_the_default(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"skip_step": "ten", "ui_scale": 1, "recent_projects": "x", "custom": [1],
                                "side_collapsed": None}), encoding="utf-8")
    monkeypatch.setattr(SettingsStore, "PATH", path)
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))
    s = SettingsStore.load()
    assert isinstance(s, Settings)
    assert s.get("skip_step") == 10 and s.get("recent_projects") is None  # (wrong type: the default)
    assert s["ui_scale"] == 1 and s["custom"] == [1] and "side_collapsed" in s  # (an int for a float; unknown keys kept)
