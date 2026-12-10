"""Where the candidate's profile is, and the Notion ids it holds — the only link between these scripts and a
workspace. The databases themselves follow the plugin's Notion template (same columns, same options); a
profile only says which ones are its own, in `notion.json` next to its index:

    {"data_sources": {"opportunities": "<data source id>", "sources": "<data source id>"}}
"""
import json, os


def profile_dir():
    """CAREER_PROFILE (the index file or its folder) when set, else the default ~/.kings-ai/career."""
    path = os.path.expanduser(os.environ.get("CAREER_PROFILE") or "~/.kings-ai/career")
    return os.path.dirname(path) if path.endswith(".md") else path


def data_source(name):
    path = os.path.join(profile_dir(), "notion.json")
    try:
        ids = json.load(open(path, encoding="utf-8")).get("data_sources", {})
    except (OSError, ValueError):
        ids = {}
    if not ids.get(name):
        raise SystemExit(f"No Notion data source '{name}' in {path}: the Notion pipeline needs the id of the "
                         "database made from the plugin's template")
    return ids[name]
