"""Tests for the themed Linux/Windows MenuBar and PopupMenu upgrades."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import stub_tk2  # noqa: E402,F401

from condense.gui.menubar import MenuBar  # noqa: E402
from condense.gui.popup import PopupMenu  # noqa: E402
from condense.gui.theme import THEME, apply_theme  # noqa: E402


def test_menubar_used_on_linux_and_windows(tmp_path, monkeypatch):
    from condense.gui.app import CondenseApp
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))

    app = CondenseApp()
    assert isinstance(app.menubar, MenuBar)
    assert app.menubar.labels() == ["File", "Project", "Export", "Edit", "Queue", "View", "Playback", "Help"]
    assert isinstance(app.export_menu, PopupMenu)
    assert isinstance(app.project_menu, PopupMenu)
    assert isinstance(app.recent_project_menu, PopupMenu)
    assert isinstance(app.marker_menu, PopupMenu)
    assert app.export_menu.index("end") + 1 == len(app._export_items())

    # Dynamic menu rebuild via delete(0, tk.END)
    before = len(app.marker_menu.items)
    assert before > 0
    app._rebuild_marker_menu_bar()
    assert len(app.marker_menu.items) == before


def test_menubar_open_switch_toggle_and_arrow_stepping(tmp_path, monkeypatch):
    from condense.gui.app import CondenseApp
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))

    app = CondenseApp()
    bar = app.menubar
    assert bar._open_idx is None

    # Open File (index 0)
    bar.open(0)
    assert bar._open_idx == 0
    assert bar._entries[0][2].is_open

    # Step right -> Project (index 1)
    bar._step_menu(+1)
    assert bar._open_idx == 1
    assert not bar._entries[0][2].is_open
    assert bar._entries[1][2].is_open

    # Step left -> back to File (index 0)
    bar._step_menu(-1)
    assert bar._open_idx == 0
    assert bar._entries[0][2].is_open

    # Clicking the open item closes it
    bar._on_click(0)
    assert bar._open_idx is None
    assert not bar._entries[0][2].is_open


def test_popup_radiobutton_checkbutton_delete_and_zero_redundant_highlight():
    apply_theme("ocean")
    root = stub_tk2.tk.Tk()
    m = PopupMenu(root, font=("Sans", 10))
    choice = stub_tk2.tk.StringVar(value="a")
    flag = stub_tk2.tk.BooleanVar(value=False)
    fired = []

    m.add_radiobutton(label="Alpha", variable=choice, value="a", command=lambda: fired.append("a"))
    m.add_radiobutton(label="Beta", variable=choice, value="b", command=lambda: fired.append("b"))
    m.add_separator()
    m.add_checkbutton(label="Toggle", variable=flag, accelerator="Ctrl+T", command=lambda: fired.append("t"))

    assert m.index("end") == 3
    assert m.labels() == ["Alpha", "Beta", "Toggle"]
    assert PopupMenu._row_mark(m.items[0]) == "●"
    assert PopupMenu._row_mark(m.items[1]) == ""

    m.invoke("Beta")
    assert choice.get() == "b" and fired == ["b"]
    assert PopupMenu._row_mark(m.items[1]) == "●"

    m.invoke("Toggle")
    assert flag.get() is True and fired == ["b", "t"]
    assert PopupMenu._row_mark(m.items[3]) == "✓"

    # Highlighting the same row twice does zero redundant bg reconfigures
    m.post(10, 10)
    m._highlight(0)
    assert m.active == 0
    reconfigs = []
    for _idx, row, cells in m.rows:
        for w in [row] + cells:
            orig = w.configure
            w.configure = lambda _orig=orig, **kw: (reconfigs.append(kw), _orig(**kw))
    m._highlight(0)
    assert reconfigs == []
    m._highlight(1)
    assert any(kw.get("bg") == THEME["bg_soft_hover"] for kw in reconfigs)
    assert any(kw.get("bg") == THEME["bg_panel"] for kw in reconfigs)
    m.unpost()

    m.delete(0, stub_tk2.tk.END)
    assert m.items == [] and m.index("end") is None
    apply_theme("dark")


def test_aqua_keeps_native_tk_menu_bar(tmp_path, monkeypatch):
    from condense.gui.app import CondenseApp
    from condense.settings import SettingsStore

    monkeypatch.setattr(SettingsStore, "PATH", tmp_path / "settings.json")
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))
    monkeypatch.setattr(CondenseApp, "_on_aqua", lambda self: True)

    app = CondenseApp()
    assert not isinstance(app.menubar, MenuBar)
    assert not isinstance(app.export_menu, PopupMenu)
