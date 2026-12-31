"""ats_list.py: every board reader on a recorded-shape response, pagination, normalisation and failure.

The network is never touched: `ats_list.get` (the curl call) is replaced by a router over fake bodies
and `time.sleep` by a recorder, so the retry waits cost nothing.
"""
import contextlib
import datetime
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "job-sweep" / "scripts" / "ats_list.py"
spec = importlib.util.spec_from_file_location("ats_list_under_test", SCRIPT)
ats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ats)
ats.gone = lambda url: False  # it asks the board's page over the network; tests that need it patch it


class Net:
    """Routes a URL to a fake body by substring; an unknown URL answers an empty body, like a blocked board."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, *extra):
        self.calls.append((url, extra))
        for key, body in self.routes.items():
            if key in url:
                return body if isinstance(body, str) else json.dumps(body)
        return ""


def run(args, routes):
    """Runs the command line; returns (exit code, parsed JSON output, the Net used)."""
    net = Net(routes)
    out = io.StringIO()
    with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"), \
            mock.patch.object(sys, "argv", ["ats_list.py"] + args), contextlib.redirect_stdout(out):
        code = ats.main()
    return code, json.loads(out.getvalue()), net


class Terms(unittest.TestCase):
    def test_a_plural_title_matches_as_the_targeting_reads_it(self):
        board = {"jobs": [{"title": t, "absolute_url": "https://example.com/%d" % n}
                          for n, t in enumerate(("Registered Nurses", "Nursery Assistant"))]}
        _, out, _ = run(["https://job-boards.greenhouse.io/acme", "--terms", "nurse"], {"greenhouse": board})
        self.assertEqual([j["title"] for j in out["jobs"]], ["Registered Nurses"])


class Normalisation(unittest.TestCase):
    def test_day_from_iso_and_epoch_milliseconds(self):
        self.assertEqual(ats.day("2026-03-05T10:00:00Z"), "2026-03-05")
        self.assertEqual(ats.day(1772668800000), "2026-03-05")
        self.assertIsNone(ats.day(None))
        self.assertIsNone(ats.day(""))

    def test_job_strips_the_title(self):
        self.assertEqual(ats.job("  iOS Engineer ", "https://x.example.com/1")["title"], "iOS Engineer")

    def test_workday_searches_only_the_terms_no_other_covers(self):
        self.assertEqual(ats.fewest(["iOS", "Swift", "Senior iOS", "Desenvolvedor iOS", "ios"]), ["ios", "swift"])
        self.assertEqual(ats.fewest(["kiosk", "ios"]), ["kiosk", "ios"])
        self.assertEqual(ats.fewest([]), [])

    def test_workday_relative_dates(self):
        today = datetime.date.today()
        self.assertEqual(ats.workday_posted("Posted Today"), today.isoformat())
        self.assertEqual(ats.workday_posted("Posted Yesterday"), (today - datetime.timedelta(days=1)).isoformat())
        self.assertEqual(ats.workday_posted("Posted 3 Days Ago"), (today - datetime.timedelta(days=3)).isoformat())
        self.assertIsNone(ats.workday_posted("Posted 30+ Days Ago"))
        self.assertIsNone(ats.workday_posted(None))


class GetJson(unittest.TestCase):
    def test_retries_with_growing_waits_then_gives_up(self):
        calls = []
        with mock.patch.object(ats, "get", return_value="<html>rate limited</html>"), \
                mock.patch.object(ats.time, "sleep", side_effect=calls.append):
            self.assertIsNone(ats.get_json("https://boards.example.com/x"))
        self.assertEqual(calls, [0, 2, 6])

    def test_recovers_when_a_retry_answers(self):
        bodies = iter(["", '{"jobs": []}'])
        with mock.patch.object(ats, "get", side_effect=lambda *a: next(bodies)), mock.patch.object(ats.time, "sleep"):
            self.assertEqual(ats.get_json("https://boards.example.com/x"), {"jobs": []})


class Readers(unittest.TestCase):
    def read(self, reader, slug, body, route=""):
        with mock.patch.object(ats, "get", Net({route: body})), mock.patch.object(ats.time, "sleep"):
            return reader(slug)

    def test_greenhouse_prefers_first_published_over_updated_at(self):
        body = {"jobs": [{"title": "iOS Engineer", "absolute_url": "https://boards.example.com/acme/jobs/1",
                          "location": {"name": "Remote, Brazil"}, "first_published": "2026-01-10T09:00:00-03:00",
                          "updated_at": "2026-03-01T09:00:00-03:00"},
                         {"title": "QA", "absolute_url": "https://boards.example.com/acme/jobs/2", "location": None,
                          "updated_at": "2026-02-01T00:00:00Z"}]}
        jobs = self.read(ats.greenhouse, "acme", body, "greenhouse")
        self.assertEqual(jobs[0], {"title": "iOS Engineer", "link": "https://boards.example.com/acme/jobs/1",
                                   "location": "Remote, Brazil", "remote": None, "date": "2026-01-10"})
        self.assertEqual(jobs[1]["date"], "2026-02-01")
        self.assertIsNone(jobs[1]["location"])

    def test_greenhouse_unknown_board_is_none(self):
        self.assertIsNone(self.read(ats.greenhouse, "nope", {"status": 404, "error": "Job not found"}, "greenhouse"))

    def test_lever(self):
        body = [{"text": "Mobile Engineer", "hostedUrl": "https://jobs.example.com/acme/1", "workplaceType": "remote",
                 "categories": {"location": "Anywhere"}, "createdAt": 1772668800000},
                {"text": "Designer", "hostedUrl": "https://jobs.example.com/acme/2", "workplaceType": "onsite",
                 "categories": {}, "createdAt": 1772668800000}]
        jobs = self.read(ats.lever, "acme", body, "lever")
        self.assertEqual([j["remote"] for j in jobs], [True, False])
        self.assertEqual(jobs[0]["date"], "2026-03-05")
        self.assertEqual(self.read(ats.lever, "acme", [], "lever"), [])
        self.assertIsNone(self.read(ats.lever, "acme", {"ok": False, "error": "Document not found"}, "lever"))

    def test_ashby(self):
        body = {"jobs": [{"title": "Swift Dev", "jobUrl": "https://jobs.example.com/acme/a", "location": "Berlin",
                          "isRemote": True, "publishedAt": "2026-02-02T12:00:00.000+00:00"}]}
        self.assertEqual(self.read(ats.ashby, "acme", body, "ashbyhq")[0],
                         {"title": "Swift Dev", "link": "https://jobs.example.com/acme/a", "location": "Berlin",
                          "remote": True, "date": "2026-02-02"})

    def test_workable_joins_city_and_country(self):
        body = {"jobs": [{"title": "iOS", "url": "https://apply.example.com/acme/j/1", "city": "Lisbon",
                          "country": "Portugal", "telecommuting": False, "published_on": "2026-04-01"},
                         {"title": "Android", "url": "https://apply.example.com/acme/j/2", "city": "", "country": "Brazil",
                          "telecommuting": True, "created_at": "2026-04-02T00:00:00Z"}]}
        jobs = self.read(ats.workable, "acme", body, "workable")
        self.assertEqual([j["location"] for j in jobs], ["Lisbon, Portugal", "Brazil"])
        self.assertEqual([j["date"] for j in jobs], ["2026-04-01", "2026-04-02"])

    def test_an_inhire_link_always_ends_in_a_segment_after_the_id(self):
        titles = {"Engenheiro(a) iOS | Sênior": "engenheiro-a-ios-senior", "株式会社": "job", None: "job"}
        for title, slug in titles.items():
            self.assertEqual(ats.title_slug(title), slug)

    def test_inhire_sends_the_tenant_header_and_builds_the_link(self):
        net = Net({"inhire": {"jobsPage": [{"displayName": "Mobile Dev", "jobId": "abc-1", "location": "Remoto",
                                            "workplaceType": "Remote"}]}})
        with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
            jobs = ats.inhire("acme")
        self.assertEqual(net.calls[0][1], ("-H", "X-Tenant: acme"))
        self.assertEqual(jobs[0]["link"], "https://acme.inhire.app/vagas/abc-1/mobile-dev")
        self.assertTrue(jobs[0]["remote"])
        self.assertIsNone(jobs[0]["date"])

    def test_gupy_reads_the_next_data_blob(self):
        data = {"props": {"pageProps": {"jobs": [
            {"id": 77, "title": "Dev iOS", "workplace": {"workplaceType": "remote",
                                                         "address": {"city": "Recife", "state": "PE", "country": "Brasil"}}},
            {"id": 78, "title": "Dev Android", "workplace": {}}]}}}
        html = '<html><script id="__NEXT_DATA__" type="application/json">%s</script></html>' % json.dumps(data)
        jobs = self.read(ats.gupy, "acme", html, "gupy.io")
        self.assertEqual(jobs[0]["link"], "https://acme.gupy.io/jobs/77")
        self.assertEqual(jobs[0]["location"], "Recife, PE, Brasil")
        self.assertTrue(jobs[0]["remote"])
        self.assertIsNone(jobs[1]["location"])

    def test_a_board_that_is_gone_is_not_an_empty_board(self):
        page = '<script id="__NEXT_DATA__" type="application/json">%s</script>'
        self.assertEqual(self.read(ats.gupy, "acme", page % '{"props":{"pageProps":{"jobs":[]}}}', "gupy.io"), [])
        self.assertIsNone(self.read(ats.gupy, "acme", page % '{"props":{"pageProps":{}}}', "gupy.io"))
        with mock.patch.object(ats, "gone", return_value=True) as gone:
            self.assertIsNone(self.read(ats.lever, "acme", [], "lever"))
        gone.assert_called_once_with("https://jobs.lever.co/acme")

    def test_gupy_page_without_the_blob_is_none(self):
        self.assertIsNone(self.read(ats.gupy, "acme", "<html>nothing</html>", "gupy.io"))

    def test_recrutei(self):
        body = {"data": {"vacancies": [{"items": [{"title": "Dev", "public_link": "https://jobs.example.com/r/1",
                                                   "location": "SP", "remote": 1},
                                                  {"title": "QA", "public_link": "https://jobs.example.com/r/2",
                                                   "location": "RJ", "remote": 0}]}, {"items": []}]}}
        jobs = self.read(ats.recrutei, "acme", body, "recrutei")
        self.assertEqual([(j["title"], j["remote"]) for j in jobs], [("Dev", True), ("QA", False)])

    def test_bamboohr_rippling_recruitee_teamtailor(self):
        bamboo = {"result": [{"jobOpeningName": "Dev", "id": "5", "location": {"city": "Austin", "state": "TX"},
                              "isRemote": None}]}
        job = self.read(ats.bamboohr, "acme", bamboo, "bamboohr")[0]
        self.assertEqual((job["link"], job["location"], job["remote"]),
                         ("https://acme.bamboohr.com/careers/5", "Austin, TX", False))
        rippling = [{"name": "Dev", "url": "https://ats.example.com/acme/1", "workLocation": {"label": "Remote"}}]
        self.assertEqual(self.read(ats.rippling, "acme", rippling, "rippling")[0]["location"], "Remote")
        self.assertIsNone(self.read(ats.rippling, "acme", {"detail": "not found"}, "rippling"))
        recruitee = {"offers": [{"title": "Dev", "careers_url": "https://acme.example.com/o/dev", "location": "Oslo",
                                 "remote": True, "published_at": "2026-05-01 10:00:00 UTC"}]}
        self.assertEqual(self.read(ats.recruitee, "acme", recruitee, "recruitee")[0]["date"], "2026-05-01")
        feed = {"items": [{"title": "Dev", "url": "https://acme.example.com/jobs/1", "date_published": "2026-06-01T08:00:00Z"}]}
        job = self.read(ats.teamtailor, "acme.teamtailor.com", feed, "teamtailor")[0]
        self.assertEqual((job["title"], job["date"], job["location"]), ("Dev", "2026-06-01", None))
        self.assertIsNone(self.read(ats.teamtailor, "acme.teamtailor.com", [], "teamtailor"))


class Pagination(unittest.TestCase):
    def test_smartrecruiters_walks_offsets_until_total_found(self):
        def page(start, n):
            return {"totalFound": 250, "content": [
                {"id": str(i), "name": "Job %d" % i, "location": {"city": "Porto", "country": "pt", "remote": False},
                 "releasedDate": "2026-01-01T00:00:00Z"} for i in range(start, start + n)]}
        net = Net({"offset=0": page(0, 100), "offset=100": page(100, 100), "offset=200": page(200, 50)})
        with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
            jobs = ats.smartrecruiters("acme")
        self.assertEqual(len(jobs), 250)
        self.assertEqual([c[0].rsplit("offset=", 1)[1] for c in net.calls], ["0", "100", "200"])
        self.assertEqual(jobs[0]["link"], "https://jobs.smartrecruiters.com/acme/0")

    def test_smartrecruiters_empty_board_is_an_empty_list_not_a_failure(self):
        net = Net({"smartrecruiters": {"totalFound": 0, "content": []}})
        with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
            self.assertEqual(ats.smartrecruiters("acme"), [])

    def test_solides_follows_total_pages(self):
        def page(n):
            return {"totalPages": 3, "data": [{"id": n * 10 + k, "title": "Dev %d.%d" % (n, k),
                                               "city": {"name": "Recife"}, "state": {"code": "PE"}, "homeOffice": True,
                                               "publishedAt": "2026-01-0%dT00:00:00Z" % n} for k in range(2)]}
        net = Net({"page=1": page(1), "page=2": page(2), "page=3": page(3)})
        with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
            jobs = ats.solides("acme")
        self.assertEqual(len(jobs), 6)
        self.assertEqual(jobs[0]["location"], "Recife, PE")
        self.assertEqual(jobs[0]["link"], "https://acme.vagas.solides.com.br/vaga/10")

    def test_quickin_follows_pages_and_falls_back_to_a_built_link(self):
        def page(n):
            return {"pages": 2, "docs": [{"_id": "id%d" % n, "title": "Dev %d" % n, "city": "Rio",
                                          "workplace_type": "remote", "createdAt": "2026-01-0%dT00:00:00Z" % n}]}
        net = Net({"page=1": page(1), "page=2": page(2)})
        with mock.patch.object(ats, "get", net), mock.patch.object(ats.time, "sleep"):
            jobs = ats.quickin("acme")
        self.assertEqual([j["title"] for j in jobs], ["Dev 1", "Dev 2"])
        self.assertEqual(jobs[1]["link"], "https://jobs.quickin.io/acme/jobs/id2")


class Workday(unittest.TestCase):
    BOARD = "acme.wd1.myworkdayjobs.com/External"

    def setUp(self):
        ats.SEARCH[:] = []
        self.addCleanup(ats.SEARCH.clear)
        ats.TENANT[:] = []
        self.addCleanup(ats.TENANT.clear)
        patcher = mock.patch.object(ats.time, "sleep")
        self.sleeps = patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def router(total, titles=None):
        """A Workday search: answers each page of 20 from `total` generated postings, or the matching `titles`."""
        def get_json(url, *extra, waits=()):
            body = json.loads(extra[extra.index("-d") + 1])
            rows = titles(body["searchText"]) if titles else ["Job %d" % i for i in range(total)]
            window = rows[body["offset"]:body["offset"] + body["limit"]]
            return {"total": len(rows), "jobPostings": [
                {"title": t, "externalPath": "/job/%s" % t.replace(" ", "-"), "locationsText": "Remote",
                 "remoteType": "Remote", "postedOn": "Posted Today"} for t in window]}
        return get_json

    def test_lists_every_page_and_reports_the_board_total(self):
        with mock.patch.object(ats, "get_json", self.router(45)):
            jobs, total = ats.workday(self.BOARD)
        self.assertEqual((len(jobs), total), (45, 45))
        self.assertEqual(jobs[0]["link"], "https://acme.wd1.myworkdayjobs.com/External/job/Job-0")
        self.assertEqual(jobs[0]["date"], datetime.date.today().isoformat())
        self.assertTrue(jobs[0]["remote"])

    def test_each_search_term_is_a_separate_search_and_results_are_deduplicated(self):
        rows = {"ios": ["iOS Engineer", "Mobile Lead"], "swift": ["Swift Dev", "iOS Engineer"], "": ["x"] * 90}
        ats.SEARCH[:] = ["ios", "swift"]
        with mock.patch.object(ats, "get_json", self.router(0, lambda text: rows[text])):
            jobs, total = ats.workday(self.BOARD)
        self.assertEqual(sorted(j["title"] for j in jobs), ["Mobile Lead", "Swift Dev", "iOS Engineer"])
        self.assertIsNone(total)

    def test_the_main_term_is_the_first_or_the_shorter_one_that_covers_it(self):
        self.assertEqual(ats.main_term(["iOS", "Swift", "Senior iOS"]), ["ios"])
        self.assertEqual(ats.main_term(["Senior iOS", "Swift", "iOS"]), ["ios"])
        self.assertEqual(ats.main_term(["Swift", "iOS"]), ["swift"])
        self.assertEqual(ats.main_term(["Senior iOS Developer", "iOS", "Developer"]), ["ios"])
        self.assertEqual(ats.main_term([]), [])

    def test_a_searched_board_costs_one_search_by_the_main_term_and_prints_no_total(self):
        calls = []

        def get_json(url, *extra, waits=()):
            calls.append(json.loads(extra[extra.index("-d") + 1])["searchText"])
            return {"total": 0, "jobPostings": []}
        out = io.StringIO()
        argv = ["ats_list.py", "https://acme.wd1.myworkdayjobs.com/External", "--terms", "iOS,Swift,Senior iOS"]
        with mock.patch.object(ats, "get_json", get_json), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(out):
            self.assertEqual(ats.main(), 0)
        self.assertEqual(calls, ["ios"])
        self.assertIsNone(json.loads(out.getvalue())["total"])

    def test_a_second_search_is_only_made_when_asked_for(self):
        calls = []

        def get_json(url, *extra, waits=()):
            calls.append(json.loads(extra[extra.index("-d") + 1])["searchText"])
            return {"total": 1, "jobPostings": [{"title": "Backend Engineer", "externalPath": "/job/1"}]}
        argv = ["ats_list.py", "https://acme.wd1.myworkdayjobs.com/External", "--terms", "Backend,Python,Go"]
        for env, extra in (({}, ["--search", "backend, python"]), ({"KINGS_BOARD_TERMS": "backend,python"}, [])):
            calls.clear()
            out = io.StringIO()
            with mock.patch.object(ats, "get_json", get_json), mock.patch.object(sys, "argv", argv + extra), \
                    mock.patch.dict(ats.os.environ, env), contextlib.redirect_stdout(out):
                self.assertEqual(ats.main(), 0)
            self.assertEqual(calls, ["backend", "python"])
            self.assertEqual(len(json.loads(out.getvalue())["jobs"]), 1)

    def test_a_board_past_its_time_hands_back_what_it_read_as_incomplete(self):
        ats.SEARCH[:] = ["ios", "swift"]
        ats.INCOMPLETE.clear()
        self.addCleanup(ats.INCOMPLETE.clear)
        clock = iter([0, 1, 2, ats.WORKDAY_LIMIT + 1])
        with mock.patch.object(ats, "get_json", self.router(900)), \
                mock.patch.object(ats.time, "monotonic", lambda: next(clock)):
            jobs, _ = ats.workday(self.BOARD)
        self.assertEqual(len(jobs), 40)
        self.assertEqual(len(ats.INCOMPLETE), 1)

    def test_a_refused_search_ends_the_board(self):
        calls = []
        def get_json(url, *extra, waits=()):
            text = json.loads(extra[extra.index("-d") + 1])["searchText"]
            calls.append(text)
            return {"total": 1, "jobPostings": [{"title": "iOS Dev", "externalPath": "/job/1"}]} if text == "ios" else None
        ats.SEARCH[:] = ["ios", "swift", "mobile"]
        ats.INCOMPLETE.clear()
        self.addCleanup(ats.INCOMPLETE.clear)
        with mock.patch.object(ats, "get_json", get_json):
            jobs, _ = ats.workday(self.BOARD)
        self.assertEqual((len(jobs), calls), (1, ["ios", "swift"]))
        self.assertIn("'swift'", ats.INCOMPLETE[0])
        calls.clear()
        ats.SEARCH[:] = ["swift", "ios"]
        with mock.patch.object(ats, "get_json", get_json):
            self.assertIsNone(ats.workday(self.BOARD))
        self.assertEqual(calls, ["swift"])

    def test_board_that_does_not_answer_is_none(self):
        with mock.patch.object(ats, "get_json", return_value=None):
            self.assertIsNone(ats.workday(self.BOARD))

    def test_large_board_is_read_up_to_1000_jobs_and_reports_its_real_total(self):
        with mock.patch.object(ats, "get_json", self.router(1500)):
            jobs, total = ats.workday(self.BOARD)
        self.assertEqual((len(jobs), total), (1000, 1500))


    def test_every_call_waits_a_gap_and_a_refusal_is_retried_with_long_waits(self):
        seen = []

        def get_json(url, *extra, waits=()):
            seen.append(waits)
            return {"total": 1, "jobPostings": []}
        with mock.patch.object(ats, "get_json", get_json):
            ats.workday(self.BOARD)
        self.assertTrue(all(w == ats.WORKDAY_WAITS and w[1] >= 30 for w in seen))
        self.sleeps.assert_any_call(ats.WORKDAY_GAP)

    def test_the_tenant_named_by_the_url_wins_over_the_host_label(self):
        calls = []

        def get_json(url, *extra, waits=()):
            calls.append(url)
            return {"total": 0, "jobPostings": []}
        ats.TENANT[:] = ["acme_corp"]
        with mock.patch.object(ats, "get_json", get_json):
            ats.workday(self.BOARD)
        self.assertEqual(calls[0], "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme_corp/External/jobs")

    def test_the_command_line_reads_the_tenant_from_an_api_url(self):
        calls = []

        def get_json(url, *extra, waits=()):
            calls.append(url)
            return {"total": 0, "jobPostings": []}
        out = io.StringIO()
        argv = ["ats_list.py", "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme_corp/External/jobs"]
        with mock.patch.object(ats, "get_json", get_json), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(out):
            ats.main()
        self.assertIn("/wday/cxs/acme_corp/External/jobs", calls[0])

    def test_a_site_of_two_letters_is_not_taken_for_a_locale(self):
        for url, site in (("wday/cxs/acme/NW/jobs", "NW"), ("en-US/NW", "NW"), ("NW", "NW"), ("en-US/External", "External")):
            calls = []

            def get_json(url, *extra, waits=()):
                calls.append(url)
                return {"total": 0, "jobPostings": []}
            with mock.patch.object(ats, "get_json", get_json), contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(sys, "argv", ["ats_list.py", "https://acme.wd1.myworkdayjobs.com/" + url]):
                ats.main()
            self.assertEqual(calls[0], "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/%s/jobs" % site)


class CommandLine(unittest.TestCase):
    GREENHOUSE = {"jobs": [
        {"title": "Senior iOS Engineer", "absolute_url": "https://boards.example.com/acme/1",
         "first_published": "2026-03-01T00:00:00Z", "location": {"name": "Remote"}},
        {"title": "BIOS Firmware Engineer", "absolute_url": "https://boards.example.com/acme/5",
         "first_published": "2026-03-02T00:00:00Z", "location": {"name": "Remote"}},
        {"title": "Iosevka Font Designer", "absolute_url": "https://boards.example.com/acme/2",
         "first_published": "2026-03-02T00:00:00Z", "location": {"name": "Remote"}},
        {"title": "SWIFT Developer", "absolute_url": "https://boards.example.com/acme/3",
         "first_published": "2026-01-02T00:00:00Z", "location": {"name": "Remote"}},
        {"title": "Undated iOS Role", "absolute_url": "https://boards.example.com/acme/4", "location": None}]}

    def test_without_terms_every_job_is_listed(self):
        code, out, _ = run(["https://job-boards.greenhouse.io/acme"], {"greenhouse": self.GREENHOUSE})
        self.assertEqual(code, 0)
        self.assertEqual((out["ats"], out["board"], out["total"], len(out["jobs"])), ("Greenhouse", "acme", 5, 5))

    def test_terms_match_whole_words_case_insensitively(self):
        code, out, _ = run(["https://job-boards.greenhouse.io/acme", "--terms", "ios, swift"], {"greenhouse": self.GREENHOUSE})
        self.assertEqual(code, 0)
        self.assertEqual([j["title"] for j in out["jobs"]], ["Senior iOS Engineer", "SWIFT Developer", "Undated iOS Role"])
        self.assertEqual(out["total"], 5)  # the board's size, not the filtered count

    def test_since_drops_older_jobs_but_keeps_undated_ones(self):
        _, out, _ = run(["https://job-boards.greenhouse.io/acme", "--since", "2026-02-01"], {"greenhouse": self.GREENHOUSE})
        self.assertEqual([j["title"] for j in out["jobs"]], ["Senior iOS Engineer", "BIOS Firmware Engineer", "Iosevka Font Designer",
                                                         "Undated iOS Role"])

    def test_a_since_with_a_time_keeps_the_jobs_of_its_day(self):
        found = [run(["https://job-boards.greenhouse.io/acme", "--since", since], {"greenhouse": self.GREENHOUSE})[1]["jobs"]
                 for since in ("2026-03-01", "2026-03-01 23:59")]
        self.assertEqual(found[0], found[1])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run(["https://job-boards.greenhouse.io/acme", "--since", "30/12/2026"], {"greenhouse": self.GREENHOUSE})

    def test_a_board_that_does_not_answer_exits_1_with_an_error(self):
        code, out, net = run(["https://job-boards.greenhouse.io/ghost"], {})
        self.assertEqual(code, 1)
        self.assertIn("didn't answer", out["error"])
        self.assertEqual((out["ats"], out["board"]), ("Greenhouse", "ghost"))
        self.assertEqual(len(net.calls), 3)  # one try and two retries

    def test_an_unknown_url_exits_2_without_any_request(self):
        code, out, net = run(["https://careers.example.com/jobs"], {})
        self.assertEqual(code, 2)
        self.assertIn("no reader", out["error"])
        self.assertEqual(net.calls, [])

    def test_an_empty_board_is_a_result_not_an_error(self):
        code, out, _ = run(["https://jobs.lever.co/acme"], {"lever": []})
        self.assertEqual((code, out["total"], out["jobs"]), (0, 0, []))

    def test_boards_are_found_from_board_urls_and_from_api_urls(self):
        cases = {
            "https://boards.greenhouse.io/acme": ("Greenhouse", "acme"),
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs": ("Greenhouse", "acme"),
            "https://jobs.lever.co/acme-co": ("Lever", "acme-co"),
            "https://api.lever.co/v0/postings/acme?mode=json": ("Lever", "acme"),
            "https://jobs.ashbyhq.com/acme": ("Ashby", "acme"),
            "https://apply.workable.com/acme/": ("Workable", "acme"),
            "https://acme.workable.com": ("Workable", "acme"),
            "https://acme.inhire.app/vagas": ("InHire", "acme"),
            "https://acme.gupy.io": ("Gupy", "acme"),
            "https://careers.smartrecruiters.com/Acme": ("SmartRecruiters", "Acme"),
            "https://acme.bamboohr.com/careers": ("BambooHR", "acme"),
            "https://acme.recruitee.com": ("Recruitee", "acme"),
            "https://acme.breezy.hr/": ("Breezy", "acme"),
            "https://acme.teamtailor.com/jobs": ("Teamtailor", "acme.teamtailor.com"),
            "https://acme.wd5.myworkdayjobs.com/en-US/External": ("Workday", "acme.wd5.myworkdayjobs.com/External"),
            "curl -H 'X-Tenant: acme' https://api.inhire.app/job-posts/public/pages": ("InHire", "acme"),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                code, out, _ = run([url], {})
                self.assertEqual((out["ats"], out["board"]), expected)
                self.assertEqual(code, 1)  # nothing answers; only the dispatch is under test


if __name__ == "__main__":
    unittest.main()
