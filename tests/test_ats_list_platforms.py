"""ats_list.py readers added or changed for the platform section of the catalog: Lever paging and its EU host, Ashby's
page query, the Teamtailor RSS feed, Eightfold, Traffit, Oracle Cloud, Manatal and Gem. Fake responses only."""
import json
import unittest
from unittest import mock

from test_ats_list import Net, ats, run


def read(reader, board, routes):
    net = Net(routes)
    with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
        del ats.INCOMPLETE[:]
        return reader(board), net


def lever_posting(n):
    return {"text": "Role %d" % n, "hostedUrl": "https://jobs.example.com/acme/%d" % n, "categories": {}, "createdAt": 1772668800000}


class Lever(unittest.TestCase):
    def test_a_big_board_is_read_in_pages_until_a_short_one(self):
        pages = {"skip=0": [lever_posting(n) for n in range(100)], "skip=100": [lever_posting(n) for n in range(100, 130)]}
        jobs, net = read(ats.lever, "acme", pages)
        self.assertEqual(len(jobs), 130)
        self.assertEqual(len(net.calls), 2)
        self.assertIn("limit=100", net.calls[0][0])

    def test_a_failed_second_page_keeps_the_first_and_says_so(self):
        jobs, _ = read(ats.lever, "acme", {"skip=0": [lever_posting(n) for n in range(100)], "skip=100": "<html>"})
        self.assertEqual(len(jobs), 100)
        self.assertTrue(ats.INCOMPLETE)

    def test_the_eu_host_is_used_for_eu_boards(self):
        for url in ("https://jobs.eu.lever.co/acme", "https://api.eu.lever.co/v0/postings/acme?mode=json"):
            with self.subTest(url=url):
                code, out, net = run([url], {"api.eu.lever.co": [lever_posting(1)]})
                self.assertEqual((code, out["ats"], out["board"], out["total"]), (0, "Lever", "acme", 1))
                self.assertTrue(all("api.eu.lever.co" in c[0] for c in net.calls))

    def test_the_standard_host_is_unchanged(self):
        code, out, net = run(["https://jobs.lever.co/acme"], {"api.lever.co": [lever_posting(1)]})
        self.assertEqual(out["total"], 1)
        self.assertIn("//api.lever.co/", net.calls[0][0])


class Ashby(unittest.TestCase):
    GRAPHQL = {"data": {"jobBoard": {"jobPostings": [{"id": "j1", "title": "Data Engineer", "locationName": "Lisbon",
                                                        "workplaceType": "Remote"}]}}}

    def test_a_board_whose_public_api_answers_nothing_is_read_through_the_page_query(self):
        jobs, net = read(ats.ashby, "acme", {"posting-api": "", "non-user-graphql": self.GRAPHQL})
        self.assertEqual(jobs, [{"title": "Data Engineer", "link": "https://jobs.ashbyhq.com/acme/j1", "location": "Lisbon",
                                 "remote": True, "date": None}])
        post = [c for c in net.calls if "non-user-graphql" in c[0]][0]
        self.assertIn("POST", post[1])
        self.assertIn("acme", json.dumps(post[1]))

    def test_the_public_api_is_tried_first_and_a_board_in_neither_is_none(self):
        _, net = read(ats.ashby, "acme", {"posting-api": {"jobs": []}})
        self.assertEqual(len(net.calls), 1)
        jobs, _ = read(ats.ashby, "acme", {"posting-api": "", "non-user-graphql": {"data": {"jobBoard": None}}})
        self.assertIsNone(jobs)


def rss(n, start=0):
    items = "".join("<item><title>Role %d</title><link>https://jobs.example.com/acme/%d</link>"
                    "<pubDate>Tue, 03 Mar 2026 10:00:00 +0000</pubDate><remoteStatus>fully</remoteStatus>"
                    "<tt:locations><tt:location><tt:city>Lisbon</tt:city><tt:country>Portugal</tt:country></tt:location>"
                    "</tt:locations></item>" % (i, i) for i in range(start, start + n))
    return '<?xml version="1.0"?><rss version="2.0" xmlns:tt="https://example.com/ns"><channel>%s</channel></rss>' % items


class Teamtailor(unittest.TestCase):
    def test_the_json_feed_is_preferred(self):
        jobs, net = read(ats.teamtailor, "acme.example.com", {"jobs.json": {"items": [{"title": "A", "url": "u", "date_published": "2026-03-01"}]}})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(net.calls), 1)

    def test_without_it_the_rss_feed_is_paged_by_offset_until_a_short_page(self):
        jobs, net = read(ats.teamtailor, "acme.example.com", {"offset=0": rss(100), "offset=100": rss(5, 100)})
        self.assertEqual(len(jobs), 105)
        self.assertEqual(jobs[0], {"title": "Role 0", "link": "https://jobs.example.com/acme/0", "location": "Lisbon, Portugal",
                                   "remote": True, "date": "2026-03-03"})
        self.assertEqual(len([c for c in net.calls if "jobs.rss" in c[0]]), 2)

    def test_a_full_json_feed_may_be_cut_at_100_so_the_rss_feed_reads_the_board(self):
        full = {"items": [{"title": "A%d" % i, "url": "u%d" % i} for i in range(100)]}
        jobs, _ = read(ats.teamtailor, "acme.example.com", {"jobs.json": full, "offset=0": rss(100), "offset=100": rss(20, 100)})
        self.assertEqual(len(jobs), 120)

    def test_a_full_json_feed_is_kept_with_a_warning_when_the_rss_feed_fails(self):
        full = {"items": [{"title": "A%d" % i, "url": "u%d" % i} for i in range(100)]}
        jobs, _ = read(ats.teamtailor, "acme.example.com", {"jobs.json": full})
        self.assertEqual(len(jobs), 100)
        self.assertTrue(ats.INCOMPLETE)

    def test_a_host_with_neither_is_none(self):
        jobs, _ = read(ats.teamtailor, "acme.example.com", {})
        self.assertIsNone(jobs)


class Eightfold(unittest.TestCase):
    def positions(self, start, n):
        return {"data": {"count": 25, "positions": [{"name": "Role %d" % i, "positionUrl": "/careers/job/%d" % i, "locations": ["Berlin"],
                                                    "postedTs": 1772668800, "workLocationOption": "remote"} for i in range(start, start + n)]}}

    def test_pages_of_ten_are_read_to_the_count(self):
        routes = {"start=0": self.positions(0, 10), "start=10": self.positions(10, 10), "start=20": self.positions(20, 5)}
        (jobs, total), net = read(ats.eightfold, "careers.example.com/example.com", routes)
        self.assertEqual((len(jobs), total), (25, 25))
        self.assertEqual(jobs[0], {"title": "Role 0", "link": "https://careers.example.com/careers/job/0", "location": "Berlin",
                                   "remote": True, "date": "2026-03-05"})
        self.assertIn("domain=example.com", net.calls[0][0])

    def test_a_missing_page_is_reported_not_hidden(self):
        (jobs, _), _ = read(ats.eightfold, "careers.example.com/example.com", {"start=0": self.positions(0, 10), "start=20": self.positions(20, 5)})
        self.assertEqual(len(jobs), 15)
        self.assertTrue(any("offset 10" in w for w in ats.INCOMPLETE))

    def test_the_board_is_found_from_a_careers_url_with_its_domain(self):
        code, out, _ = run(["https://careers.example.com/careers?domain=example.com&start=0"], {})
        self.assertEqual((out["ats"], out["board"]), ("Eightfold", "careers.example.com/example.com"))


class Traffit(unittest.TestCase):
    def read_pages(self, pages, total):
        calls = []

        def fake(url, *extra):
            number = int([e for e in extra if e.startswith("X-Request-Current-Page")][0].split(": ")[1])
            calls.append((url, extra))
            return "HTTP/2 200\r\nx-result-total-count: %d\r\n\r\n" % total, json.dumps(pages.get(number, []))
        with mock.patch.object(ats, "get_with_headers", fake):
            del ats.INCOMPLETE[:]
            return ats.traffit("acme.traffit.com"), calls

    def item(self, n):
        return {"id": n, "url": "https://acme.traffit.com/public/an/%d" % n, "valid_start": "2026-03-01 10:00:00",
                "advert": {"name": "Role %d" % n, "locations": [{"locality": "Warsaw", "country": "Poland"}]}, "options": {"remote": "1"}}

    def test_pages_go_by_request_header_and_the_total_comes_from_a_header(self):
        (jobs, total), calls = self.read_pages({1: [self.item(1), self.item(2)], 2: [self.item(3)]}, 3)
        self.assertEqual((len(jobs), total), (3, 3))
        self.assertEqual(jobs[0]["location"], "Warsaw, Poland")
        self.assertIs(jobs[0]["remote"], True)
        self.assertEqual(jobs[0]["date"], "2026-03-01")
        self.assertEqual(len(calls), 2)
        self.assertIn("X-Request-Page-Size: 100", calls[0][1])

    def test_an_empty_board_is_an_empty_list(self):
        result, _ = self.read_pages({}, 0)
        self.assertEqual(result, ([], 0))


class Oracle(unittest.TestCase):
    def page(self, start, n, total):
        return {"items": [{"TotalJobsCount": total, "requisitionList": [
            {"Id": str(i), "Title": "Role %d" % i, "PrimaryLocation": "Dublin", "WorkplaceType": "Remote", "PostedDate": "2026-03-04"}
            for i in range(start, start + n)]}]}

    def test_pages_of_two_hundred_are_read_to_the_total(self):
        (jobs, total), net = read(ats.oracle, "acme.fa.us2.oraclecloud.com/CX_1",
                                  {"offset=0": self.page(0, 200, 230), "offset=200": self.page(200, 30, 230)})
        self.assertEqual((len(jobs), total), (230, 230))
        self.assertEqual(jobs[0]["link"], "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/0")
        self.assertIn("siteNumber=CX_1", net.calls[0][0])

    def test_a_site_that_does_not_answer_is_none(self):
        self.assertIsNone(read(ats.oracle, "acme.fa.us2.oraclecloud.com/CX_9", {})[0])

    def test_the_board_is_found_from_a_candidate_experience_url(self):
        _, out, _ = run(["https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/es/sites/CX_1/jobs"], {})
        self.assertEqual((out["ats"], out["board"]), ("Oracle Cloud", "acme.fa.us2.oraclecloud.com/CX_1"))


class ManatalAndGem(unittest.TestCase):
    def test_manatal_follows_next_and_builds_the_link_from_the_hash(self):
        page1 = {"count": 2, "next": "x", "results": [{"position_name": "A", "hash": "h1", "city": "Rome", "country": "Italy", "is_remote": False}]}
        page2 = {"count": 2, "next": None, "results": [{"position_name": "B", "hash": "h2", "is_remote": True}]}
        (jobs, total), _ = read(ats.manatal, "acme", {"page=1": page1, "page=2": page2})
        self.assertEqual((len(jobs), total), (2, 2))
        self.assertEqual(jobs[0]["link"], "https://www.careers-page.com/acme/job/h1")
        self.assertEqual(jobs[0]["location"], "Rome, Italy")

    def test_manatal_boards_are_found_from_every_url_shape(self):
        for url in ("https://www.careers-page.com/acme", "https://acme.careers-page.com/", "https://acme.careers-page.com/other",
                    "https://www.careers-page.com/api/v1.0/c/acme/jobs/"):
            with self.subTest(url=url):
                _, out, _ = run([url], {})
                self.assertEqual((out["ats"], out["board"]), ("Manatal", "acme"))

    def test_gem(self):
        body = [{"title": "Role", "absolute_url": "https://jobs.example.com/acme/1", "location": {"name": "Remote"},
                 "location_type": "remote", "first_published_at": "2026-03-01T00:00:00Z"}]
        jobs, _ = read(ats.gem, "acme", {"job_board/v0/acme": body})
        self.assertEqual(jobs[0]["date"], "2026-03-01")
        self.assertIs(jobs[0]["remote"], True)
        self.assertIsNone(read(ats.gem, "acme", {"job_board": {"error": "x"}})[0])
        _, out, _ = run(["https://jobs.gem.com/acme"], {})
        self.assertEqual((out["ats"], out["board"]), ("Gem", "acme"))

    def test_breezy(self):
        body = [{"name": "Role", "url": "https://acme.breezy.hr/p/1-role", "published_date": "2026-03-01T10:00:00.000Z",
                 "location": {"name": "Austin, TX", "is_remote": False}},
                {"name": "Remote role", "url": "https://acme.breezy.hr/p/2-remote", "location": {"name": "Remote", "is_remote": True}}]
        jobs, net = read(ats.breezy, "acme", {"acme.breezy.hr/json": body})
        self.assertEqual([(j["title"], j["date"], j["remote"]) for j in jobs], [("Role", "2026-03-01", None), ("Remote role", None, True)])
        self.assertIn("//acme.breezy.hr/json", net.calls[0][0])
        self.assertIsNone(read(ats.breezy, "acme", {"breezy.hr": "<html>"})[0])
        _, out, _ = run(["https://acme.breezy.hr/"], {"breezy.hr/json": body})
        self.assertEqual((out["ats"], out["board"], out["total"]), ("Breezy", "acme", 2))


if __name__ == "__main__":
    unittest.main()
