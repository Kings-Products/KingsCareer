"""No posting disappears: what the scripts got no text for is read by a cheap way or held as an unread card."""
import glob
import json
import os
import sys
import unittest
from unittest import mock

from test_check_description import quiet
from test_rejected import RunCase

import create_opportunities
import fetch_posting
import no_text
import rejected
import sweep_candidates
import target_rule

RULES = ("| Target terms | `ios` |\n| Other-stack terms | `android` |\n| Excluded terms | `flutter` |\n"
         "| Check-the-description terms | `mobile` |\n")
POSTING = "Build the app. " * 40


def page(**over):
    return {"status": 200, "url": "https://jobs.example.com/ios-engineer", "title": "iOS Engineer", "password": False,
            "html": "<h1>iOS Engineer</h1>", "block": f"<p>{POSTING}</p>", **over}


class NoText(RunCase):
    def setUp(self):
        super().setUp()
        self.write("rules.md", RULES)
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        self.texts, self.errors, self.boards, self.rendered = {}, {}, {}, {}
        self.read_links, self.fetched, self.opened = [], [], []

    def listed(self, *jobs, kind=""):
        """Jobs of one source that ended up in no-text.tsv."""
        with open(os.path.join(self.run_dir, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": kind, "jobs": list(jobs)}], f)
        with open(os.path.join(self.run_dir, "scripts", "no-text.tsv"), "w") as f:
            f.writelines(f"{j['link']}\tBoard\t{j['title']}\n" for j in jobs)

    def job(self, n, title="iOS Engineer", **over):
        return {"link": f"https://jobs.example.com/{n}", "title": title, **over}

    def go(self, *args, playwright=False, known=()):
        def read(link):
            self.read_links.append(link)
            text = self.texts.get(link)
            return ({"text": text} if text else None), self.errors.get(link, "")

        def fetch(url):
            self.fetched.append(url)
            return (200, url, self.boards[url]) if url in self.boards else (404, url, "")

        def render(link, blocked):
            self.opened.append(link)
            return self.rendered.get(link)
        with mock.patch.object(no_text, "PAUSE", 0), mock.patch.object(no_text, "read", read), \
                mock.patch.object(no_text, "render", render), mock.patch.object(no_text.origin, "fetch", fetch), \
                mock.patch.object(no_text.script_cards, "known", return_value=set(known)), \
                mock.patch.object(no_text.vagas_index, "closed_pages", return_value=set()), \
                mock.patch.object(no_text.sources_run, "playwright_ready", lambda allowed: allowed and playwright):
            return quiet(no_text.main, [self.run_dir, *args])

    def by_link(self):
        out = {}
        for path in glob.glob(os.path.join(self.run_dir, "cards", "*.json")):
            with open(path) as f:
                card = json.load(f)
            out[card["link"].rsplit("/", 1)[1]] = card
        return out

    def test_a_read_posting_gets_a_card_and_an_unread_one_is_kept_without_text(self):
        self.listed(self.job(1, company="Acme"), self.job(2, company="Beta"))
        self.texts["https://jobs.example.com/1"] = POSTING
        out = self.go()
        cards = self.by_link()
        self.assertEqual((cards["1"]["title"], cards["1"]["description"], "unread" in cards["1"]),
                         ("Acme → iOS Engineer", POSTING, False))
        self.assertEqual((cards["2"]["description"], cards["2"]["unread"], cards["2"]["aggregator"]),
                         ("", "no script reads it", True))
        self.assertIn("1 read by script, 0 by the employer's board, 0 headless, 1 unread", out)

    def test_titles_known_and_rejected_links_and_old_postings_get_no_card(self):
        rejected.record([("closed", "https://jobs.example.com/3", "iOS", "Board")], "2026-12-15")
        self.listed(self.job(1, "Android Developer"), self.job(2, "Router IOS Flutter Consultant"),
                    self.job(3), self.job(4), self.job(5, date="2026-01-02"))
        out = self.go(known={"https://jobs.example.com/4"})
        self.assertEqual((self.by_link(), self.read_links), ({}, []))
        self.assertIn("2 dropped by their title, 1 already in Notion, 1 rejected on an earlier run, 1 too old", out)

    def test_the_employers_own_board_is_read_by_the_exact_title(self):
        link = "https://boards.greenhouse.io/acme/jobs/9"
        self.boards["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = json.dumps(
            {"jobs": [{"title": "iOS Engineer", "id": 9, "absolute_url": link, "location": {"name": "Lisbon"}}]})
        canonical = "https://job-boards.greenhouse.io/acme/jobs/9"
        self.texts[canonical] = POSTING
        self.listed(self.job(1, company="Acme"))
        out = self.go()
        card = self.by_link()["9"]
        self.assertEqual((card["link"], card["via"], card["origin"]["status"]),
                         (canonical, ["https://jobs.example.com/1"], "found"))
        self.assertIn("1 by the employer's board", out)

    def test_a_headless_page_is_used_only_when_playwright_is_there_and_on(self):
        self.listed(self.job(1))
        self.rendered["https://jobs.example.com/1"] = page()
        self.go()
        self.assertEqual(self.opened, [])
        os.remove(os.path.join(self.run_dir, "scripts", "no-text-done.tsv"))
        self.go("--no-playwright", playwright=True)
        self.assertEqual(self.opened, [])
        os.remove(os.path.join(self.run_dir, "scripts", "no-text-done.tsv"))
        out = self.go(playwright=True)  # the unread card of the try before is filled
        self.assertIn("1 headless, 0 unread", out)
        card = self.by_link()["1"]
        self.assertEqual((card["description"].strip(), "unread" in card), (POSTING.strip(), False))
        self.assertEqual(len(glob.glob(os.path.join(self.run_dir, "cards", "*.json"))), 1)

    def test_a_headless_page_with_no_posting_element_or_a_challenge_stays_unread(self):
        self.listed(self.job(1), self.job(2))
        self.rendered["https://jobs.example.com/1"] = page(block="", url="https://jobs.example.com/1")
        self.rendered["https://jobs.example.com/2"] = page(title="Just a moment...", status=403)
        self.go(playwright=True)
        cards = self.by_link()
        self.assertEqual(cards["1"]["unread"], "no posting text on the page")
        self.assertIn("refused", cards["2"]["unread"])

    def test_a_site_that_refuses_twice_is_left_alone(self):
        jobs = [self.job(n) for n in range(6)]
        for job in jobs:
            self.errors[job["link"]] = "json_ld: curl: (22) The requested URL returned error: 429"
        self.listed(*jobs)
        with mock.patch.object(no_text.script_cards, "WORKERS", 1):
            self.go(playwright=True)
        self.assertEqual((len(self.read_links), self.opened, len(self.by_link())), (2, [], 6))

    def test_a_paused_site_is_held_with_no_request(self):
        self.listed(self.job(1, company="Acme"))
        self.go("--paused", "example.com", playwright=True)
        card = self.by_link()["1"]
        self.assertEqual((self.read_links, self.fetched, self.opened), ([], [], []))
        self.assertEqual(card["origin"]["status"], "paused")

    def test_a_resumed_run_reads_nothing_twice(self):
        self.listed(self.job(1))
        self.go()
        self.read_links.clear()
        out = self.go()
        self.assertEqual(self.read_links, [])
        self.assertIn("1 unread", out)

    def test_a_title_to_be_decided_by_its_text_keeps_the_mark_and_is_not_judged_unread(self):
        self.listed(self.job(1, "Mobile Engineer"))
        self.go()
        self.assertIs(self.by_link()["1"]["check_description"], True)
        with mock.patch.object(target_rule, "fetch_text", lambda link: self.fail("read again")):
            quiet(target_rule.check, self.run_dir, target_rule.load(), True)
        self.assertNotIn("to_decide", self.by_link()["1"])


class Held(RunCase):
    UNREAD = {"description": "", "unread": "no script reads it", "empresa": "Acme"}

    def create(self, *flags):
        with mock.patch.object(create_opportunities, "index_items", return_value=[]), \
                mock.patch.object(create_opportunities, "live_properties", return_value={"properties": {}}), \
                mock.patch.object(create_opportunities, "create") as made, \
                mock.patch.object(create_opportunities, "DRY", False), \
                mock.patch.object(create_opportunities, "LIVE", None), \
                mock.patch("sys.argv", ["create_opportunities.py", self.run_dir, "--dry-run", *flags]), \
                self.assertRaises(SystemExit):
            made.return_value = {"id": "p", "url": ""}
            self.out = quiet(create_opportunities.main)
        return made

    def test_an_unread_card_is_held_and_never_a_page_nor_filed_as_dropped(self):
        for verdict in (None, "new"):
            with self.subTest(verdict=verdict):
                self.card("a", verdict=verdict, **self.UNREAD)
                made = self.create()
                made.assert_not_called()
                with open(os.path.join(self.run_dir, "held.tsv")) as f:
                    self.assertIn("not read: no script reads it", f.read())
        quiet(rejected.collect, self.run_dir)
        self.assertEqual(rejected.rows(), [])
        self.assertEqual(len(self.cards()), 1)

    def test_a_new_card_no_briefer_handled_is_held(self):
        self.card("a", verdict="new", description="d", empresa="Acme", origin={"status": "direct"})
        self.create().assert_not_called()
        with open(os.path.join(self.run_dir, "held.tsv")) as f:
            self.assertIn("not briefed", f.read())

    def test_an_unread_card_is_compared_with_no_other(self):
        base = {"title": "Acme → iOS Engineer", "empresa": "Acme"}
        self.card("a", link="https://acme.example/jobs/1", **base, description="", unread="why")
        self.card("b", link="https://acme.example/jobs/2", **base, description=POSTING)
        self.card("c", link="https://acme.example/jobs/2", **base, description="", unread="why")
        with mock.patch.object(sweep_candidates, "index_items", return_value=[]), \
                mock.patch("sys.argv", ["sweep_candidates.py", self.run_dir]):
            quiet(sweep_candidates.main)
        found = {os.path.basename(p)[:-5]: json.load(open(p))["candidates"]
                 for p in glob.glob(os.path.join(self.run_dir, "cards", "*.json"))}
        self.assertEqual(found, {"a": [], "b": []})


class Refusal(unittest.TestCase):
    def test_the_fetcher_says_which_status_refused_it(self):
        error = no_text.subprocess.CalledProcessError(22, ["curl"], stderr=b"curl: (22) The requested URL returned error: 403")

        def refused(url):
            raise error
        with mock.patch.object(fetch_posting, "FETCHERS", (refused,)), \
                mock.patch.object(sys, "argv", ["fetch_posting.py", "https://jobs.example.com/1"]), \
                mock.patch("sys.stderr") as err, self.assertRaises(SystemExit):
            quiet(fetch_posting.main)
        self.assertRegex("".join(c.args[0] for c in err.write.call_args_list), no_text.REFUSED)


if __name__ == "__main__":
    unittest.main()
