"""Work off the Tk thread, one way: ``self._background(work, done)`` runs work() on a thread and done(result) back on
the Tk thread; an error goes to failed(exc), or to the log with where it happened — never lost. ``self._on_tk(fn,
*args)`` runs fn on the Tk thread from any thread (for progress). Both go through the app's message queue, which
_poll_queue empties every 100 ms. ``_attach_log()`` shows Condense's warnings (core/log.py) on the Console tab.

wait=True runs it all at once, here (the tests, and callers that must have the answer now)."""
import logging
import queue
import sys
import threading
import traceback
from pathlib import Path
from typing import Callable, Dict, Optional

import tkinter as tk

from condense.core.log import log
from condense.core.transcript import TranscriptDocument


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

    def _poll_queue(self):
        """The messages from background work, handled on the Tk thread. One that fails is logged and the rest go on:
        an error used to end the polling for good (no more progress, no exports finishing) until a restart."""
        try:
            for _ in range(500):
                try:
                    msg = self.msg_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_message(msg)
                except Exception:  # noqa: BLE001  (a UI boundary: logged with where it happened)
                    self._append_log(f"Error while handling a background message ({msg.get('type')}):\n"
                                     + traceback.format_exc(limit=6).rstrip(), "ERROR")
        finally:
            self.after(100, self._poll_queue)

    def _handle_message(self, msg: Dict):
        mtype = msg.get("type")
        if mtype == "call":  # (self._on_tk: any function, run here on the Tk thread)
            msg["fn"](*msg.get("args", ()))
        elif mtype == "log":
            self._append_log(msg["text"], msg.get("level", "INFO"))
        elif mtype == "progress":
            self.progress_var.set(msg["percent"])
            self.lbl_status.config(text=msg["status"])
        elif mtype in ("job_update", "job_info"):
            for j in self.queue.jobs:
                if j["id"] == msg.get("job_id"):
                    status_changed = "status" in msg and msg["status"] != j["status"]
                    for k in ("status", "stage", "progress", "output_dir", "info", "kept"):
                        if k in msg:
                            j[k] = msg[k]
                    self.queue.update_job_row(j)
                    if status_changed or mtype == "job_info":
                        self.queue.save()
                        if self.queue.selected_task() is j:
                            self.queue.show_task_details(j)
        elif mtype == "transcript_ready":
            names = []
            for j in self.queue.jobs:
                if j["id"] in (msg.get("job_ids") or []):
                    j["doc_path"] = msg["doc_path"]
                    names.append(j["name"])
            self.queue.save()
            if self.active_doc is None:
                try:
                    self._render_doc(TranscriptDocument.load(Path(msg["doc_path"])))
                except Exception as exc:
                    self._append_log(f"Could not load transcript: {exc}", "ERROR")
            else:
                # Don't pull the editor away from what you're working on.
                self._append_log(f"✓ Transcript ready: {', '.join(names) or Path(msg['doc_path']).name} — double-click it in the queue to open.", "SUCCESS")
        elif mtype in ("rerun_progress", "rerun_done", "rerun_failed"):
            self._handle_rerun_message(msg)
        elif mtype == "trim":
            self._on_trim_msg(msg)
        elif mtype == "episode":
            self._on_episode_msg(msg)
        elif mtype == "subtitles":
            self._on_subtitles_msg(msg)
        elif mtype == "maxqda_copy":
            self._on_maxqda_copy_msg(msg)
        elif mtype == "probe":
            self.gpu_info, self.deps = msg["gpu"], msg["deps"]
            self._update_header()
            missing = [k for k in ("ffmpeg", "whisper") if not self.deps.get(k)]
            if missing:
                self._append_log(f"Missing: {', '.join(missing)}. See Setup & Status.", "WARN")
        elif mtype == "done":
            self._progress(1.0 if msg.get("success") else None)  # full for a moment, then gone
            self.btn_stop.config(state=tk.DISABLED)
            self.btn_run.config(state=tk.NORMAL)
            self.queue.save()
            ok = msg.get("success")
            self._append_log("Pipeline finished." if ok else "Pipeline finished with errors or was stopped.", "SUCCESS" if ok else "ERROR")
            if self.__dict__.get("pp_tree") is not None:
                self._refresh_project_panel()  # new transcripts appear in the project
