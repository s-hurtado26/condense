"""widgets.later: a timer for a window that may close first is held by the main window, and skipped once the window
is gone (a timer held by the window itself left Tk a stale command name: #70, #73)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import stub_tk2  # noqa: E402,F401  (GUI modules import tkinter)

from condense.gui.widgets import cancel_later, later  # noqa: E402


class Root:
    def __init__(self):
        self.jobs, self.cancelled = {}, []

    def after(self, ms, fn):
        self.jobs[f"after#{len(self.jobs)}"] = (ms, fn)
        return f"after#{len(self.jobs) - 1}"

    def after_idle(self, fn):
        return self.after(0, fn)

    def after_cancel(self, job):
        self.cancelled.append(job)
        self.jobs.pop(job, None)

    def run(self):
        for _ms, fn in list(self.jobs.values()):
            fn()
        self.jobs.clear()


class Window:
    def __init__(self, root):
        self.root, self.open = root, True

    def _root(self):
        return self.root

    def winfo_exists(self):
        return self.open

    def after(self, *a):  # (never used: the window holds no timer)
        raise AssertionError("scheduled on the window itself")

    after_idle = after


def test_held_by_the_main_window_and_skipped_once_closed():
    root = Root()
    win, ran = Window(root), []
    later(win, 0, ran.append, "idle")
    later(win, 150, ran.append, "poll")
    assert [ms for ms, _ in root.jobs.values()] == [0, 150]
    root.run()
    assert ran == ["idle", "poll"]
    later(win, 50, ran.append, "after closing")
    win.open = False  # closed before it is due
    root.run()
    assert ran == ["idle", "poll"]


def test_cancelled_through_the_main_window():
    root = Root()
    win, ran = Window(root), []
    job = later(win, 300, ran.append, "x")
    cancel_later(win, job)
    cancel_later(win, None)
    root.run()
    assert ran == [] and root.cancelled == [job]
