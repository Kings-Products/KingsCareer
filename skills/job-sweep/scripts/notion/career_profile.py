"""Where the candidate's profile is, and the Notion ids and names it holds: the only link between these scripts
and a workspace. The profile's `notion.json` (next to its index) says which databases are its own and, when they
differ from the plugin's Notion template, what their properties and options are called:

    {"data_sources": {"opportunities": "<data source id>", "sources": "<data source id>"},
     "names": {...}}                      # optional, see notion_schema.py
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# The scripts one folder up (link_keys, target_rule, known_links) are imported by name from here.
for folder in (os.path.dirname(HERE), os.path.join(HERE, "..", "..", "..", "..", "lib")):
    if os.path.isdir(folder) and folder not in sys.path:
        sys.path.append(folder)
from career_profile_path import profile_dir  # noqa: E402  the plugin's shared resolver (lib/)


def is_set(value):
    """An id or path that holds something: not empty and not a `<placeholder>` left from the template."""
    value = value.strip() if isinstance(value, str) else ""
    return bool(value) and not re.fullmatch(r"<.*>", value)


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


_SCHEMAS = {}


def schema(db):
    """The names, types, options and texts of one database: the template's, with the profile's overrides. One
    object per profile and database, so a type learned from the live database (`adapt`) holds for the whole run."""
    from notion_schema import Db
    names = notion_config().get("names")
    key = (db, profile_dir(), json.dumps(names, sort_keys=True))
    if key not in _SCHEMAS:
        _SCHEMAS[key] = Db(db, names)
    return _SCHEMAS[key]
