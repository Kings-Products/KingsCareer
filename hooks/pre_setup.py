#!/usr/bin/env python3
"""Pre-setup: runs before any skill of this plugin starts (a PreToolUse hook on the Skill tool).

When the profile keeps its texts and its application rules in Notion (`notion.json` → "pages": {"texts": <id>,
"rules": <id>}), copies both pages to `<profile>/.cache/` (texts.md, application-rules.md) so a flow reads one
local file instead of looking each item up; the copies are refreshed when older than the TTL. Without those
pages it does nothing and the flows read the profile's own markdown files, as always.

  pre_setup.py --hook    from the hook: reads the tool call on stdin; never fails, never prints
  pre_setup.py           refresh now          pre_setup.py --clean   remove the copies
  pre_setup.py --path    print the cache folder
"""
import json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "skills", "job-sweep", "scripts", "notion"))
import kings_log  # noqa: E402
from career_profile import profile_dir  # noqa: E402

PREFIX = "kings-career:"
TTL = int(os.environ.get("KINGS_CAREER_PRESETUP_TTL_MIN", "30")) * 60
FILES = {"texts": "texts.md", "rules": "application-rules.md"}


def cache_dir():
    return os.path.join(profile_dir(), ".cache")


def pages():
    try:
        return json.load(open(os.path.join(profile_dir(), "notion.json"), encoding="utf-8")).get("pages") or {}
    except (OSError, ValueError):
        return {}


def fresh():
    stamp = os.path.join(cache_dir(), ".stamp")
    return os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < TTL


def refresh():
    ids = {k: v for k, v in pages().items() if k in FILES and v}
    if not ids:
        return False
    from notion_api import api
    os.makedirs(cache_dir(), exist_ok=True)
    for key, page in ids.items():
        markdown = api(f"v1/pages/{page}/markdown").get("markdown", "")
        if not markdown.strip():
            raise RuntimeError(f"empty Notion page for '{key}'")
        tmp = os.path.join(cache_dir(), FILES[key] + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(markdown)
        os.replace(tmp, os.path.join(cache_dir(), FILES[key]))  # whole or nothing: never a half copy
    open(os.path.join(cache_dir(), ".stamp"), "w").close()
    return True


def main(args):
    if args and args[0] == "--hook":
        try:
            skill = (json.load(sys.stdin).get("tool_input") or {}).get("skill", "")
            if skill.startswith(PREFIX):
                kings_log.log(skill, "skill started")
                if not fresh():
                    with kings_log.run("pre-setup") as r:
                        r.note = "copies refreshed" if refresh() else "no Notion text pages: profile markdown"
        except Exception as error:
            kings_log.log("pre-setup", "failed: %s" % error)
        return
    if args and args[0] == "--path":
        print(cache_dir())
        return
    if args and args[0] == "--clean":
        for name in list(FILES.values()) + [".stamp"]:
            try:
                os.remove(os.path.join(cache_dir(), name))
            except OSError:
                pass
        return
    print(cache_dir() if refresh() else "no Notion text pages in notion.json: the flows read the profile's markdown")


if __name__ == "__main__":
    main(sys.argv[1:])
