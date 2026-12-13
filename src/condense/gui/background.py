"""Work off the Tk thread, one way: ``self._background(work, done)`` runs work() on a thread and done(result) back on
the Tk thread; an error goes to failed(exc), or to the log with where it happened — never lost. ``self._on_tk(fn,
*args)`` runs fn on the Tk thread from any thread (for progress). Both go through the app's message queue, which
_poll_queue empties every 100 ms. ``_attach_log()`` shows Condense's warnings (core/log.py) on the Console tab.

wait=True runs it all at once, here (the tests, and callers that must have the answer now)."""
import logging
import sys
import threading
import traceback
from typing import Callable, Optional

from condense.core.log import log


class BackgroundMixin:
    def _on_tk(self, fn: Callable, *args) -> None:
        self.msg_queue.put({"type": "call", "fn": fn, "args": args})

    def _background(self, work: Callable[[], object], done: Optional[Callable[[object], object]] = None,
                    failed: Optional[Callable[[BaseException], object]] = None, what: str = "", wait: bool = False):
        """Returns done's result when wait=True, else the thread (for the few callers that join it or ask if it is alive)."""
        if wait:
            try:
                value = work()
            except Exception as exc:  # noqa: BLE001  (handed to failed, or logged)
                return self._background_failed(exc, traceback.format_exc(), failed, what)
            return done(value) if done is not None else value

        def run():
            try:
                value = work()
            except Exception as exc:  # noqa: BLE001
                self._on_tk(self._background_failed, exc, traceback.format_exc(), failed, what)
                return
            if done is not None:
                self._on_tk(done, value)

        thread = threading.Thread(target=run, daemon=True, name=what or getattr(work, "__name__", "background"))
        thread.start()
        return thread

    def report_callback_exception(self, exc, val, tb):
        """An error in a click, a key or a timer (Tk calls this): on the Console tab too, not only in the log file."""
        text = "".join(traceback.format_exception(exc, val, tb))
        sys.stderr.write("Exception in Tkinter callback\n" + text)
        try:
            self._append_log(f"Something went wrong: {val or exc.__name__}\n" + text.rstrip(), "ERROR")
        except Exception:  # noqa: BLE001  (the Console isn't there yet, or is gone: stderr has it)
            pass

    def _background_failed(self, exc: BaseException, tb: str, failed, what: str):
        if failed is not None:
            return failed(exc)
        self._append_log(f"{what or 'Background work'} failed: {exc}\n" + tb.rstrip(), "ERROR")
        return None

    def _attach_log(self) -> None:
        app = self

        class ToConsole(logging.Handler):
            def emit(self, record: logging.LogRecord):
                try:
                    level = "ERROR" if record.levelno >= logging.ERROR else "WARN"
                    app._on_tk(app._append_log, record.getMessage(), level)
                except Exception:  # noqa: BLE001  (logging must never raise)
                    pass

        handler = ToConsole(logging.WARNING)
        log.addHandler(handler)
        if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, ToConsole) for h in log.handlers):
            stderr = logging.StreamHandler()  # (the launcher keeps stderr in its log file, with the tracebacks)
            stderr.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            log.addHandler(stderr)
        log.setLevel(logging.INFO)
        self._log_handler = handler

    def destroy(self):
        handler = self.__dict__.get("_log_handler")
        if handler is not None:
            log.removeHandler(handler)  # (a closed window no longer gets the warnings)
        super().destroy()
