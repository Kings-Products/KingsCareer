#!/usr/bin/env python3
"""The LinkedIn pause file: one file that tells every later run of the day to leave LinkedIn alone.

  linkedin_pause.py status          prints `paused <date>: <warning>` when the file holds today's date, `clear`
                                    otherwise (no file, an older date, an empty file); the exit code is 0 either way
  linkedin_pause.py write <warning> writes today's date and the warning; a pause already written today is kept
  linkedin_pause.py path            prints the file's path

The file is the profile index's **LinkedIn pause file** (the first backticked value of that row of the index file, relative to the profile folder), default `<profile>/linkedin-paused.txt`; the `LINKEDIN_PAUSE_FILE`
variable or `--file PATH` (before the command, for hand use: skills and schedules never pass it) names another.
`write` refuses to replace an existing file that is not a pause file. Its first line is the date
(`YYYY-MM-DD`), the rest the warning LinkedIn showed. A skill, an agent's caller or a scheduled run reads it
**before** it reads or sends anything on LinkedIn; whoever sees the first warning writes it. A date before today
means the pause is over: nothing deletes the file, the date does the work.

Python 3.9+, standard library only.
"""
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile_path import profile_dir, profile_index  # noqa: E402

DEFAULT_NAME = "linkedin-paused.txt"


DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class PauseFileError(Exception):
    """The path holds a file that is not a pause file: it is never overwritten."""


def index_setting():
    """The path in the profile index's 'LinkedIn pause file' row, or None."""
    try:
        with open(profile_index(), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0].lower().startswith("linkedin pause file"):
            found = re.search(r"`([^`]+)`", cells[1])
            value = found.group(1).strip() if found else (cells[1] if " " not in cells[1] else "")
            if value and not value.startswith("<") and value.lower() != "none":
                return value
    return None


def pause_path(override=None):
    value = override or os.environ.get("LINKEDIN_PAUSE_FILE", "").strip()
    if value:
        return os.path.expanduser(value)
    folder = profile_dir()
    return os.path.join(folder, os.path.expanduser(index_setting() or DEFAULT_NAME))


def read(path, today=None):
    """(date, warning) when the file holds today's date, else None."""
    today = today or datetime.date.today().isoformat()
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    if lines and lines[0].strip() == today:
        return today, " ".join(line.strip() for line in lines[1:] if line.strip())
    return None


def write(path, warning, today=None):
    """Writes today's pause; returns False when one was already written today (the first warning is kept)."""
    today = today or datetime.date.today().isoformat()
    if read(path, today):
        return False
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read()
        if content.strip() and not DATE.fullmatch(content.split("\n", 1)[0].strip()):
            raise PauseFileError("%s exists and is not a pause file (its first line is not a date)" % path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(today + "\n" + (warning or "LinkedIn showed a warning").strip() + "\n")
    os.replace(tmp, path)
    return True


def main(argv):
    path_override = None
    if argv[:1] == ["--file"] and len(argv) >= 2:
        path_override, argv = argv[1], argv[2:]
    path = pause_path(path_override)
    if argv[:1] == ["status"]:
        found = read(path)
        print(f"paused {found[0]}: {found[1]}" if found else "clear")
        return 0
    if argv[:1] == ["write"] and len(argv) >= 2:
        try:
            print(("written " if write(path, " ".join(argv[1:])) else "already paused today ") + path)
        except PauseFileError as e:
            print("refused: %s" % e, file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["path"]:
        print(path)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
