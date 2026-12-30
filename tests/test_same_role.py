"""A role with an open page is not new: the card joins the oldest open one, a role whose pages all closed is recorded
again naming them, and an application anywhere among them keeps it out of the queue."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

from notion_support import OPP_ID, ProfileCase, ms, rt, select, title, url

import create_opportunities as create
import fold_cards
import notion_check
import status_check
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


def links_blocks(table_id):
    """A page's links section, after a table of the posting's own that is not it."""
    heading = {"type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Links by country"}]}}
    return [{"type": "table", "id": "other"}, heading, {"type": "table", "id": table_id}]


class SameRoleCase(SweepCase):
    def create(self, items, lines=None, states=None, label="Republished from: ", dry=False, join=False, tables=None,
               apps=None, fail=None):
        """`lines`: page id -> the pages its "Republished from" line mentions; `states`: link -> posting verdict (or
        an exception to raise); `tables`: page id -> the URLs of its links table; `apps`: application id -> status."""
        calls, self.checked = [], []

        def api(path, method="GET", body=None):
            self.assertFalse(dry, f"a dry run called {path}")
            if method == "PATCH" and path == fail:
                raise RuntimeError("write refused")
            calls.append((method, path, body))
            key = (path.split("/") + [""])[3].split("?")[0]
            if method == "GET" and path.startswith("/v1/blocks/"):
                if key.startswith("t-"):
                    return {"results": [{"table_row": {"cells": [[{"href": u}]]}} for u in (tables or {})[key[2:]]]}
                found = []
                if key in (lines or {}):
                    text = [{"type": "text", "plain_text": label}]
                    text += [{"type": "mention", "mention": {"type": "page", "page": {"id": i}}} for i in lines[key]]
                    found.append({"type": "paragraph", "paragraph": {"rich_text": text}})
                return {"results": found + (links_blocks("t-" + key) if key in (tables or {}) else [])}
            properties = {"Country": ms([])}
            if key in (apps or {}):
                properties["Status"] = select(apps[key])
            return {"id": "new1", "url": "https://n/new1", "results": [], "properties": properties}

        def verdict(record):
            self.assertFalse(dry, "a dry run checked a posting")
            self.checked.append(record["link"])
            state = (states or {}).get(record["link"], "open")
            if isinstance(state, Exception):
                raise state
            return state, ""

        out = io.StringIO()
        with mock.patch.object(create, "api", api), mock.patch.object(create, "index_items", lambda: items), \
                mock.patch.object(create, "live_properties", lambda: {"properties": {}}), \
                mock.patch.object(type(create.schema("opportunities")), "problems", lambda *a, **k: []), \
                mock.patch.object(create.status_check, "verdict", verdict), \
                mock.patch("sys.argv", ["c", self.run_dir] + (["--dry-run"] if dry else []) + (["--join"] if join else [])), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as end:
                create.main()
        create.LIVE, create.DRY = None, False
        self.assertEqual(end.exception.code, 1 if fail else 0)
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
        self.create([old()], join=True)
        self.assertEqual(self.read("a")["created"]["id"], "p1")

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


class OtherLinksTest(SameRoleCase):
    """A page closes only when none of its links is open."""

    BOARD = "https://jobicy.com/jobs/9-nurse"
    LINKEDIN = "https://www.linkedin.com/jobs/view/4481234567/"

    def test_a_linkedin_job_counts_because_people_apply_there(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "closed"}, tables={"p1": [self.LINKEDIN]})
        self.assertFalse(self.pages_made(calls))
        self.assertIn(self.LINKEDIN, self.patched(calls, "/v1/pages/p1"))

    def test_an_open_link_of_the_table_keeps_the_page_open_and_takes_the_link(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "closed"}, tables={"p1": [MID]})
        self.assertFalse(self.pages_made(calls))
        props = self.patched(calls, "/v1/pages/p1")
        self.assertNotIn("Closed", props)
        self.assertIn(MID, props)
        self.assertIn(OLD, self.patched(calls, "/v1/blocks/t-p1/children"))

    def test_with_every_link_closed_the_page_closes(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "closed", MID: "closed"}, tables={"p1": [MID]})
        self.assertIn("Closed", self.patched(calls, "/v1/pages/p1"))
        self.assertEqual(len(self.pages_made(calls)), 1)

    def test_an_aggregators_link_proves_nothing_and_an_unconfirmed_one_keeps_the_page(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "closed"}, tables={"p1": [self.BOARD]})
        self.assertNotIn(self.BOARD, self.checked)
        self.assertIn("Closed", self.patched(calls, "/v1/pages/p1"))
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "closed", MID: "unverified"}, tables={"p1": [MID]})
        self.assertNotIn("Closed", self.patched(calls, "/v1/pages/p1"))
        self.assertFalse(self.pages_made(calls))

    def test_only_an_address_where_one_applies_keeps_a_page_open(self):
        for link, kept in (("https://unlisted-board.example/jobs/9", False),
                           ("https://acme.wd1.myworkdayjobs.com/x/job/y_R-9", True),
                           ("https://careers.acme.com/jobs/9", True),
                           ("https://www.linkedin.com/jobs/view/4499999999/", True)):
            with self.subTest(link=link):
                self.put(a=again(previous="p1"))
                calls = self.create([old()], states={OLD: "closed"}, tables={"p1": [link]})
                props = self.patched(calls, "/v1/pages/p1")
                self.assertEqual(("Closed" in props, link in props), (not kept, kept))

    def test_a_board_is_never_the_employers_own_site(self):
        self.assertFalse(create.status_check.applies_there("https://talent.com/view?id=9", "Talent Partners → Nurse"))

    def test_a_status_of_the_users_own_takes_the_open_link(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old("Interviewing")], states={OLD: "closed"})
        self.assertIn(NEW, self.patched(calls, "/v1/pages/p1"))

    def test_reopening_gives_the_page_the_open_link(self):
        self.put(a=card(link=NEW, via=[]))
        calls = self.create([old("Closed", copies=create.link_key(NEW))])
        self.assertIn(NEW, self.patched(calls, "/v1/pages/p1"))

    def test_a_status_of_the_users_own_is_not_closed(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old("Interviewing")], states={OLD: "closed"})
        self.assertNotIn("Closed", json.dumps(calls))
        self.assertEqual(self.read("a")["created"]["id"], "p1")

    def test_a_check_that_raises_is_unconfirmed(self):
        self.put(a=again(previous="p1"))
        self.create([old()], states={OLD: ValueError("bad link"), NEW: ValueError("bad link")})
        self.assertEqual(self.read("a")["created"]["id"], "p1")


class SameRunTest(SameRoleCase):
    def test_a_second_card_of_the_role_joins_the_page_the_first_made(self):
        self.put(a=again(previous="p1"), b=again(previous="p1", link=NEW + "1", via=[]))
        calls = self.create([old("Closed")], lines={"new1": ["p1"]})
        self.assertEqual(len(self.pages_made(calls)), 1)
        done = self.read("b")["created"]
        self.assertEqual((done["id"], done["same_role"]), ("new1", True))


class JoinWritesTest(SameRoleCase):
    def test_the_properties_go_before_the_links(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()])
        paths = [c[1] for c in calls if c[0] == "PATCH"]
        self.assertEqual(paths, ["/v1/pages/p1", "/v1/blocks/p1/children"])

    def test_a_failed_table_write_leaves_the_old_link_for_the_rerun(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], states={OLD: "unverified"}, fail="/v1/blocks/p1/children")
        self.assertEqual(self.patched(calls, "/v1/pages/p1"), "[]")
        calls = self.create([old()], states={OLD: "unverified"})
        self.assertIn(OLD, self.patched(calls, "/v1/blocks/p1/children"))
        self.assertIn(NEW, self.patched(calls, "/v1/pages/p1"))

    def test_the_links_go_to_the_table_under_the_links_heading(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old()], tables={"p1": []})
        self.assertIn(NEW, self.patched(calls, "/v1/blocks/t-p1/children"))

    def test_an_old_link_already_in_the_table_is_not_added_again(self):
        self.put(a=again(previous="p1"))
        calls = self.create([old(copies=create.link_key(OLD))], states={OLD: "unverified"})
        self.assertNotIn(OLD, self.patched(calls, "/v1/blocks/p1/children"))

    def test_the_join_pass_waits_for_the_briefer_when_neither_link_can_be_confirmed(self):
        self.put(a=again(previous="p1", apply=None, origin={"status": "agent", "why": ""}))
        before = self.read("a")
        self.assertFalse([c for c in self.create([old()], states={OLD: "unverified"}, join=True) if c[0] != "GET"])
        self.assertEqual(self.read("a"), before)

    def test_the_join_pass_saves_a_merge_turned_new_that_did_not_join(self):
        self.put(a=card(link=NEW, verdict="merge", merge_into="p1"))
        self.create([old("Closed")], join=True)
        done = self.read("a")
        self.assertEqual((done["verdict"], done["previous"], "merge_into" in done), ("new", ["p1"], False))


class LaterPagesTest(SameRoleCase):
    def test_a_page_republished_from_the_chain_is_part_of_the_role(self):
        for lines, joined in (({"p2": ["p1"]}, "p2"), ({}, None)):
            with self.subTest(lines=lines):
                self.put(a=again(previous="p1"))
                self.create([old("Closed"), mid()], lines=lines)
                done = self.read("a")["created"]
                self.assertEqual(done["id"] if done.get("same_role") else None, joined)

    def test_a_match_on_a_closed_page_joins_the_open_one(self):
        self.put(a=card(link=OLD, via=[]))
        calls = self.create([old("Closed"), mid()], lines={"p2": ["p1"]})
        self.assertNotIn("Active", self.patched(calls, "/v1/pages/p1"))
        done = self.read("a")["created"]
        self.assertEqual((done["id"], done["same_role"]), ("p2", True))


class SentApplicationTest(SameRoleCase):
    def test_only_a_sent_application_is_applied(self):
        for status, applied in (("Queued", None), ("To decide", None), ("Blocked", None), ("Applied", ["app1"]),
                                ("Rejected", ["app1"])):
            with self.subTest(status=status):
                self.put(a=again(previous="p1", applied=["stale"]))
                self.create([old(application=["app1"])], apps={"app1": status})
                self.assertEqual(self.read("a").get("applied"), applied)

    def test_a_missing_relation_is_said(self):
        self.put(a=card())
        self.create([])
        self.assertIn("names.opportunities.properties.application", self.out)
        lines, _ = notion_check.check(lambda source: {"properties": {}}, {"opportunities": OPP_ID}, only=["opportunities"])
        self.assertIn("already-applied check off", "\n".join(lines))

    def test_a_relation_switched_off_on_purpose_is_not_said(self):
        self.assertIsNone(Db("opportunities", {"opportunities": {"properties": {"application": None}}}).applied_off({}))


class StatusCheckTest(ProfileCase):
    ID = "33333333-3333-3333-3333-333333333333"
    RECORD = {"id": ID, "title": "Acme → Nurse", "link": OLD, "status": "active"}

    def api(self, path, method="GET", body=None):
        if method == "PATCH":
            self.patches.append((path, json.dumps(body)))
            return {}
        if path.startswith("/v1/blocks/t-"):
            self.table_reads += 1
            return {"results": [{"table_row": {"cells": [[{"href": MID}]]}}]}
        if path.startswith("/v1/blocks/"):
            return {"results": links_blocks("t-p1")}
        return {"properties": {"Status": select("Active"), "Link": url(OLD)}}

    def run_cli(self, *args, other="open"):
        out = io.StringIO()
        with mock.patch("notion_api.api", self.api), contextlib.redirect_stdout(out), \
                mock.patch.object(status_check, "verdict", lambda r, **k: ("closed" if r["link"] == OLD else other, "e")):
            status_check.main(list(args))
        return out.getvalue()

    def setUp(self):
        super().setUp()
        self.patches, self.table_reads = [], 0

    def path(self, name, record=None):
        path = os.path.join(self.tmp, name)
        if record:
            with open(path, "w") as f:
                json.dump(record if name.endswith(".json") else record[0], f)
        return path

    def test_check_and_apply_keep_the_page_and_change_its_link(self):
        self.run_cli("check", self.path("pages.json", [self.RECORD]), "--out", self.path("r.jsonl"))
        with open(self.path("r.jsonl")) as f:
            result = json.load(f)
        self.assertEqual((result["verdict"], result["open_link"]), ("open", MID))
        self.run_cli("apply", self.path("r.jsonl"), "--yes")
        written = json.dumps(self.patches)
        self.assertNotIn("Closed", written)
        self.assertIn(MID, written)

    def test_a_closed_verdict_written_by_hand_asks_the_other_links(self):
        self.run_cli("apply", self.path("r.jsonl", [{**self.RECORD, "verdict": "closed", "evidence": "browser 1x"}]), "--yes")
        self.assertNotIn("Closed", json.dumps(self.patches))

    def test_an_unconfirmed_link_is_named_and_keeps_the_page_open(self):
        self.run_cli("check", self.path("pages.json", [self.RECORD]), "--out", self.path("r.jsonl"), other="unverified")
        with open(self.path("r.jsonl")) as f:
            result = json.load(f)
        self.assertEqual((result["verdict"], result["unsure_links"]), ("unverified", [MID]))
        closed = self.path("c.jsonl", [{**self.RECORD, "verdict": "closed", "evidence": "browser 1x"}])
        self.assertIn(MID, self.run_cli("apply", closed, "--yes", other="unverified"))
        self.assertEqual(self.patches, [])

    def test_links_checked_closes_without_asking_the_table_again(self):
        line = {**self.RECORD, "verdict": "closed", "evidence": "browser 1x", "links_checked": True}
        self.run_cli("apply", self.path("r.jsonl", [line]), "--yes", other="unverified")
        self.assertEqual(self.table_reads, 0)
        self.assertIn("Closed", json.dumps(self.patches))


class KnownLinksTest(ProfileCase):
    def test_only_an_aggregators_link_of_a_closed_page_stays_known(self):
        board, linkedin = "https://jobicy.com/jobs/9-nurse", "https://www.linkedin.com/jobs/view/4481234567/"
        row = {"id": "p1", "created_time": "2026-01-01T12:00:00Z", "last_edited_time": "t",
               "properties": {"Title": title("Acme → Nurse"), "Company": rt("Acme"), "Link": url(OLD), "Post": url(""),
                              "Country": ms([]), "Location": rt(""), "Status": select("Closed")}}
        with mock.patch.object(vagas_index, "rows", lambda: [row]), mock.patch("sys.argv", ["v"]), \
                mock.patch.object(vagas_index, "copy_links", lambda pages: {"p1": [MID, board, linkedin]}), \
                contextlib.redirect_stdout(io.StringIO()):
            vagas_index.main()
        known = vagas_index.known_links()
        self.assertEqual([create.link_key(u) in known for u in (board, MID, linkedin)], [True, False, False])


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
