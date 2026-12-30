#!/usr/bin/env python3
"""The plugin's queues: what waits in each one, and the one way a run works through it.

  queues.py map [--json]     every queue: what waits, who adds, who works on it, where it lives in this profile
  queues.py open <queue>     a run starts: everything that waits
  queues.py more <queue>     what arrived since this run last looked; ask after every batch
  queues.py close <queue>    the last look, before the report. Something arrived → it is given and the run goes on
                             (`closed` is false: work on it and close again); nothing → the run is over
  queues.py stop <queue>     the run can't go on (no browser, a site's warning, out of time): what waits stays for the next
  queues.py live <queue>     `live since <time>` while a run works on the queue, else `free`
  option: --job <name>       the scheduled job's name, when it isn't the default of the map

`open`, `more` and `close` print `{"new": [...], "still_waiting": [...], "closed": false}`. `new` is the work.
`still_waiting` was already given to this run and is still in the queue: it was tried and stays for the next run.
An item that left the queue and came back is new again.

**Nothing is lost.** Before each look, the request the scheduler keeps for one more run is dropped (the index's
**Job caught-up command**, and the one of `after_sweep.py`), because this look answers it. An item is written before its
run is asked for, so what comes after the look leaves a new request, and the job runs once more. Whoever adds an item adds it first and
asks `live` after: `live` → the run takes it; `free` → start the job.

The state is `.cache/queues/<queue>.json` in the profile. A run that never closed counts as live for 4 hours after its
last look. queues.md, beside this file, explains the queues. Python 3.9+, standard library only.
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import after_sweep  # noqa: E402
from after_sweep import Profile, fcntl  # noqa: E402

CAUGHT_UP = "job caught-up command"
STATE = Path(".cache") / "queues"
LIVE_HOURS = 4  # longer than any batch; a run that crashed stops holding new items after it
# chain: the name `after_sweep.py` gives the queue's job in the browser slot. handled: how an item leaves the queue.
QUEUES = {
    "applications": {
        "waits": "Roles to apply to",
        "added_by": "`job-sweep`, `job-intake`, you",
        "worked_by": "`job-apply`", "job": "job-apply", "chain": "apply",
        "row": "Application queue", "command_row": "Application queue command",
        "handled": "Its file moves to the run's folder, or its record changes status"},
    "sources": {
        "waits": "Companies and sites to check as job sources",
        "added_by": "`job-sweep`, `job-apply`, `source-discovery`, `source-check`, you",
        "worked_by": "`source-check` §3c", "job": "source-check", "chain": "sources",
        "row": "Source queue",
        "handled": "Its file is deleted once the result is recorded; after 3 failed tries it moves to `failed/`"},
    "repair": {
        "waits": "Source scripts that stopped reading",
        "added_by": "The script runner (`sources_run.py`)",
        "worked_by": "`source-check` §4c", "job": "source-repair", "chain": None,
        "row": "Repair queue",
        "handled": "The runner deletes its file when the script reads well; after 3 tries it moves to `failed/`"},
    "recruiters": {
        "waits": "Lists of recruiters whose employers are to be read",
        "added_by": "`job-apply` §4c, you",
        "worked_by": "`source-discovery`", "job": None, "chain": None,
        "row": "Discovery log", "subfolder": "handed",
        "handled": "Its file is deleted once its people are in the log"},
}


def items_of(name, profile):
    """[(key, item)] waiting now. OSError or RuntimeError when the queue can't be read: never an empty list."""
    queue = QUEUES[name]
    command = profile.command(queue["command_row"].lower()) if "command_row" in queue else None
    if command:
        done = subprocess.run(command + ["list"], cwd=profile.folder, capture_output=True, text=True,
                              timeout=after_sweep.TIMEOUT)
        try:
            found = json.loads(done.stdout) if done.returncode == 0 else None
            return [(str(item["id"]), item) for item in found]
        except (ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f"the {queue['command_row']} did not answer `list` (exit {done.returncode}): "
                               f"{(done.stderr or done.stdout).strip()[-200:]}") from error
    folder = folder_of(name, profile)
    if folder is None:
        raise RuntimeError(f"the profile's index names no {queue['row']}")
    return [(path.name, str(path)) for path in sorted(folder.glob("*.json"))
            if not path.name.startswith(".") and not re.fullmatch(r"progress-\d\.json", path.name)]


def folder_of(name, profile):
    folder = profile.folder_of(QUEUES[name]["row"].lower())
    return folder / QUEUES[name].get("subfolder", "") if folder else None


@contextlib.contextmanager
def state_of(name, profile):
    """The run's state, one process at a time, written back at the end."""
    path = profile.folder / STATE / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        state = read_state(path)
        yield state
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def read_state(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"open": data["open"] is True, "looked": float(data["looked"]), "given": list(data["given"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"open": False, "looked": 0.0, "given": []}


def is_live(state):
    return state["open"] and time.time() - state["looked"] < LIVE_HOURS * 3600


def drop_requests(name, profile, job):
    """The next look answers every request made until now. A failure only costs one run more."""
    queue = QUEUES[name]
    if queue["chain"]:
        after_sweep.Chain(profile, {}).answered(queue["chain"])
    command = profile.command(CAUGHT_UP)
    job = job or queue["job"]
    if not command or not job:
        return
    if not any("{job}" in part for part in command):
        print("queues: the Job caught-up command has no {job}; it was not run", file=sys.stderr)
        return
    try:
        done = subprocess.run([part.replace("{job}", job) for part in command], cwd=profile.folder,
                              capture_output=True, text=True, timeout=after_sweep.TIMEOUT)
        if done.returncode != 0:
            raise OSError(f"exit {done.returncode}: {(done.stderr or done.stdout).strip()[-200:]}")
    except (OSError, subprocess.SubprocessError) as error:
        print(f"queues: the Job caught-up command failed, so {job} may run once more: {error}", file=sys.stderr)


def look(name, profile, action, job=None):
    with state_of(name, profile) as state:
        if action == "open":
            if is_live(state):
                print(f"queues: an earlier run of {name} never closed (last look {clock(state['looked'])}); "
                      "this one takes everything that waits", file=sys.stderr)
            state["given"] = []
        # Closed before the look: who adds an item from here on finds the queue free and starts the job.
        state["open"] = action != "close"
        state["looked"] = time.time()
    drop_requests(name, profile, job)
    try:
        waiting = items_of(name, profile)
    except Exception:
        if action == "open":
            with state_of(name, profile) as state:
                state["open"] = False
        raise
    with state_of(name, profile) as state:
        given = set(state["given"])
        new = [item for key, item in waiting if key not in given]
        state["given"] = [key for key, _ in waiting]
        state["open"] = action != "close" or bool(new)
        state["looked"] = time.time()
        return {"new": new, "still_waiting": [item for key, item in waiting if key in given],
                "closed": not state["open"]}


def clock(seconds):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds))


def table(profile=None):
    """The map, as a markdown table; with a profile, where each queue lives in it."""
    head = ["Queue", "What waits", "Who adds", "Who works on it", "How an item leaves", "Where (row of the index)"]
    rows = []
    for name, queue in QUEUES.items():
        row = " or ".join(filter(None, (queue["row"], queue.get("command_row"))))
        rows.append([f"`{name}`", queue["waits"], queue["added_by"], queue["worked_by"], queue["handled"],
                     row + (f" → `{queue['subfolder']}/`" if "subfolder" in queue else "")])
        if profile:
            command = profile.command(queue["command_row"].lower()) if "command_row" in queue else None
            rows[-1].append(f"`{' '.join(command)}`" if command else f"`{folder_of(name, profile) or 'not set'}`")
    lines = [head + (["In this profile"] if profile else [])]
    lines += [["---"] * len(lines[0])] + rows
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("map", "open", "more", "close", "stop", "live"))
    ap.add_argument("queue", nargs="?", choices=tuple(QUEUES))
    ap.add_argument("--job")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action != "map" and not a.queue:
        ap.error(f"{a.action} needs a queue: {', '.join(QUEUES)}")
    if a.action == "map" and a.json:
        print(json.dumps(QUEUES, ensure_ascii=False, indent=1))
        return 0
    try:
        profile = Profile()
    except (OSError, ValueError) as error:
        if a.action == "map":
            print(table())
            return 0
        print(f"queues: the profile index can't be read: {error}", file=sys.stderr)
        return 1
    if a.action == "map":
        print(table(profile))
        return 0
    if a.action == "stop":
        with state_of(a.queue, profile) as state:
            state["open"] = False
        print("stopped")
        return 0
    if a.action == "live":
        state = read_state(profile.folder / STATE / (a.queue + ".json"))
        print(f"live since {clock(state['looked'])}" if is_live(state) else "free")
        return 0
    try:
        print(json.dumps(look(a.queue, profile, a.action, a.job), ensure_ascii=False, indent=1))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"queues: {a.queue} can't be read: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
