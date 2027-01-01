"""No posting disappears: what the scripts got no text for is read by a cheap way or held as an unread card."""
import glob
import json
import os
import socket
import sys
import unittest
from unittest import mock

from test_check_description import quiet
from test_rejected import RunCase

import carry_held
import create_opportunities
import fetch_posting
import fold_cards
import headless_page
import mode_level
import no_text
import origin
import public_address
import refine_cards
import rejected
import script_cards
import sweep_candidates
import target_rule

RULES = ("| Target terms | `ios` |\n| Other-stack terms | `android` |\n| Excluded terms | `flutter` |\n"
         "| Check-the-description terms | `mobile` |\n")
POSTING = "Build the app. " * 40


def page(**over):
    return {"status": 200, "url": "https://jobs.example.com/ios-engineer", "title": "iOS Engineer", "password": False,
            "html": "<h1>iOS Engineer</h1>", "block": f"<p>{POSTING}</p>", **over}


class NoTextCase(RunCase):
    def setUp(self):
        super().setUp()
        self.write("rules.md", RULES)
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        self.texts, self.errors, self.boards, self.rendered = {}, {}, {}, {}
        self.read_links, self.fetched, self.opened, self.closed = [], [], [], {}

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
            return ({"text": text, **self.closed.get(link, {})} if text else None), self.errors.get(link, "")

        def fetch(url):
            self.fetched.append(url)
            return (200, url, self.boards[url]) if url in self.boards else (404, url, "")

        def render(link, blocked):
            self.opened.append(link)
            return self.rendered.get(link)
        with mock.patch.object(no_text, "PAUSE", 0), mock.patch.object(no_text, "read", read), \
                mock.patch.object(no_text, "render", render), mock.patch.object(no_text.origin, "fetch", fetch), \
                mock.patch.object(no_text, "public", lambda url: True), \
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



class NoText(NoTextCase):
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


class Again(NoTextCase):
    """Two runs, and a run again."""

    LINK, ORIGINAL = "https://jobs.example.com/1", "https://job-boards.greenhouse.io/acme/jobs/9"

    def earlier(self, **fields):
        """The card of yesterday's run, carried into this one."""
        card = script_cards.card_of({"name": "Board"}, self.job(1, company="Acme"), {"text": fields.pop("text", "")})
        card.update(fields)
        run = self.folder("run-2026-12-15")
        with open(os.path.join(run, "cards", card["slug"] + ".json"), "w") as f:
            json.dump(card, f)
        self.carry()

    def carry(self):
        with mock.patch("sys.argv", ["carry_held.py", self.run_dir]):
            return quiet(carry_held.main)

    def all(self):
        out = []
        for path in sorted(glob.glob(os.path.join(self.run_dir, "cards", "*.json"))):
            with open(path) as f:
                out.append(json.load(f))
        return out

    def test_a_carried_card_with_text_is_never_written_over(self):
        self.earlier(text=POSTING, link=self.ORIGINAL, via=[self.LINK], origin={"status": "found"}, verdict="new")
        self.listed(self.job(1, company="Acme"))
        self.go()
        self.assertEqual([(c["link"], c["description"]) for c in self.all()], [(self.ORIGINAL, POSTING)])

    def test_a_carried_unread_card_and_the_same_posting_listed_again_are_one_card(self):
        self.earlier(link=self.ORIGINAL, via=[self.LINK], origin={"status": "found"}, unread="x", verdict="new")
        self.texts[self.ORIGINAL] = POSTING
        self.listed(self.job(1, company="Acme"))
        self.go()
        self.assertEqual([(c["link"], c["description"], c["carried"]) for c in self.all()], [(self.ORIGINAL, POSTING, 1)])

    def test_a_new_card_never_takes_the_path_of_another(self):
        name = script_cards.card_of({"name": "Board"}, self.job(1), {})["slug"] + ".json"
        with open(os.path.join(self.run_dir, "cards", name), "w") as f:
            json.dump({"title": "Other", "link": "https://jobs.example.com/other", "description": "kept"}, f)
        self.listed(self.job(1))
        self.go()
        self.assertEqual(sorted(c["link"][-5:] for c in self.all()), ["com/1", "other"])

    def test_what_a_run_listed_and_stopped_before_reading_is_carried(self):
        before = self.folder("run-2026-12-15")
        os.makedirs(os.path.join(before, "scripts"))
        with open(os.path.join(before, "scripts", "script-results.json"), "w") as f:
            json.dump([{"name": "Board", "type": "", "jobs": [self.job(1, company="Acme"), self.job(2)]}], f)
        with open(os.path.join(before, "scripts", "no-text.tsv"), "w") as f:
            f.write(f"{self.LINK}\tBoard\tiOS Engineer\nhttps://jobs.example.com/2\tBoard\tiOS Engineer\n")
        with open(os.path.join(before, "scripts", "no-text-done.tsv"), "w") as f:
            f.write("https://jobs.example.com/2\tknown\n")
        self.assertIn("CARRIED, never read: Acme → iOS Engineer", self.carry())
        self.texts[self.LINK] = POSTING
        self.listed()
        self.go()
        self.assertEqual([(c["title"], c["description"], c["carried"]) for c in self.all()],
                         [("Acme → iOS Engineer", POSTING, 1)])

    def test_a_posting_given_up_is_not_carded_again_in_that_run(self):
        self.earlier(unread="x", carried=carry_held.MAX_CARRIES)
        self.assertEqual(self.all(), [])
        self.listed(self.job(1, company="Acme"))
        self.go()
        self.assertEqual((self.all(), [row[1] for row in rejected.rows()]), ([], ["unreadable"]))

    def test_the_link_origin_found_is_read_by_a_second_pass(self):
        self.listed(self.job(1, company="Acme"))
        self.go()
        card = self.all()[0]
        path = os.path.join(self.run_dir, "cards", card["slug"] + ".json")
        no_text.write(path, {**card, "link": self.ORIGINAL, "via": [self.LINK], "origin": {"status": "found"}})
        self.texts[self.ORIGINAL] = POSTING
        self.go()
        card = self.all()[0]
        self.assertEqual((card["description"], card["origin_read"], card["origin"]["status"]),
                         (POSTING, self.ORIGINAL, "found"))

    def test_a_carried_card_whose_employers_posting_was_rejected_leaves(self):
        self.earlier(unread="x")
        rejected.record([("closed", self.ORIGINAL, "iOS", "Board")], "2026-12-15")
        self.board()
        self.listed()
        self.go()
        self.assertEqual((self.all(), len(self.cards("cards-rejected"))), ([], 1))

    def board(self, place="Lisbon"):
        self.boards["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = json.dumps(
            {"jobs": [{"title": "iOS Engineer", "id": 9, "absolute_url": "https://boards.greenhouse.io/acme/jobs/9",
                       "location": {"name": place}}]})
        self.texts[self.ORIGINAL] = POSTING

    def test_the_only_copy_of_another_place_is_not_this_posting(self):
        self.board("Berlin")
        self.listed(self.job(1, company="Acme", location="Lisbon, Portugal"))
        self.go()
        self.assertEqual([(c["link"], c["description"]) for c in self.all()], [(self.LINK, "")])

    def test_the_employer_the_posting_names_fills_a_card_without_one(self):
        self.listed(self.job(1))
        self.go()
        self.texts[self.LINK] = POSTING
        os.remove(os.path.join(self.run_dir, "scripts", "no-text-done.tsv"))
        with mock.patch.object(script_cards, "text_of", lambda value: "Acme" if value is None else ""):
            self.go()
        self.assertEqual([(c["empresa"], c["title"]) for c in self.all()], [("Acme", "Acme → iOS Engineer")])

    def test_a_card_with_no_title_stops_nothing(self):
        self.card("a", title=None, description="d")
        self.listed(self.job(1))
        self.assertIn("1 unread", self.go())

    def test_a_markdown_pipeline_asks_its_own_rows(self):
        self.write_notion({})
        self.write("pipeline.md", f"## Opportunities\n\n| Company | Role | Link |\n|---|---|---|\n| Acme | iOS | {self.LINK} |\n")
        self.listed(self.job(1))
        with mock.patch.object(no_text.script_cards, "known", side_effect=AssertionError("Notion asked")):
            with mock.patch.object(no_text, "PAUSE", 0), mock.patch.object(no_text.vagas_index, "closed_pages", return_value=set()):
                self.assertIn("1 already in Notion", quiet(no_text.main, [self.run_dir, "--no-playwright"]))


class Closed(NoTextCase):
    LINK = "https://www.linkedin.com/jobs/view/1"

    def setUp(self):
        super().setUp()
        self.texts[self.LINK] = POSTING
        self.closed[self.LINK] = {"closed": True, "company": "Acme", "location": "Lisbon"}

    def board(self, *places):
        self.boards["https://boards-api.greenhouse.io/v1/boards/acme/jobs"] = json.dumps({"jobs": [
            {"title": "iOS Engineer", "id": 9 + n, "location": {"name": place},
             "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{9 + n}"} for n, place in enumerate(places)]})

    def test_a_closed_posting_gets_no_card_and_is_filed(self):
        self.listed({"link": self.LINK, "title": "iOS Engineer"})
        self.assertIn("1 closed", self.go(playwright=True))
        self.assertEqual((self.by_link(), self.opened), ({}, []))
        self.assertIn(rejected.job_key(self.LINK), rejected.ledger(rejected.run_date(self.run_dir)))

    def test_an_unread_card_found_closed_leaves_the_cards(self):
        self.card("m", link=self.LINK, title="Acme → iOS Engineer", description="", unread="refused")
        self.go()
        self.assertEqual(self.by_link(), {})
        self.assertEqual(len(os.listdir(os.path.join(self.run_dir, "cards-rejected"))), 1)

    def test_one_the_employer_still_lists_is_kept_by_the_name_and_place_on_the_closed_page(self):
        self.board("Porto", "Lisbon")
        self.texts["https://job-boards.greenhouse.io/acme/jobs/10"] = POSTING
        self.listed({"link": self.LINK, "title": "iOS Engineer"})
        self.assertIn("1 by the employer's board", self.go())
        card = self.by_link()["10"]
        self.assertEqual((card["via"], card["empresa"]), ([self.LINK], "Acme"))

    def test_one_the_board_lists_but_nobody_could_read_is_held_not_filed(self):
        self.board("Lisbon")
        self.errors["https://job-boards.greenhouse.io/acme/jobs/9"] = "curl: (22) The requested URL returned error: 503"
        self.listed({"link": self.LINK, "title": "iOS Engineer"})
        self.assertIn("1 unread", self.go())
        card = self.by_link()["9"]
        self.assertEqual((card["empresa"], card["origin"]["status"]), ("Acme", "found"))
        self.assertIn("still lists it", card["unread"])

    def test_copies_that_cannot_be_told_apart_are_held_too(self):
        self.board("Porto", "Faro")
        self.listed({"link": self.LINK, "title": "iOS Engineer"})
        self.assertIn("1 unread", self.go())


class Manners(NoTextCase):
    def test_linkedin_is_asked_once_by_the_whole_run(self):
        jobs = [{"link": f"https://www.linkedin.com/jobs/view/{n}", "title": "iOS Engineer"} for n in range(6)]
        for job in jobs:
            self.errors[job["link"]] = "linkedin_job: curl: (22) The requested URL returned error: 999"
        self.listed(*jobs)
        self.go(playwright=True)
        self.assertEqual((len(self.read_links), self.opened), (1, []))
        self.assertTrue(rejected.linkedin_refused(self.run_dir))

    def test_a_step_refused_before_leaves_linkedin_alone(self):
        rejected.note_linkedin_refusal(self.run_dir)
        link = "https://www.linkedin.com/jobs/view/1"
        self.listed({"link": link, "title": "iOS Engineer"})
        self.go(playwright=True)
        self.card("m", link=link, check_description=True)
        with mock.patch.object(target_rule, "fetch_text", lambda url: self.fail("LinkedIn asked")):
            quiet(target_rule.check, self.run_dir, target_rule.load(), False)
        self.assertEqual((self.read_links, self.opened), ([], []))

    def test_target_rule_asks_linkedin_once_after_a_refusal(self):
        for n in range(3):
            self.card(f"m{n}", link=f"https://www.linkedin.com/jobs/view/{n}", check_description=True)
        asked = []
        with mock.patch.object(target_rule, "fetch_text", lambda url: asked.append(url)):
            quiet(target_rule.check, self.run_dir, target_rule.load(), False)
        self.assertEqual(len(asked), 1)

    def test_a_linkedin_page_is_never_opened_headless(self):
        self.listed({"link": "https://www.linkedin.com/jobs/view/1", "title": "iOS Engineer"})
        self.go(playwright=True)
        self.assertEqual(self.opened, [])

    def test_subdomains_are_one_site_and_the_card_keeps_the_refusal(self):
        jobs = [{"link": f"https://{c}.board.example/jobs/{n}", "title": "iOS Engineer"} for c in "abc" for n in range(4)]
        for job in jobs:
            self.errors[job["link"]] = "x: curl: (22) The requested URL returned error: 503"
        self.listed(*jobs)
        self.go()
        self.assertEqual(len(self.read_links), 2)
        with mock.patch.object(origin, "fetch", side_effect=AssertionError("asked again")), \
                mock.patch.object(origin, "find", side_effect=AssertionError("asked again")), \
                mock.patch("sys.argv", ["origin.py", "run", self.run_dir]):
            quiet(origin.main)
        self.assertEqual({c["origin"]["why"].split(" at ")[0] for c in self.by_link().values()}, {"HTTP 503"})

    def test_a_private_address_is_never_read(self):
        self.listed({"link": "http://10.0.0.1/job", "title": "iOS Engineer"})
        with mock.patch.object(no_text, "read", side_effect=AssertionError("read")):
            with mock.patch.object(no_text, "PAUSE", 0), mock.patch.object(no_text.script_cards, "known", return_value=set()), \
                    mock.patch.object(no_text.vagas_index, "closed_pages", return_value=set()):
                quiet(no_text.main, [self.run_dir, "--no-playwright"])
        self.assertEqual(self.by_link()["job"]["unread"], "not a public web address")

    def test_a_retry_leaves_an_unread_card_out(self):
        unread = {"title": "Acme → iOS", "description": "", "unread": "x", "origin": {"status": "agent"}}
        self.assertFalse(origin.look_again(unread))
        self.assertTrue(origin.look_again({**unread, "description": "d"}))


class Origin(NoTextCase):
    """origin.py and the run's LinkedIn mark."""

    def run_origin(self, fetch, link="https://www.linkedin.com/jobs/view/%d", *args):
        for n in range(5):
            self.card(f"c{n}", title="iOS Engineer", link=link % n)
        with mock.patch.object(origin, "fetch", fetch), mock.patch("sys.argv", ["origin.py", "run", self.run_dir, *args]):
            quiet(origin.main)
        return [json.load(open(p))["origin"]["why"] for p in glob.glob(os.path.join(self.run_dir, "cards", "*.json"))]

    def test_the_first_refusal_stops_the_other_workers(self):
        for status in (999, 403, 429):
            with self.subTest(status=status):
                asked = []
                why = self.run_origin(lambda url: asked.append(url) or (status, url, ""))
                self.assertEqual((len(asked), rejected.linkedin_refused(self.run_dir)), (1, True))
                self.assertEqual(sorted(w.split(" at ")[0] for w in why), sorted([f"HTTP {status}"] + ["HTTP 999"] * 4))
                os.remove(os.path.join(self.run_dir, "scripts", "linkedin-refused"))

    def test_with_the_mark_there_nothing_is_asked(self):
        rejected.note_linkedin_refusal(self.run_dir)
        for link in ("https://www.linkedin.com/jobs/view/%d", "https://lnkd.in/d%d"):
            why = self.run_origin(lambda url: self.fail("asked"), link)
            self.assertEqual({w.split(" at ")[0] for w in why}, {"HTTP 999"})

    def test_a_redirect_to_linkedin_is_covered(self):
        rejected.note_linkedin_refusal(self.run_dir)
        asked = []

        def fetch(url):
            asked.append(url)
            return 200, "https://www.linkedin.com/jobs/view/1", ""
        why = self.run_origin(fetch, "https://jobs.example.com/%d")
        self.assertEqual((len(asked), {w.split(" at ")[0] for w in why}), (5, {"HTTP 999"}))


class Help(NoTextCase):
    def test_asking_for_help_creates_nothing(self):
        for module in (carry_held, create_opportunities, fold_cards, refine_cards, script_cards, sweep_candidates,
                       mode_level):
            for flag in ("-h", "--help"):
                with self.subTest(module=module.__name__, flag=flag), \
                        mock.patch("sys.argv", [module.__name__ + ".py", flag]):
                    self.assertIn("Usage", quiet(module.main))
        self.assertEqual(os.listdir(self.cwd), [])


class Public(unittest.TestCase):
    def test_only_public_web_addresses(self):
        def resolve(host, port, **kw):
            ip = {"public.example": "93.184.216.34", "inside.example": "192.168.0.10", "loop.example": "::1"}[host]
            return [(0, 0, 0, "", (ip, port))]
        with mock.patch.object(socket, "getaddrinfo", resolve):
            self.assertTrue(public_address.public("https://public.example/x"))
            for url in ("https://inside.example/", "http://loop.example/", "ftp://public.example/",
                        "http://user@public.example/", "http://127.0.0.1/", "http://2130706433/", "file:///etc/passwd"):
                self.assertFalse(public_address.public(url), url)


class Unresolved(NoTextCase):
    def test_a_name_that_does_not_resolve_is_not_called_private(self):
        def fail(*args, **kwargs):
            raise socket.gaierror("no such name")
        with mock.patch.object(socket, "getaddrinfo", fail):
            how = no_text.attempt(no_text.Sites(self.run_dir), {}, self.job(1), None, [], None)
        self.assertEqual(how[3], "could not resolve")


class Route:
    """A Playwright route: `answers` maps an address to (status, headers)."""

    def __init__(self, url, answers, navigation=True):
        self.answers, self.asked, self.done = answers, [], None
        self.request = mock.Mock(url=url, is_navigation_request=lambda: navigation, frame=mock.Mock(parent_frame=None))

    def fetch(self, url=None, max_redirects=None):
        assert max_redirects == 0
        url = url or self.request.url
        self.asked.append(url)
        status, headers = self.answers.get(url, (200, {}))
        return mock.Mock(status=status, headers=headers)

    def abort(self):
        self.done = "aborted"

    def fulfill(self, **kwargs):
        self.done = kwargs


class Gate(unittest.TestCase):
    def pass_gate(self, url, answers=(), navigation=True):
        route, seen = Route(url, dict(answers), navigation), {}
        with mock.patch.object(headless_page, "public", lambda u: "10." not in u):
            headless_page.gate(route, ["linkedin.com"], seen)
        return route, seen

    def test_a_blocked_or_private_address_is_never_asked(self):
        for url in ("https://www.linkedin.com/x", "http://10.0.0.1/"):
            route, _ = self.pass_gate(url)
            self.assertEqual((route.done, route.asked), ("aborted", []))

    def test_every_redirect_hop_is_checked(self):
        for target in ("https://www.linkedin.com/x", "http://10.0.0.1/"):
            for navigation in (True, False):
                route, _ = self.pass_gate("https://a.example/", {"https://a.example/": (302, {"location": target})}, navigation)
                self.assertEqual((route.done, route.asked), ("aborted", ["https://a.example/"]))

    def test_a_page_that_redirects_to_itself_is_asked_again_with_no_wait(self):
        route = Route("https://a.example/", {})
        turns = iter([(302, {"location": "/"}), (200, {})])
        route.fetch = lambda url=None, max_redirects=None: mock.Mock(**dict(zip(("status", "headers"), next(turns))))
        seen = {}
        with mock.patch.object(headless_page, "public", lambda u: True):
            headless_page.gate(route, [], seen)
        self.assertEqual((seen, route.done["response"].status), ({"status": 200}, 200))

    def test_an_allowed_redirect_is_followed(self):
        hop = {"https://a.example/": (301, {"location": "/b"})}
        route, seen = self.pass_gate("https://a.example/", hop)
        self.assertEqual(seen["from"], "https://a.example/")
        self.assertIn('location.replace("https://a.example/b")', route.done["body"])
        route, _ = self.pass_gate("https://a.example/", hop, navigation=False)
        self.assertEqual(route.asked, ["https://a.example/", "https://a.example/b"])


class Held(RunCase):
    UNREAD = {"description": "", "unread": "no script reads it", "empresa": "Acme"}

    def create(self, *flags):
        """The pages it asked Notion to make."""
        calls = []

        def api(path, method="GET", body=None):
            calls.append((method, path))
            return {"id": "new1", "url": "https://n/new1", "results": [], "properties": {}}
        with mock.patch.object(create_opportunities, "index_items", return_value=[]), \
                mock.patch.object(create_opportunities, "api", api), \
                mock.patch.object(create_opportunities, "live_properties", return_value={"properties": {}}), \
                mock.patch.object(type(create_opportunities.schema("opportunities")), "problems", lambda *a, **k: []), \
                mock.patch.object(create_opportunities, "DRY", False), \
                mock.patch.object(create_opportunities, "LIVE", None), \
                mock.patch("sys.argv", ["create_opportunities.py", self.run_dir, *flags]), \
                self.assertRaises(SystemExit):
            quiet(create_opportunities.main)
        return [c for c in calls if c == ("POST", "/v1/pages")]

    def one(self, slug):
        with open(os.path.join(self.run_dir, "cards", slug + ".json")) as f:
            return json.load(f)

    def held(self):
        with open(os.path.join(self.run_dir, "held.tsv")) as f:
            return [line.split("\t")[0] + " " + line.rstrip("\n").split("\t")[3] for line in f]

    def test_an_unread_card_is_held_and_never_a_page_nor_filed_as_dropped(self):
        gone = {"status": "gone", "why": "HTTP 404"}   # a 404 to a program may well be open
        self.card("a", **self.UNREAD)
        self.card("b", verdict="new", **self.UNREAD)
        self.card("c", origin=gone, **self.UNREAD)
        self.assertEqual(self.create(), [])
        self.assertEqual(self.held(), [f"{s}.json not read: no script reads it" for s in "abc"])
        self.assertEqual([self.one(s)["held"] for s in "abc"], ["not read: no script reads it"] * 3)
        quiet(rejected.collect, self.run_dir)
        self.assertEqual(rejected.rows(), [])
        self.assertEqual(len(self.cards()), 3)

    def test_one_a_browser_read_as_closed_is_filed_closed(self):
        self.card("a", apply="gone", **self.UNREAD)
        self.create()
        quiet(rejected.collect, self.run_dir)
        self.assertEqual([row[1] for row in rejected.rows()], ["closed"])

    def test_a_new_card_no_briefer_handled_is_held_on_the_card_too(self):
        self.card("a", verdict="new", description="d", empresa="Acme", origin={"status": "direct"})
        self.assertEqual(self.create(), [])
        self.assertEqual((self.held(), self.one("a")["held"]), (["a.json not briefed"], "not briefed"))

    def test_an_unread_card_is_carried_over_two_runs(self):
        self.card("a", run=self.folder("run-2026-12-14"), held="not read: x", origin={"status": "gone"}, **self.UNREAD)
        for day, times in (("run-2026-12-15", 1), ("run-2026-12-17", 2)):
            run = self.folder(day)
            with mock.patch("sys.argv", ["carry_held.py", run]):
                quiet(carry_held.main)
            with open(os.path.join(run, "cards", "a.json")) as f:
                card = json.load(f)
            self.assertEqual((card["carried"], card["unread"], "held" in card, "origin" in card),
                             (times, "no script reads it", False, False))

    def test_an_unread_card_is_compared_with_no_other(self):
        base = {"title": "Acme → iOS Engineer", "empresa": "Acme"}
        self.card("a", link="https://acme.example/jobs/1", **base, description="", unread="why")
        self.card("b", link="https://acme.example/jobs/2", **base, description=POSTING)
        self.card("c", link="https://acme.example/jobs/2", **base, description="", unread="why")
        with mock.patch.object(sweep_candidates, "index_items", return_value=[]), \
                mock.patch("sys.argv", ["sweep_candidates.py", self.run_dir]):
            quiet(sweep_candidates.main)
        found = {name[:-5]: self.one(name[:-5])["candidates"] for name in self.cards()}
        self.assertEqual(found, {"a": [], "b": []})

    def test_fold_and_refine_leave_an_unread_card_alone(self):
        # Two copies of one role of a job site: readable ones would fold into one.
        base = {"title": "Acme → iOS Engineer", "empresa": "Acme", "aggregator": True}
        for module in (fold_cards, refine_cards):
            with self.subTest(module=module.__name__):
                self.card("a", **base, description="", unread="why")
                self.card("b", **base, description=POSTING)
                with mock.patch.object(fold_cards, "index_items", return_value=[]), \
                        mock.patch("sys.argv", [module.__name__ + ".py", self.run_dir]):
                    quiet(module.main)
                self.assertEqual(self.cards(), ["a.json", "b.json"])


class Refusal(unittest.TestCase):
    def test_a_refused_page_is_asked_once_and_a_login_wall_is_a_refusal(self):
        error = no_text.subprocess.CalledProcessError(22, ["curl"], stderr=b"curl: (22) The requested URL returned error: 403")
        with mock.patch.object(fetch_posting.subprocess, "run", side_effect=error) as run:
            for _ in range(2):
                self.assertRaises(no_text.subprocess.CalledProcessError, fetch_posting.get, "https://once.example/1")
        self.assertEqual(run.call_count, 1)
        self.assertIn("=http,https", run.call_args[0][0])
        wall = mock.Mock(stdout=b"<html>", stderr=b"https://www.linkedin.com/authwall?x=1")
        with mock.patch.object(fetch_posting.subprocess, "run", return_value=wall):
            with self.assertRaises(no_text.subprocess.CalledProcessError) as raised:
                fetch_posting.get("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/77")
        self.assertTrue(fetch_posting.refusal(raised.exception))
        fetch_posting._refused.clear()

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
