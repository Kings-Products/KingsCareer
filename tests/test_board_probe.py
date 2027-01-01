"""board_probe.py: a company's boards by name and by its site. Requests are faked; the transport is tried against a
server on this machine."""
import gzip
import http.server
import json
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "source-check" / "scripts"))
import board_probe  # noqa: E402

SITE = "https://www.acme.example.com"
GH = "https://boards-api.greenhouse.io/v1/boards/%s"


def setUpModule():
    patch = mock.patch.dict(getattr(board_probe, "PACE", {}), {"workable": 0})  # no real waits between the fake requests
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def web(pages):
    """A fake `get`: an address not in `pages` answers 404; every request is kept in `get.asked`."""
    asked = []

    def get(url, headers=None, cap=0):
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


def found(line, *keys):
    return [tuple(b[k] for k in keys) for b in line["boards"]]


class ByName(unittest.TestCase):
    def test_a_board_that_only_has_the_companys_name_is_a_clue(self):
        got = probe(greenhouse("acme", "Acme, Inc.", 3), "Acme Ltd", "https://acme.example.org")
        self.assertEqual(got["boards"], [{"system": "greenhouse", "slug": "acme", "name": "Acme, Inc.", "jobs": 3,
                                          "url": "https://job-boards.greenhouse.io/acme", "by": "name",
                                          "confirmed": False, "name_match": True}])

    def test_another_name_does_not_match(self):
        self.assertEqual(found(probe(greenhouse("acme", "Acme Robotics")), "confirmed", "name_match"), [(False, False)])

    def test_a_board_that_links_to_the_companys_domain_is_confirmed(self):
        api = "https://api.ashbyhq.com/posting-api/job-board/acme"
        plain = {api: json.dumps({"jobs": [{}]})}
        linked = {api: json.dumps({"jobs": [{"jobUrl": SITE + "/openings/1"}]})}
        self.assertFalse(probe(plain, website=SITE)["boards"][0]["confirmed"])
        self.assertTrue(probe(linked, website=SITE)["boards"][0]["confirmed"])

    def test_a_single_generic_word_never_matches_by_name(self):
        self.assertEqual(found(probe(greenhouse("digital", "Digital"), "Digital"), "name_match"), [(False,)])

    def test_an_empty_answer_is_no_board(self):
        empty = {"https://api.smartrecruiters.com/v1/companies/acme/postings?limit=1": '{"totalFound": 0, "content": []}',
                 "https://acme.bamboohr.com/careers/list": "<html>not a list</html>"}
        self.assertEqual(probe(empty)["boards"], [])

    def test_the_slugs_come_from_the_whole_name_and_the_domain(self):
        self.assertEqual(board_probe.slugs("Açme Care Group", "https://careers.acmehealth.example.com"),
                         ["acmecaregroup", "acme-care-group", "acmecare", "acme-care", "acmehealth"])
        self.assertEqual(board_probe.slugs("Acme", "https://www.linkedin.com/company/other"), ["acme"])

    def test_every_board_page_the_shared_reader_covers_is_one_it_reads(self):
        for system, (_, page, _) in board_probe.SYSTEMS.items():
            if system in ("personio", "pinpoint", "pandape", "factorial", "getonbrd", "zoho", "zoho-eu", "zoho-in"):
                continue
            with self.subTest(system):
                self.assertTrue(any(re.search(p, page % "acme") for p, _, _ in board_probe.ats_list.BOARDS))


# One invented answer per reader, in the shape the system answers with: (answer, openings, board's own name).
ZOHO = ('<html><head><title>Acme Careers</title></head><body><input type="hidden" value="[{&#34;Posting_Title&#34;:'
        '&#34;Nurse&#34;},{&#34;Posting_Title&#34;:&#34;Baker&#34;}]" id="jobs"></body></html>')
SHAPES = {
    "greenhouse": ({"jobs": [{"id": 1, "title": "Nurse"}], "meta": {"total": 1}}, 1, None),
    "lever": ([{"id": "a", "text": "Nurse"}], 1, None),
    "lever-eu": ([{"id": "a", "text": "Nurse"}], 1, None),
    "ashby": ({"apiVersion": "1", "jobs": [{"title": "Nurse"}]}, 1, None),
    "smartrecruiters": ({"totalFound": 40, "content": [{"name": "Nurse", "company": {"name": "Acme"}}]}, 40, "Acme"),
    "recruitee": ({"offers": [{"title": "Nurse", "company_name": "Acme"}]}, 1, "Acme"),
    "breezy": ([{"name": "Nurse", "company": {"name": "Acme"}}], 1, "Acme"),
    "teamtailor": ('<?xml version="1.0"?><rss><channel><title>Acme</title><item><title>Nurse</title></item></channel></rss>',
                   1, "Acme"),
    "personio": ('<?xml version="1.0"?><workzag-jobs><position><id>7</id><name>Nurse</name></position></workzag-jobs>',
                 1, None),
    "bamboohr": ({"meta": {"totalCount": 1}, "result": [{"id": "1", "jobOpeningName": "Nurse"}]}, 1, None),
    "rippling": ([{"uuid": "a", "name": "Nurse"}], 1, None),
    "pinpoint": ({"data": [{"id": "1", "title": "Nurse"}]}, 1, None),
    "gupy": ('<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"jobs":[{"id":1}],'
             '"careerPage":{"name":"Acme"}}}}</script>', 1, "Acme"),
    "inhire": ({"tenantName": "Acme", "jobsPage": [{"jobId": "1", "displayName": "Nurse"}]}, 1, "Acme"),
    "quickin": ({"docs": [{"_id": "a", "title": "Nurse"}], "limit": 30, "page": 1, "pages": 3, "total": 70}, 70, None),
    "solides": ({"totalPages": 2, "currentPage": 1, "count": 30, "data": [{"id": 1, "title": "Nurse"}]}, 30, None),
    "manatal": ({"count": 32, "next": None, "results": [{"hash": "a", "position_name": "Nurse"}]}, 32, None),
    "pandape": ('<title>ACME - Trabalhe Conosco | Pandapé</title><a href="/Detail/11">a</a><a href="/Detail/12">b</a>',
                2, "ACME - Trabalhe Conosco | Pandapé"),
    "factorial": ('<title>Acme</title><a href="/job_posting/nurse-1">a</a>', 1, "Acme"),
    "getonbrd": ({"data": [{"id": "nurse"}], "meta": {"page": 1, "per_page": 120, "total_pages": 1}}, 1, None),
    "zoho": (ZOHO, 2, "Acme Careers"),
    "zoho-eu": (ZOHO, 2, "Acme Careers"),
    "zoho-in": (ZOHO, 2, "Acme Careers"),
    "workable": ({"name": "Acme", "jobs": [{"title": "Nurse"}]}, 1, "Acme"),
}


class Readers(unittest.TestCase):
    def test_every_system_reads_its_own_shape(self):
        self.assertEqual(sorted(SHAPES), sorted(board_probe.SYSTEMS))
        for system, (answer, count, name) in SHAPES.items():
            with self.subTest(system):
                text = answer if isinstance(answer, str) else json.dumps(answer)
                self.assertEqual(board_probe.SYSTEMS[system][2](text), (count, name))

    def test_one_page_of_a_longer_list_is_not_its_total(self):
        for system, answer in (("quickin", {"docs": [{}], "pages": 3}), ("solides", {"data": [{}], "totalPages": 2}),
                               ("getonbrd", {"data": [{}], "meta": {"total_pages": 4}})):
            with self.subTest(system):
                self.assertIsNone(board_probe.SYSTEMS[system][2](json.dumps(answer))[0])

    def test_a_title_with_the_systems_name_is_still_the_companys(self):
        self.assertTrue(board_probe.same_name("Acme", "ACME - Trabalhe Conosco | Pandapé"))
        self.assertTrue(board_probe.same_name("Acme S.A.", "ACME S.A. - Trabalhe Conosco | Pandapé"))


class BySite(unittest.TestCase):
    HOME = '<a href="/careers">Work with us</a><a href="https://www.linkedin.com/company/acme/jobs">Jobs</a>'

    def test_the_only_board_of_a_careers_page_is_confirmed_whatever_it_is_called(self):
        pages = greenhouse("acmehq", "Another Name")
        pages.update({SITE: self.HOME,
                      SITE + "/careers": '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acmehq"></script>'
                                         '<a href="https://acme.icims.com/jobs/1/job">Apply</a>'})
        get = web(pages)
        got = board_probe.Probe(get).lead({"name": "Acme", "website": SITE})
        self.assertEqual((got["site_status"], got["careers_pages"]), (200, [SITE + "/careers"]))
        self.assertEqual(found(got, "system", "slug", "jobs", "confirmed"),
                         [("greenhouse", "acmehq", 2, True), ("icims.com", None, None, False)])
        self.assertFalse([u for u in get.asked if "linkedin.com" in u])

    def test_a_portfolio_on_the_home_page_is_not_the_companys(self):
        pages = {SITE: '<a href="https://jobs.lever.co/portfolioone">x</a>'}
        self.assertEqual(found(probe(pages, website=SITE), "confirmed"), [(False,)])

    def test_several_boards_with_no_match_are_clues(self):
        pages = {SITE: self.HOME, SITE + "/careers": '<a href="https://jobs.lever.co/clientone">x</a>'
                                                     '<a href="https://jobs.lever.co/clienttwo">y</a>'
                                                     '<a href="https://jobs.lever.co/acme">z</a>'}
        self.assertEqual(found(probe(pages, website=SITE), "slug", "confirmed"),
                         [("acme", True), ("clientone", False), ("clienttwo", False)])

    def test_a_careers_page_on_another_companys_host_is_not_followed(self):
        get = web({SITE: '<a href="https://partner.example.org/careers">Careers at our partner</a>',
                   "https://partner.example.org/careers": '<a href="https://jobs.lever.co/partner">x</a>'})
        got = board_probe.Probe(get).lead({"name": "Acme", "website": SITE})
        self.assertEqual((got["boards"], got["careers_pages"]), ([], []))
        self.assertNotIn("https://partner.example.org/careers", get.asked)

    def test_a_careers_page_on_a_subdomain_is_the_companys(self):
        page = "https://talent.acme.example.com/careers"
        pages = {SITE: '<a href="%s">Careers</a>' % page, page: '<a href="https://jobs.lever.co/other">x</a>'}
        self.assertEqual(found(probe(pages, website=SITE), "slug", "confirmed"), [("other", True)])

    def test_a_vendors_own_pages_are_not_boards(self):
        home = "".join('<a href="%s">x</a>' % u for u in (
            "https://www.rippling.com/privacy", "https://www.hibob.com/hr-software/", "https://hibob.com/pricing",
            "https://www.lever.co/job-seeker-support/", "https://support.greenhouse.io/hc/en-us",
            "https://docs.google.com/document/d/abc", "https://www.careers-page.com/pricing"))
        self.assertEqual(probe({SITE: home}, website=SITE)["boards"], [])
        self.assertEqual(board_probe.board_of("https://www.careers-page.com/acme")[:2], ("manatal", "acme"))

    def test_a_customers_board_on_the_vendors_main_host_is_kept(self):
        for url in ("https://www.comeet.com/jobs/acme/12.00A",
                    "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=abc",
                    "https://herp.careers/v1/acme", "https://portaldetalentos.senior.com.br/acme",
                    "https://www.jobs.nhs.uk/candidate/search/results?keyword=acme"):
            with self.subTest(url):
                got = probe({SITE: '<a href="%s">Openings</a>' % url}, website=SITE)
                self.assertEqual(found(got, "slug", "url", "confirmed"), [(None, url, False)])
                self.assertIsNone(board_probe.site_url(url))

    def test_a_vendor_that_is_the_lead_still_has_its_careers_page_read(self):
        get = web({"https://rippling.com": '<a href="https://rippling.com/careers">Careers</a>'})
        board_probe.Probe(get).lead({"name": "Rippling", "website": "https://rippling.com"})
        self.assertIn("https://rippling.com/careers", get.asked)

    def test_a_site_on_a_hiring_system_is_a_board_and_not_the_companys_site(self):
        for website in ("https://ats.rippling.com/acme/jobs", "https://jobs.quickin.io/acme", "https://acme.gupy.io"):
            with self.subTest(website):
                self.assertIsNone(board_probe.site_url(website))
                self.assertEqual(board_probe.own_domain(website), "")
        self.assertEqual(board_probe.site_url("https://www.rippling.com"), "https://www.rippling.com")

    def test_a_website_that_is_a_board_is_the_first_clue(self):
        got = probe({}, "Some Name", "https://acmehq.gupy.io")
        self.assertEqual(found(got, "system", "slug", "by", "confirmed"), [("gupy", "acmehq", "site", True)])

    def test_a_regional_host_is_kept(self):
        self.assertEqual(board_probe.board_of("https://acme.na.teamtailor.com/jobs"),
                         ("teamtailor", "acme.na", "https://acme.na.teamtailor.com"))
        self.assertEqual(board_probe.board_of("https://acme.factorialhr.com.br/")[2], "https://acme.factorialhr.com.br")
        self.assertEqual(board_probe.board_of("https://job-boards.eu.greenhouse.io/acme")[2],
                         "https://job-boards.eu.greenhouse.io/acme")
        get = web({})
        board_probe.Probe(get).lead({"name": "Acme", "website": "https://acme.factorialhr.com.br/"})
        self.assertIn("https://acme.factorialhr.com.br/", get.asked)

    def test_a_board_found_both_ways_is_listed_once_as_the_sites(self):
        pages = greenhouse("acme", "Acme")
        pages[SITE] = '<a href="https://job-boards.greenhouse.io/acme">Openings</a>'
        self.assertEqual(found(probe(pages, website=SITE), "slug", "by", "confirmed"), [("acme", "site", True)])

    def test_a_refusal_ends_the_site(self):
        get = web({SITE: (403, SITE, "")})
        got = board_probe.Probe(get).lead({"name": "Acme", "website": SITE})
        self.assertEqual((got["site_status"], got["careers_pages"]), (403, []))
        self.assertEqual([u for u in get.asked if "acme.example.com" in u], [SITE])


def answering(*addresses):
    """A fake getaddrinfo: every name answers with these."""
    return lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in addresses]


class Addresses(unittest.TestCase):
    def test_an_ip_written_out_is_never_asked(self):
        for url in ("http://127.0.0.1/", "http://192.168.0.1/jobs", "http://[::1]/", "http://2130706433/",
                    "http://0x7f.0.0.1/", "http://8.8.8.8/"):
            with self.subTest(url), mock.patch.object(board_probe, "curl") as curl:
                self.assertEqual(board_probe.get(url)[0], 0)
                curl.assert_not_called()

    def test_a_name_that_resolves_to_a_private_address_is_not_asked(self):
        for ips in (("10.0.0.5",), ("127.0.0.1",), ("169.254.169.254",), ("93.184.216.34", "192.168.1.1")):
            with self.subTest(ips), mock.patch.object(socket, "getaddrinfo", answering(*ips)), \
                    mock.patch.object(board_probe, "curl") as curl:
                self.assertEqual(board_probe.get(SITE)[0], 0)
                curl.assert_not_called()

    def test_a_public_name_is_held_to_the_address_that_was_checked(self):
        with mock.patch.object(socket, "getaddrinfo", answering("93.184.216.34")), \
                mock.patch.object(board_probe, "curl", return_value=(200, None, "ok", False)) as curl:
            self.assertEqual(board_probe.get(SITE), (200, SITE, "ok"))
        self.assertEqual(curl.call_args[0][:2], (SITE, "www.acme.example.com:443:93.184.216.34"))

    def test_every_redirect_is_checked_again(self):
        def resolve(host, port, *a, **k):
            return answering("10.0.0.5" if host.startswith("intranet") else "93.184.216.34")(host, port)
        for to in ("http://intranet.example.com/", "http://127.0.0.1/", "https://www.linkedin.com/company/acme",
                   "https://remotive.com/company/acme"):
            with self.subTest(to), mock.patch.object(socket, "getaddrinfo", resolve), \
                    mock.patch.object(board_probe, "curl", return_value=(302, to, "", False)) as curl:
                self.assertEqual(board_probe.get(SITE)[2], "")
                self.assertEqual(curl.call_count, 1)


class Transport(unittest.TestCase):
    """The real curl against a server here, with the address check standing aside."""

    def setUp(self):
        hits = self.hits = []
        pages = self.pages = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                status, headers, body = pages.get(self.path, (404, {}, b""))
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:  # the reader stopped at its cap
                    pass

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.root = "http://board.example.com:%d" % server.server_port
        patch = mock.patch.object(board_probe, "public_addresses", return_value=["127.0.0.1"])
        patch.start()
        self.addCleanup(patch.stop)

    def test_brackets_and_braces_in_an_address_are_one_request(self):
        board_probe.get(self.root + "/careers[1-30]{a,b}")
        self.assertEqual(self.hits, ["/careers[1-30]{a,b}"])

    def test_a_board_answer_above_the_page_cap_is_read_whole(self):
        answer = (" " * 2_000_000 + ZOHO).encode()
        self.pages["/zoho"] = (200, {}, answer)
        self.assertEqual(len(board_probe.get(self.root + "/zoho", cap=board_probe.MAX_BOARD)[2]), len(answer.decode()))
        self.assertEqual(len(board_probe.get(self.root + "/zoho")[2]), board_probe.MAX_PAGE)

    def test_a_download_that_unpacks_past_the_cap_stops(self):
        self.pages["/bomb"] = (200, {"Content-Encoding": "gzip"}, gzip.compress(b"0" * 5_000_000))
        with mock.patch.object(board_probe, "MAX_PAGE", 1000):
            self.assertEqual(board_probe.get(self.root + "/bomb", cap=200_000), (board_probe.TOO_BIG, self.root + "/bomb", ""))
            self.assertEqual(board_probe.get(self.root + "/bomb", cap=1000)[::2], (200, "0" * 1000))

    def test_a_redirect_with_a_space_or_raw_utf_8_goes_to_the_right_page(self):
        for sent, asked in (("/vagas abertas", "/vagas%20abertas"),
                            ("/posi\u00e7\u00f5es".encode().decode("latin-1"), "/posi%C3%A7%C3%B5es"),
                            ("/posi\u00e7\u00f5es", "/posi%C3%A7%C3%B5es"),  # sent as latin-1
                            ("/a%20b?x=1&y=2", "/a%20b?x=1&y=2")):
            with self.subTest(sent):
                self.pages.update({"/old": (301, {"Location": sent}, b""), asked: (200, {}, b"here")})
                self.assertEqual(board_probe.get(self.root + "/old"), (200, self.root + asked, "here"))

    def test_a_redirect_is_followed_by_hand(self):
        self.pages.update({"/old": (301, {"Location": "/new"}, b""), "/new": (200, {}, b"here")})
        self.assertEqual(board_probe.get(self.root + "/old"), (200, self.root + "/new", "here"))


class Run(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.leads, self.out = Path(tmp.name) / "leads.json", Path(tmp.name) / "out.jsonl"

    def run_it(self, leads, get):
        self.leads.write_text(json.dumps(leads))
        return board_probe.run(self.leads, self.out, get=get)

    def lines(self):
        return [json.loads(line) for line in self.out.read_text().splitlines()]

    def test_a_stopped_run_goes_on_where_it_was(self):
        self.out.write_text('{"name": "Acme", "website": null, "boards": []}\n{"name": "Glo')
        get = web(greenhouse("globex", "Globex"))
        said = self.run_it([{"name": "Acme"}, {"name": "Globex"}, {"name": "Globex"}, {"website": SITE}], get)
        self.assertEqual(said, "1 leads probed (1 already done): 1 with a board, 0 of them confirmed")
        self.assertEqual(json.loads(self.out.read_text().splitlines()[-1])["name"], "Globex")
        self.assertFalse([u for u in get.asked if "acme" in u])

    def test_two_companies_with_one_name_are_two_leads(self):
        self.run_it([{"name": "Acme", "website": "https://acme.example.com"},
                     {"name": "Acme", "website": "https://acme.example.org"}], web({}))
        self.assertEqual(sorted(line["website"] for line in self.lines()),
                         ["https://acme.example.com", "https://acme.example.org"])

    def test_an_offline_run_writes_nothing_and_stops_early(self):
        asked = []

        def offline(url, headers=None, cap=0):
            asked.append(url)
            return 0, url, ""
        said = self.run_it([{"name": "Lead %d" % i} for i in range(200)], offline)
        self.assertEqual(self.out.read_text(), "")
        self.assertIn("is the network down?", said)
        self.assertIn("198.18.x.x", said)
        self.assertLess(len({re.search(r"lead-?(\d+)", u).group(1) for u in asked if re.search(r"lead-?\d+", u)}), 100)
        self.run_it([{"name": "Lead 1"}], web({}))
        self.assertEqual([line["name"] for line in self.lines()], ["Lead 1"])

    def test_offline_a_website_that_is_a_board_is_not_written_either(self):
        self.run_it([{"name": "Acme", "website": "https://acme.gupy.io"}], lambda url, headers=None, cap=0: (0, url, ""))
        self.assertEqual(self.out.read_text(), "")

    def test_a_system_with_no_usable_answer_is_recorded(self):
        def get(url, headers=None, cap=0):
            status = {"api.lever.co": 503, "api.ashbyhq.com": 403}.get(url.split("/")[2], 404)
            return status, url, ""
        self.run_it([{"name": "Acme"}], get)
        self.assertEqual(self.lines()[0]["unanswered"], ["ashby", "lever"])

    def test_a_paced_system_is_asked_one_at_a_time_with_a_gap(self):
        times, running, most = [], [], []

        def get(url, headers=None, cap=0):
            if "workable" in url:
                running.append(url)
                most.append(len(running))
                times.append(time.monotonic())
                time.sleep(0.01)
                running.remove(url)
            return 404, url, ""
        with mock.patch.dict(board_probe.PACE, {"workable": 0.05}):
            self.run_it([{"name": "Lead%d" % i} for i in range(4)], get)
        self.assertEqual(max(most), 1)
        self.assertGreaterEqual(min(b - a for a, b in zip(times, times[1:])), 0.05)

    def test_a_system_that_keeps_refusing_is_given_up_and_named(self):
        asked = []

        def get(url, headers=None, cap=0):
            asked.append(url)
            return (429 if "greenhouse" in url else 404), url, ""
        with mock.patch.object(board_probe, "REFUSAL_WAIT", 0):
            said = self.run_it([{"name": "Lead %d" % i} for i in range(12)], get)
        self.assertIn("Given up after repeated 429: greenhouse", said)
        self.assertLessEqual(sum("greenhouse" in u for u in asked), board_probe.MAX_REFUSALS + board_probe.PER_SYSTEM)

    def test_one_lead_that_fails_does_not_end_the_run(self):
        def get(url, headers=None, cap=0):
            if "boom" in url:
                raise OSError("curl missing")
            return 404, url, ""
        said = self.run_it([{"name": n} for n in ("Boom", "Globex", "Initech", "Hooli")], get)
        self.assertIn("Failed, not written: Boom (OSError)", said)
        self.assertEqual(sorted(line["name"] for line in self.lines()), ["Globex", "Hooli", "Initech"])

    def test_an_interrupt_drops_the_leads_not_started(self):
        asked = set()

        def get(url, headers=None, cap=0):
            asked.add(re.search(r"lead\d+", url).group(0))
            raise KeyboardInterrupt
        with mock.patch.object(board_probe, "LEAD_WORKERS", 1), self.assertRaises(KeyboardInterrupt):
            self.run_it([{"name": "Lead%d" % i} for i in range(50)], get)
        self.assertLess(len(asked), 10)


if __name__ == "__main__":
    unittest.main()
