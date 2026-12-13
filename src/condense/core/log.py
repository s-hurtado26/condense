"""Condense's log, for what may fail without stopping the work: a backup, a side file, a bit of photo metadata.

Such a failure is written down instead of passed over in silence: ``with logged("Writing the clip's TXT and SRT"):
…`` logs it (with where it happened) and carries on. The app shows warnings on its Console tab (gui/app.py adds the
handler); the launcher keeps everything written to stderr in its log file (platform.detect.log_file)."""
import logging
from contextlib import contextmanager

log = logging.getLogger("condense")


@contextmanager
def logged(what: str, level: int = logging.WARNING):
    """Run the block; if it fails, log "what failed: the error" (and its traceback) and go on."""
    try:
        yield
    except Exception as exc:  # noqa: BLE001  (the point: anything, but written down)
        log.log(level, "%s failed: %s", what, exc, exc_info=level >= logging.WARNING)
