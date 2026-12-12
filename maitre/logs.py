"""Logging: a size-capped log file in the data folder, the console when there is one, and the last
few problems kept in memory so Settings > Diagnostics can show them without opening a file."""
import collections
import logging
import logging.handlers
import sys
import threading
from datetime import datetime, timezone

log = logging.getLogger("maitre")
_recent = collections.deque(maxlen=50)
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
log.addHandler(logging.NullHandler())      # until setup(): libraries and tests stay quiet


def reset():
    """Closes the log file and goes quiet again (tests, or before setting up a second time)."""
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.addHandler(logging.NullHandler())


class _Recent(logging.Handler):
    def emit(self, record):
        try:
            _recent.append(dict(at=datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="seconds"),
                                level=record.levelname.lower(), where=record.name.removeprefix("maitre."),
                                text=record.getMessage()[:500]))
        except Exception:
            self.handleError(record)


def recent():
    """Recent warnings and errors, newest first."""
    return list(reversed(_recent))


def setup(folder, console=True, max_bytes=1_000_000, backups=3):
    """Call once at start-up. Safe to call again (handlers are replaced, not added twice)."""
    reset()
    log.setLevel(logging.INFO)
    log.propagate = False
    fmt = logging.Formatter(FORMAT)
    folder.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(folder / "maitre.log", maxBytes=max_bytes, backupCount=backups,
                                              encoding="utf-8", delay=True)
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if console and sys.stderr is not None:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    rh = _Recent(logging.WARNING)
    log.addHandler(rh)

    def crashed(exc_type, exc, tb, thread=None):
        log.error("Unexpected error%s", f" in {thread.name}" if thread else "", exc_info=(exc_type, exc, tb))

    sys.excepthook = lambda t, e, tb: crashed(t, e, tb)
    threading.excepthook = lambda a: crashed(a.exc_type, a.exc_value, a.exc_traceback, a.thread)
    return log
