#!/usr/bin/env python3
"""What runs after a sweep: the next jobs, decided by the profile's settings and queues, started by its scheduler.

  after_sweep.py sweep --job <name> [--status ok|paused]   a sweep job ended (its finish hook)
  after_sweep.py apply [--status ok|paused]                the application job ended (its finish hook)
  after_sweep.py sources [--status ok|paused]              the source check ended (its finish hook)
  after_sweep.py ask --queue applications|sources          something was added to a queue nobody is working on
  options: --dry-run · --apply-job, --repair-job, --sources-job <name> (job-apply, source-repair, source-check)

The settings are rows of the profile's index ("What runs after a sweep" in the template), all off without a row.
After a sweep: the script repair, when it is on and the Repair queue has files; the applications, when on and
the Application queue has roles; the source check, when on and the Source queue has leads, after the last sweep
of the day. A paused sweep starts nothing.

The applications and the source check share **the browser slot**: one of them runs at a time. While it is taken
neither is started; what was asked for waits, and the end of the job in the slot (`apply`, `sources`) frees it
and starts what waits, applications first. A job that reports no end holds the slot for 12 hours. The slot is
`.cache/after-sweep.json` in the profile: `{"job": "apply"|"sources"|null, "started", "apply", "sources"}`, the
last two being what waits.

Jobs start through the **Job start command**, run without a shell, `{job}` replaced by the job's name; it must
return once the job is started, and an answer saying `disabled` or `not started` is a failure. With no command
it only says what would come next. It prints one line. The exit code is 1 when something failed, after
everything else was still tried. Python 3.9+, standard library only.
"""
import argparse
import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import kings_log  # noqa: E402
from career_profile_path import profile_dir, profile_index  # noqa: E402

try:
    import fcntl
except ImportError:  # not on Windows: two hooks at once are then not serialised
    fcntl = None

REPAIR = "repair the source scripts after a sweep"
APPLY = "apply to the roles that fit after a sweep"
SOURCES = "check new sources after a sweep"
START = "job start command"
LAST_SWEEP = "last sweep of the day"
REPAIR_AFTER = "repair scripts after these sweeps"
SWITCHES = {REPAIR: "Repair the source scripts after a sweep",
            APPLY: "Apply to the roles that fit after a sweep",
            SOURCES: "Check new sources after a sweep"}
STATE = Path(".cache") / "after-sweep.json"
QUEUES = Path(".cache") / "queues"  # the state of each queue's run, written by queues.py
QUEUES_OF = {"apply": ("applications", "recruiters"), "sources": ("sources",)}
LIVE_HOURS = 4  # a queue's run that never closed: longer than any batch
JOBS = {"apply": "job-apply", "sources": "source-check"}
SLOT_HOURS = 12  # a job that never reported its end stops holding the browser slot
SETTING = {"apply": APPLY, "sources": SOURCES}
REFUSED = re.compile(r"\bdisabled\b|\bnot started\b", re.I)  # a scheduler may say so and still exit 0
TIMEOUT = 120


def read_settings(text):
    """{row name, lower case, without its explanation: value cell} of the index's tables."""
    rows = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip("|"))]
        if len(cells) >= 2:
            name = cells[0].replace("**", "").replace("`", "").split(" (")[0].strip().lower()
            rows.setdefault(name, cells[1].replace("\\|", "|"))
    return rows


def values(cell):
    """The values a cell holds: what is in backticks, else the plain text split at commas. Examples don't count."""
    cell = re.sub(r"\(e\.g\.[^)]*\)", "", cell or "")
    found = re.findall(r"`([^`]+)`", cell)
    if not found:
        found = re.sub(r"\([^)]*\)", "", cell).split(",")
    found = [v.strip() for v in found]
    return [v for v in found if v and v.lower() not in ("none", "empty", "-") and not re.fullmatch(r"<[^<>]*>", v)]


def value(cell):
    """The first value of a cell, or None. `none` first means none, whatever example follows it."""
    text = re.sub(r"\(e\.g\.[^)]*\)", "", cell or "").strip()
    found = re.findall(r"`([^`]+)`", text)
    first = found[0] if found else text
    return next(iter(values(f"`{first}`")), None) if first else None


def is_on(cell):
    words = re.findall(r"[a-z]+", (cell or "").lower())
    return bool(words) and words[0] in ("on", "yes")


class Profile:
    def __init__(self):
        self.folder = Path(profile_dir())
        self.rows = read_settings(Path(profile_index()).read_text(encoding="utf-8"))

    def on(self, name):
        return is_on(self.rows.get(name))

    def folder_of(self, name):
        found = value(self.rows.get(name))
        if not found or "://" in found:
            return None
        return self.folder / os.path.expanduser(found)

    def command(self, name):
        found = value(self.rows.get(name))
        if not found:
            return None
        found = found.replace("<plugin>", shlex.quote(str(ROOT)))
        return [os.path.expanduser(part) for part in shlex.split(found)]


def waiting_files(folder, results=False):
    """The files of a queue folder; `failed/` waits for the user and a `progress-N.json` is not an item."""
    if folder is None:
        return 0
    folders = [folder, folder / "results"] if results else [folder]
    return sum(1 for f in folders for p in f.glob("*.json")
               if not p.name.startswith(".") and not re.fullmatch(r"progress-\d\.json", p.name))


def queued_roles(profile):
    """The roles waiting for application: the queue command's `count`, else the queue folder's files."""
    command = profile.command("application queue command")
    if command:
        done = subprocess.run(command + ["count"], cwd=profile.folder, capture_output=True, text=True,
                              timeout=TIMEOUT)
        lines = done.stdout.split()
        if done.returncode != 0 or not lines or not lines[-1].isdigit():
            raise RuntimeError(f"the Application queue command did not answer `count` (exit {done.returncode}): "
                               f"{(done.stderr or done.stdout).strip()[-200:]}")
        return int(lines[-1])
    folder = profile.folder_of("application queue")
    total = 0
    for path in folder.glob("*.json") if folder else ():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            total += len(data["roles"] if isinstance(data, dict) else data)
        except (OSError, ValueError, KeyError, TypeError):
            total += 1  # the application run reads it and says what is wrong
    return total


class Chain:
    def __init__(self, profile, jobs, dry_run=False):
        self.profile, self.jobs, self.dry_run = profile, jobs, dry_run
        self.said, self.failed = [], False
        self.state = {"job": None, "started": 0, "apply": False, "sources": False}
        self.roles, self.uncounted, self.overdue = None, False, False
        try:
            self.command = profile.command(START)
        except ValueError as error:
            self.command = None
            self.fail(f"Job start command unreadable: {error}")
        self.live = bool(self.command) and not dry_run

    def fail(self, message):
        self.failed = True
        self.said.append(message)

    def start(self, job, why):
        """True when the job started, or would start."""
        if not self.live:
            self.said.append(f"would start {job} ({why})" + ("" if self.command else " — no Job start command"))
            return True
        if not any("{job}" in part for part in self.command):
            self.fail(f"{job} not started: the Job start command has no {{job}}")
            return False
        command = [part.replace("{job}", job) for part in self.command]
        try:
            done = subprocess.run(command, cwd=self.profile.folder, capture_output=True, text=True, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError) as error:
            self.fail(f"{job} not started: {error}")
            return False
        answer = f"{done.stdout}\n{done.stderr}"
        if done.returncode != 0 or REFUSED.search(answer):
            self.fail(f"{job} not started (exit {done.returncode}): {' '.join(answer.split())[-200:]}")
            return False
        self.said.append(f"started {job} ({why})")
        return True

    # The browser slot and what waits for it.
    @contextlib.contextmanager
    def slot(self):
        """The state read now, one hook at a time, and written back at the end."""
        path = self.profile.folder / STATE
        if self.live:
            path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix(".lock"), "a") if self.live else contextlib.nullcontext() as lock:
            if self.live and fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)
            self.load(path)
            yield
            self.save(path)

    def load(self, path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        started = data.get("started")
        job = data.get("job") if data.get("job") in SETTING and isinstance(started, (int, float)) else None
        self.state = {"job": job, "started": started if job else 0,
                      "apply": data.get("apply") is True, "sources": data.get("sources") is True}

    def save(self, path):
        if not self.live:
            return
        if not (self.state["job"] or self.state["apply"] or self.state["sources"]):
            path.unlink(missing_ok=True)
            return
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state), encoding="utf-8")
        os.replace(tmp, path)

    def expire(self, ending=None):
        """Free a slot whose job never reported; its own late report is not a missing one."""
        job = self.state["job"]
        if job and job != ending and time.time() - self.state["started"] >= SLOT_HOURS * 3600:
            self.said.append(f"the previous {self.jobs[job]} never reported its end: its slot is freed "
                             "(check its finish hook)")
            # What waited for that job goes first: the source check goes before new applications.
            self.overdue = job == "apply" and self.state["sources"]
            self.state["job"] = None

    def count_roles(self):
        if self.roles is None and not self.uncounted:
            try:
                self.roles = queued_roles(self.profile)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                self.uncounted = True
                self.fail(f"{self.jobs['apply']} not started: {error}")
        return self.roles

    def fill(self, only=None):
        """Start what waits, if the slot is free: applications first, unless the source check is overdue."""
        order = ("sources", "apply") if self.overdue else ("apply", "sources")
        for kind in order:
            if self.state["job"] or not self.state[kind] or only not in (None, kind):
                continue
            if not self.profile.on(SETTING[kind]):
                self.state[kind] = False
                continue
            if self.held(kind):
                self.said.append(f"{self.jobs[kind]} waits for a conversation working on its queue")
                continue
            count = self.count_roles() if kind == "apply" else waiting_files(
                self.profile.folder_of("source queue"), results=True)
            if count is None:
                continue  # still asked for: the next event counts again
            if not count:
                self.state[kind] = False
            elif self.start(self.jobs[kind], f"{count} {'role(s)' if kind == 'apply' else 'lead(s)'}"):
                self.state.update({"job": kind, "started": time.time(), kind: False})
        holder = self.state["job"]
        for kind in ("apply", "sources"):
            if holder and self.state[kind]:
                self.said.append(f"{self.jobs[kind]} waits for {self.jobs[holder]} to end")

    def after_sweep(self, job, repair_job):
        profile = self.profile
        if profile.on(REPAIR):
            after = values(profile.rows.get(REPAIR_AFTER))
            broken = waiting_files(profile.folder_of("repair queue"))
            if broken and (not after or job in after):
                self.start(repair_job, f"{broken} script(s)")
        last = values(profile.rows.get(LAST_SWEEP))
        check = profile.on(SOURCES) and (not last or job in last)
        # Counted before the slot is read: counting takes seconds, and the job in the slot may end meanwhile.
        roles = self.count_roles() if profile.on(APPLY) else 0
        with self.slot():
            self.expire()
            self.state["apply"] = self.state["apply"] or roles is None or roles > 0
            self.state["sources"] = self.state["sources"] or check
            self.fill()

    def job_ended(self, kind, paused=False):
        with self.slot():
            if paused:  # it goes on later and keeps the slot
                if self.state["job"] == kind:
                    self.state["started"] = time.time()
                return
            self.expire(ending=kind)
            # It died holding work that came while it ran, or it found a conversation on its queue.
            if (not self.dry_run and self.end_run(kind)) or self.held(kind):
                self.state[kind] = True
            if self.state["job"] == kind:
                self.state["job"] = None
            elif kind == "apply" and self.state["job"] == "sources":
                self.state["apply"] = True  # an application run that found the source check running stood down
            elif kind == "sources" and self.state["job"] == "apply":
                self.state["sources"] = True  # and the other way round
            self.fill()

    @contextlib.contextmanager
    def run_of(self, name):
        """The state of a queue's run (queues.py), under its lock, written back when it changed. {} without one."""
        path = self.profile.folder / QUEUES / f"{name}.json"
        if not path.exists():
            yield {}
            return
        with open(path.with_suffix(".lock"), "a") as lock:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
                state = state if isinstance(state, dict) else {}
            except (OSError, ValueError):
                state = {}
            before = json.dumps(state)
            yield state
            if json.dumps(state) != before:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, path)

    def held(self, kind):
        """True while a conversation works on the queue: a job started now would find it taken and end."""
        with self.run_of(QUEUES_OF[kind][0]) as state:
            looked = state.get("looked")
            return (state.get("open") is True and state.get("scheduled") is False
                    and isinstance(looked, (int, float)) and time.time() - looked < LIVE_HOURS * 3600)

    def end_run(self, kind):
        """Close the queues of a scheduled run that ended without closing them. True when it owes a run."""
        owed = False
        for name in QUEUES_OF[kind]:
            with self.run_of(name) as state:
                if state.get("scheduled") is True:  # else a conversation's run, still going
                    owed = owed or (name == QUEUES_OF[kind][0] and bool(state.get("owed")))
                    state.update({"open": False, "owed": []})
        return owed

    def release(self, kind):
        """A conversation left the queue: start its job when a sweep asked for it meanwhile."""
        if self.live:
            with self.slot():
                if self.state[kind]:
                    self.fill(only=kind)

    def ask(self, kind):
        if not self.profile.on(SETTING[kind]):
            self.fail(f"{self.jobs[kind]} not started: {SWITCHES[SETTING[kind]]} is off")
            return
        with self.slot():
            self.expire()
            self.state[kind] = True
            self.fill()

    def answered(self, kind):
        """The job in the slot is about to read its queue again: what was asked for until now needs no other run."""
        with self.slot():
            if self.state["job"] == kind:
                self.state[kind] = False

    def line(self):
        said = list(self.said) or ["nothing to start"]
        missing = [name for key, name in SWITCHES.items() if key not in self.profile.rows]
        if missing:
            said.append(f"no row in the profile index for {', '.join(missing)}: off (see the profile template, "
                        "What runs after a sweep)")
        return "after-sweep: " + "; ".join(said)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("event", choices=("sweep", "apply", "sources", "ask"), help="which job ended, or `ask`")
    ap.add_argument("--queue", choices=("applications", "sources"), help="what was added to (with `ask`)")
    ap.add_argument("--job", help="the sweep job's name (with `sweep`)")
    ap.add_argument("--status", default="ok", help="ok or paused: how that job ended")
    ap.add_argument("--apply-job", default=JOBS["apply"])
    ap.add_argument("--repair-job", default="source-repair")
    ap.add_argument("--sources-job", default=JOBS["sources"])
    ap.add_argument("--dry-run", action="store_true", help="start nothing, say what would start")
    a = ap.parse_args(argv)
    if a.event == "sweep" and not a.job:
        ap.error("sweep needs --job <name>")
    if a.event == "ask" and not a.queue:
        ap.error("ask needs --queue applications|sources")
    paused = a.status == "paused"
    if paused:
        # The queues are written as the job ends: the resumed run's own finish goes on from here.
        print(f"after-sweep: the {a.event} job is paused; nothing starts until it ends")
        if a.event == "sweep":
            return 0
    try:
        profile = Profile()
    except (OSError, ValueError) as error:
        print(f"after-sweep: the profile index can't be read: {error}")
        return 1
    chain = Chain(profile, {"apply": a.apply_job, "sources": a.sources_job}, a.dry_run)
    try:
        if a.event == "sweep":
            chain.after_sweep(a.job, a.repair_job)
        elif a.event == "ask":
            chain.ask("apply" if a.queue == "applications" else "sources")
        else:
            chain.job_ended(a.event, paused)
    except OSError as error:
        chain.fail(str(error))
    if paused:
        return 0
    line = chain.line()
    kings_log.log("after-sweep", line)
    print(line)
    return 1 if chain.failed else 0


if __name__ == "__main__":
    sys.exit(main())
