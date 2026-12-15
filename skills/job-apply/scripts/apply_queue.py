#!/usr/bin/env python3
"""The application queue as records of the Applications database in Notion: the command contract of `job-sweep` §6
and `job-apply` §2 (`add`, `list`, `count`, `set`). With no Notion, the queue folder covers the same flow in files.

  apply_queue.py add <file.json | - | JSON>  one role or a list ({"title", "link", "channel", "page", "status"}), or the
                                         run file {"roles": [...]}. `page` = the Opportunities page id; `status` =
                                         Queued (default) or To decide. A role whose opportunity already has an
                                         application record is skipped and named on stderr; a role with no `page`
                                         is skipped when an application with its title is still open (a Closed
                                         or Rejected one doesn't block it). A role with no `title` or `link` stops
                                         the command before anything is written. Prints the new record ids
  apply_queue.py list [--status S]       JSON array of {"id", "record_url", "title", "channel", "link", "page", "url"}
                                         for the records in S (Queued, To decide or Blocked; default Queued);
                                         `page` / `url` point to the role's opportunity page
  apply_queue.py count [--status S]      only the number
  apply_queue.py set <id> <status> [--note TEXT]
                                         Queued, To decide, Blocked, Applied, Confirmed, Closed, or `trash` (the
                                         record goes to Notion's trash); --note appends a line to the record

`channel`: `ats` or `ats:<platform>`, `form`, `site`, `email`, `easy-apply`, `dm`. The posting's link is the first
line of the record's body (`Link: <url>`). Property names, options and the link prefix come from `notion_schema.py`
(the template's, or `notion.json` -> `names` -> `applications`); the database id is `notion.json` ->
`data_sources` -> `applications`. Writes go through the `ntn` CLI; Python 3.9+, standard library only.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "job-sweep", "scripts", "notion"))
import career_profile  # noqa: E402
from notion_api import api  # noqa: E402
from notion_blocks import paragraph  # noqa: E402

QUEUE = ("queued", "to-decide", "blocked")
SETTABLE = QUEUE + ("applied", "confirmed", "closed")
OVER = ("closed", "rejected")  # an application in one of these doesn't block a new one with the same title
CHANNELS = {"form": "ats", "site": "site", "email": "email", "easy-apply": "easy-apply", "dm": "dm"}


def db():
    return career_profile.schema("applications")


def canonical(name, allowed):
    """`Queued`, `queued` and `To decide` / `to-decide` as the canonical key; an option name the profile renamed
    goes through the schema's reverse lookup first."""
    table = db()
    key = table.option_key("status", name)
    key = key if key in table.groups["status"] else name.strip().lower().replace(" ", "-")
    if key not in allowed:
        raise SystemExit(f"status '{name}': use one of {', '.join(a.replace('-', ' ') for a in allowed)}")
    return key


def channel_key(raw):
    raw = (raw or "").strip().lower()
    if raw.startswith("ats"):
        return "ats"
    if raw in CHANNELS:
        return CHANNELS[raw]
    raise SystemExit(f"channel '{raw}': use ats, ats:<platform>, form, site, email, easy-apply or dm")


def query(status=None):
    table, out, cursor = db(), [], None
    flt = None
    if status:
        flt = {"property": table.name("status"), table.kind("status"): {"equals": table.option("status", status)}}
    while True:
        body = {"page_size": 100, **({"filter": flt} if flt else {}), **({"start_cursor": cursor} if cursor else {})}
        data = api(f"/v1/data_sources/{career_profile.data_source('applications')}/query", "POST", body)
        out += data["results"]
        if not data.get("has_more"):
            return out
        cursor = data["next_cursor"]


def add(path):
    table = db()
    if path == "-":
        data = json.load(sys.stdin)
    elif path.lstrip().startswith(("{", "[")):
        data = json.loads(path)
    else:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    roles = data if isinstance(data, list) else data.get("roles", [data])
    for number, role in enumerate(roles, 1):
        for field in ("title", "link"):
            if not str(role.get(field) or "").strip():
                raise SystemExit(f"apply_queue.py: role {number} ({role.get('title') or 'no title'}) has no {field}")
    existing = query()
    known_pages = {p.replace("-", "") for page in existing for p in table.get(page["properties"], "opportunity", False)}
    known_titles = {table.get(page["properties"], "title").strip().lower() for page in existing
                    if str(table.option_key("status", table.get(page["properties"], "status", False))).strip().lower() not in OVER}
    for role in roles:
        title, page_id = role["title"].strip(), (role.get("page") or "").replace("-", "")
        status = canonical(role.get("status") or "Queued", ("queued", "to-decide"))
        # With a page, the page alone says whether the role has a record: two roles can share a title.
        if (page_id in known_pages) if page_id else (title.lower() in known_titles):
            print(f"skipped (already has a record): {title}", file=sys.stderr)
            continue
        props = {**table.payload("title", title), **table.payload("status", table.option("status", status)),
                 **table.payload("channel", table.option("channel", channel_key(role.get("channel"))))}
        if page_id:
            props.update(table.payload("opportunity", page_id))
        link = table.text("link_prefix") + role["link"]
        page = api("/v1/pages", "POST", {"parent": {"type": "data_source_id",
                                                    "data_source_id": career_profile.data_source("applications")},
                                         "properties": props, "children": [paragraph(link)]})
        known_pages.add(page_id)
        known_titles.add(title.lower())
        print(page["id"])


def link_of(page_id):
    prefix = db().text("link_prefix")
    for block in api(f"/v1/blocks/{page_id}/children?page_size=5").get("results", []):
        text = "".join(t["plain_text"] for t in (block.get(block["type"]) or {}).get("rich_text", []))
        if text.startswith(prefix):
            return text[len(prefix):].strip()
    return ""


def records(status):
    table, out = db(), []
    for page in query(status):
        props = page["properties"]
        related = table.get(props, "opportunity", False)
        chosen = table.option_key("channel", table.get(props, "channel", False))
        out.append({"id": page["id"], "record_url": page.get("url", ""), "title": table.get(props, "title"),
                    "channel": chosen, "link": link_of(page["id"]), "page": related[0] if related else "",
                    "url": "https://www.notion.so/" + related[0].replace("-", "") if related else ""})
    return out


def set_status(page_id, status, note):
    table = db()
    if status.strip().lower() == "trash":
        api(f"/v1/pages/{page_id}", "PATCH", {"in_trash": True})
    else:
        key = canonical(status, SETTABLE)
        api(f"/v1/pages/{page_id}", "PATCH", {"properties": table.payload("status", table.option("status", key))})
        if note:
            api(f"/v1/blocks/{page_id}/children", "PATCH", {"children": [paragraph(note)]})
    print(page_id)


def option(args, flag, default=None):
    if flag in args:
        i = args.index(flag)
        if i + 1 >= len(args):
            raise SystemExit(f"apply_queue.py: {flag} needs a value (see --help)")
        value = args[i + 1]
        del args[i:i + 2]
        return value
    return default


def main(argv):
    if argv in ([], ["-h"], ["--help"]):
        print(__doc__)
        return 0
    try:
        if len(argv) == 2 and argv[0] == "add":
            add(argv[1])
            return 0
        if argv[0] == "set":
            rest = argv[1:]
            note = option(rest, "--note")
            if len(rest) == 2:
                set_status(rest[0], rest[1], note)
                return 0
        if argv[0] in ("list", "count"):
            rest = argv[1:]
            status = canonical(option(rest, "--status", "Queued"), QUEUE)
            if not rest:
                found = records(status)
                print(len(found) if argv[0] == "count" else json.dumps(found, ensure_ascii=False, indent=1))
                return 0
    except (RuntimeError, ValueError, OSError) as error:
        raise SystemExit(f"apply_queue.py: {error}")
    raise SystemExit(f"apply_queue.py: unknown arguments {' '.join(argv)!r} (see --help)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
