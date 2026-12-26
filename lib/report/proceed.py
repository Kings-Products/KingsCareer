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

from markdown_store import write_atomic

BUSY = 75  # the resume command's exit for "not now"
TIMEOUT = 600  # seconds a resume command is given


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
        if answer:
            item["checked"], item["note"] = answer
    report.save_side(ref, "waiting", waiting)
    return waiting, answers


def _key(item):
    return (item.get("role"), item.get("step"), item.get("person"), item.get("value"),
            None if item.get("role") or item.get("value") else item.get("title"))


def carry(report, ref, items):
    """The items of a new finish, with what the user had ticked or written on the same ones and nobody acted on."""
    waiting, _ = read_waiting(report, ref)
    old = {_key(item): item for item in (waiting or {}).get("items", []) if not item.get("released")}
    for item in items:
        before = old.get(_key(item), {})
        if before.get("note"):
            item["answer"] = before["note"]
        if before.get("checked"):
            item["checked"] = True
    return items


def release(item, note, when):
    """The role file of a released item, changed as job-apply §2b defines it: (path, new text)."""
    path = os.path.expanduser(item["role"])
    with open(path, encoding="utf-8") as f:
        role = json.load(f)
    if not isinstance(role, dict):
        raise ValueError("not an object")
    said = {"user_note": note} if note else {}
    if item.get("step"):
        # The application itself is done: only this step of it was waiting.
        entry = {key: item[key] for key in ("step", "person", "link") if item.get(key)}
        role.setdefault("released_steps", []).append(dict(entry, released=when, **said))
    else:
        if "result" in role or "previous" not in role:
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
    for path, content in before.items():
        if content is None:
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
    """(went well, what happened) for one report the user asked to continue."""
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
    ticked = [(item, answer[1]) for item, answer in zip(waiting["items"], answers) if answer and answer[0]]
    before, released = {}, []

    def undo():
        restore(before)
        for item in released:
            item.pop("released", None)
        report.save_side(ref, "waiting", waiting)

    try:
        if continues == "choice":
            path = os.path.join(report.config.state, f"{ref}.choice.json")
            before[path] = _bytes(path)
            report.save_side(ref, "choice", {"values": [item.get("value") for item, _ in ticked], "at": when})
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
                    before.setdefault(path, _bytes(path))
                    write_atomic(path, text)
                released.append(item)
            if not released:
                return close("needs-you", "nothing could be released", False)
        # Saved before the run starts: it reads this list.
        for item in released:
            item["released"] = True
        report.save_side(ref, "waiting", waiting)
        command = report.config.resume
        if command:
            code, reason = run_command(command, job, ref)
        else:
            report.resume(job, ref)
            code, reason = 0, ""
    except BaseException:
        undo()
        raise
    if code:
        undo()
        if code == BUSY:
            return True, f"{ref}: busy, left for the next call"
        return False, f"{ref}: not resumed (exit {code}): {reason}"
    if command:
        # Until the run starts, the next call must not resume it again.
        if report.store.read(ref)["status"] in ("needs-you", "continue"):
            report.store.set_fields(ref, status="in-progress")
        return True, f"{ref}: resumed ({len(released)} ticked)"
    return True, f"{ref}: released {len(released)}, back in progress; run folder: {waiting.get('run') or 'unknown'}"


def prune(report, today, dry=False):
    """Deletes the local files of runs that already have a done page; yields a line per file."""
    keep_from = (today - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    done = report.store.done_days()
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
                # One page per run: a day with more files of this kind than done pages keeps them all.
                if done.get(job, {}).get(day, 0) < len(paths):
                    continue
                for path in sorted(paths):
                    if not dry:
                        os.remove(path)
                    yield f"{'would delete' if dry else 'deleted'} {os.path.relpath(path, profile)}"
