"""board_probe.py: a company's boards by name and by its site, with every request faked."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "source-check" / "scripts"))
import board_probe  # noqa: E402

SITE = "https://www.acme.example.com"
GH = "https://boards-api.greenhouse.io/v1/boards/%s"


def web(pages):
    """A fake `get`: an address not in `pages` answers 404; every request is kept in `get.asked`."""
    asked = []

    def get(url, headers=None):
        asked.append(url)
        value = pages.get(url, (404, url, ""))
        return value if isinstance(value, tuple) else (200, url, value)
    get.asked = asked
    return get


def jobs(n, url="https://job-boards.greenhouse.io/acme/jobs/1"):
    return json.dumps({"jobs": [{"title": "Nurse", "absolute_url": url}] * n})


def greenhouse(slug, name, n=2, **extra):
    return dict({GH % slug + "/jobs": jobs(n), GH % slug: json.dumps({"name": name})}, **extra)


def probe(pages, name="Acme", website=None):
    return board_probe.Probe(web(pages)).lead({"name": name, "website": website})


class ByName(unittest.TestCase):
    def test_a_board_under_the_name_is_confirmed_by_its_own_name(self):
        got = probe(greenhouse("acme", "Acme, Inc.", 3), "Acme Ltd")
        self.assertEqual(got["boards"], [{"system": "greenhouse", "slug": "acme", "name": "Acme, Inc.", "jobs": 3,
                                          "url": "https://job-boards.greenhouse.io/acme", "by": "name", "confirmed": True}])
        self.assertIsNone(got["site_status"])

    def test_a_board_that_only_shares_the_address_is_a_clue(self):
        got = probe(greenhouse("acme", "Acme Robotics"))
        self.assertEqual([b["confirmed"] for b in got["boards"]], [False])

    def test_a_board_with_no_name_is_a_clue_unless_it_links_to_the_companys_domain(self):
        address = "https://api.ashbyhq.com/posting-api/job-board/acme"
        plain = {address: json.dumps({"jobs": [{}]})}
        linked = {address: json.dumps({"jobs": [{"jobUrl": SITE + "/openings/1"}]})}
        self.assertFalse(probe(plain, website=SITE)["boards"][0]["confirmed"])
        self.assertTrue(probe(linked, website=SITE)["boards"][0]["confirmed"])

    def test_a_single_generic_word_is_never_confirmed_by_its_name(self):
        got = probe(greenhouse("digital", "Digital"), "Digital")
        self.assertEqual([b["confirmed"] for b in got["boards"]], [False])

    def test_an_empty_answer_is_no_board(self):
        empty = {"https://api.smartrecruiters.com/v1/companies/acme/postings?limit=1": '{"totalFound": 0, "content": []}',
                 "https://acme.bamboohr.com/careers/list": "<html>not a list</html>"}
        self.assertEqual(probe(empty)["boards"], [])

    def test_the_slugs_come_from_the_whole_name_and_the_domain(self):
        self.assertEqual(board_probe.slugs("Açme Care Group", "https://careers.acmehealth.example.com"),
                         ["acmecaregroup", "acme-care-group", "acmecare", "acme-care", "acmehealth"])
        self.assertEqual(board_probe.slugs("Acme", "https://www.linkedin.com/company/other"), ["acme"])

    def test_a_system_that_keeps_refusing_is_given_up_and_named(self):
        asked = []

        def get(url, headers=None):
            asked.append(url)
            return (429 if "greenhouse" in url else 404), url, ""
        with mock.patch.object(board_probe, "REFUSAL_WAIT", 0), tempfile.TemporaryDirectory() as tmp:
            leads = Path(tmp) / "leads.json"
            leads.write_text(json.dumps([{"name": "Lead %d" % i} for i in range(12)]))
            said = board_probe.run(leads, Path(tmp) / "out.jsonl", get=get)
        self.assertIn("Given up after repeated 429, not asked for every lead: greenhouse", said)
        self.assertLessEqual(sum("greenhouse" in u for u in asked), board_probe.MAX_REFUSALS + board_probe.PER_SYSTEM)

    def test_every_board_page_the_shared_reader_covers_is_one_it_reads(self):
        for system, (_, page, _) in board_probe.SYSTEMS.items():
            if system in ("personio", "pinpoint", "pandape", "factorial", "getonbrd", "zoho", "zoho-eu", "zoho-in"):
                continue
            with self.subTest(system):
                self.assertTrue(any(re.search(p, page % "acme") for p, _, _ in board_probe.ats_list.BOARDS))


class BySite(unittest.TestCase):
    HOME = '<a href="/careers">Work with us</a><a href="https://www.linkedin.com/company/acme/jobs">Jobs</a>'

    def test_a_board_linked_from_a_careers_page_is_confirmed_whatever_it_is_called(self):
        pages = greenhouse("acmehq", "Another Name")
        pages.update({SITE: self.HOME,
                      SITE + "/careers": '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acmehq"></script>'
                                         '<a href="https://acme.icims.com/jobs/1/job">Apply</a>'})
        get = web(pages)
        got = board_probe.Probe(get).lead({"name": "Acme", "website": SITE})
        self.assertEqual((got["site_status"], got["careers_pages"]), (200, [SITE + "/careers"]))
        self.assertEqual([(b["system"], b["slug"], b["jobs"], b["by"], b["confirmed"]) for b in got["boards"]],
                         [("greenhouse", "acmehq", 2, "site", True), ("icims.com", None, None, "site", True)])
        self.assertFalse([u for u in get.asked if "linkedin.com" in u])

    def test_a_document_or_a_vendors_home_page_is_not_a_board(self):
        pages = {SITE: '<a href="https://docs.google.com/document/d/abc">Policy</a><a href="https://hibob.com/">Powered by</a>'}
        self.assertEqual(probe(pages, website=SITE)["boards"], [])

    def test_a_board_found_both_ways_is_listed_once_as_the_sites(self):
        pages = greenhouse("acme", "Acme")
        pages[SITE] = '<a href="https://job-boards.greenhouse.io/acme">Openings</a>'
        got = probe(pages, website=SITE)
        self.assertEqual([(b["slug"], b["by"]) for b in got["boards"]], [("acme", "site")])

    def test_a_refusal_ends_the_site(self):
        get = web({SITE: (403, SITE, "")})
        got = board_probe.Probe(get).lead({"name": "Acme", "website": SITE})
        self.assertEqual((got["site_status"], got["careers_pages"]), (403, []))
        self.assertEqual([u for u in get.asked if "acme.example.com" in u], [SITE])

    def test_curl_is_never_told_to_skip_the_certificate(self):
        with mock.patch.object(board_probe.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=b"body\n200 " + SITE.encode())
            self.assertEqual(board_probe.get(SITE), (200, SITE, "body"))
        command = run.call_args[0][0]
        self.assertNotIn("-k", command)
        self.assertNotIn("--insecure", command)


class Run(unittest.TestCase):
    def test_a_stopped_run_goes_on_where_it_was(self):
        with tempfile.TemporaryDirectory() as tmp:
            leads, out = Path(tmp) / "leads.json", Path(tmp) / "out.jsonl"
            leads.write_text(json.dumps([{"name": "Acme"}, {"name": "Globex"}, {"name": "Globex"}, {"website": SITE}]))
            out.write_text('{"name": "Acme", "boards": []}\n{"name": "Glo')
            get = web(greenhouse("globex", "Globex"))
            said = board_probe.run(leads, out, get=get)
            lines = out.read_text().splitlines()
        self.assertEqual(said, "1 leads probed (1 already done): 1 with a board, 1 of them confirmed")
        self.assertEqual(json.loads(lines[-1])["name"], "Globex")
        self.assertFalse([u for u in get.asked if "acme" in u])


if __name__ == "__main__":
    unittest.main()
