"""origin.py: which page is the posting's origin, with every request faked."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "skills", "job-sweep", "scripts"))
import origin  # noqa: E402

GH = "https://boards.greenhouse.io/acme/jobs/4481234567"
UUID = "0a1b2c3d-1111-2222-3333-444455556666"
LEVER = "https://jobs.lever.co/acme/" + UUID


def web(pages):
    """A fake `get`: an address not in `pages` answers 404, and every request is kept in `web.asked`."""
    asked = []

    def get(url):
        asked.append(url)
        value = pages.get(url, (404, url, ""))
        return value if isinstance(value, tuple) else (200, url, value)
    get.asked = asked
    return get


class FindTest(unittest.TestCase):
    def test_a_posting_on_a_shipped_sources_hiring_system_is_direct(self):
        for url in ("https://acme.vagas.solides.com.br/vaga/970984",
                    "https://www.jobs.nhs.uk/candidate/jobadvert/A1583-26-00001"):
            with self.subTest(url):
                get = web({})
                self.assertEqual(origin.find(url + "?utm_source=x", "Acme → Nurse", True, get=get)["url"], url)
                self.assertEqual(get.asked, [])

    def test_the_nhs_beta_address_is_the_same_posting(self):
        got = origin.find("https://beta.jobs.nhs.uk/candidate/jobadvert/A1", get=web({}))
        self.assertEqual(got["url"], "https://www.jobs.nhs.uk/candidate/jobadvert/A1")

    def test_workables_job_board_is_not_the_companys_posting(self):
        board = "https://jobs.workable.com/view/abc"
        get = web({board: '<a href="https://apply.workable.com/acme/j/0123456789/">Apply now</a>'})
        got = origin.find(board, "Acme → Nurse", True, get=get)
        self.assertEqual((got["status"], got["url"]), ("found", "https://apply.workable.com/acme/j/0123456789/"))
        self.assertEqual(get.asked, [board])

    def test_a_company_whose_name_ends_in_jobs_is_still_on_a_hiring_system(self):
        url = "https://acmejobs.workable.com/j/0123456789"
        self.assertEqual(origin.find(url, get=web({}))["status"], "direct")

    def test_a_whatjobs_link_is_left_to_the_agent_without_a_request(self):
        get = web({})
        got = origin.find("https://de.whatjobs.com/pub_api__cpl__1__2?utm_source=x", "Acme → Nurse", True, get=get)
        self.assertEqual((got["status"], get.asked), ("agent", []))

    def test_a_hiring_system_link_is_the_origin_without_a_request(self):
        get = web({})
        self.assertEqual(origin.find(GH + "?utm_source=x", get=get)["status"], "direct")
        self.assertEqual(get.asked, [])

    def test_an_aggregator_is_followed_to_the_hiring_system(self):
        got = origin.find("https://jobicy.com/jobs/1", "Acme → iOS Engineer", True,
                          get=web({"https://jobicy.com/jobs/1": f'<a href="{GH}?utm_source=jobicy">Apply now</a>'}))
        self.assertEqual((got["status"], got["url"], got["hops"]), ("found", GH, ["https://jobicy.com/jobs/1"]))

    def test_the_employers_page_hands_over_to_its_hiring_system(self):
        page = "https://careers.acme.com/jobs/ios-engineer"
        got = origin.find(page, "Acme → iOS Engineer", get=web({page: f'<h1>iOS Engineer</h1><a href="{GH}">Apply</a>'}))
        self.assertEqual((got["status"], got["url"]), ("found", GH))

    def test_an_employers_page_with_its_own_form_is_the_origin(self):
        page = "https://careers.acme.com/jobs/ios-engineer"
        self.assertEqual(origin.find(page, "Acme → iOS Engineer", True, get=web({page: "<div id=root></div>"}))["status"], "direct")

    def test_a_home_page_or_a_list_is_never_an_origin(self):
        for page in ("https://acme.com/", "https://acme.com/en/careers"):
            self.assertEqual(origin.find(page, "Acme → iOS Engineer", get=web({page: "<h1>iOS Engineer</h1>"}))["status"], "agent")

    def test_a_paused_site_is_never_requested_not_even_by_a_redirect(self):
        get = web({"https://jobicy.com/jobs/1": (200, "https://www.linkedin.com/jobs/view/1", "")})
        self.assertEqual(origin.find("https://jobicy.com/jobs/1", "A → B", True, ["linkedin.com"], get)["status"], "paused")
        self.assertEqual(get.asked, ["https://jobicy.com/jobs/1"])
        self.assertEqual(origin.find("https://lnkd.in/abc", "A → B", False, ["linkedin.com"], get)["status"], "paused")
        self.assertEqual(len(get.asked), 1)

    def test_gone_and_blocked(self):
        page = "https://jobicy.com/jobs/1"
        self.assertEqual(origin.find(page, get=web({}))["status"], "gone")
        self.assertEqual(origin.find(page, get=web({page: (403, page, "")}))["status"], "agent")

    def test_a_malformed_address_in_the_page_is_skipped(self):
        page = "https://careers.acme.com/jobs/ios-engineer"
        got = origin.find(page, "Acme → iOS Engineer", get=web({page: '<a href="https://[bad">Apply</a> https://[bad/1234'}))
        self.assertEqual(got["status"], "direct")


class NamesRoleTest(unittest.TestCase):
    def test_a_role_of_one_rung_word_is_not_any_page(self):
        self.assertFalse(origin.names_role("Acme → Principal", "https://acme.example.com/p/1", "<title>Cook</title>"))
        self.assertTrue(origin.names_role("Acme → Principal", "https://acme.example.com/p/1", "<h1>Principal</h1>"))


class CompanyBoardTest(unittest.TestCase):
    def board(self, jobs):
        return web({"https://api.ashbyhq.com/posting-api/job-board/zopa": json.dumps({"jobs": [
            {"title": t, "jobUrl": u, "location": place} for t, u, place in jobs]})})

    def test_only_the_exact_title_counts(self):
        get = self.board([("Senior iOS Engineer", "https://jobs.ashbyhq.com/zopa/1", "London"),
                          ("iOS Engineer", "https://jobs.ashbyhq.com/zopa/2", "London")])
        self.assertEqual([j["url"] for j in origin.on_company_board("Zopa Bank → Senior iOS Engineer", get)],
                         ["https://jobs.ashbyhq.com/zopa/1"])
        self.assertEqual(origin.on_company_board("Zopa Bank → Staff iOS Engineer", get), [])
        self.assertEqual(origin.on_company_board("Senior iOS Engineer", get), [])

    def test_one_copy_is_the_origin_and_several_are_left_to_the_agent(self):
        blocked = {"status": "agent", "url": None, "hops": [], "why": "HTTP 403"}
        one = [{"title": "T", "location": "London", "url": "https://jobs.ashbyhq.com/zopa/1"}]
        with mock.patch.object(origin, "find", lambda *a, **k: dict(blocked)):
            with mock.patch.object(origin, "on_company_board", lambda t: one):
                self.assertEqual(origin.resolve("https://x.io/1", "Zopa → T")["status"], "found")
            with mock.patch.object(origin, "on_company_board", lambda t: one * 2):
                got = origin.resolve("https://x.io/1", "Zopa → T")
        self.assertEqual((got["status"], len(got["candidates"])), ("agent", 2))


class LinkTest(unittest.TestCase):
    def test_posting_url(self):
        for url, want in (("https://jobs.lever.co/a/1/apply?utm_source=x&gh_jid=7", "https://jobs.lever.co/a/1?gh_jid=7"),
                          ("https://job-boards.greenhouse.io/embed/job_app?token=824&for=coin", "https://job-boards.greenhouse.io/coin/jobs/824"),
                          ("https://Boards.Greenhouse.io/embed/job_app?token=824&for=coin", "https://job-boards.greenhouse.io/coin/jobs/824"),
                          ("https://othergreenhouse.io/embed/job_app?token=824&for=coin", "https://othergreenhouse.io/embed/job_app?token=824&for=coin"),
                          ("https://acme.com/jobs#ios-developer", "https://acme.com/jobs#ios-developer"),
                          ("https://acme.com/jobs/1#apply", "https://acme.com/jobs/1")):
            self.assertEqual(origin.posting_url(url), want)


class HiddenPostingTest(unittest.TestCase):
    def test_the_posting_in_the_pages_data(self):
        for markup, want in (
                ('"u":"https:\\/\\/boards.greenhouse.io\\/embed\\/job_app?for=acme\\u0026token=4481234"',
                 "https://job-boards.greenhouse.io/acme/jobs/4481234"),
                ('<iframe src="https://boards.greenhouse.io/embed/job_app?token=4481234&amp;for=acme">',
                 "https://job-boards.greenhouse.io/acme/jobs/4481234"),
                ('"https://boards.greenhouse.io/embed/job_app?token=4481234"',
                 "https://boards.greenhouse.io/embed/job_app?token=4481234"),
                ('"https://acme.breezy.hr/p/0a1b2c-nurse/apply"', "https://acme.breezy.hr/p/0a1b2c-nurse"),
                ('"https://acme.applytojob.com/apply/AbCdEfGhIj/Nurse"', "https://acme.applytojob.com/apply/AbCdEfGhIj/Nurse"),
                ('"https://acme.peopleforce.io/careers/apply/x7Yk2pQ"', "https://acme.peopleforce.io/careers/apply/x7Yk2pQ"),
                ('"https://board.example/out?id=1&url=https://jobs.lever.co/acme/%s"' % UUID, LEVER),
                ('<a href="https://board.example/out?id=1&amp;url=https://jobs.lever.co/acme/%s">' % UUID, LEVER),
                ('"https://board.example/out?id=1&url=https%%3A%%2F%%2Fjobs.lever.co%%2Facme%%2F%s"' % UUID, LEVER),
                ('"https://board.example/out?url=https://jobs.lever.co/acme/%s"' % UUID, LEVER),
                ('"https://boards.greenhouse.io/embed/job_app?token=4481234" "https://boards.greenhouse.io/acme/jobs/4481234"',
                 "https://boards.greenhouse.io/acme/jobs/4481234"),
                ('"https://careers-acme.icims.com/jobs/1234/nurse/job?in_iframe=1&amp;utm_source=x" '
                 '"https://careers-acme.icims.com/jobs/1234/nurse/job"', "https://careers-acme.icims.com/jobs/1234/nurse/job"),
                ('"https://boards.eu.greenhouse.io/embed/job_app?for=acme&token=4481234"',
                 "https://job-boards.eu.greenhouse.io/acme/jobs/4481234")):
            with self.subTest(markup):
                self.assertEqual(origin.hidden_posting(markup), want)

    def test_two_postings_images_and_api_addresses_are_none(self):
        for markup in (
                '"https://acme.breezy.hr/p/0a1b2c-nurse" "https://acme.breezy.hr/p/9f8e7d-cook"',
                '"https://boards.greenhouse.io/embed/job_app?for=acme\\u0026token=1111111" '
                '"https://boards.greenhouse.io/embed/job_app?for=acme\\u0026token=2222222"',
                '"https://boards-api.greenhouse.io/v1/boards/acme/jobs/4481234"',
                '"https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/x/job/Nurse_4481234"',
                '"https://cdn.greenhouse.io/logos/4481234"', '"https://boards.greenhouse.io/logos/4481234.png"',
                '"https://acme.applytojob.com/apply/application"', '"https://acme.breezy.hr/p/privacy-policy"',
                '"https://acme.applytojob.com/apply/categories"', '"https://acme.applytojob.com/apply/Categories"',
                '"https://1800flowers.icims.com/jobs/search"', '"https://team2024.teamtailor.com/privacy"'):
            with self.subTest(markup):
                self.assertIsNone(origin.hidden_posting(markup))


class RetryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_dir = folder.name
        os.makedirs(os.path.join(self.run_dir, "cards"))

    def card(self, name, **fields):
        card = dict({"title": "Nurse", "link": "https://jobicy.com/jobs/" + name, "aggregator": True}, **fields)
        with open(os.path.join(self.run_dir, "cards", name + ".json"), "w") as f:
            json.dump(card, f)

    def read(self, name):
        with open(os.path.join(self.run_dir, "cards", name + ".json")) as f:
            return json.load(f)

    def run_origin(self, *extra):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["origin.py", "run", self.run_dir, *extra]), \
                contextlib.redirect_stdout(out):
            origin.main()
        return out.getvalue()

    def test_only_cards_left_to_the_agent_and_named_since_are_looked_at_again(self):
        left = {"status": "agent", "url": None, "hops": [], "why": "no apply link"}
        self.card("named", title="Acme → Nurse", verdict="new", origin=left)
        self.card("unnamed", origin=left)
        self.card("skipped", title="Acme → Nurse", verdict="skip", origin=left)
        self.card("known", title="Acme → Nurse", verdict="same-origin", origin=left)
        self.card("merged", title="Acme → Nurse", verdict="merge", origin=left)
        self.card("made", title="Acme → Nurse", created={"id": "1"}, origin=left)
        self.card("settled", title="Acme → Nurse", origin=dict(left, status="gone"))
        self.card("fresh", title="Acme → Nurse")
        found = {"status": "found", "url": GH, "hops": [], "why": "x"}
        with mock.patch.object(origin, "resolve", return_value=found) as resolve:
            out = self.run_origin("--retry")
            self.assertEqual(resolve.call_count, 1)
            self.run_origin("--retry")
            self.assertEqual(resolve.call_count, 1)
        self.assertIn("1 of 8 cards looked at again: 1 found", out)
        card = self.read("named")
        self.assertEqual((card["link"], card["via"]), (GH, ["https://jobicy.com/jobs/named"]))
        self.assertNotIn("origin", self.read("fresh"))

    def test_a_card_still_open_is_not_asked_a_third_time(self):
        self.card("a", title="Acme → Nurse", origin={"status": "agent", "url": None, "hops": [], "why": "no apply link"})
        left = {"status": "agent", "url": None, "hops": [], "why": "no apply link"}
        with mock.patch.object(origin, "resolve", return_value=left) as resolve:
            self.run_origin("--retry")
            self.run_origin("--retry")
        self.assertEqual(resolve.call_count, 1)

    def test_a_card_named_from_the_start_is_not_looked_at_again(self):
        self.card("a", title="Acme → Nurse")
        left = {"status": "agent", "url": None, "hops": [], "why": "no apply link"}
        with mock.patch.object(origin, "resolve", return_value=left) as resolve:
            self.run_origin()
            self.run_origin("--retry")
        self.assertEqual(resolve.call_count, 1)

    def test_a_refused_page_is_not_requested_again_only_the_companys_board(self):
        self.card("a", title="Acme → Nurse",
                  origin={"status": "agent", "url": None, "hops": [], "why": "HTTP 403 at https://jobicy.com/jobs/a"})
        with mock.patch.object(origin, "find") as find, mock.patch.object(
                origin, "on_company_board", return_value=[{"title": "Nurse", "location": "", "url": GH}]):
            self.run_origin("--retry")
        find.assert_not_called()
        self.assertEqual(self.read("a")["link"], GH)

    def test_linkedins_own_refusal_counts_too(self):
        self.card("a", title="Acme → Nurse",
                  origin={"status": "agent", "url": None, "hops": [], "why": "HTTP 999 at https://jobicy.com/jobs/a"})
        with mock.patch.object(origin, "find") as find, \
                mock.patch.object(origin, "on_company_board", return_value=[]):
            self.run_origin("--retry")
        find.assert_not_called()


class RunTest(unittest.TestCase):
    def test_a_found_origin_replaces_the_link_and_is_cached(self):
        with tempfile.TemporaryDirectory() as run:
            os.makedirs(os.path.join(run, "cards"))
            path, cache = os.path.join(run, "cards", "a.json"), os.path.join(run, "cache.json")

            def once():
                with open(path, "w") as f:
                    json.dump({"title": "Acme → iOS", "link": "https://jobicy.com/jobs/1", "aggregator": True}, f)
                with mock.patch.object(sys, "argv", ["origin.py", "run", run, "--cache", cache]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    origin.main()
                with open(path) as f:
                    return json.load(f)

            found = {"status": "found", "url": GH, "hops": ["https://jobicy.com/jobs/1"], "why": "x"}
            with mock.patch.object(origin, "resolve", return_value=found) as resolve:
                self.assertEqual((once()["link"], once()["via"]), (GH, ["https://jobicy.com/jobs/1"]))
                self.assertEqual(resolve.call_count, 1)


if __name__ == "__main__":
    unittest.main()
