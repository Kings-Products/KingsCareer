"""Optional log line in the KingsScript daily log, for whoever uses it; a no-op for everyone else.

Writes only when the KingsScript log folder already exists ($KINGS_HOME/logs, default ~/.kingsScripts/logs),
in its own format: "[date time] [source #pid] message". Never creates the folder, never raises, never prints:
a run is the same with or without it.
"""
import datetime
import os
import time

_DIR = os.path.join(os.path.expanduser(os.environ.get("KINGS_HOME") or "~/.kingsScripts"), "logs")


def log(source, message):
    try:
        if not os.path.isdir(_DIR):
            return
        now = datetime.datetime.now()
        line = "[%s] [%s #%d] %s\n" % (now.strftime("%Y-%m-%d %H:%M:%S"), source, os.getpid(), message)
        with open(os.path.join(_DIR, now.strftime("%Y-%m-%d") + ".log"), "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


class run:
    """`with kings_log.run("script.py") as r: ... r.note = "9 written"` logs the start and the end (time, note, failure)."""

    def __init__(self, source):
        self.source, self.note = source, ""

    def __enter__(self):
        self.start = time.time()
        log(self.source, "started")
        return self

    def __exit__(self, kind, error, trace):
        took = "done in %ds" % round(time.time() - self.start)
        if kind is not None and kind is not SystemExit:
            log(self.source, "failed after %ds: %s: %s" % (round(time.time() - self.start), kind.__name__, error))
        else:
            log(self.source, took + (" — " + self.note if self.note else ""))
        return False
