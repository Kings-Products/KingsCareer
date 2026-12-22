"""Where the candidate's profile folder is. One resolver for the hook and for anything that needs the folder.

Order, first match wins:
  1. the CAREER_PROFILE environment variable
  2. a `CAREER_PROFILE: <path>` line (or a `| CAREER_PROFILE | <path> |` table row) in the project (./CLAUDE.md,
     ./.claude/CLAUDE.md, ./AGENTS.md, then ./.claude/AGENTS.md), then in ~/.claude/CLAUDE.md
  3. the default, ~/.kings-ai/career

The value is the profile folder or its index (README.md, or any .md file inside the folder). Relative paths
in such a line are read from that file's folder. Never raises, never prints.
"""
import os
import re

DEFAULT = "~/.kings-ai/career"
_LINE = re.compile(r"^\s*(?:[-*]\s*)?`?CAREER_PROFILE(?:`:|:`|:)\s*(.+?)\s*$")
_ROW = re.compile(r"^\s*\|\s*`?CAREER_PROFILE`?\s*\|\s*(.+?)\s*\|?\s*$")  # a row of a named-paths table


def _clean(value):
    value = value.strip()
    if value.startswith("`") and value.count("`") >= 2:
        value = value.split("`")[1]
    return value.strip().strip("`\"'").strip()


def _line_value(instructions):
    try:
        with open(instructions, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError):
        return None
    for line in lines:
        found = _LINE.match(line) or _ROW.match(line)
        if found:
            value = _clean(found.group(1))
            if value and not value.startswith("<"):  # "<path>/README.md" is an example, not a setting
                return os.path.normpath(os.path.join(os.path.dirname(instructions), os.path.expanduser(value)))
    return None


def _folder(path):
    path = os.path.expanduser(path)
    return os.path.dirname(path) if path.endswith(".md") else path


def profile_value():
    """What the resolver found, or the default: the folder or its index file."""
    value = os.environ.get("CAREER_PROFILE", "").strip()
    if not value:
        project = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        for instructions in (os.path.join(project, "CLAUDE.md"), os.path.join(project, ".claude", "CLAUDE.md"),
                             os.path.join(project, "AGENTS.md"), os.path.join(project, ".claude", "AGENTS.md"),
                             os.path.expanduser("~/.claude/CLAUDE.md")):
            value = _line_value(instructions)
            if value:
                break
    return value or DEFAULT


def profile_dir():
    return _folder(profile_value())


def profile_index():
    """The index file: the one the setting names when it is a .md file, else README.md of the folder."""
    value = os.path.expanduser(profile_value())
    return value if value.endswith(".md") else os.path.join(value, "README.md")
