"""The Notion application queue command (`add`, `list`, `count`, `set`) and the `applications` schema it uses."""
import contextlib
import importlib.util
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from notion_support import ProfileCase

import notion_schema
from notion_schema import Db

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("apply_queue", ROOT / "skills" / "job-apply" / "scripts" / "apply_queue.py")
apply_queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_queue)

APP_ID = "33333333-3333-3333-3333-333333333333"
OPP_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OPP_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


def plain(rich_text):
    return [{"plain_text": t["text"]["content"]} for t in rich_text]


class FakeNotion:
    """The slice of the Notion API the command uses: create, query by status, children, patch."""

    def __init__(self):
        self.pages, self.children, self.n = {}, {}, 0

    def __call__(self, path, method="GET", body=None):
        if path.endswith("/query"):
            wanted = ((body or {}).get("filter") or {}).get("select", {}).get("equals") or \
                     ((body or {}).get("filter") or {}).get("status", {}).get("equals")
            hits = [p for p in self.pages.values() if not p.get("in_trash") and (wanted is None or p["properties"]["Status"]["select"]["name"] == wanted)]
            return {"results": hits, "has_more": False}
        if path == "/v1/pages" and method == "POST":
            self.n += 1
            pid = "page-%d" % self.n
            props = {}
            for name, value in body["properties"].items():
                if "title" in value:
                    props[name] = {"type": "title", "title": plain(value["title"])}
                elif "select" in value:
                    props[name] = {"type": "select", "select": value["select"]}
                elif "relation" in value:
                    props[name] = {"type": "relation", "relation": value["relation"]}
            self.pages[pid] = {"id": pid, "url": "https://www.notion.so/" + pid, "properties": props}
            self.children[pid] = [{"type": "paragraph", "paragraph": {"rich_text": plain(c["paragraph"]["rich_text"])}} for c in body["children"]]
            return self.pages[pid]
        if "/blocks/" in path:
            pid = path.split("/blocks/")[1].split("/")[0]
            if method == "PATCH":
                self.children[pid] += [{"type": "paragraph", "paragraph": {"rich_text": plain(c["paragraph"]["rich_text"])}} for c in body["children"]]
                return {}
            return {"results": self.children[pid]}
        pid = path.rsplit("/", 1)[-1]
        if method == "PATCH":
            if body.get("in_trash"):
                self.pages[pid]["in_trash"] = True
            for name, value in (body.get("properties") or {}).items():
                self.pages[pid]["properties"][name] = {"type": "select", "select": value["select"]}
        return self.pages[pid]


class QueueCase(ProfileCase):
    notion = {"data_sources": {"opportunities": "o", "sources": "s", "applications": APP_ID}}

    def setUp(self):
        super().setUp()
        self.fake = FakeNotion()
        patcher = mock.patch.object(apply_queue, "api", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cmd(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin or "")):
            apply_queue.main(list(argv))
        return out.getvalue().strip(), err.getvalue()

    def add(self, *roles):
        return self.run_cmd("add", "-", stdin=json.dumps(list(roles)))[0].split()


ROLE = {"title": "Acme → Backend Engineer", "link": "https://careers.example.com/jobs/1", "channel": "ats:greenhouse", "page": OPP_A}


class Commands(QueueCase):
    def test_add_creates_a_queued_record_with_the_link_on_its_first_line(self):
        (pid,) = self.add(ROLE)
        page = self.fake.pages[pid]
        self.assertEqual(page["properties"]["Status"]["select"]["name"], "Queued")
        self.assertEqual(page["properties"]["Channel"]["select"]["name"], "ATS")
        self.assertEqual(page["properties"]["Opportunity"]["relation"], [{"id": OPP_A.replace("-", "")}])
        self.assertEqual(self.fake.children[pid][0]["paragraph"]["rich_text"][0]["plain_text"], "Link: " + ROLE["link"])

    def test_add_skips_a_role_that_already_has_a_record(self):
        self.add(ROLE)
        out, err = self.run_cmd("add", json.dumps(ROLE))
        self.assertEqual(out, "")
        self.assertIn("skipped", err)
        self.assertEqual(len(self.fake.pages), 1)

    def test_with_a_page_the_duplicate_check_compares_the_page_not_the_title(self):
        self.add(ROLE)
        again = self.add({**ROLE, "page": OPP_B, "link": "https://careers.example.com/jobs/2"})
        self.assertEqual(len(again), 1)
        self.assertEqual(len(self.fake.pages), 2)

    def test_without_a_page_a_closed_application_with_the_same_title_does_not_block(self):
        nopage = {k: v for k, v in ROLE.items() if k != "page"}
        (pid,) = self.add(nopage)
        self.assertIn("skipped", self.run_cmd("add", json.dumps(nopage))[1])
        self.run_cmd("set", pid, "Closed")
        self.assertEqual(len(self.add(nopage)), 1)
        self.assertEqual(len(self.fake.pages), 2)

    def test_a_role_without_a_link_stops_with_a_clear_message_before_writing(self):
        bad = {k: v for k, v in ROLE.items() if k != "link"}
        with self.assertRaises(SystemExit) as stop:
            self.run_cmd("add", json.dumps([{**ROLE, "title": "Other"}, bad]))
        self.assertIn("has no link", str(stop.exception))
        self.assertEqual(self.fake.pages, {})

    def test_add_takes_inline_json_a_file_and_a_run_file(self):
        self.run_cmd("add", json.dumps({"title": "A → B", "link": "https://x.example.com/1", "channel": "email"}))
        path = os.path.join(self.tmp, "run.json")
        Path(path).write_text(json.dumps({"sweep": "r1", "roles": [{"title": "C → D", "link": "https://x.example.com/2", "channel": "dm", "status": "To decide"}]}))
        self.run_cmd("add", path)
        self.assertEqual(sorted(p["properties"]["Status"]["select"]["name"] for p in self.fake.pages.values()), ["Queued", "To decide"])

    def test_list_and_count_return_only_the_requested_status(self):
        self.add(ROLE, {"title": "C → D", "link": "https://x.example.com/2", "channel": "form", "page": OPP_B, "status": "To decide"})
        listing = json.loads(self.run_cmd("list")[0])
        self.assertEqual([r["title"] for r in listing], ["Acme → Backend Engineer"])
        self.assertEqual(listing[0]["link"], ROLE["link"])
        self.assertEqual(listing[0]["channel"], "ats")
        self.assertEqual(listing[0]["page"], OPP_A.replace("-", ""))
        self.assertEqual(self.run_cmd("count")[0], "1")
        self.assertEqual(self.run_cmd("count", "--status", "To decide")[0], "1")
        self.assertEqual(self.run_cmd("count", "--status", "Blocked")[0], "0")

    def test_set_changes_the_status_appends_the_note_and_trash_removes_the_record(self):
        (pid,) = self.add(ROLE)
        self.run_cmd("set", pid, "Blocked", "--note", "Blocked: needs a login")
        self.assertEqual(self.run_cmd("count")[0], "0")
        self.assertEqual(self.run_cmd("count", "--status", "Blocked")[0], "1")
        self.assertEqual(self.fake.children[pid][-1]["paragraph"]["rich_text"][0]["plain_text"], "Blocked: needs a login")
        self.run_cmd("set", pid, "applied")
        self.assertEqual(self.fake.pages[pid]["properties"]["Status"]["select"]["name"], "Applied")
        self.run_cmd("set", pid, "trash")
        self.assertTrue(self.fake.pages[pid]["in_trash"])

    def test_bad_input_stops_with_a_message(self):
        for argv in (["add", json.dumps({**ROLE, "channel": "carrier pigeon"})], ["add", json.dumps({**ROLE, "status": "Applied"})],
                     ["set", "x", "Rejected-ish"], ["list", "--status", "Applied"], ["bogus"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                self.run_cmd(*argv)

    def test_a_profile_that_renamed_the_options_still_works_with_the_contract_words(self):
        self.write_notion({"data_sources": {"applications": APP_ID},
                           "names": {"applications": {"options": {"status": {"queued": "In queue"}}}}})
        (pid,) = self.add(ROLE)
        self.assertEqual(self.fake.pages[pid]["properties"]["Status"]["select"]["name"], "In queue")
        self.assertEqual(self.run_cmd("count")[0], "1")


class Schema(unittest.TestCase):
    def test_the_applications_database_has_the_template_names_and_the_queue_options(self):
        db = Db("applications")
        self.assertEqual([db.name(k) for k in ("title", "status", "channel", "opportunity")], ["Title", "Status", "Channel", "Opportunity"])
        self.assertEqual(db.kind("opportunity"), "relation")
        for option in ("Queued", "To decide", "Blocked", "Applied", "Confirmed"):
            self.assertIn(option, db.groups["status"].values())

    def test_a_relation_is_read_and_written_as_a_list_of_ids(self):
        db = Db("applications")
        self.assertEqual(db.payload("opportunity", "abc"), {"Opportunity": {"relation": [{"id": "abc"}]}})
        self.assertEqual(db.get({"Opportunity": {"type": "relation", "relation": [{"id": "abc"}]}}, "opportunity"), ["abc"])

    def test_the_template_asks_for_the_applications_id(self):
        self.assertIn('"applications"', (ROOT / "profile-template" / "notion.json").read_text())
        self.assertIn("applications", notion_schema.DBS)


if __name__ == "__main__":
    unittest.main()
