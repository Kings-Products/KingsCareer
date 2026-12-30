"""A role with an open page is not new: the card joins the oldest open one, a role whose pages all closed is recorded
again naming them, and an application anywhere among them keeps it out of the queue."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from notion_support import OPP_ID, ms, rt, select, title, url

import create_opportunities as create
import fold_cards
import vagas_index
from notion_schema import Db
from test_same_origin import SweepCase, card, item

NEW = "https://boards.greenhouse.io/acme/jobs/9990000001"
OLD = "https://boards.greenhouse.io/acme/jobs/1110000001"
MID = "https://boards.greenhouse.io/acme/jobs/2220000002"
VIA = "https://jobicy.com/jobs/1-nurse"
COPY = "https://jobicy.com/jobs/2-nurse"


def page(page_id, url_, created, status="Active", **over):
    return item(status, **{"id": page_id, "link": url_, "lkey": create.link_key(url_), "created": created, **over})


def old(status="Active", **over):
    return page("p1", OLD, "2026-01-01", status, **over)


def mid(status="Active", **over):
    return page("p2", MID, "2026-02-01", status, **over)


ORIGIN_OF_A = card()["link"]


def again(**over):
    """Today's card of the role, under a link no page has, with the newest page as the verifier's `previous`."""
    return card(**{"link": NEW, "via": [VIA], "previous": ["p2", "p1"], **over})


class SameRoleCase(SweepCase):
    def create(self, items, lines=None, states=None, label="Republished from: ", dry=False, join=False):
        """`lines`: page id -> the pages its "Republished from" line mentions; `states`: link -> posting verdict."""
        calls, self.checked = [], []

        def api(path, method="GET", body=None):
            self.assertFalse(dry, f"a dry run called {path}")
            calls.append((method, path, body))
            page_id = path.split("/")[3] if path.startswith("/v1/blocks/") else None
            if method == "GET" and page_id in (lines or {}):
                text = [{"type": "text", "plain_text": label}]
                text += [{"type": "mention", "mention": {"type": "page", "page": {"id": i}}} for i in lines[page_id]]
                return {"results": [{"type": "paragraph", "paragraph": {"rich_text": text}}]}
            return {"id": "new1", "url": "https://n/new1", "results": [], "properties": {"Country": ms([])}}

        def verdict(record):
            self.assertFalse(dry, "a dry run checked a posting")
            self.checked.append(record["link"])
            return (states or {}).get(record["link"], "open"), ""

        out = io.StringIO()
        with mock.patch.object(create, "api", api), mock.patch.object(create, "index_items", lambda: items), \
                mock.patch.object(create, "live_properties", lambda: {"properties": {}}), \
                mock.patch.object(type(create.schema("opportunities")), "problems", lambda *a, **k: []), \
                mock.patch.object(create.status_check, "verdict", verdict), \
                mock.patch("sys.argv", ["c", self.run_dir] + (["--dry-run"] if dry else []) + (["--join"] if join else [])), contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as end:
                create.main()
        create.LIVE, create.DRY = None, False
        self.assertEqual(end.exception.code, 0)
        self.out = out.getvalue()
        return calls

    def pages_made(self, calls):
        return [c[2] for c in calls if c[1] == "/v1/pages"]

    def patched(self, calls, path):
        return json.dumps([c[2] for c in calls if c[0] == "PATCH" and c[1] == path])


class JoinTest(SameRoleCase):
    def test_the_oldest_open_page_takes_the_card(self):
        self.put(a=again(pais=["Peru"], copies=[{"pais": "Chile", "local": "Santiago", "link": COPY}]))
        calls = self.create([old(country="Spain"), mid()])
        self.assertFalse(self.pages_made(calls))
        rows = self.patched(calls, "/v1/blocks/p1/children")
        for link in (NEW, COPY, VIA):
            self.assertIn(link, rows)
        countries = self.patched(calls, "/v1/pages/p1")
        for name in ("Spain", "Peru", "Chile"):
            self.assertIn(name, countries)
        self.assertNotIn(NEW, countries)   # both answer open: the Link stays
        self.assertFalse([c for c in calls if "p2" in c[1] and c[0] != "GET"])
        done = self.read("a")
        self.assertEqual((done["verdict"], done["created"]["id"], done["created"]["same_role"]), ("same-origin", "p1", True))
        self.assertIn("JOIN", self.out)

    def test_a_dead_link_gives_way_to_the_cards_open_one(self):
        self.put(a=again())
        calls = self.create([old()], states={OLD: "unverified"})
        self.assertIn(NEW, self.patched(calls, "/v1/pages/p1"))
        rows = self.patched(calls, "/v1/blocks/p1/children")
        self.assertIn(OLD, rows)
        self.assertNotIn(NEW, rows)

    def test_a_merge_into_an_earlier_open_page_joins_it(self):
        self.put(a=card(link=NEW, verdict="merge", merge_into="p1"))
        calls = self.create([old()])
        self.assertFalse(self.pages_made(calls))
        self.assertIn(NEW, self.patched(calls, "/v1/blocks/p1/children"))
        self.assertTrue(self.read("a")["created"]["same_role"])

    def test_a_second_card_with_the_joined_link_finds_the_page(self):
        self.put(a=again(), b=card(link=NEW, via=[VIA]))
        calls = self.create([old()])
        self.assertFalse(self.pages_made(calls))
        self.assertEqual(self.read("b")["created"]["links_added"], 0)

    def test_a_loop_of_republished_lines_ends(self):
        self.put(a=again(previous="p2"))
        calls = self.create([old(), mid()], lines={"p1": ["p2"], "p2": ["p1"]})
        # Each page's line once, then the links table of the joined page.
        self.assertEqual([c[1].split("/")[3] for c in calls if c[0] == "GET"], ["p2", "p1", "p1"])
        self.assertEqual(self.read("a")["created"]["id"], "p1")


class JoinPassTest(SameRoleCase):
    def raw(self, name):
        with open(os.path.join(self.run_dir, "cards", name + ".json"), "rb") as f:
            return f.read()

    def logs(self):
        return [name for name in ("held.tsv", "not-recorded.tsv") if os.path.exists(os.path.join(self.run_dir, name))]

    def test_only_the_joins_are_written_and_the_full_run_takes_the_rest_once(self):
        other = {"link": NEW + "9", "via": [], "title": "Acme → Chef"}
        def own(n, **over):
            return again(link=NEW + n, via=[], **over)   # its own link: a joined one would leave it as a known posting

        left = {"new": card(**other), "nameless": own("1", empresa=""), "unsure": own("2", check_description=True),
                "refused": own("3", apply="blocked: captcha"), "gone": own("4", apply=None, origin={"status": "gone", "why": ""}),
                "known": card(), "today": card(link=NEW + "8", via=[], verdict="merge", merge_into="today"),
                "shut": again(link=NEW + "7", via=[], previous="p3", title="Acme → Porter")}
        self.put(a=again(apply=None, origin={"status": "agent", "why": ""}), **left)
        before = {name: self.raw(name) for name in left}
        pages = [old(), mid(), page("p3", MID + "3", "2026-01-01", "Closed"), page("today", MID + "4", "2026-12-22"),
                 item(id="same")]
        calls = self.create(pages, join=True)
        self.assertEqual({name: self.raw(name) for name in left}, before)
        self.assertEqual((self.logs(), self.pages_made(calls)), ([], []))
        self.assertEqual({c[1].split("/")[3] for c in calls if c[0] == "PATCH"}, {"p1"})
        done = self.read("a")
        self.assertEqual((done["verdict"], done["created"]["same_role"]), ("same-origin", True))
        calls = self.create(pages)
        # "new" and "shut"; the held and refused ones are listed now, not before.
        self.assertEqual((len(self.pages_made(calls)), self.logs()), (2, ["held.tsv", "not-recorded.tsv"]))
        self.assertEqual(self.read("a"), done)

    def test_a_merge_into_an_earlier_page_joins_before_the_briefing(self):
        self.put(a=card(link=NEW, verdict="merge", merge_into="p1", apply=None, origin={"status": "agent", "why": ""}))
        calls = self.create([old()], join=True, states={OLD: "unverified"})
        self.assertEqual(self.read("a")["created"]["id"], "p1")
        self.assertNotIn(NEW, self.patched(calls, "/v1/pages/p1"))   # no confirmed origin: the Link stays

    def test_a_page_open_only_on_paper_is_closed_and_the_card_left_for_the_full_run(self):
        self.put(a=again(previous="p1"))
        before = self.raw("a")
        calls = self.create([old()], states={OLD: "closed"}, join=True)
        self.assertIn("Closed", self.patched(calls, "/v1/pages/p1"))
        self.assertEqual((self.raw("a"), self.pages_made(calls), self.logs()), (before, [], []))


class ReopenedTest(SameRoleCase):
    def test_a_page_open_only_on_paper_is_closed_and_the_role_recorded_again(self):
        self.put(a=again(previous="p2"))
        calls = self.create([old("Closed"), mid()], lines={"p2": ["p1"]}, states={MID: "closed"})
        closed = self.patched(calls, "/v1/pages/p2")
        self.assertIn("Closed", closed)
        self.assertIn("Checked on", closed)
        made = self.pages_made(calls)
        self.assertEqual(len(made), 1)
        line = made[0]["children"][0]["paragraph"]["rich_text"]
        self.assertEqual([t["mention"]["page"]["id"] for t in line if t["type"] == "mention"], ["p1", "p2"])
        self.assertTrue(self.read("a")["created"]["reopened"])
        self.assertIn("REOPENED", self.out)

    def test_closed_and_expired_pages_need_no_status_check(self):
        self.put(a=again())
        calls = self.create([old("Expired"), mid("Closed")])
        self.assertEqual((len(self.pages_made(calls)), self.checked), (1, []))
        self.assertFalse([c for c in calls if c[0] == "PATCH"])

    def test_a_page_the_index_lacks_is_ignored(self):
        self.put(a=card(link=NEW, previous="gone"))
        made = self.pages_made(self.create([]))
        self.assertNotIn("gone", json.dumps(made))
        self.assertNotIn("reopened", self.read("a")["created"])


class AppliedTest(SameRoleCase):
    def test_an_application_at_the_end_of_the_chain_is_found_in_the_localized_line(self):
        self.write_notion({"data_sources": {"opportunities": OPP_ID},
                           "names": {"opportunities": {"texts": {"republished": "Republicado de: "}}}})
        self.put(a=again(previous="p2"))
        self.create([old("Closed", application=["app1"]), mid("Closed")], lines={"p2": ["p1"]}, label="Republicado de: ")
        done = self.read("a")
        self.assertEqual((done["applied"], done["previous"]), (["app1"], ["p1", "p2"]))
        self.assertIn("already applied", self.out)

    def test_a_joined_card_says_it_too(self):
        self.put(a=again(previous="p2"))
        self.create([old(application=["app1"]), mid()], lines={"p2": ["p1"]})
        self.assertEqual(self.read("a")["applied"], ["app1"])

    def test_the_same_posting_and_a_copy_of_today_say_it_too(self):
        self.put(a=card(), b=card(link=NEW, via=[], verdict="merge", merge_into="today"))
        pages = [mid(application=["app1"], link=ORIGIN_OF_A, lkey=create.link_key(ORIGIN_OF_A)),
                 page("today", MID, "2026-12-22")]
        self.create(pages, lines={"today": ["p2"]})
        self.assertEqual((self.read("a")["applied"], self.read("b")["applied"]), (["app1"], ["app1"]))


class DryRunTest(SameRoleCase):
    def test_a_dry_run_reads_checks_and_writes_nothing(self):
        self.put(a=again())
        self.assertEqual(self.create([old(application=["app1"]), mid()], dry=True), [])
        self.assertIn("(posting not checked)", self.out)
        self.assertNotIn("created", self.read("a"))


class ApplicationPropertyTest(SameRoleCase):
    def index(self, application=None):
        props = {"Title": title("Acme → Nurse"), "Company": rt("Acme"), "Link": url(OLD), "Post": url(""),
                 "Country": ms([]), "Location": rt(""), "Status": select("Active")}
        if application:
            props["Application"] = application
        row = {"id": "p1", "url": "u1", "created_time": "2026-01-01T12:00:00Z", "last_edited_time": "t", "properties": props}
        with mock.patch.object(vagas_index, "rows", lambda: [row]), mock.patch.object(vagas_index, "copy_links", lambda p: {}):
            return vagas_index.index_items()[0]

    def test_the_index_reads_the_applications_of_a_page(self):
        self.assertEqual(self.index({"type": "relation", "relation": [{"id": "app1"}]})["application"], ["app1"])
        self.assertEqual(self.index()["application"], [])
        self.assertEqual(self.index(rt("sent"))["application"], [])

    def test_a_database_without_it_is_no_problem(self):
        def about(db, properties):
            return [p for p in db.problems({"properties": properties}, options=False) if p.startswith("key 'application'")]

        self.assertEqual(about(Db("opportunities"), {}), [])
        self.assertEqual(about(Db("opportunities"), {"Application": {"type": "rich_text"}}), [])
        named = Db("opportunities", {"opportunities": {"properties": {"application": "Sent"}}})
        self.assertEqual(len(about(named, {})), 1)

    def test_with_no_application_anywhere_a_known_posting_reads_no_line(self):
        self.put(a=card(via=[]))
        self.assertEqual(self.create([item(copies="x")]), [])
        self.assertNotIn("applied", self.read("a"))


class FoldPreviousTest(SweepCase):
    def test_every_earlier_page_is_named_and_todays_is_not(self):
        base = {"aggregator": True, "verdict": None, "pais": ["Peru"], "local": "Lima", "origin": {"status": "found"}}
        self.put(a=card(**base))
        pages = [{**p, "country": "Peru"} for p in (mid(), old("Closed"), page("today", NEW, "2026-12-22"))]
        with mock.patch.object(fold_cards, "index_items", lambda: pages), mock.patch.object(sys, "argv", ["f", self.run_dir]), \
                contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        self.assertEqual(self.read("a")["previous"], ["p1", "p2"])


if __name__ == "__main__":
    unittest.main()
