"""Where the candidate's profile is, and the Notion ids and names it holds: the only link between these scripts
and a workspace. The profile's `notion.json` (next to its index) says which databases are its own and, when they
differ from the plugin's Notion template, what their properties and options are called:

    {"data_sources": {"opportunities": "<data source id>", "sources": "<data source id>"},
     "names": {...}}                      # optional, see notion_schema.py
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# The scripts one folder up (link_keys, target_rule, known_links) are imported by name from here.
for folder in (os.path.dirname(HERE), os.path.join(HERE, "..", "..", "..", "..", "lib")):
    if os.path.isdir(folder) and folder not in sys.path:
        sys.path.append(folder)


def is_set(value):
    """An id or path that holds something: not empty and not a `<placeholder>` left from the template."""
    value = value.strip() if isinstance(value, str) else ""
    return bool(value) and not re.fullmatch(r"<.*>", value)


# BEGIN fallback resolver: delete this block, and the `except ImportError` branch below, once
# lib/career_profile_path.py is in the plugin.
LINE = re.compile(r"^[\s>*+-]*[`*]*CAREER_PROFILE[`*]*\s*:\s*(.+?)\s*$")


def _clean(value):
    code = re.search(r"`([^`]+)`", value)
    return (code.group(1) if code else value).strip().strip("*\"'")


def _from_claude_md(path):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                found = LINE.match(line)
                if found and is_set(_clean(found.group(1))):
                    return _clean(found.group(1))
    except OSError:
        pass
    return None


def _profile_dir_fallback():
    """CAREER_PROFILE (a folder or its README.md), else a `CAREER_PROFILE:` line in the project's CLAUDE.md or
    ~/.claude/CLAUDE.md, else ~/.kings-ai/career."""
    value = os.environ.get("CAREER_PROFILE") if is_set(os.environ.get("CAREER_PROFILE")) else None
    for path in (os.path.join(os.getcwd(), "CLAUDE.md"), os.path.join(os.getcwd(), ".claude", "CLAUDE.md"),
                 os.path.expanduser("~/.claude/CLAUDE.md")):
        value = value or _from_claude_md(path)
    path = os.path.expanduser(os.path.expandvars(value or "~/.kings-ai/career"))
    return os.path.dirname(path) if path.endswith(".md") else path
# END fallback resolver


try:
    from career_profile_path import profile_dir  # the plugin's shared resolver (lib/)
except ImportError:
    profile_dir = _profile_dir_fallback


def notion_config():
    try:
        with open(os.path.join(profile_dir(), "notion.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def data_source_or_none(name):
    value = (notion_config().get("data_sources") or {}).get(name)
    return value.strip() if is_set(value) else None


def data_source(name):
    found = data_source_or_none(name)
    if not found:
        raise SystemExit(f"No Notion data source '{name}' in {os.path.join(profile_dir(), 'notion.json')}: the "
                         "Notion pipeline needs the id of the database made from the plugin's template "
                         "(then run notion_check.py)")
    return found


def schema(db):
    """The names, types, options and texts of one database: the template's, with the profile's overrides."""
    from notion_schema import Db
    return Db(db, notion_config().get("names"))
