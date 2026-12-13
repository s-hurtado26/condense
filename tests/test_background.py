"""gui/background.py and the app's message loop: results come back on the Tk thread, errors are never lost, and one
failing message doesn't stop the loop."""
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import stub_tk2  # noqa: E402,F401  (GUI modules import tkinter)

from condense.gui.background import BackgroundMixin  # noqa: E402
from condense.gui.queue_panel import QueueMixin  # noqa: E402


class FakeApp(BackgroundMixin, QueueMixin):
    def __init__(self):
        self.msg_queue = queue.Queue()
        self.logged = []
        self.scheduled = []

    def _append_log(self, text, level="INFO"):
        self.logged.append((level, text))

    def after(self, ms, fn=None, *a):
        self.scheduled.append(fn)

    def drain(self, seconds=2.0):
        end = time.time() + seconds
        while time.time() < end:
            self.scheduled.clear()
            self._poll_queue()
            assert self.scheduled == [self._poll_queue]  # always polls again
            time.sleep(0.01)


def test_done_on_the_tk_thread():
    app = FakeApp()
    got = []
    app._background(lambda: threading.current_thread().name, lambda v: got.append((v, threading.current_thread().name)),
                    what="naming")
    app.drain(0.3)
    assert got == [("naming", threading.main_thread().name)]


def test_errors_go_to_failed_or_the_log():
    app = FakeApp()
    seen = []
    app._background(lambda: 1 / 0, seen.append, what="Dividing")
    app._background(lambda: 1 / 0, lambda v: None, lambda exc: seen.append(type(exc).__name__))
    app.drain(0.3)
    assert seen == ["ZeroDivisionError"]
    assert app.logged and app.logged[0][0] == "ERROR" and "Dividing failed" in app.logged[0][1] and "ZeroDivisionError" in app.logged[0][1]


def test_wait_runs_here():
    app = FakeApp()
    assert app._background(lambda: 21, lambda v: v * 2, wait=True) == 42
    assert app._background(lambda: 1 / 0, None, lambda exc: "handled", wait=True) == "handled"
    assert app.msg_queue.empty()


def test_a_failing_message_does_not_stop_the_loop():
    app = FakeApp()
    after = []
    app._on_tk(lambda: 1 / 0)
    app._on_tk(after.append, "still handled")
    app.drain(0.1)
    assert after == ["still handled"]
    assert any(level == "ERROR" and "ZeroDivisionError" in text for level, text in app.logged)


def test_logged_writes_it_down_and_goes_on(caplog):
    from condense.core.log import logged
    with caplog.at_level("WARNING", logger="condense"):
        with logged("The backup of G1D1"):
            raise OSError("disk full")
        after = "went on"
    assert after == "went on"
    assert "The backup of G1D1 failed: disk full" in caplog.text and "OSError" in caplog.text


def test_app_warnings_reach_the_console():
    import logging
    from condense.core.log import log
    app = FakeApp()
    app._attach_log()
    try:
        log.warning("Writing G1D1's TXT failed")
        app.drain(0.05)
    finally:
        log.removeHandler(app._log_handler)
    assert ("WARN", "Writing G1D1's TXT failed") in app.logged
    assert logging.getLogger("condense").level == logging.INFO


def test_messages():
    from tkinter import messagebox
    from condense.gui.dialogs import DialogMixin

    class App(DialogMixin, FakeApp):
        pass
    app, got = App(), []
    saved = {k: getattr(messagebox, k) for k in ("askyesno", "askyesnocancel", "showerror")}
    messagebox.askyesno = lambda title, text, **k: got.append(("yesno", title, k)) or True
    messagebox.askyesnocancel = lambda title, text, **k: got.append(("yesnocancel", title, k)) or None
    messagebox.showerror = lambda title, text, **k: got.append(("error", title, k))
    try:
        assert app._confirm("Delete code", "Delete “Help”?", danger=True) is True
        app._confirm("Transcribe", "Add 2 recordings?")
        assert app._confirm("Its own transcript", "Use it?", cancel=True) is None
        app._report_error("Could not save transcript", "disk full")
    finally:
        for k, v in saved.items():
            setattr(messagebox, k, v)
    assert got[0] == ("yesno", "Delete code", {"icon": "warning", "default": "no", "parent": app})  # Enter: No
    assert got[1] == ("yesno", "Transcribe", {"parent": app})
    assert got[2][0] == "yesnocancel" and got[3][:2] == ("error", "Could not save transcript")
    assert ("ERROR", "Could not save transcript: disk full") in app.logged


def test_callback_errors_reach_the_console():
    """An error in a click or a timer goes to the Console tab as well as stderr (Tk's default only printed it)."""
    app = type("A", (BackgroundMixin,), {})()
    logged = []
    app._append_log = lambda msg, level="INFO": logged.append((level, msg))
    try:
        raise ValueError("bad width")
    except ValueError:
        app.report_callback_exception(*sys.exc_info())
    assert logged and logged[0][0] == "ERROR" and "bad width" in logged[0][1] and "Traceback" in logged[0][1]
    app._append_log = None  # the Console gone: still no error of its own
    try:
        raise ValueError("again")
    except ValueError:
        app.report_callback_exception(*sys.exc_info())
