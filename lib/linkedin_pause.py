#!/usr/bin/env python3
"""The LinkedIn pause file: one file that tells every later run of the day to leave LinkedIn alone.

  linkedin_pause.py status          prints `paused <date>: <warning>` when the file holds today's date, `clear`
                                    otherwise (no file, an older date, an empty file); the exit code is 0 either way
  linkedin_pause.py write <warning> writes today's date and the warning; a pause already written today is kept
  linkedin_pause.py path            prints the file's path

The file is the profile index's **LinkedIn pause file**, default `<profile>/linkedin-paused.txt`; `--file PATH`
(before the command) or the `LINKEDIN_PAUSE_FILE` variable names another. Its first line is the date
(`YYYY-MM-DD`), the rest the warning LinkedIn showed. A skill, an agent's caller or a scheduled run reads it
**before** it reads or sends anything on LinkedIn; whoever sees the first warning writes it. A date before today
means the pause is over: nothing deletes the file, the date does the work.

Python 3.9+, standard library only.
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from career_profile_path import profile_dir  # noqa: E402

DEFAULT_NAME = "linkedin-paused.txt"


def pause_path(override=None):
    value = override or os.environ.get("LINKEDIN_PAUSE_FILE", "").strip()
    return os.path.expanduser(value) if value else os.path.join(profile_dir(), DEFAULT_NAME)


def read(path, today=None):
    """(date, warning) when the file holds today's date, else None."""
    today = today or datetime.date.today().isoformat()
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    if lines and lines[0].strip() == today:
        return today, " ".join(l.strip() for l in lines[1:] if l.strip())
    return None


def write(path, warning, today=None):
    """Writes today's pause; returns False when one was already written today (the first warning is kept)."""
    today = today or datetime.date.today().isoformat()
    if read(path, today):
        return False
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
        print(("written " if write(path, " ".join(argv[1:])) else "already paused today ") + path)
        return 0
    if argv[:1] == ["path"]:
        print(path)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
