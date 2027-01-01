"""The origin rule in the Notion scripts: the same posting joins its page, a closed one opens again only with proof, and
a card nobody can apply through is never a page."""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from notion_support import ProfileCase

import create_opportunities as create
import fold_cards
import rejected
import sweep_candidates
import vagas_index

ORIGIN = "https://boards.greenhouse.io/acme/jobs/4481234567"
JOBICY = "https://jobicy.com/jobs/163264-ios"


def item(status="Active", **over):
    return {"id": "p1", "title": "Acme → iOS Engineer", "company": "Acme", "link": ORIGIN, "post": "", "country": "", "local": "",
            "status": status, "created": "2026-01-01", "lkey": create.link_key(ORIGIN), "rkey": "ios engineer", "ckey": "acme",
            "copies": "", **over}


def card(**over):
    return {"title": "Acme → iOS Engineer", "empresa": "Acme", "link": ORIGIN, "via": [JOBICY], "verdict": "new", "apply": "ok",
            "overview": "o", "description": "d", "origin": {"status": "found"}, **over}


class SweepCase(ProfileCase):
    def setUp(self):
        super().setUp()
        self.run_dir = os.path.join(self.tmp, "run-2026-12-22")
        os.makedirs(os.path.join(self.run_dir, "cards"))

    def put(self, **cards):
        for name, value in cards.items():
            with open(os.path.join(self.run_dir, "cards", name + ".json"), "w") as f:
                json.dump(value, f)

    def read(self, name):
        with open(os.path.join(self.run_dir, "cards", name + ".json")) as f:
            return json.load(f)

    def files(self):
        return sorted(os.listdir(os.path.join(self.run_dir, "cards")))

    def create(self, items, opened="open"):
        calls = []

        def api(path, method="GET", body=None):
            calls.append((method, path, body))
            return {"id": "new1", "url": "https://n/new1", "results": [], "properties": {}}

        with mock.patch.object(create, "api", api), mock.patch.object(create, "index_items", lambda: items), \
                mock.patch.object(create, "live_properties", lambda: {"properties": {}}), \
                mock.patch.object(type(create.schema("opportunities")), "problems", lambda *a, **k: []), \
                mock.patch.object(create.status_check, "verdict", lambda record: (opened, "")), \
                mock.patch("sys.argv", ["create_opportunities.py", self.run_dir]), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as end:
                create.main()
        create.LIVE = None
        self.assertEqual(end.exception.code, 0)
        return calls

    def refused(self):
        with open(os.path.join(self.run_dir, "not-recorded.tsv")) as f:
            return f.read()


class CreateTest(SweepCase):
    def test_a_known_origin_adds_the_aggregators_link_and_no_page(self):
        self.put(a=card())
        calls = self.create([item()])
        self.assertFalse([c for c in calls if c[1] == "/v1/pages"])
        self.assertIn(JOBICY, json.dumps([c for c in calls if c[0] == "PATCH"]))
        self.assertTrue(self.read("a")["created"]["same_origin"])

    def test_a_link_the_page_already_has_is_not_added_again(self):
        self.put(a=card())
        self.assertFalse([c for c in self.create([item(copies=create.link_key(JOBICY))]) if c[0] != "GET"])

    def test_a_closed_page_opens_again_only_when_the_posting_answers_open(self):
        for opened, origin, apply, reopened in (("open", "found", None, True), ("closed", "found", "ok", False),
                                                ("unverified", "found", "ok", False), ("open", "agent", None, False)):
            with self.subTest(opened=opened, origin=origin):
                self.put(a=card(via=[], apply=apply, origin={"status": origin, "why": ""}))
                calls = self.create([item("Closed")], opened)
                self.assertEqual(any("Active" in json.dumps(c[2]) for c in calls if c[1] == "/v1/pages/p1"), reopened)

    def test_two_cards_of_the_run_with_one_origin_make_one_page(self):
        self.put(a=card(), b=card(via=["https://torre.ai/post/abcdef12-x"]))
        calls = self.create([])
        self.assertEqual(len([c for c in calls if c[1] == "/v1/pages"]), 1)
        self.assertIn(JOBICY, json.dumps([c for c in calls if c[1] == "/v1/pages"][0][2]))
        self.assertTrue(self.read("b")["created"]["same_origin"])

    def test_a_careers_page_shared_by_two_roles_is_not_one_job(self):
        link = "https://acme.com/careers"
        page = item(link=link, lkey=create.link_key(link))
        self.put(a=card(link=link, via=[], title="Acme → Senior iOS Engineer"), b=card(link=link, via=[]))
        self.assertEqual(len([c for c in self.create([page]) if c[1] == "/v1/pages"]), 1)
        self.assertTrue(self.read("b")["created"]["same_origin"])

    def test_a_rejected_posting_taken_for_a_known_one_is_never_a_page(self):
        rejected.record([("closed", ORIGIN, "t", "s")], "2026-12-21")
        self.put(a=card(verdict="same-origin"))
        self.assertFalse([c for c in self.create([]) if c[1] == "/v1/pages"])
        self.assertIn("rejected on 2026-12-21: closed", self.refused())
        self.put(a=card())   # judged new in this run: it stands
        self.assertEqual(len([c for c in self.create([]) if c[1] == "/v1/pages"]), 1)

    def test_no_way_to_apply_is_listed_and_never_a_page(self):
        self.put(a=card(apply="blocked: captcha"), b=card(apply=None, origin={"status": "gone", "why": "HTTP 404"}))
        self.assertFalse([c for c in self.create([]) if c[1] == "/v1/pages"])
        self.assertIn("blocked: captcha", self.refused())
        self.assertIn("HTTP 404", self.refused())

    def test_a_new_card_no_briefer_handled_waits_whatever_its_origin(self):
        for origin, extra, why in ((None, {}, "not briefed"), ({"status": "agent", "why": "HTTP 403"}, {}, "not briefed"),
                                   ({"status": "direct"}, {"apply": "ok", "description": " "}, "no description")):
            with self.subTest(origin=origin, why=why):
                self.put(a=card(**{"apply": None, "origin": origin, **extra}))
                self.assertFalse([c for c in self.create([]) if c[1] == "/v1/pages"])
                self.assertEqual(self.read("a")["held"], why)


class CandidatesTest(SweepCase):
    def candidates(self, items):
        with mock.patch.object(sweep_candidates, "index_items", lambda: items), \
                mock.patch("sys.argv", ["sweep_candidates.py", self.run_dir]), contextlib.redirect_stdout(io.StringIO()):
            sweep_candidates.main()

    def test_a_known_origin_stays_only_when_the_page_has_something_to_learn(self):
        self.put(a=card(verdict=None))
        self.candidates([item()])
        self.assertEqual((self.read("a")["verdict"], self.read("a")["merge_into"]), ("same-origin", "p1"))
        self.candidates([item(copies=create.link_key(JOBICY))])
        self.assertEqual(self.files(), [])

    def test_a_copy_inside_the_run_leaves_its_link_on_the_first_card(self):
        self.put(a=card(verdict=None, via=None), b=card(verdict=None))
        self.candidates([])
        self.assertEqual((self.files(), self.read("a")["via"]), (["a.json"], [JOBICY]))


class FoldTest(SweepCase):
    def test_two_confirmed_origins_in_one_place_stay_two_jobs(self):
        base = {"aggregator": True, "verdict": None, "pais": ["Peru"], "local": "Lima"}
        self.put(a=card(**base), b=card(**base, link=ORIGIN[:-1] + "9"), c=card(**{**base, "pais": ["Chile"], "local": "Santiago"}),
                 d=card(**{**base, "verdict": "same-origin"}))
        with mock.patch.object(fold_cards, "index_items", lambda: []), mock.patch("sys.argv", ["fold_cards.py", self.run_dir]), \
                contextlib.redirect_stdout(io.StringIO()):
            fold_cards.main()
        self.assertEqual(self.files(), ["a.json", "b.json", "d.json"])
        self.assertEqual([c["pais"] for c in self.read("a")["copies"]], ["Chile"])


class IndexTest(ProfileCase):
    def test_the_link_of_a_closed_page_may_have_opened_again(self):
        row = ["Acme → iOS Engineer", "Acme", ORIGIN, "", "", "", create.link_key(ORIGIN), "ios engineer", create.link_key(JOBICY)]
        for state, known in (("open", 2), ("closed", 1)):
            self.write("vagas-index.tsv", "\t".join(row + [state]) + "\n")
            self.assertEqual(len(vagas_index.known_links()), known)


if __name__ == "__main__":
    unittest.main()
