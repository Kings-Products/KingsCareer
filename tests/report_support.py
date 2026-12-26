"""Shared fixtures of the run report tests: the lib on the path, a clock, and a Notion that lives in memory."""
import datetime
import os
import sys

from notion_support import ProfileCase

LIB_REPORT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "report")
if LIB_REPORT not in sys.path:
    sys.path.insert(0, LIB_REPORT)

import report  # noqa: E402

from notion_schema import PROPERTIES  # noqa: E402

REPORTS_ID = "33333333-3333-3333-3333-333333333333"


def _read(block):
    """A block as Notion answers it: every text with its plain form."""
    inner = block[block["type"]]
    if "rich_text" not in inner:
        return block
    texts = [dict(t, plain_text=t["text"]["content"]) for t in inner["rich_text"]]
    return dict(block, **{block["type"]: dict(inner, rich_text=texts)})


class FakeNotion:
    """The calls the Notion store makes. `down` makes every call fail; `log` keeps (method, path, body)."""

    def __init__(self, metrics=()):
        self.types = {name: kind for name, kind in PROPERTIES["reports"].values()}
        self.types.update({name: "number" for name in metrics})
        self.pages, self.children, self.log, self.down, self.count = {}, {}, [], False, 0

    def _id(self):
        self.count += 1
        return f"id{self.count}"

    def _stored(self, properties):
        out = {}
        for name, value in properties.items():
            if name not in self.types:
                raise RuntimeError(f"{name} is not a property that exists")
            kind = self.types[name]
            content = value[kind]
            if kind in ("title", "rich_text"):
                content = [{"plain_text": t["text"]["content"]} for t in content]
            out[name] = {"type": kind, kind: content}
        return out

    def _add(self, parent, blocks):
        added = []
        for block in blocks:
            block = dict(block, id=self._id())
            kind = block["type"]
            inner = block[kind].get("children") if isinstance(block[kind], dict) else None
            if kind == "table_row":
                cells = [[dict(t, plain_text=t["text"]["content"]) for t in c] for c in block[kind]["cells"]]
                block[kind] = {"cells": cells}
            self.children.setdefault(parent, []).append(block)
            added.append(block)
            if inner:
                block["has_children"] = True
                self._add(block["id"], inner)
        return added

    def __call__(self, path, method="GET", body=None):
        if self.down:
            raise RuntimeError("no network")
        self.log.append((method, path, body))
        parts = path.strip("/").split("?")[0].split("/")[1:]
        if parts[0] == "data_sources" and parts[-1] == "query":
            wanted = body.get("filter")
            found = [{"id": page, "properties": properties} for page, properties in self.pages.items()
                     if not wanted or (properties[wanted["property"]]["status"] or {}).get("name")
                     == wanted["status"]["equals"]]
            started = body["sorts"][0]["property"]
            found.sort(key=lambda page: page["properties"][started]["date"]["start"],
                       reverse=body["sorts"][0]["direction"] == "descending")
            at = int(body.get("start_cursor", 0))  # two pages a call, so that the pagination is walked
            return {"results": found[at:at + 2], "has_more": at + 2 < len(found), "next_cursor": str(at + 2)}
        if parts[0] == "data_sources":
            return {"properties": {name: {"type": kind} for name, kind in self.types.items()}}
        if parts[0] == "pages" and method == "POST":
            page = self._id()
            empty = {"title": [], "rich_text": [], "select": None, "status": None, "date": None, "number": None,
                     "relation": []}
            self.pages[page] = {name: {"type": kind, kind: empty[kind]} for name, kind in self.types.items()}
            self.pages[page].update(self._stored(body["properties"]))
            self._add(page, body.get("children", []))
            return {"id": page}
        if parts[0] == "pages":
            if method == "PATCH":
                self.pages[parts[1]].update(self._stored(body["properties"]))
            return {"id": parts[1], "url": f"https://notion.test/{parts[1]}", "properties": self.pages[parts[1]]}
        if parts[-1] == "children":
            if method == "PATCH":
                assert len(body["children"]) <= 100
                return {"results": self._add(parts[1], body["children"])}
            return {"results": [_read(block) for block in self.children.get(parts[1], [])]}
        if method == "DELETE":
            assert body is None
            for blocks in self.children.values():
                blocks[:] = [b for b in blocks if b["id"] != parts[1]]
            return {}
        if method == "GET":
            for blocks in self.children.values():
                for block in blocks:
                    if block["id"] == parts[1]:
                        return _read(block)
            raise RuntimeError(f"GET {path}: Could not find block")
        for blocks in self.children.values():  # PATCH of one table row
            for block in blocks:
                if block["id"] == parts[1]:
                    cells = [[dict(t, plain_text=t["text"]["content"]) for t in c] for c in body["table_row"]["cells"]]
                    block["table_row"] = {"cells": cells}
        return {}


class Clock:
    def __init__(self):
        self.now = datetime.datetime(2026, 3, 1, 9, 0, tzinfo=datetime.timezone.utc)

    def __call__(self):
        return self.now

    def tick(self, minutes):
        self.now += datetime.timedelta(minutes=minutes)


class ReportCase(ProfileCase):
    def setUp(self):
        super().setUp()
        for name in ("KINGS_HOME", "KINGS_JOB_REF", "KINGS_JOB_STATUS", "KINGS_JOB_EXIT", "KINGS_JOB_LOG",
                     "KINGS_JOB_RESUME_AT"):
            os.environ.pop(name, None)
        self.clock = Clock()
        self.saved_now, report.now = report.now, self.clock
        self.run_dir = os.path.join(self.tmp, "run")
        os.makedirs(self.run_dir)

    def tearDown(self):
        report.now = self.saved_now
        super().tearDown()

    def put(self, path, text=""):
        path = os.path.join(self.run_dir, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
