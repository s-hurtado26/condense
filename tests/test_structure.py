"""Fast checks that need no ffmpeg: every module imports, no undefined names, the Whisper runner compiles."""
import ast
import builtins
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
import stub_tk2  # noqa: E402,F401  (GUI modules import tkinter)


def _modules():
    for path in sorted((ROOT / "src" / "condense").rglob("*.py")):
        yield path, ".".join(path.relative_to(ROOT / "src").with_suffix("").parts).replace(".__init__", "")


def test_no_undefined_names():
    problems = {}
    for path, mod in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defined = set(dir(builtins)) | {"__file__", "__name__"} | set(dir(importlib.import_module(mod)))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, ast.arg):
                defined.add(node.arg)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                defined.add(node.id)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                defined.update((a.asname or a.name).split(".")[0] for a in node.names)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                defined.add(node.name)
        missing = sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in defined})
        if missing:
            problems[mod] = missing
    assert not problems, problems



def test_global_names_defined_scope_by_scope():
    """Every name a function, method or class body looks up globally is defined at its module's top level. Unlike the
    test above this follows Python's scopes (symtable): a method named like a function doesn't stand in for it
    (0.54.0: transcript.py called util's sync_text_with_words, and its own method of that name hid the missing import;
    rounded.py caught tk.TclError without importing tk)."""
    import symtable
    problems = {}
    for path, mod in _modules():
        top = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
        defined = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported()} | \
            set(dir(builtins)) | {"__file__", "__name__"}
        missing = set()

        def walk(t):
            for s in t.get_symbols():
                implicit = s.is_global() or (t.get_type() == "class" and not (s.is_assigned() or s.is_local() or s.is_free()))
                if s.is_referenced() and implicit and s.get_name() not in defined:
                    missing.add(s.get_name())
            for c in t.get_children():
                walk(c)
        for c in top.get_children():
            walk(c)
        if missing:
            problems[mod] = sorted(missing)
    assert not problems, problems


def test_whisper_runner_compiles():
    from condense.asr.runner import WHISPER_RUNNER

    compile(WHISPER_RUNNER, "WHISPER_RUNNER", "exec")


def test_version_and_cli():
    import condense
    from condense.__main__ import main

    assert condense.__version__
    assert main(["--version"]) == 0


def test_one_file_chooser():
    """Every file and folder chooser goes through gui/file_dialogs.py, so all of them look and act the same (on Linux
    the desktop's own; elsewhere the system's) — no module opens Tk's dialogs by itself."""
    direct = []
    for path, mod in _modules():
        if mod == "condense.gui.file_dialogs":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "filedialog":
                direct.append(f"{mod}:{node.lineno} filedialog.{node.attr}")
    assert not direct, direct


def test_retired_settings_dropped(tmp_path, monkeypatch):
    import json

    from condense.settings import SettingsStore

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"commentary_include": ["memo"], "commentary_minutes": 2}), encoding="utf-8")
    monkeypatch.setattr(SettingsStore, "PATH", path)
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))
    assert SettingsStore.load() == {"commentary_minutes": 2}


def test_one_way_to_run_ffmpeg():
    """Every ffmpeg and ffprobe command is built by media/ff.py (the same flags everywhere, errors not lost)."""
    by_hand = []
    for path, mod in _modules():
        if mod == "condense.media.ff":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.List) and node.elts and isinstance(node.elts[0], ast.Constant)
                    and node.elts[0].value in ("ffmpeg", "ffprobe")):
                by_hand.append(f"{mod}:{node.lineno}")
    assert not by_hand, by_hand


def test_one_kind_of_popup_menu():
    """Right-click and ▾ menus are PopupMenu (themed; the system's own on the Mac). tk.Menu is for the menu bar only:
    on Linux a tk.Menu popup looks like another program's and didn't close on a click elsewhere."""
    allowed = {"condense.gui.popup", "condense.gui.app", "condense.gui.project"}  # (the menu bar and its submenus)
    elsewhere = []
    for path, mod in _modules():
        if mod in allowed:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Menu"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "tk"):
                elsewhere.append(f"{mod}:{node.lineno}")
    assert not elsewhere, elsewhere


def test_unreadable_settings_kept(tmp_path, monkeypatch, caplog):
    from condense.settings import SettingsStore

    path = tmp_path / "settings.json"
    path.write_text('{"transcript_scale": 0.8, ', encoding="utf-8")  # cut off half way (a full disk, a crash)
    monkeypatch.setattr(SettingsStore, "PATH", path)
    monkeypatch.setattr(SettingsStore, "_migrate", classmethod(lambda cls: None))
    with caplog.at_level("WARNING", logger="condense"):
        assert SettingsStore.load() == {}
    assert (tmp_path / "settings.json.broken").read_text(encoding="utf-8") == '{"transcript_scale": 0.8, '
    assert "starting from the defaults" in caplog.text
    path.unlink()
    assert SettingsStore.load() == {}  # (none yet: quietly the defaults)


def test_one_way_to_open_a_window():
    """Every window is made by _dialog (gui/dialogs.py): above the main window, Escape closes it, Enter presses its one
    primary button, centred over the main window. (Pop-up menus and tooltips are not windows.)"""
    allowed = {"condense.gui.dialogs", "condense.gui.popup", "condense.gui.widgets"}
    direct = []
    for path, mod in _modules():
        if mod in allowed:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Toplevel"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "tk"):
                direct.append(f"{mod}:{node.lineno}")
    assert not direct, direct


def test_one_way_to_ask_and_tell():
    """Every message goes through _confirm / _inform / _warn / _report_error (gui/dialogs.py): questions that delete,
    replace, rename or move default to No, errors are also written to the Console tab."""
    direct = []
    for path, mod in _modules():
        if mod == "condense.gui.dialogs":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "messagebox"
                    and node.attr.startswith(("ask", "show"))):
                direct.append(f"{mod}:{node.lineno} messagebox.{node.attr}")
    assert not direct, direct


def test_one_frame_reader():
    """Video frames are read in one place, gui/video_decoder.py (the big picture, the small videos, Sync by hand): no
    other module pipes ffmpeg's frames or decodes PPM itself."""
    found = []
    for path, mod in _modules():
        if mod == "condense.gui.video_decoder" or not mod.startswith("condense.gui"):
            continue
        src = path.read_text(encoding="utf-8")
        for needle in ("image2pipe", "read_ppm_frame("):
            if needle in src:
                found.append(f"{mod}: {needle}")
    assert not found, found


def test_menus_open_one_way():
    """A ▾ menu opens under its button with PopupMenu.popup_below, a menu at the mouse with popup_at_pointer (or at a
    right-click's own place): not each with its own sums and its own try/except."""
    found = []
    for path, mod in _modules():
        if mod == "condense.gui.popup":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "tk_popup"
                    and any("winfo_" in ast.dump(a) for a in node.args)):
                found.append(f"{mod}:{node.lineno}")
    assert not found, found


def test_one_way_to_work_in_the_background():
    """The GUI starts threads only through _background (gui/background.py): errors are logged with where they happened,
    and done() runs on the Tk thread. The frame readers (gui/video_decoder.py) are the one exception: streams, polled."""
    found = []
    for path, mod in _modules():
        if not mod.startswith("condense.gui") or mod in ("condense.gui.background", "condense.gui.video_decoder"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr == "Thread" and getattr(node.value, "id", "") == "threading":
                found.append(f"{mod}:{node.lineno}")
    assert not found, found


GUI_FUNCTION_MAX_LINES = 120


def test_gui_functions_stay_short():
    """No function in the GUI longer than 120 lines (0.53.0: the longest is 113). The long ones were windows built in
    one function, their parts sharing a dict of closures: hard to change safely. A window that grows goes into a class of
    its own (HandSync, SectionsWindow, RetrievalWindow …), each part a method."""
    long = []
    for path, mod in _modules():
        if not mod.startswith("condense.gui"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = node.end_lineno - node.lineno + 1
                if n > GUI_FUNCTION_MAX_LINES:
                    long.append(f"{mod}.{node.name}: {n} lines")
    assert not long, long


def test_timers_only_on_the_main_window():
    """after()/after_idle() only on the app itself (self in its mixins, app or self.app elsewhere); on any other
    window or widget, through widgets.later(). Tk keeps an `after` by the name of its command, and a window closed
    first deletes that command while Tk still holds the name: tkinter names every lambda "<id><lambda>", so a new
    callback (a window's Escape handler) could get the same name, and Tk called it with no arguments (#70, #73)."""
    found = []
    for path, mod in _modules():
        if not mod.startswith("condense.gui") or mod == "condense.gui.widgets":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        widget_classes = []  # classes that are Tk widgets themselves (their self is not the app)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and any(isinstance(b, ast.Attribute) and getattr(b.value, "id", "") in ("tk", "ttk")
                                                      and b.attr != "Tk" for b in node.bases):  # (Tk: the main window)
                widget_classes.append(node)
        inside_widget = {id(n) for c in widget_classes for n in ast.walk(c)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("after", "after_idle")):
                continue
            recv = node.func.value
            ok = (isinstance(recv, ast.Name) and recv.id in ("self", "app") and id(node) not in inside_widget) or \
                 (isinstance(recv, ast.Attribute) and recv.attr == "app")
            if not ok:
                found.append(f"{mod}:{node.lineno} {ast.unparse(recv)}.{node.func.attr}(…)")
    assert not found, found


def test_no_star_imports():
    """Every module says where its names come from (0.54.0: the GUI's `from _common import *` is gone)."""
    found = [f"{mod}:{node.lineno}" for path, mod in _modules()
             for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names)]
    assert not found, found


def _settings_uses():
    """(module, line, key, how, node) for every literal key read or written through .settings or a name for it."""
    out = []
    for path, mod in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            aliases = set()
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        pairs = zip(t.elts, n.value.elts) if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) else [(t, n.value)]
                        aliases |= {a.id for a, v in pairs if isinstance(a, ast.Name) and isinstance(v, ast.Attribute) and v.attr == "settings"}
            ours = lambda v: (isinstance(v, ast.Attribute) and v.attr == "settings") or (isinstance(v, ast.Name) and v.id in aliases)  # noqa: E731
            for n in ast.walk(fn):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and ours(n.func.value):
                    if n.func.attr in ("get", "setdefault", "pop") and n.args and isinstance(n.args[0], ast.Constant):
                        out.append((mod, n.lineno, n.args[0].value, n.func.attr, n))
                    elif n.func.attr == "update":
                        out += [(mod, n.lineno, kw.arg, "update", n) for kw in n.keywords if kw.arg]
                elif isinstance(n, ast.Subscript) and ours(n.value) and isinstance(n.slice, ast.Constant):
                    out.append((mod, n.lineno, n.slice.value, "[]", n))
    return out


def test_every_setting_is_declared():
    """Every settings key used is in condense/settings.py's KEYS (its default, type and what it is), so there is one
    place to see them all."""
    from condense.settings import declared
    uses = _settings_uses()
    assert len({k for _m, _l, k, _h, _n in uses}) > 50  # (the scan finds them)
    undeclared = sorted({f"{k} ({m}:{line})" for m, line, k, _h, _n in uses if declared(k) is None})
    assert not undeclared, undeclared


def test_settings_defaults_in_one_place():
    """A declared setting is read without a default of its own: Settings.get gives the one in KEYS."""
    from condense.settings import declared
    own = [f"{m}:{line} {k}" for m, line, k, how, n in _settings_uses()
           if how == "get" and len(n.args) > 1 and declared(k) is not None]
    assert not own, own


COMPONENTS = [  # (module file, class, the app's attribute for it)
    ("queue_panel.py", "QueuePanel", "queue"),
    ("project_panel.py", "ProjectPanel", "project_panel"),
    ("editor.py", "TranscriptEditor", "editor"),
    ("coding_tab.py", "CodeMode", "code_mode"),
    ("coding_timeline.py", "Timeline", "timeline"),
    ("video.py", "VideoArea", "video"),
]
PARTS_OF = {
    "editor.py": ["segments.py", "navigation.py", "review_marks.py"],
    "video.py": ["video_stage.py", "video_sources.py"],
    "coding_timeline.py": ["timeline_geom.py", "timeline_draw.py"],
    "coding_tab.py": ["codebook_panel.py", "coding_stripes.py"],
}  # a component's other modules


def component_files(module):
    return [module] + PARTS_OF.get(module, [])


@pytest.mark.parametrize("module, cls_name, attr", COMPONENTS)
def test_components_are_parts_of_their_own(module, cls_name, attr):
    """A part of the main window that is a component (app.<attr>): the app doesn't mix it in, code outside it uses
    only its interface (no `.<attr>._name`), and its attributes are looked up by name (`x.__dict__.get("…")`,
    getattr, hasattr) only on it — a lookup by string is what a rename can't see (0.55.0: the task cards stopped
    scrolling with the wheel)."""
    import importlib
    from condense.gui.app import CondenseApp
    comp = getattr(importlib.import_module("condense.gui." + module[:-3]), cls_name)
    files = component_files(module)
    assert comp not in CondenseApp.__mro__ and not any(c.__module__.split(".")[-1] + ".py" in files
                                                        for c in CondenseApp.__mro__)
    found = []
    for path in list((ROOT / "src" / "condense").rglob("*.py")) + list((ROOT / "tests").rglob("*.py")):
        if path.name in files:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__")
                    and isinstance(node.value, ast.Attribute) and node.value.attr == attr):
                found.append(f"{path.name}:{node.lineno} .{attr}.{node.attr}")
    own = {n.attr for f in files for n in ast.walk(ast.parse((ROOT / "src/condense/gui" / f).read_text(encoding="utf-8")))
           if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and getattr(n.value, "id", "") == "self"}
    for path in list((ROOT / "src" / "condense" / "gui").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in ("getattr", "hasattr") and len(node.args) >= 2:
                recv, key = node.args[0], node.args[1]
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
                    and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "__dict__":
                recv, key = node.func.value.value, node.args[0]
            else:
                continue
            if not (isinstance(key, ast.Constant) and key.value in own):
                continue
            in_a_component = any(path.name in component_files(c[0]) for c in COMPONENTS)
            asks_the_app = (isinstance(recv, ast.Name) and recv.id == "self" and not in_a_component) or \
                (isinstance(recv, ast.Name) and recv.id == "app") or (isinstance(recv, ast.Attribute) and recv.attr == "app")
            if asks_the_app:  # the app asked for one of the component's names (a component's own self, or an event, is fine)
                found.append(f"{path.name}:{node.lineno} {ast.unparse(node)}")
    assert not found, found


TAKE_THE_COMPONENT = {"TaskCards"}  # what is given the component itself; everything else wants a Tk widget


@pytest.mark.parametrize("module", [f for c in COMPONENTS for f in component_files(c[0])])
def test_components_give_the_app_as_parent(module):
    """A component isn't a widget: a menu, a window or a question needs the app (`PopupMenu(self.app)`,
    `parent=self.app`), not the component. Converting a mixin leaves a bare `self` where the app was (0.55.0, before
    release: the task queue's right-click menu and "Compress anyway" would have failed on real Tk)."""
    found = []
    for node in ast.walk(ast.parse((ROOT / "src/condense/gui" / module).read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        given = list(node.args) + [k.value for k in node.keywords]
        if name not in TAKE_THE_COMPONENT and any(isinstance(v, ast.Name) and v.id == "self" for v in given):
            found.append(f"{module}:{node.lineno} {ast.unparse(node)[:80]}")
    assert not found, found


@pytest.mark.parametrize("module", [f for c in COMPONENTS for f in component_files(c[0])])
def test_components_ask_the_app_for_the_apps_things(module):
    """In a component, `self` is the component: the main window (`winfo_toplevel() is self.app`) and the app's state
    by name (`self.app.__dict__.get("tx_mode")`) are the app's. 0.59.0: the editor first asked itself for the mode
    (so it redrew while hidden) and compared the key's window with itself (so Ctrl+Enter stopped working)."""
    import importlib
    comp_cls = next(c for c in COMPONENTS if module in component_files(c[0]))
    comp = getattr(importlib.import_module("condense.gui." + comp_cls[0][:-3]), comp_cls[1])
    own = set(dir(comp))
    for f in component_files(comp_cls[0]):
        own |= {n.attr for n in ast.walk(ast.parse((ROOT / "src/condense/gui" / f).read_text(encoding="utf-8")))
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and getattr(n.value, "id", "") == "self"}
        own |= {n.slice.value for n in ast.walk(ast.parse((ROOT / "src/condense/gui" / f).read_text(encoding="utf-8")))
                if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Attribute)
                and n.value.attr == "__dict__" and isinstance(n.slice, ast.Constant)}  # self.__dict__["x"] = …
        own |= {n.args[0].value for n in ast.walk(ast.parse((ROOT / "src/condense/gui" / f).read_text(encoding="utf-8")))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "setdefault"
                and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.func.value, ast.Attribute)
                and n.func.value.attr == "__dict__"}  # self.__dict__.setdefault("x", …)
    found = []
    for node in ast.walk(ast.parse((ROOT / "src/condense/gui" / module).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Compare) and any(isinstance(c, ast.Name) and c.id == "self"
                                                 for c in [node.left] + node.comparators):
            found.append(f"{module}:{node.lineno} {ast.unparse(node)[:80]}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "setdefault", "pop") \
                and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "__dict__" \
                and getattr(node.func.value.value, "id", "") == "self" and node.args \
                and isinstance(node.args[0], ast.Constant) and node.args[0].value not in own:
            found.append(f"{module}:{node.lineno} {ast.unparse(node)[:80]} (not the component's)")
    assert not found, found


@pytest.mark.parametrize("module, cls_name, attr", COMPONENTS)
def test_what_components_ask_of_the_app_exists(module, cls_name, attr):
    """Every `self.app.<name>` a component reads is something the app has: a method, a class attribute, or an
    attribute it sets. Moving a part out of the app can leave a name behind (0.56.0: the panel's two colours were
    first left as app.PP_OPEN / app.PP_SELECTED, which only the real-Tk check caught)."""
    import inspect
    import textwrap
    from condense.gui.app import CondenseApp
    has = set(dir(CondenseApp))
    for cls in CondenseApp.__mro__:
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(cls)))
        except (TypeError, OSError):
            continue
        has |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
                and getattr(n.value, "id", "") == "self"}
    trees = [ast.parse((ROOT / "src/condense/gui" / f).read_text(encoding="utf-8")) for f in component_files(module)]
    asked = {n.attr for t in trees for n in ast.walk(t) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute)
             and n.value.attr == "app" and getattr(n.value.value, "id", "") == "self"}
    tk_own = ("winfo_", "after", "bind", "unbind", "event_", "focus", "grab_", "wm_", "tk_", "update", "option_",
              "clipboard_", "selection_", "wait_", "nametowidget", "register", "call", "configure", "config", "cget",
              "destroy", "quit", "title", "geometry", "protocol", "attributes", "lift", "lower", "iconify",
              "deiconify", "withdraw", "resizable", "minsize", "maxsize", "createcommand", "eval")  # tk.Tk's own
    missing = sorted(n for n in asked - has if not n.startswith(tk_own))
    assert not missing, missing


def test_no_name_in_two_mixins():
    """Each method or class attribute of the app comes from one mixin. With two, the order of the app's bases would
    quietly pick one, and moving code between modules (0.57.0 sorted the player's) could change which."""
    import collections
    from condense.gui.app import CondenseApp
    seen = collections.defaultdict(list)
    for cls in CondenseApp.__mro__:
        if cls.__module__.startswith("condense.gui"):
            for name in cls.__dict__:
                if not (name.startswith("__") and name.endswith("__")):
                    seen[name].append(cls.__name__)
    twice = {name: owners for name, owners in seen.items() if len(owners) > 1}
    assert not twice, twice


def test_what_the_app_looks_up_by_name_exists():
    """Every attribute looked up on the app by name (`self.__dict__.get("x")`, getattr, hasattr in the app's own
    classes; `self.app.__dict__.get("x")` in a component) is one the app sets. When a part becomes a component its
    names move and are renamed, and a lookup by the old name would find nothing, silently (0.55.0's lesson)."""
    import inspect
    import textwrap
    from condense.gui.app import CondenseApp
    sets, mixin_files = set(dir(CondenseApp)), set()
    for cls in CondenseApp.__mro__:
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(cls)))
        except (TypeError, OSError):
            continue
        if cls.__module__.startswith("condense.gui"):
            mixin_files.add(cls.__module__.split(".")[-1] + ".py")
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and getattr(n.value, "id", "") == "self":
                sets.add(n.attr)
            if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Attribute) \
                    and n.value.attr == "__dict__" and isinstance(n.slice, ast.Constant):
                sets.add(n.slice.value)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "setdefault" and n.args \
                    and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "__dict__" \
                    and isinstance(n.args[0], ast.Constant):
                sets.add(n.args[0].value)  # self.__dict__.setdefault("x", …) sets it
    for path in (ROOT / "src" / "condense" / "gui").glob("*.py"):  # windows and parts: app.__dict__.setdefault("x", …)
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "setdefault" and n.args \
                    and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "__dict__" \
                    and isinstance(n.args[0], ast.Constant) and (getattr(n.func.value.value, "id", "") == "app"
                                                                 or getattr(n.func.value.value, "attr", "") == "app"):
                sets.add(n.args[0].value)
    component_paths = {f for c in COMPONENTS for f in component_files(c[0])}
    found = []
    for path in (ROOT / "src" / "condense" / "gui").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        ranges = [(n.lineno, n.end_lineno) for n in tree.body if isinstance(n, ast.ClassDef)
                  and (n.name.endswith("Mixin") or n.name == "CondenseApp")]
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in ("getattr", "hasattr") and len(node.args) >= 2:
                recv, key = node.args[0], node.args[1]
            elif isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "setdefault") and node.args \
                    and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "__dict__":
                recv, key = node.func.value.value, node.args[0]
            else:
                continue
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                continue
            on_app = (isinstance(recv, ast.Name) and recv.id == "self" and path.name in mixin_files
                      and any(a <= node.lineno <= b for a, b in ranges)) or \
                (isinstance(recv, ast.Attribute) and recv.attr == "app" and path.name in component_paths)
            if on_app and key.value not in sets and not key.value.isupper():  # (a constant: a test may override it)
                found.append(f"{path.name}:{node.lineno} {ast.unparse(node)[:90]}")
    assert not found, found


def test_one_app_icon():
    """macOS, Linux and Windows all draw the Condense icon from platform/icon.py (one design, one source of truth)."""
    import xml.etree.ElementTree as ET
    from condense.platform import icon, mac, windows

    ET.fromstring(icon.ICON_SVG)
    assert mac.MacAppInstaller.ICON_SVG == icon.ICON_SVG
    assert windows.build_ico is icon.build_ico
    png = icon.render_icon_png(32)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    ico = icon.build_ico((16, 32))
    assert ico[:4] == b"\0\0\1\0"
