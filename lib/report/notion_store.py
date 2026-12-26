"""The run report as a page of the profile's Notion reports database (`notion.json` → `data_sources.reports`),
with the same interface as MarkdownStore. Property and status names are notion_schema's."""
import datetime
import json
import os
import sys

from career_profile import data_source, schema
from markdown_store import write_atomic
from notion_api import api
from notion_blocks import blocks, heading, paragraph, rich, table
from notion_schema import REQUIRED

FIELDS = ("phase", "phases", "ended", "minutes", "summary", "tokens", "cost", "opportunities")
COLOR = "blue_background"


class NotionStore:
    def __init__(self, config):
        self.config = config
        self.names = schema("reports")
        self.pages, self.tables = {}, {}
        self.incomplete = False  # something of the report was refused

    def _page(self, ref):
        """The page as it is now; its property types are learned from it."""
        page = self.pages[ref] = api(f"/v1/pages/{ref}")
        self.names.adapt(page.get("properties"))
        return page

    def location(self, ref):
        return (self.pages.get(ref) or self._page(ref)).get("url") or ref

    def open(self, job, title, phases, started):
        source = data_source("reports")
        live = api(f"/v1/data_sources/{source}").get("properties") or {}
        self.names.adapt(live)
        missing = [self.names.name(k) for k in ("title",) + REQUIRED["reports"] if self.names.name(k) not in live]
        if missing:
            raise RuntimeError(f"the reports database has no property {', '.join(missing)} (run notion_check.py)")
        fields = {"title": title, "job": job, "status": self.names.option("status", "in-progress"),
                  "started": _minutes(started)}
        if phases:
            fields.update(phase=0, phases=len(phases))
        properties = {}
        for key, value in fields.items():
            properties.update(self.names.payload(key, value))
        properties = {name: value for name, value in properties.items() if name in live}
        body = {"parent": {"type": "data_source_id", "data_source_id": source}, "properties": properties}
        if phases:
            t = self.config.t
            body["children"] = [heading(t("phases"), 2, COLOR)] + table(
                [[t("phase"), t("situation")]] + [[f"{i}. {name}", "—"] for i, name in enumerate(phases, 1)])
        return api("/v1/pages", "POST", body)["id"]

    def read(self, ref):
        props = self._page(ref)["properties"]
        get = self.names.get
        return {"job": get(props, "job"),
                "status": self.names.option_key("status", get(props, "status")),
                "phase": get(props, "phase", required=False) or 0,
                "started": get(props, "started", required=False)}

    def _row_blocks(self, ref):
        """The rows of the first table of the page, its header excluded."""
        tables = [b for b in _children(ref) if b["type"] == "table"]
        return _children(tables[0]["id"])[1:] if tables else []

    def rows(self, ref):
        self.tables[ref] = self._row_blocks(ref)
        return ["".join(t.get("plain_text", "") for t in row["table_row"]["cells"][1]) for row in self.tables[ref]]

    def set_row(self, ref, number, text, still=None):
        """`still(page)`, asked right before the write, can call it off."""
        found = self.tables.get(ref) or self.tables.setdefault(ref, self._row_blocks(ref))
        if number <= len(found) and (not still or still(self.read(ref))):
            row = found[number - 1]
            api(f"/v1/blocks/{row['id']}", "PATCH",
                {"table_row": {"cells": [row["table_row"]["cells"][0], rich(text)]}})

    def set_fields(self, ref, status=None, metrics=None, still=None, **fields):
        """Everything else first, the status last: an automation on it then fires on a complete page."""
        if still and not still(self.read(ref)):
            return
        live = (self.pages.get(ref) or self._page(ref)).get("properties") or {}
        properties = {}
        for key in FIELDS:
            if key not in fields:
                continue
            value = fields[key]
            if value is None and self.names.name(key):  # a resumed run has not ended
                properties[self.names.name(key)] = {self.names.kind(key): None}
                continue
            if key == "ended":
                value = _minutes(value)
            elif key == "opportunities":
                value = value[:100]
            properties.update(self.names.payload(key, value, clear=key == "summary"))
        # Only what the profile maps and the database has: one unknown name would reject the whole update.
        for metric, value in (metrics or {}).items():
            name = self.names.metrics.get(metric)
            if (live.get(name) or {}).get("type") == "number" and isinstance(value, (int, float)):
                properties[name] = {"number": value}
        # A column the database does not have, or one refused value, never keeps a report from closing.
        properties = {name: value for name, value in properties.items() if name in live}
        if properties:
            try:
                api(f"/v1/pages/{ref}", "PATCH", {"properties": properties})
            except RuntimeError:
                if not status:
                    raise
                # One refused value takes the whole call with it: each goes alone, so the others still land.
                for name, value in properties.items():
                    try:
                        api(f"/v1/pages/{ref}", "PATCH", {"properties": {name: value}})
                    except RuntimeError as refused:
                        self.incomplete = True
                        print(f"report fields not written: {name}: {refused}", file=sys.stderr)
        if status:
            api(f"/v1/pages/{ref}", "PATCH",
                {"properties": self.names.payload("status", self.names.option("status", status))})

    def ask(self):
        return self.config.t("ask-notion", status=self.names.option("status", "continue"))

    def write_body(self, ref, markdown, waiting, how="", answer="", choice=False):
        """Returns the waiting items with their blocks."""
        children = []
        if waiting:
            children = [heading(self.config.t("waiting"), 2, COLOR)] + ([paragraph(how)] if how else [])
        first = len(children)
        for item in waiting:
            children.append(_option(item) if choice else _todo(item, answer))
        children += blocks(markdown, heading_color=COLOR)
        # The blocks of an earlier finish go first, so a report closed twice has one body.
        path = os.path.join(self.config.state, f"{ref}.body.json")
        for block in _read(path):
            try:
                api(f"/v1/blocks/{block}", "DELETE")
            except RuntimeError:
                pass  # deleted by hand meanwhile
        ids = []
        write_atomic(path, "[]")
        for i in range(0, len(children), 100):
            done = api(f"/v1/blocks/{ref}/children", "PATCH", {"children": children[i:i + 100]})
            ids += [b["id"] for b in done.get("results", [])]
            write_atomic(path, json.dumps(ids))
        items = []
        for item, block in zip(waiting, ids[first:]):
            # What was written inside the item apart from its last line, where the answer goes.
            own = [b["id"] for b in _children(block)][:-1] if answer and not choice else []
            # The item's line as Notion reads it back: its markdown is gone.
            line = _plain(children[first + len(items)])
            items.append(dict(item, block=block, own=own, line=line))
        return items

    def answers(self, ref, items):
        """Per item, (ticked, what the user wrote in it), or None when it was deleted."""
        out = []
        for item in items:
            try:
                block = api(f"/v1/blocks/{item['block']}")
            except RuntimeError as error:
                if "Could not find" not in str(error):
                    raise  # no network is not a deleted item
                block = {"archived": True}
            if block.get("archived") or block.get("in_trash"):
                out.append(None)
                continue
            note = [_plain(block).replace(item.get("line", ""), "") if "value" not in item else ""]
            if block.get("has_children"):
                note += [_plain(b).strip().removeprefix(self.config.t("answer"))
                         for b in _children(block["id"]) if b["id"] not in item.get("own", [])]
            out.append((block["to_do"]["checked"], "\n".join(x.strip() for x in note if x.strip())))
        return out

    def _query(self, key, option):
        """Every report with this status, oldest first."""
        source = data_source("reports")
        self.names.adapt(api(f"/v1/data_sources/{source}").get("properties"))
        status, started = self.names.name(key), self.names.name("started")
        body = {"page_size": 100, "sorts": [{"property": started, "direction": "ascending"}],
                "filter": {"property": status, self.names.kind(key): {"equals": self.names.option(key, option)}}}
        while True:
            found = api(f"/v1/data_sources/{source}/query", "POST", body)
            yield from found.get("results", [])
            if not found.get("has_more"):
                return
            body = dict(body, start_cursor=found["next_cursor"])

    def to_continue(self):
        return [page["id"] for page in self._query("status", "continue")]

    def done_days(self):
        """{job: {day: done reports started that day}}."""
        out = {}
        for page in self._query("status", "done"):
            job = self.names.get(page["properties"], "job")
            day = (self.names.get(page["properties"], "started", required=False) or "")[:10]
            days = out.setdefault(job, {})
            days[day] = days.get(day, 0) + 1
        return out


def _plain(block):
    """The text of a block, read from Notion or about to be sent to it."""
    return "".join(t["plain_text"] if "plain_text" in t else t["text"]["content"]
                   for t in block.get(block.get("type"), {}).get("rich_text", []))


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _children(block):
    return api(f"/v1/blocks/{block}/children?page_size=100").get("results", [])


def _minutes(value):
    return datetime.datetime.fromisoformat(value).isoformat(timespec="minutes")


def _todo(item, answer):
    url = item.get("url", "")
    title = {"type": "text", "annotations": {"bold": True},
             "text": {"content": item.get("title", ""), "link": {"url": url} if url.startswith("http") else None}}
    made = {"checked": bool(item.get("checked")), "rich_text": [title] + rich(": " + item.get("need", ""))}
    details = blocks(item.get("details") or "", nest=False)[:99 if answer else 100]
    if answer:
        details.append(paragraph(f"{answer} {item.get('answer', '')}".rstrip()))
    if details:
        made["children"] = details
    return {"type": "to_do", "to_do": made}


def _option(item):
    return {"type": "to_do", "to_do": {"checked": bool(item.get("checked")), "rich_text": rich(item.get("title", ""))}}
