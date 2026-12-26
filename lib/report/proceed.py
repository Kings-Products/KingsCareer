"""Going on with a run from its report (`continue`) and deleting what finished reports already keep (`prune`).

`<state>/<ref>.waiting.json` holds `{"run", "items"}`: what a report listed as waiting, what the user ticked and
wrote in it, and where each item is on the page.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time

from markdown_store import fcntl, write_atomic

BUSY = 75  # the resume command's exit for "not now"
TIMEOUT = 600  # seconds a resume command is given
TRIES = 4  # of putting a report's status back, a few seconds apart


def warn(message):
    print(message, file=sys.stderr)


def read_waiting(report, ref):
    """(waiting, answers) with what the page says now saved into the items; (None, []) without a usable list.
    An answer is (ticked, note), or None for an item that is no longer on the page."""
    waiting = report.side(ref, "waiting")
    items = waiting.get("items") if isinstance(waiting, dict) else None
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
        return None, []
    answers = report.store.answers(ref, items)
    for item, answer in zip(items, answers):
        if answer and answer[1] is not None:
            item["checked"], item["note"] = answer
    report.save_side(ref, "waiting", waiting)
    return waiting, answers


def _key(item):
    return (item.get("role"), item.get("step"), item.get("person"), item.get("value"),
            None if item.get("role") or item.get("value") else item.get("title"))


def _shown(item):
    return item.get("need") or "", item.get("details") or ""


def carry(report, ref, items, choice):
    """The items of a new finish, with what the user had ticked or written on the same ones and nobody acted on.
    A tick approves what the item showed, so it only stays on the same text; a choice keeps tick and untick."""
    waiting, _ = read_waiting(report, ref)
    old = {_key(item): item for item in (waiting or {}).get("items", []) if not item.get("released")}
    for item in items:
        before = old.get(_key(item), {})
        if before.get("note"):
            item["answer"] = before["note"]
        if choice and before:
            item["checked"] = bool(before.get("checked"))
        elif before.get("checked") and _shown(before) == _shown(item):
            item["checked"] = True
    return items


def release(item, note, when):
    """The role file of a released item, changed as job-apply §2b defines it: (path, new text).
    None as the text: the role is not waiting (sent, say), and its file is left alone."""
    path = os.path.expanduser(item["role"])
    with open(path, encoding="utf-8") as f:
        role = json.load(f)
    if not isinstance(role, dict):
        raise ValueError("not an object")
    said = {"user_note": note} if note else {}
    if item.get("step"):
        # The application itself is done: only this step of it was waiting.
        entry = {key: item[key] for key in ("step", "person", "link") if item.get(key)}
        steps = role.setdefault("released_steps", [])
        if any(done.get("result") == "sent" and all(done.get(k) == item.get(k) or not (done.get(k) or item.get(k))
                                                   for k in ("step", "person", "link")) for done in steps):
            return path, None
        steps.append(dict(entry, released=when, **said))
    elif role.get("result") not in ("waiting", "blocked") and ("result" in role or "previous" not in role):
        return path, None
    else:
        if "result" in role:
            role["previous"] = {"result": role.pop("result", None), "detail": role.pop("detail", None)}
        role.pop("user_note", None)
        role.update(released=when, recorded=False, **said)
    return path, json.dumps(role, ensure_ascii=False, indent=1)


def _bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def restore(before):
    """`before`: {path: (content before, content written)}. A file the run has written since stays as it is."""
    for path, (content, written) in before.items():
        if _bytes(path) != written:
            warn(f"not restored, written since: {path}")
        elif content is None:
            os.remove(path)
        else:
            write_atomic(path, content)


def run_command(command, job, ref):
    """(exit code, reason) of the profile's resume command; it runs without a shell."""
    argv = [os.path.expanduser(part.replace("{job}", job).replace("{ref}", ref)) for part in command]
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)
    return done.returncode, (done.stderr or done.stdout).strip()[-200:]


def go_on(report, ref, when):
    """(went well, what happened) for one report the user asked to continue; one caller at a time per report."""
    os.makedirs(report.config.state, exist_ok=True)
    with open(os.path.join(report.config.state, f"{ref}.continue.lock"), "w") as lock:
        if fcntl:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True, f"{ref}: busy, another continue has it"
        return _go_on(report, ref, when)


def _go_on(report, ref, when):
    page = report.store.read(ref)
    job = page["job"]
    if page["status"] not in ("needs-you", "continue"):
        return True, f"{ref}: nothing to continue ({page['status']})"

    def close(status, message, ok=True):
        report.store.set_fields(ref, status=status)
        return ok, f"{ref}: {message}"

    continues = report.config.flow(job).get("continues")
    if not continues:
        return close("done", f"{job} does not continue, closed")
    waiting, answers = read_waiting(report, ref)
    if not waiting:
        # Not "done": the list may be on the machine that ran the job.
        return close("needs-you", f"cannot continue: no waiting list in {report.config.state}", False)
    if not any(answers):
        return close("needs-you", "cannot continue: none of its items is on the page", False)
    mixed = [item.get("title") for item, answer in zip(waiting["items"], answers) if answer and answer[1] is None]
    if mixed:
        return close("needs-you", f"cannot continue: '{mixed[0]}' holds more than one '{report.t('answer')}' line "
                                  "(an item below it lost its first line): remove the leftover lines", False)
    choice = continues == "choice"
    on = [(item, answer[1]) for item, answer in zip(waiting["items"], answers) if answer and answer[0]]
    ticked = [(item, note) for item, note in on if not item.get("released")]
    if (choice and any(item.get("released") for item in waiting["items"])) or (on and not ticked):
        return close("needs-you", "already released, not run again", False)
    before, released, claimed = {}, [], False

    def write(path, content):
        before.setdefault(path, (_bytes(path), None))
        write_atomic(path, content)
        before[path] = before[path][0], _bytes(path)

    def put_back():
        """What to tell the user when the status could not be put back; "" when there is nothing to tell."""
        failed = None
        for attempt in range(TRIES if claimed else 0):
            if attempt:
                time.sleep(2 ** attempt)
            try:
                # Only over "in progress": whatever else the page says by now was written by the run.
                if report.store.read(ref)["status"] == "in-progress":
                    report.store.set_fields(ref, status=page["status"])
                return ""
            except (OSError, RuntimeError) as error:
                failed = error
        return f"; the report is still 'in progress' ({failed}): set it to Continue again" if failed else ""

    def undo():
        restore(before)
        for item in released:
            item.pop("released", None)
        report.save_side(ref, "waiting", waiting)
        return put_back()

    try:
        if choice:
            write(os.path.join(report.config.state, f"{ref}.choice.json"),
                  json.dumps({"values": [item.get("value") for item, _ in ticked], "at": when}))
            released = [item for item, _ in ticked]
        else:
            if not ticked:
                return close("done", "nothing ticked, closed")
            for item, note in ticked:
                if item.get("role"):
                    try:
                        path, text = release(item, note, when)
                    except (OSError, ValueError, AttributeError) as error:
                        warn(f"{ref}: '{item.get('title')}' not released, role file {item['role']}: {error}")
                        continue
                    if text is not None:
                        write(path, text)
                released.append(item)
            if not released:
                return close("needs-you", "nothing could be released", False)
        # Saved before the run starts: it reads this list.
        for item in released:
            item["released"] = True
        report.save_side(ref, "waiting", waiting)
        command = report.config.resume
        claimed = True
        if command:
            started = len(report.side(ref, "parts", []))
            # Before the command: from here on the page is the run's, and no other call takes it.
            report.store.set_fields(ref, status="in-progress")
            code, reason = run_command(command, job, ref)
        else:
            report.resume(job, ref)
            code, reason = 0, ""
    except BaseException:
        stuck = undo()
        if stuck:
            warn(f"{ref}{stuck}")
        raise
    if code:
        if len(report.side(ref, "parts", [])) > started:
            return False, f"{ref}: the resume command exited {code} after the run started, left as it is: {reason}"
        stuck = undo()
        if code == BUSY:
            return not stuck, f"{ref}: busy, left for the next call{stuck}"
        return False, f"{ref}: not resumed (exit {code}): {reason}{stuck}"
    if command:
        return True, f"{ref}: resumed ({len(released)} ticked)"
    return True, f"{ref}: released {len(released)}, back in progress; run folder: {waiting.get('run') or 'unknown'}"


def prune(report, today, dry=False):
    """Deletes the local files of runs that already have a done page; yields a line per file."""
    keep_from = (today - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    done, unfinished = report.store.days()
    profile = os.path.realpath(report.config.profile)
    for job, patterns in report.config.prune.items():
        for pattern in patterns:
            days = {}
            for path in glob.glob(os.path.join(glob.escape(profile), pattern), recursive=True):
                day = re.search(r"\d{4}-\d{2}-\d{2}", os.path.basename(path))
                inside = os.path.realpath(path).startswith(profile + os.sep)
                if day and inside and os.path.isfile(path) and day[0] < keep_from:
                    days.setdefault(day[0], []).append(path)
            for day, paths in sorted(days.items()):
                # One page per run: a day with a run not done, or more files of this kind than done pages, stays.
                if (job, day) in unfinished or done.get(job, {}).get(day, 0) < len(paths):
                    continue
                for path in sorted(paths):
                    if not dry:
                        os.remove(path)
                    yield f"{'would delete' if dry else 'deleted'} {os.path.relpath(path, profile)}"
