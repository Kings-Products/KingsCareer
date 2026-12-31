#!/usr/bin/env python3
"""Job sources kept in a Notion database made from the plugin's template (the id from the profile's notion.json), mirrored to a local markdown page for the sweep.

The database holds one page per source; property and option names are the template's, or `notion.json` → `names`: properties for what is
filtered at a glance, the page body for how to search it. Reading through the Notion CLI keeps
the sweep off the Notion MCP: one query for every row, plus one body fetch per page that
changed since the last pull (bodies are cached by last_edited_time).

  pull   Write the mirror (default: ../sources.md, the page job-sweep reads).
         Each page's "Script" section (a heading "Script" followed by a code block) is saved under
         scripts/ instead of going into the mirror, with scripts/index.json listing the active ones.
  run    Run every active source that has a script, with no model involved, through the plugin's
         runner (RUNNER; its header documents the results): one entry per source with "total" and
         "jobs" after the terms and the date filter, or "error", "suspect" or "skipped". It keeps each
         source's last good total in script-health.json and leaves the broken ones in repair/, for the
         source-repair job. --only ID… runs just those; --accept makes what they answer the new normal
         (an answer of 0 also needs --proof "<what the site shows>").
  script-set PAGE FILE
         Write FILE as the source page's Script section (replacing the one there) and tick "Script".
  script-clear PAGE
         Remove the page's Script section and untick "Script" (the source goes back to the agents).
  push   Update rows after a sweep or a source check, from a JSON list (--dry-run: print what would change):
         [{"id": "<page id>", "last_run": "YYYY-MM-DD", "status": "active", "access": "api",
           "how": "<how to read it>", "notes": "...", "url": "...", "type": "board", "region": ["Brazil"],
           "activation": "on", "category": "Gupy", "script": "<file>"}]
         Values are the neutral names of the source skills (sources-command.md) or the database's own option
         names; `python3 notion_schema.py` lists them. Every key but "id" is optional; "id" may be replaced by
         "name" (the source's title). An entry with "create": true and a "name" no row has creates the source
         (activation defaults to on, status to active, frequency to daily). "category" is how the sweep batches
         sources read the same way: the ATS or feed for an API source (Gupy, Greenhouse…), "HTML" for a page.
         "reason" (a list) is required with "activation": "off": why the source is off, so a source switched
         off for one search can be switched back on for another.
         Only the properties that differ from the row are sent (a row already up to date costs no request), a
         few at a time; a failed row is tried again with a pause, the rest go on, and the failures are listed at
         the end (exit 1). Running the same file again sends only what is still missing.
         "result" is the lead's file of the source queue: "recorded" (and "script", when the entry has one) turn
         true in it as soon as the row is written, so a report counts the sources one by one.
         --progress FILE keeps {"done", "total"} there while the push runs, for any other report.

A script is one of two things. One-line forms that run the plugin's own code, merged when there are several:
`ats_list <board URL or method text>` (the shared ATS reader), `linkedin_jobs [location=…] [mode=…]` and
`aggregator <slug>` (a job site the plugin ships a script for). Anything else is a
Python program, run with `python3 -I` in a scratch folder, that prints every open job of the source as
{"total": <jobs on the board>, "jobs": [{"title", "link", "location", "remote", "date"}]}; the runner
filters the terms and the date, the same way for every source.

Usage: sources.py pull [--out FILE] | run --out DIR --terms T [--since DATE] [--only ID …] [--accept [--proof TEXT]]
         [--board-terms T] [--no-playwright] [--detach]
       | script-set PAGE FILE | script-clear PAGE | push FILE [--dry-run] [--progress FILE]
"""
import argparse
import collections
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from career_profile import data_source, profile_dir, schema  # noqa: E402

RUNNER = os.path.join(HERE, "..", "sources_run.py")
# Paths that follow the profile folder are worked out when used, so importing this module needs no profile.
PROFILE_PATHS = {"sources": "sources", "cache": "sources/.cache", "scripts": "sources/scripts",
                 "health": "sources/script-health.json", "repair": "sources/repair", "out": "sources.md"}


def path_of(name):
    return os.path.join(profile_dir(), PROFILE_PATHS[name])


def script_section():
    heading = re.escape(schema("sources").text("script"))
    return re.compile(rf"^#+\s*{heading}\s*\n+```[\w+-]*\n(.*?)\n```\s*", re.S | re.M)



# Bodies fetched side by side on a pull; Notion allows ~3 requests/s on average, so a refused fetch waits and retries.
PULL_WORKERS = 8
# Order of the sections in the mirror; a status not listed here goes last.
STATUS_ORDER = ["active", "needs login", "down", "record only", "off"]


def ntn(args, body=None):
    # ntn waits on stdin when nothing is piped, so always give it something.
    out = subprocess.run(["ntn", *args], input=json.dumps(body) if body is not None else "",
                         capture_output=True, text=True, check=True).stdout
    return out


def api(path, method="GET", body=None):
    args = ["api", path] + (["-X", method] if method != "GET" else [])
    return json.loads(ntn(args, body))


def rows():
    out, cursor = [], None
    while True:
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        page = api(f"v1/data_sources/{data_source('sources')}/query", "POST", body)
        out += page["results"]
        if not page.get("has_more"):
            return out
        cursor = page["next_cursor"]


def edited_just_now(page):
    """last_edited_time only has minutes: a body read in the minute of its last edit may still change with no trace,
    so it isn't cached."""
    try:
        edited = datetime.datetime.fromisoformat(page["last_edited_time"].replace("Z", "+00:00"))
    except ValueError:
        return False
    return (datetime.datetime.now(datetime.timezone.utc) - edited).total_seconds() < 120


def body_of(page):
    """Page body without the front matter, from cache when the page hasn't changed."""
    os.makedirs(path_of("cache"), exist_ok=True)
    path = os.path.join(path_of("cache"), page["id"] + ".json")
    if os.path.exists(path):
        with open(path) as f:
            cached = json.load(f)
        if cached["edited"] == page["last_edited_time"]:
            return cached["body"]
    for attempt in range(4):
        try:
            md = ntn(["pages", "get", page["id"]])
            break
        except subprocess.CalledProcessError:
            # Rate limited or a hiccup: wait and try again, longer each time.
            if attempt == 3:
                raise
            time.sleep(2 ** attempt * 3)
    if md.startswith("---"):
        md = md.split("\n---\n", 1)[1] if "\n---\n" in md else ""
    body = md.strip()
    if edited_just_now(page):
        return body
    with open(path, "w") as f:
        json.dump({"edited": page["last_edited_time"], "body": body}, f)
    return body


def keep_cached_body(page, edited_before):
    """A property update changes last_edited_time but not the body: move the cached body to the new time,
    so the next pull doesn't fetch ~1,300 unchanged bodies again after a sweep's push. Only when the cache
    was current before the update — a body edited since (a script set) must still be fetched."""
    path = os.path.join(path_of("cache"), page.get("id", "") + ".json")
    if page.get("last_edited_time") and os.path.exists(path):
        cached = json.load(open(path))
        if cached["edited"] == edited_before:
            cached["edited"] = page["last_edited_time"]
            json.dump(cached, open(path, "w"))


def forget_body(page_id):
    """Drops the page's cached body after its script changed: last_edited_time only has minutes, so an edit in the
    same minute as the cached read looks like no edit. The id may come with or without dashes."""
    bare = page_id.replace("-", "")
    dashed = "-".join((bare[:8], bare[8:12], bare[12:16], bare[16:20], bare[20:]))
    for name in {page_id, bare, dashed}:
        try:
            os.remove(os.path.join(path_of("cache"), name + ".json"))
        except FileNotFoundError:
            pass


def row_of(page, names, body=""):
    """One source as a dict by canonical key, with the page's id and body."""
    p = page["properties"]
    row = {"id": page["id"], "body": body}
    for key in ("name", "url", "activation", "status", "type", "access", "region", "frequency", "last_run",
                "how", "notes"):
        row[key] = names.get(p, key)
    row["region"] = ", ".join(row["region"])
    row["category"] = names.get(p, "category", required=False)
    return row


def pull(out_path):
    names = schema("sources")
    source = data_source("sources")
    db = api(f"v1/databases/{api(f'v1/data_sources/{source}')['parent']['database_id']}")
    # A title inside the description would end the Search section for whoever reads the mirror: it goes two levels down.
    intro = re.sub(r"^(#+) ", lambda m: "#" * (len(m.group(1)) + 2) + " ",
                   "".join(t["plain_text"] for t in db.get("description", [])), flags=re.M)
    pages = rows()
    with concurrent.futures.ThreadPoolExecutor(PULL_WORKERS) as pool:
        bodies = list(pool.map(body_of, pages))
    section = script_section()
    items = []
    for p, body in zip(pages, bodies):
        found = section.search(body)
        row = row_of(p, names, section.sub("", body).strip())
        row["script"] = found.group(1) if found else ""
        items.append(row)
    save_scripts(items)

    def opt(group, value):
        return names.option(group, value)

    order = [opt("status", s) for s in STATUS_ORDER]
    rank = {s: i for i, s in enumerate(order)}
    items.sort(key=lambda r: (rank.get(r["status"], len(rank)), r["type"], r["name"].lower()))

    today = datetime.date.today().isoformat()
    lines = [
        f"# {names.text('title')}",
        "",
        names.text("mirror_note").format(
            date=today, activation=names.label("activation"), on=opt("activation", "on"),
            frequency=names.label("frequency"), last_run=names.label("last_run"), status=names.label("status"),
            notes=names.label("notes")),
        "",
        f"## {names.text('search')}",
        "",
        intro,
        "",
    ]
    columns = [k for k in ("name", "activation", "type", "access", "category", "region", "frequency", "last_run",
                           "how", "notes", "script") if names.name(k)]
    heads = [names.name(k) for k in columns] + ["id"]
    for status in order + sorted({r["status"] for r in items} - set(order)):
        group = [r for r in items if r["status"] == status]
        if not group:
            continue
        lines += [f"## {status or names.text('no_status')}", "",
                  "| " + " | ".join(heads) + " |",
                  "|" + "---|" * len(heads)]
        for r in group:
            cell = dict(r, name=f"[{r['name']}]({r['url']})" if r["url"] else r["name"],
                        script=names.text("script_yes") if r["script"] else "")
            cells = [cell[k] for k in columns] + [r["id"]]
            lines.append("| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |")
        lines.append("")

    lines += [f"## {names.text('details')}", ""]
    for r in items:
        if r["body"] and r["status"] != opt("status", "off"):
            # Page bodies use "##" headings; push them under the source's own heading.
            body = re.sub(r"^(#+) ", lambda m: "#" * (len(m.group(1)) + 2) + " ", r["body"], flags=re.M)
            lines += [f"### {r['name']}", "", body, ""]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"{out_path}: {len(items)} sources")
    scripted = [opt("access", a) for a in SCRIPTED_ACCESS]
    bare = [r["name"] for r in items if r["activation"] == opt("activation", "on")
            and r["status"] == opt("status", "active") and r["access"] in scripted and not r["script"]
            and r["category"] != opt("category", "script")
            # The ATS-search rows are web-search discovery read by an agent, not one list to script.
            and not r["name"].startswith(names.text("ats_search_prefix"))]
    if bare:
        print(f"WARNING: {len(bare)} active API/page sources without a script (read by agents until they get one): "
              + ", ".join(bare))


def save_scripts(items):
    """One file per source script, plus the index of the active ones that `run` reads."""
    names = schema("sources")
    scripts = path_of("scripts")
    os.makedirs(scripts, exist_ok=True)
    for name in os.listdir(scripts):
        os.remove(os.path.join(scripts, name))
    index = []
    for r in items:
        if not r["script"]:
            continue
        with open(os.path.join(scripts, r["id"] + ".txt"), "w", encoding="utf-8") as f:
            f.write(r["script"] + "\n")
        if r["activation"] == names.option("activation", "on") and r["status"] == names.option("status", "active"):
            index.append({"id": r["id"], "name": r["name"], "url": r["url"], "access": r["access"],
                          "category": r["category"], "type": r["type"]})
    with open(os.path.join(scripts, "index.json"), "w") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)


def run(opts):
    """The plugin's runner over the scripts `pull` saved, with this profile's health file and repair queue."""
    args = [sys.executable, RUNNER, "run", "--scripts", path_of("scripts"), "--out", opts.out, "--terms", opts.terms,
            "--workers", str(opts.workers), "--health", path_of("health"), "--repair", path_of("repair")]
    if opts.since:
        args += ["--since", opts.since]
    if opts.board_terms:
        args += ["--board-terms", opts.board_terms]
    for flag in ("no_playwright", "accept", "detach"):
        if getattr(opts, flag):
            args.append("--" + flag.replace("_", "-"))
    if opts.proof:
        args += ["--proof", opts.proof]
    if opts.only:
        args += ["--only", *opts.only]
    sys.exit(subprocess.run(args).returncode)


def drop_script(page_id):
    """Deletes the page's Script section (heading + code block), when there is one."""
    heading = schema("sources").text("script")
    blocks = api(f"v1/blocks/{page_id}/children?page_size=100")["results"]
    for i, b in enumerate(blocks):
        if b["type"].startswith("heading_") and \
                "".join(t["plain_text"] for t in b[b["type"]]["rich_text"]).strip() == heading:
            api(f"v1/blocks/{b['id']}", "DELETE")
            if i + 1 < len(blocks) and blocks[i + 1]["type"] == "code":
                api(f"v1/blocks/{blocks[i + 1]['id']}", "DELETE")
            break


def script_clear(page_id):
    try:
        drop_script(page_id)
        api(f"v1/pages/{page_id}", "PATCH", {"properties": schema("sources").payload("script", False)})
    finally:
        forget_body(page_id)
    print(f"script removed from {page_id}")


def script_set(page_id, file):
    """Replaces the page's Script section with FILE, and ticks "Script"."""
    names = schema("sources")
    code = open(file, encoding="utf-8").read().strip()
    lines = [line.split()[0] for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]
    shell = all(word in ("ats_list", "linkedin_jobs", "aggregator") for word in lines)
    # A rich_text item holds at most 2000 characters
    chunks = [{"type": "text", "text": {"content": code[i:i + 2000]}} for i in range(0, len(code), 2000)]
    try:
        drop_script(page_id)
        api(f"v1/blocks/{page_id}/children", "PATCH", {"children": [
            {"type": "heading_2",
             "heading_2": {"rich_text": [{"type": "text", "text": {"content": names.text("script")}}]}},
            {"type": "code", "code": {"language": "shell" if shell else "python", "rich_text": chunks}}]})
        api(f"v1/pages/{page_id}", "PATCH", {"properties": names.payload("script", True)})
    finally:
        forget_body(page_id)
    print(f"script set on {page_id}")


def localize(u):
    """The entry with every neutral value turned into the database's option name; a value that is not a
    neutral one (the database's own option name, an ATS) passes through."""
    names = schema("sources")
    u = dict(u)
    for key in ("activation", "access", "status", "category", "type", "reason", "region"):
        value = u.get(key)
        if isinstance(value, list):
            u[key] = [names.option(key, v) for v in value]
        elif isinstance(value, str):
            u[key] = names.option(key, value)
    return u


def fields(u):
    """The Notion properties for the optional keys of one push entry."""
    names = schema("sources")
    props = {}
    if u.get("url"):
        props.update(names.payload("url", u["url"]))
    if u.get("type"):
        props.update(names.payload("type", u["type"]))
    if u.get("region"):
        # A bare string would be iterated letter by letter.
        props.update(names.payload("region", [u["region"]] if isinstance(u["region"], str) else u["region"]))
    if u.get("how"):
        props.update(names.payload("how", u["how"]))
    if "access" in u:
        props.update(names.payload("access", u["access"]))
    if u.get("category"):
        props.update(names.payload("category", u["category"]))
    if "notes" in u:
        # An empty note clears the field.
        props.update(names.payload("notes", u["notes"] or "", clear=True))
    if u.get("reason"):
        props.update(names.payload("reason", [u["reason"]] if isinstance(u["reason"], str) else u["reason"]))
    return props


SCRIPTED_ACCESS = ("api", "page")


def needs_script(u, page_id, current):
    """An entry that would leave a source on through an API or a page without a script."""
    names = schema("sources")
    scripted = [names.option("access", a) for a in SCRIPTED_ACCESS]
    on_name, off_name = names.option("activation", "on"), names.option("activation", "off")
    if u.get("script") or u.get("activation") == off_name:
        return False
    access = u.get("access")
    if page_id is None:
        return u.get("create") and (access or "") in scripted
    if access not in scripted and u.get("activation") != on_name:
        return False
    p = current[page_id]["properties"] if page_id in current else api(f"v1/pages/{page_id}")["properties"]
    on = (u.get("activation") or names.get(p, "activation")) == on_name
    return on and (access or names.get(p, "access")) in scripted and not names.get(p, "script")


def plain(prop):
    """A property as a comparable value, whether it came from a query (with "type") or is about to be sent."""
    kind = prop.get("type") or next(iter(prop))
    value = prop.get(kind)
    if kind in ("title", "rich_text"):
        return "".join(t.get("plain_text") or t.get("text", {}).get("content", "") for t in value)
    if kind in ("select", "status"):
        return (value or {}).get("name", "")
    if kind == "multi_select":
        return sorted(o["name"] for o in value)
    if kind == "date":
        return (value or {}).get("start", "")
    return value


def changed(props, page):
    """Only the properties whose value differs from the row as the query returned it."""
    have = page["properties"] if page else {}
    return {k: v for k, v in props.items() if k not in have or plain(v) != plain(have[k])}


# Property updates sent side by side, each request start spaced to stay under Notion's ~3 requests/s.
PUSH_WORKERS = 4
PUSH_INTERVAL = 0.34
PUSH_TRIES = 3
_pace = threading.Lock()
_last = [0.0]


def paced_api(*args):
    with _pace:
        wait = _last[0] + PUSH_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
    return api(*args)


def patch(job):
    """One row's update with retries; returns None, or the error of its last try."""
    label, page_id, props, edited_before = job
    for attempt in range(PUSH_TRIES):
        try:
            page = paced_api(f"v1/pages/{page_id}", "PATCH", {"properties": props})
            keep_cached_body(page, edited_before)
            print(f"updated {label}: {', '.join(props)}", flush=True)
            return None
        except (subprocess.CalledProcessError, ValueError) as error:
            if attempt == PUSH_TRIES - 1:
                detail = getattr(error, "stderr", "") or str(error)
                return f"{label} ({page_id}): {detail.strip()[:200]}"
            time.sleep(3 * 3 ** attempt)


def write_json(path, value):
    """A reader of the file never sees it half written."""
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


class Progress:
    """How far a push is, for whoever shows it: the entries done in a file, and each lead marked in its own."""

    def __init__(self, path, updates):
        self.path, self.done, self.total = path and os.path.expanduser(path), 0, len(updates)
        self.lock, self.wrote = threading.Lock(), None
        # A company with two boards may be two entries of one lead: it is marked when the last one is written.
        self.left = collections.Counter(u["result"] for u in updates if u.get("result"))
        self.scripted = {u["result"] for u in updates if u.get("result") and u.get("script")}
        self.save()

    def save(self):
        if not self.path:
            return
        try:
            write_json(self.path, {"done": self.done, "total": self.total})
            self.wrote = time.monotonic()
        except OSError as error:
            # Showing the progress never stops the recording.
            print(f"progress not shown: {error}", file=sys.stderr)
            self.path = None

    def step(self, entry, written=False):
        """One entry ended; `written` when its row, and its script when it has one, are in the database."""
        with self.lock:
            lead = entry.get("result")
            if written and lead:
                self.left[lead] -= 1
                if not self.left[lead]:
                    mark_result(lead, lead in self.scripted)
            self.done += 1
            if self.done == self.total or self.path and time.monotonic() - self.wrote >= 1:
                self.save()


def mark_result(path, scripted):
    path = os.path.expanduser(path)
    try:
        with open(path, encoding="utf-8") as f:
            lead = json.load(f)
        lead["recorded"] = True
        if scripted:
            lead["script"] = True
        write_json(path, lead)
    except (OSError, ValueError, TypeError) as error:
        # The row is in the database: a lead file that can't be marked never stops the rest.
        print(f"not marked: {path}: {error}", file=sys.stderr)


def push(file, dry=False, progress=None):
    names = schema("sources")
    updates = json.load(open(file))
    track = Progress(None if dry else progress, updates)
    by_name = None
    current = {p["id"]: p for p in rows()}
    # An empty database has no row to learn the column types from: its schema says them.
    live = next(iter(current.values())) if current else api(f"v1/data_sources/{data_source('sources')}")
    names.adapt(live.get("properties"))
    edited = {k: p["last_edited_time"] for k, p in current.items()}
    jobs, unchanged = [], 0
    for u in map(localize, updates):
        if needs_script(u, u.get("id"), current):
            print(f"skip: {u.get('name') or u.get('id')} would be on through {u.get('access') or 'its access'} "
                  "without a script: give \"script\": <file>, or record it off with a reason", file=sys.stderr)
            track.step(u)
            continue
        if u.get("activation") == names.option("activation", "off") and not u.get("reason"):
            print(f"skip: {u.get('name') or u.get('id')} is switched off without a reason", file=sys.stderr)
            track.step(u)
            continue
        page_id = u.get("id")
        if not page_id and u.get("create"):
            if by_name is None:
                by_name = {names.get(p["properties"], "name").lower(): p["id"] for p in current.values()}
            if u["name"].lower() not in by_name:
                props = {**names.payload("name", u["name"]),
                         **names.payload("activation", u.get("activation", names.option("activation", "on"))),
                         **names.payload("status", u.get("status", names.option("status", "active"))),
                         **names.payload("frequency", names.option("frequency", "daily")), **fields(u)}
                if dry:
                    print(f"would create {u['name']}")
                    continue
                page = api("v1/pages", "POST", {"parent": {"type": "data_source_id", "data_source_id": data_source("sources")},
                                                 "properties": props})
                if not page.get("id"):
                    raise SystemExit(f"Notion did not create {u['name']}: {page.get('message') or page}")
                print(f"created {u['name']}: {page['id']}", flush=True)
                if u.get("script"):
                    script_set(page["id"], u["script"])
                track.step(u, written=True)
                continue
        if not page_id:
            if by_name is None:
                by_name = {names.get(p["properties"], "name").lower(): p["id"] for p in current.values()}
            page_id = by_name.get(u["name"].lower())
            if not page_id:
                print(f"skip: no source named {u['name']!r}", file=sys.stderr)
                track.step(u)
                continue
        props = fields(u)
        if "activation" in u:
            props.update(names.payload("activation", u["activation"]))
        if "last_run" in u:
            props.update(names.payload("last_run", u["last_run"]))
        if "status" in u:
            props.update(names.payload("status", u["status"]))
        props = changed(props, current.get(page_id))
        label = u.get("name") or page_id
        if u.get("script"):
            # The script's body write changes the page, so its properties go with it, in this pass.
            if dry:
                print(f"would set the script of {label}" + (f" and {', '.join(props)}" if props else ""))
                continue
            if props:
                api(f"v1/pages/{page_id}", "PATCH", {"properties": props})
            script_set(page_id, u["script"])
            track.step(u, written=True)
        elif props:
            jobs.append((u, (label, page_id, props, edited.get(page_id))))
        else:
            unchanged += 1
            if not dry:
                track.step(u, written=True)
    if dry:
        for _, (label, _, props, _) in jobs:
            print(f"would update {label}: {', '.join(props)}")
        print(f"{len(jobs)} rows to update, {unchanged} already up to date (dry run)")
        return

    def update(job):
        entry, row = job
        failure = patch(row)
        track.step(entry, written=not failure)
        return failure

    with concurrent.futures.ThreadPoolExecutor(PUSH_WORKERS) as pool:
        failures = [f for f in pool.map(update, jobs) if f]
    print(f"{len(jobs) - len(failures)} rows updated, {unchanged} already up to date, {len(failures)} failed")
    for failure in failures:
        print(f"FAILED {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)


def main():
    args = argparse.ArgumentParser()
    sub = args.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull")
    p.add_argument("--out", default=None)
    q = sub.add_parser("push")
    q.add_argument("file")
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--progress", help="a file that holds {\"done\", \"total\"} while the push runs")
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--terms", required=True)
    r.add_argument("--board-terms", default="", help="what a Workday board is searched by (default: the first of --terms)")
    r.add_argument("--since")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--only", nargs="*")
    r.add_argument("--accept", action="store_true")
    r.add_argument("--proof", default="")
    r.add_argument("--no-playwright", action="store_true")
    r.add_argument("--detach", action="store_true")
    c = sub.add_parser("script-clear")
    c.add_argument("page")
    s = sub.add_parser("script-set")
    s.add_argument("page")
    s.add_argument("file")
    opts = args.parse_args()
    if opts.cmd == "pull":
        pull(opts.out or path_of("out"))
    elif opts.cmd == "push":
        push(opts.file, opts.dry_run, opts.progress)
    elif opts.cmd == "run":
        run(opts)
    elif opts.cmd == "script-clear":
        script_clear(opts.page)
    else:
        script_set(opts.page, opts.file)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
