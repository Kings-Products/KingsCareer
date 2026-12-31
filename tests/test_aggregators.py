"""The bundled aggregator scripts: generic, documented, Python 3.9, and they read a made-up answer. No network."""
import ast
import datetime
import http.client
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from io import StringIO
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent / "skills" / "job-sweep"
DIR = SKILL / "aggregators"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(SKILL.parent / "source-check" / "scripts"))
sys.path.insert(0, str(DIR))
import _common as common  # noqa: E402
import company_leads  # noqa: E402
import generic_check  # noqa: E402
import origin  # noqa: E402
import sources_run as sr  # noqa: E402

TERMS = "nurse,accountant,data analyst,java developer,recruiter"
SCRIPTS = sorted(p for p in DIR.glob("*.py") if not p.name.startswith("_"))
SEARCHED = ["4dayweek", "himalayas", "remotefirstjobs", "remotejobs"]
DAY = int(datetime.datetime(2026, 12, 1, 12, tzinfo=datetime.timezone.utc).timestamp())


def load(name):
    spec = importlib.util.spec_from_file_location("aggregator_" + name, DIR / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# One posting as each site answers it, published on the given day of December 2026.
ROWS = {
    "himalayas": lambda day, n: {"title": "Nurse", "applicationLink": "https://example.com/%d" % n,
                                 "companyName": "Initech", "locationRestrictions": [],
                                 "pubDate": DAY + (day - 1) * 86400},
    "4dayweek": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "company": {"name": "Initech"},
                                "locations": [{"city": "Springfield", "country": "Freedonia"}],
                                "work_arrangement": "hybrid", "posted_at": "2026-12-%02dT10:00:00Z" % day},
    "remotejobs": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "company": {"name": "Initech"},
                                  "location": "USA", "location_normalization": {"work_arrangement": "remote"},
                                  "posted_at": "2026-12-%02dT10:00:00+00:00" % day},
    "remotefirstjobs": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n,
                                       "company_name": "Initech", "locations": ["Freedonia"],
                                       "published_at": "2026-12-%02dT10:00:00" % day},
    "arbeitnow": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "company_name": "Initech",
                                 "location": "Springfield", "remote": False,
                                 "created_at": DAY + (day - 1) * 86400},
    "workable": lambda day, n: ["Nurse", "Initech", "Springfield, Freedonia", "on site", "Full-time",
                                "[View](https://jobs.workable.com/jobs/%d.md)" % n],
    "whatjobs": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "company": "Initech",
                                "location": "Springfield", "posted": "December %dth, 2026" % day},
    "solides": lambda day, n: {"titulo": "Nurse", "link_candidatura": "https://example.com/%d" % n,
                               "empresa": "Initech", "local": "Springfield", "modalidade": "remoto",
                               "publicado_em": "2026-12-%02d" % day},
    "jobtech": lambda day, n: {"headline": "Nurse", "webpage_url": "https://example.com/%d" % n,
                               "employer": {"name": "Initech"}, "workplace_address": {"country": "Freedonia"},
                               "publication_date": "2026-12-%02dT10:00:00" % day},
    "eures": lambda day, n: {"title": "Nurse", "id": str(n), "employer": {"name": "Initech"},
                             "locationMap": {"XX": []}, "lastModificationDate": (DAY + (day - 1) * 86400) * 1000},
    "nhsjobs": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "employer": "Initech",
                               "locations": ["Springfield"], "postDate": "2026-12-%02dT10:00:00.123456789" % day},
    "jobicy": lambda day, n: {"jobTitle": "Nurse", "url": "https://example.com/%d" % n, "companyName": "Initech",
                              "jobGeo": "Freedonia", "pubDate": "2026-12-%02dT10:00:00+00:00" % day},
    "neobankbeat": lambda day, n: {"title": "Nurse", "url": "https://example.com/%d" % n, "company": "Initech",
                                   "location": "Springfield", "wp": "onsite", "posted": "2026-12-%02d" % day},
    "remoteok": lambda day, n: {"position": "Nurse", "url": "https://example.com/%d" % n, "company": "Initech",
                                "location": "Freedonia", "date": "2026-12-%02dT10:00:00+00:00" % day},
}
# Where a site's row can't give the usual link or day: it builds the link itself, or prints no date.
CONVERTED = {"workable": ("https://jobs.workable.com/view/1", None),
             "eures": ("https://europa.eu/eures/portal/jv-se/jv-details/1?lang=en", "2026-12-05")}
# Job sites where the application is made too: their host is where a posting's way ends, so it is no job board.
APPLIED_ON = {"nhsjobs"}


class EveryScript(unittest.TestCase):
    def test_there_is_one_fake_posting_for_each_script(self):
        self.assertEqual(sorted(ROWS), [p.stem for p in SCRIPTS])

    def test_is_generic_with_terms_of_unrelated_professions(self):
        for path in SCRIPTS + [DIR / "_common.py"]:
            with self.subTest(path.stem):
                self.assertEqual(generic_check.report(path.read_text(), TERMS), [])

    def test_parses_as_python_3_9_and_imports_only_the_standard_library(self):
        allowed = {"_common", "datetime", "email", "http", "json", "os", "re", "sys", "time", "urllib", "xml"}
        for path in SCRIPTS + [DIR / "_common.py"]:
            with self.subTest(path.stem):
                tree = ast.parse(path.read_text(), feature_version=(3, 9))
                names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
                self.assertEqual(names - allowed, set())

    def test_starts_under_dash_i_as_the_runner_launches_it(self):
        for path in SCRIPTS:
            with self.subTest(path.stem):
                # Nothing to ask for: no terms for a searched board, a resume point with nothing left for a whole one.
                done = {"script": path.stem, "page": 1, "queue": [], "later": [], "old": {}}
                env = dict(os.environ, KINGS_TERMS="", KINGS_RESUME=json.dumps(done), KINGS_PROGRESS="")
                out = subprocess.run([sys.executable, "-I", str(path)], env=env, capture_output=True, text=True,
                                     timeout=60).stdout
                answer = json.loads(out)
                self.assertTrue(answer.get("jobs") == [] or "needs search terms" in answer["error"], answer)
                self.assertIn("\n# timeout: 600\n", path.read_text())

    def test_every_sources_host_is_known_as_a_job_board(self):
        for path in SCRIPTS:
            with self.subTest(path.stem):
                host = origin.host(load(path.stem).API.replace("%d", "1"))
                self.assertEqual(bool(origin.BOARDS.search(host)), path.stem not in APPLIED_ON, host)
                labels = host.split(".")
                names = {company_leads.key("".join(labels)), company_leads.key(labels[0]),
                         company_leads.key(path.stem)}
                self.assertTrue(names & company_leads.BOARDS, names)
        self.assertTrue(origin.BOARDS.search("arbeitnow.co.uk"))

    def test_has_a_section_and_a_table_row_in_the_index(self):
        index = (DIR / "README.md").read_text()
        for path in SCRIPTS:
            with self.subTest(path.stem):
                self.assertIn("[`%s`](%s)" % (path.name, path.name), index)
        self.assertEqual(index.count("\n- **How it is read:**"), len(SCRIPTS))
        self.assertEqual(index.count("\n| ["), len(SCRIPTS))
        for path in SCRIPTS:
            self.assertIn("| `aggregator %s` |" % path.stem, index)

    def test_the_catalog_links_the_index(self):
        self.assertIn("(aggregators/README.md)", (SKILL / "sources-catalog.md").read_text())

    def test_converts_a_posting_with_its_company_and_date(self):
        for name, row in ROWS.items():
            with self.subTest(name):
                job = load(name).convert(row(5, 1))
                link, date = CONVERTED.get(name, ("https://example.com/1", "2026-12-05"))
                self.assertEqual((job["title"], job["link"], job["company"], job["date"]),
                                 ("Nurse", link, "Initech", date))


def printed(module, terms="nurse", since="", **env):
    """What the script prints, read back."""
    env = dict({"KINGS_TERMS": terms, "KINGS_SINCE": since, "KINGS_PROGRESS": "", "KINGS_RESUME": ""}, **env)
    with mock.patch.dict(os.environ, env), mock.patch.object(common.time, "sleep"), \
            mock.patch("sys.stdout", new_callable=StringIO) as out:
        try:
            common.emit(module.main)
        except SystemExit:
            pass
    return json.loads(out.getvalue())


class SearchedBoards(unittest.TestCase):
    ANSWERS = {"himalayas": lambda rows: {"jobs": rows},
               "4dayweek": lambda rows: {"data": rows, "has_more": False},
               "remotejobs": lambda rows: {"data": rows, "pagination": {"has_more": False}},
               "remotefirstjobs": lambda rows: {"jobs": rows}}

    def answers(self, name, *rows):
        """One page with the rows, then empty ones (Himalayas asks until a page is empty)."""
        def fetch(url, deadline):
            first = not fetch.calls
            fetch.calls.append(url)
            return self.ANSWERS[name](list(rows) if first else [])
        fetch.calls = []
        return fetch

    def test_one_encoded_search_per_term(self):
        for name in SEARCHED:
            with self.subTest(name), mock.patch.object(common, "fetch", side_effect=self.answers(name)) as fetch:
                printed(load(name), "data analyst,c++")
                urls = [c.args[0] for c in fetch.call_args_list]
                self.assertEqual(len(urls), 2)
                self.assertIn("=data+analyst", urls[0])
                self.assertIn("=c%2B%2B", urls[1])

    def test_prints_the_contracts_shape(self):
        for name in SEARCHED:
            with self.subTest(name), mock.patch.object(common, "fetch", self.answers(name, ROWS[name](5, 1))):
                result = printed(load(name))
                self.assertEqual(sorted(result), ["jobs", "total"])
                self.assertIsNone(result["total"])
                self.assertEqual([j["company"] for j in result["jobs"]], ["Initech"])

    def test_a_row_that_cannot_be_read_is_left_out(self):
        for name in SEARCHED:
            with self.subTest(name), mock.patch.object(
                    common, "fetch", self.answers(name, None, "x", ROWS[name](5, 1))):
                self.assertEqual(len(printed(load(name))["jobs"]), 1)

    def test_a_null_inside_a_list_is_not_fatal(self):
        rows = {"himalayas": dict(ROWS["himalayas"](5, 1), locationRestrictions=[None, "Freedonia"]),
                "4dayweek": dict(ROWS["4dayweek"](5, 1), locations=[None, {"city": None, "country": "Freedonia"}]),
                "remotefirstjobs": dict(ROWS["remotefirstjobs"](5, 1), locations=[None, "Freedonia"])}
        for name, row in rows.items():
            with self.subTest(name):
                self.assertEqual(load(name).convert(row)["location"], "Freedonia")

    def test_a_job_the_api_only_now_shows_keeps_its_day_apart_from_date(self):
        for name in SEARCHED:
            module = load(name)
            if not module.DELAY_DAYS:
                continue
            with self.subTest(name), mock.patch.object(
                    common, "fetch", self.answers(name, ROWS[name](10 - module.DELAY_DAYS, 1))):
                job = printed(module, since="2026-12-10")["jobs"][0]
                self.assertEqual((job["date"], job["posted"]), (None, "2026-12-%02d" % (10 - module.DELAY_DAYS)))

    def test_without_terms_it_says_so_and_searches_nothing(self):
        for name in SEARCHED:
            with self.subTest(name), mock.patch.object(common, "fetch") as fetch:
                self.assertIn("needs search terms", printed(load(name), "")["error"])
                fetch.assert_not_called()

    def test_4dayweek_takes_the_company_from_the_address_when_the_posting_has_none(self):
        row = {"url": "https://example.com/job/clerk-at-initech-labs-0a1b2c3d", "company": None}
        self.assertEqual(load("4dayweek").convert(row)["company"], "Initech Labs")


def job(row):
    return {"title": "Nurse", "link": "https://example.com/%d" % row[1], "date": "2026-12-%02d" % row[0]}


class SharedRead(unittest.TestCase):
    """`_common.read`: pages as lists of (day, number) rows."""

    def read(self, pages, since="2026-12-10", queries=("nurse",), more=True, max_pages=9, env=None, **kwargs):
        asked = []

        def page_of(query, page, deadline):
            asked.append((query, page))
            rows = pages[page - 1] if page <= len(pages) else []
            if isinstance(rows, Exception):
                raise rows
            return rows, more
        with mock.patch.dict(os.environ, dict({"KINGS_PROGRESS": "", "KINGS_RESUME": ""}, **(env or {}))):
            found = common.read("x", queries, since, page_of, job, max_pages, gap=0, **kwargs)
        return found, asked

    def test_two_pages_in_a_row_older_than_the_window_end_the_query(self):
        found, asked = self.read([[(20, 1)], [(2, 2)], [(20, 3)], [(2, 4)], [(2, 5)], [(20, 6)]])
        self.assertEqual([p for _, p in asked], [1, 2, 3, 4, 5])
        self.assertEqual(len(found["jobs"]), 2)
        self.assertEqual(sorted(found), ["jobs", "whole"])

    def test_a_later_page_that_fails_keeps_the_jobs_read(self):
        found, _ = self.read([[(20, 1)], OSError("reset")])
        self.assertEqual(len(found["jobs"]), 1)
        self.assertIn("page 2 failed", found["incomplete"])

    def test_a_later_failure_raises_on_a_first_try_that_saves_progress_and_not_on_the_second(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {"KINGS_PROGRESS": os.path.join(folder, "p")}
            with self.assertRaises(OSError):
                self.read([[(20, 1)], OSError("reset")], env=env)
            resume = {"script": "x", "page": 2, "queue": ["nurse"], "later": [], "old": {}, "worked": True,
                      "notes": [], "dropped": []}
            found, _ = self.read([[], OSError("reset")], env=dict(env, KINGS_RESUME=json.dumps(resume)))
            self.assertIn("page 2 failed", found["incomplete"])

    def test_a_term_the_site_refuses_is_dropped_and_named_and_all_of_them_is_an_error(self):
        def page_of(query, page, deadline):
            if query != "nurse":
                raise refusal(400)
            return [(20, 1)], False
        with mock.patch.dict(os.environ, {"KINGS_PROGRESS": "", "KINGS_RESUME": ""}):
            found = common.read("x", ["c#", "nurse"], "", page_of, job, 9, gap=0)
            self.assertEqual(len(found["jobs"]), 1)
            self.assertIn("c# (HTTP 400 on page 1)", found["incomplete"])
            with self.assertRaises(urllib.error.HTTPError):
                common.read("x", ["c#", "f#"], "", page_of, job, 9, gap=0)
        for code in (401, 403, 429):
            with self.subTest(code), self.assertRaises(urllib.error.HTTPError):
                self.read([refusal(code)], queries=("nurse", "welder"))

    def test_a_date_is_iso_or_rfc_822_and_nothing_else(self):
        for value in ("2026-12-28", "2026-12-28T23:00:00Z", "Mon, 28 Dec 2026 23:00:00 +0000", 1798495200):
            with self.subTest(value):
                self.assertEqual(common.day(value), "2026-12-28")
        self.assertIsNone(common.day(""))
        for value in ("Mon, 28 De", "28/12/2026", "2026-12-281", "soon", ["2026-12-28"]):
            with self.subTest(str(value)), self.assertRaises(ValueError):
                common.day(value)

    def test_a_page_of_mostly_unreadable_rows_is_incomplete(self):
        with mock.patch.dict(os.environ, {"KINGS_PROGRESS": "", "KINGS_RESUME": ""}):
            found = common.read("x", ["nurse"], "", lambda q, p, d: ([(20, 1), None, None], False), job, 9, gap=0)
        self.assertEqual(len(found["jobs"]), 1)
        self.assertIn("most rows of page 1", found["incomplete"])

    def test_one_old_page_at_the_page_limit_is_the_end(self):
        found, _ = self.read([[(20, 1)], [(2, 2)]], max_pages=2)
        self.assertEqual(sorted(found), ["jobs", "whole"])

    def test_an_empty_page_with_more_announced_is_not_the_whole_board(self):
        found, _ = self.read([[(20, 1)], []], since="", queries=[None])
        self.assertFalse(found["whole"])
        self.assertIn("came empty", found["incomplete"])

    def test_the_first_request_failing_is_an_error(self):
        with self.assertRaises(OSError):
            self.read([OSError("reset")])

    def test_a_page_where_no_row_can_be_read_is_a_failure(self):
        with self.assertRaises(ValueError):
            common.converted([None], job)

    def test_an_empty_first_page_of_a_whole_board_is_an_error_and_of_a_search_is_not(self):
        with self.assertRaises(ValueError):
            self.read([[]], queries=[None])
        self.assertEqual(self.read([[]])[0]["jobs"], [])

    def test_a_cap_is_reported_and_every_query_gets_its_first_page(self):
        pages = [[(20, 1)], [(20, 2)], [(20, 3)]]
        found, asked = self.read(pages, queries=("nurse", "welder"), max_requests=3)
        self.assertEqual(asked, [("nurse", 1), ("welder", 1), ("nurse", 2)])
        self.assertIn("request limit: 2 of 2", found["incomplete"])
        self.assertIn("more than 2 pages", self.read(pages, max_pages=2)[0]["incomplete"])
        ceiling = self.read(pages, max_pages=2, ceiling=True)[0]
        self.assertIn("more than 2 pages", ceiling["capped"])
        self.assertNotIn("incomplete", ceiling)

    def test_saves_each_page_and_goes_on_from_where_it_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "progress.jsonl")
            pages = [[(20, 1)], [(20, 2)], [(20, 3)]]
            with self.assertRaises(OSError):
                self.read(pages[:2] + [OSError("reset")], env={"KINGS_PROGRESS": path})
            with open(path) as f:
                steps = [json.loads(line) for line in f]
            self.assertEqual([len(s["jobs"]) for s in steps], [1, 1])
            found, asked = self.read(pages, more=True, max_pages=3,
                                     env={"KINGS_RESUME": json.dumps(steps[-1]["resume"])})
            self.assertEqual([p for _, p in asked], [3])
            self.assertEqual([j["link"] for j in found["jobs"]], ["https://example.com/3"])
            self.assertFalse(found["whole"])

    def test_another_scripts_resume_point_is_ignored(self):
        _, asked = self.read([[(20, 1)]], more=False, env={"KINGS_RESUME": '{"script": "other", "page": 7}'})
        self.assertEqual(asked, [("nurse", 1)])


def events(result):
    return ("event: message\ndata: %s\n\n" % json.dumps({"jsonrpc": "2.0", "id": 1, "result": result})).encode()


def table(count, *rows):
    lines = ["Found **{:,}** matching jobs.".format(count), "| Title | Company |", "|---|---|"]
    return "\n".join(lines + ["| %s |" % " | ".join(row) for row in rows]).encode()


def xml_page(rows):
    ads = "".join("<vacancyDetails><title>%s</title><url>%s</url><employer>%s</employer><postDate>%s</postDate>"
                  "<locations><location>Springfield</location></locations></vacancyDetails>"
                  % (r["title"], r["url"], r["employer"], r["postDate"]) for r in rows)
    return ("<nhsJobs>%s<totalPages>1</totalPages></nhsJobs>" % ads).encode()


def asked(call):
    """The query of a request's address."""
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(call.args[0]).query))


class Boards(unittest.TestCase):
    """The answer of each site as bytes, so what a script asks and how it reads are both seen."""
    ANSWERS = {
        "workable": lambda rows: table(len(rows), *rows),
        "whatjobs": lambda rows: events({"structuredContent": {"jobs": rows}}),
        "solides": lambda rows: events({"content": [{"text": json.dumps({"vagas": rows})}]}),
        "jobtech": lambda rows: json.dumps({"hits": rows, "total": {"value": len(rows)}}).encode(),
        "eures": lambda rows: json.dumps({"jvs": rows, "numberRecords": len(rows)}).encode(),
        "nhsjobs": xml_page,
        "jobicy": lambda rows: json.dumps({"jobs": rows, "nextCursor": None}).encode(),
        "neobankbeat": lambda rows: json.dumps({"jobs": rows}).encode(),
        "remoteok": lambda rows: json.dumps([{"legal": "terms"}] + rows).encode(),
    }
    SEARCHED = ["workable", "solides", "jobtech", "eures", "nhsjobs"]

    def script(self, name):
        module = load(name)
        if name == "solides":
            module.session["Mcp-Session-Id"] = "made-up"
        if name == "whatjobs":
            module.MARKETS = ["us"]
        return module

    def run_script(self, module, *answers, **kwargs):
        with mock.patch.object(common, "get", side_effect=list(answers)) as get:
            result = printed(module, **kwargs)
        self.asked = get.call_args_list
        return result



class NewBoards(Boards):
    def test_every_script_is_read_from_its_own_answer(self):
        for name, answer in self.ANSWERS.items():
            with self.subTest(name):
                result = self.run_script(self.script(name), answer([ROWS[name](5, 1)]))
                self.assertIsNone(result.get("error"))
                self.assertEqual([j["company"] for j in result["jobs"]], ["Initech"])

    def test_one_encoded_search_per_term(self):
        for name in self.SEARCHED:
            with self.subTest(name):
                answer = self.ANSWERS[name]([])
                result = self.run_script(self.script(name), answer, answer, terms="data analyst,c++")
                self.assertEqual((result["total"], result["jobs"], len(self.asked)), (None, [], 2))
                call = self.asked[0].args
                sent = call[0] + (call[3].decode() if len(call) > 3 and call[3] else "")
                self.assertTrue("data+analyst" in sent or '"data analyst"' in sent, sent)

    def test_the_searched_ones_need_terms(self):
        for name in self.SEARCHED + ["whatjobs"]:
            with self.subTest(name):
                result = self.run_script(self.script(name), terms="")
                self.assertIn("needs search terms", result["error"])
                self.assertEqual(len(self.asked), 0)

    def test_workable_asks_a_full_search_again_by_work_arrangement(self):
        module, row = load("workable"), ROWS["workable"]
        result = self.run_script(module, table(61, row(5, 1)), table(30, row(5, 2)), table(30, row(5, 3)),
                                 table(1, row(5, 4)), since="2026-12-01")
        self.assertEqual([asked(c).get("workplace") for c in self.asked], [None, "on_site", "hybrid", "remote"])
        self.assertNotIn("incomplete", result)
        self.assertIn("day_range=", self.asked[0].args[0])
        self.assertEqual(len(result["jobs"]), 4)
        self.assertNotIn("capped", result)

    def test_workable_says_so_when_the_parts_add_up_to_less_than_the_whole(self):
        row = ROWS["workable"]
        result = self.run_script(load("workable"), table(45, row(5, 1)), table(20, row(5, 2)), table(0), table(0))
        self.assertIn("1 searches had more", result["capped"])
        # A blank employment type is in none of the parts.
        answers = [table(45, row(5, 1)), table(45, row(5, 2)), table(0), table(0), table(20, row(5, 3)), table(0),
                   table(0), table(0)]
        result = self.run_script(load("workable"), *answers)
        self.assertEqual([asked(c).get("employment_type") for c in self.asked],
                         [None, None, None, None, "Full-time", "Part-time", "Contract", "Temporary"])
        self.assertIn("1 searches had more", result["capped"])

    def test_workable_searches_every_term_before_it_splits_one_and_names_the_ones_never_searched(self):
        module, row = load("workable"), ROWS["workable"]
        module.MAX_SEARCHES = 3
        result = self.run_script(module, table(99, row(5, 1)), table(99, row(5, 2)), table(1, row(5, 3)),
                                 terms="nurse,welder")
        self.assertEqual([asked(c)["query"] for c in self.asked], ["nurse", "welder", "nurse"])
        self.assertIn("request limit", result["incomplete"])
        module = load("workable")
        module.MAX_SEARCHES = 1
        result = self.run_script(module, table(99, row(5, 1)), terms="nurse,welder")
        self.assertIn("never searched: welder", result["incomplete"])
        self.assertEqual(len(result["jobs"]), 1)

    def test_workable_keeps_the_parts_to_ask_and_the_cuts_in_its_resume_point(self):
        row = ROWS["workable"]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "p")
            module = load("workable")
            module.MAX_SEARCHES = 2
            self.run_script(module, table(45, row(5, 1)), table(20, row(5, 2)), KINGS_PROGRESS=path)
            with open(path) as f:
                resume = json.dumps([json.loads(line) for line in f][-1]["resume"])
        result = self.run_script(load("workable"), table(0), table(0), KINGS_RESUME=resume)
        self.assertEqual([asked(c)["workplace"] for c in self.asked], ["hybrid", "remote"])
        self.assertIn("1 searches had more", result["capped"])

    def test_workable_keeps_a_title_with_a_bar_and_refuses_an_answer_without_a_count(self):
        module = load("workable")
        row = module.parse(table(1, ["Nurse \\| Nights"] + ROWS["workable"](5, 1)[1:]).decode())[1][0]
        self.assertEqual(module.convert(row)["title"], "Nurse | Nights")
        self.assertIn("no result count", self.run_script(module, b"<html>")["error"])

    def test_nhsjobs_says_incomplete_when_a_search_passes_its_own_page_limit(self):
        module = load("nhsjobs")
        module.MAX_PAGES = 1
        answer = xml_page([ROWS["nhsjobs"](5, 1)]).replace(b"<totalPages>1<", b"<totalPages>2<")
        result = self.run_script(module, answer)
        self.assertIn("more than 1 pages", result["incomplete"])
        self.assertNotIn("capped", result)

    def test_platsbanken_past_the_sites_offset_is_capped(self):
        module = load("jobtech")
        module.MAX_PAGES = 1
        full = json.dumps({"hits": [ROWS["jobtech"](5, 1)], "total": {"value": 5000}}).encode()
        result = self.run_script(module, full)
        self.assertIn("more than 1 pages", result["capped"])
        self.assertNotIn("incomplete", result)

    def test_whatjobs_searches_each_country_and_says_when_an_answer_is_full(self):
        module = load("whatjobs")
        module.MARKETS = ["us", "br"]
        full = self.ANSWERS["whatjobs"]([ROWS["whatjobs"](5, n) for n in range(10)])
        unserved = events({"content": [{"text": "can't show listings here yet"}]})
        result = self.run_script(module, full, unserved)
        sent = [json.loads(c.args[3])["params"]["arguments"] for c in self.asked]
        self.assertEqual([a["market"] for a in sent], ["us", "br"])
        self.assertEqual((len(result["jobs"]), result["jobs"][0]["location"]), (10, "Springfield, US"))
        self.assertIn("1 searches filled", result["capped"])

    def test_eures_sends_the_window_as_the_portals_period(self):
        module = load("eures")
        body = json.loads(module.build("nurse", 2, datetime.date.today().isoformat()))
        self.assertEqual((body["page"], body["publicationPeriod"]), (2, "LAST_DAY"))
        self.assertNotIn("publicationPeriod", json.loads(module.build("nurse", 1, "2020-01-01")))
        self.assertGreaterEqual(module.GAP, 10)

    def test_eures_window_reaches_the_start_of_the_day_of_since(self):
        module = load("eures")
        for back, period in ((0, "LAST_DAY"), (1, "LAST_THREE_DAYS"), (3, "LAST_WEEK"), (7, "LAST_MONTH")):
            since = (datetime.date.today() - datetime.timedelta(back)).isoformat()
            with self.subTest(back):
                self.assertEqual(json.loads(module.build("nurse", 1, since))["publicationPeriod"], period)

    def test_eures_keeps_a_job_dated_the_day_before_the_window(self):
        answer = self.ANSWERS["eures"]([ROWS["eures"](9, 1), ROWS["eures"](8, 2)])
        result = self.run_script(load("eures"), answer, since="2026-12-10")
        self.assertEqual([(j["date"], j["posted"]) for j in result["jobs"]], [(None, "2026-12-09")])

    def test_jobicy_follows_the_cursor_and_keeps_it_for_a_resumed_run(self):
        row = ROWS["jobicy"]
        first = json.dumps({"jobs": [row(20, 1)], "nextCursor": "a b"}).encode()
        second = self.ANSWERS["jobicy"]([row(20, 2)])
        result = self.run_script(load("jobicy"), first, second)
        self.assertEqual((len(result["jobs"]), result["total"]), (2, None))
        self.assertIn("cursor=a+b", self.asked[1].args[0])
        self.assertIn("last 7 days", result["capped"])
        resume = {"script": "jobicy", "page": 2, "queue": [None], "later": [], "old": {}, "memo": {"cursor": "a b"}}
        result = self.run_script(load("jobicy"), second, KINGS_RESUME=json.dumps(resume))
        self.assertEqual(len(self.asked), 1)
        self.assertIn("cursor=a+b", self.asked[0].args[0])

    def test_remoteok_says_so_only_when_the_window_reaches_past_the_feed(self):
        feed = self.ANSWERS["remoteok"]([ROWS["remoteok"](20, 1), ROWS["remoteok"](5, 2), None])
        self.assertNotIn("capped", self.run_script(load("remoteok"), feed, since="2026-12-10"))
        self.assertIn("100 newest", self.run_script(load("remoteok"), feed, since="2026-12-01")["capped"])

    def test_neobankbeat_keeps_a_job_that_waited_for_the_weekly_refresh(self):
        rows = [ROWS["neobankbeat"](8, 1), ROWS["neobankbeat"](1, 2)]
        result = self.run_script(load("neobankbeat"), self.ANSWERS["neobankbeat"](rows), since="2026-12-10")
        self.assertEqual([(j["date"], j["posted"]) for j in result["jobs"]], [(None, "2026-12-08")])

    def test_whatjobs_old_jobs_do_not_make_an_answer_full(self):
        old = self.ANSWERS["whatjobs"]([ROWS["whatjobs"](1, n) for n in range(10)])
        module = load("whatjobs")
        module.MARKETS = ["us"]
        self.assertNotIn("capped", self.run_script(module, old, since="2026-12-10"))
        self.assertIn("capped", self.run_script(load("whatjobs"), old, old, since="2026-12-01", KINGS_COUNTRY="US"))

    def test_neobankbeat_gives_nothing_from_a_file_older_than_the_window(self):
        rows = [ROWS["neobankbeat"](8, 1), dict(ROWS["neobankbeat"](8, 2), posted=None)]
        stale = json.dumps({"generated": "2026-12-07", "jobs": rows}).encode()
        result = self.run_script(load("neobankbeat"), stale, since="2026-12-10")
        self.assertEqual((result.get("error"), result["jobs"]), (None, []))
        self.assertEqual(len(self.run_script(load("neobankbeat"), stale, since="2026-12-09")["jobs"]), 2)
        self.assertIn("no jobs", self.run_script(load("neobankbeat"), b'{"jobs": []}')["error"])


class Options(Boards):
    """What a source's line can ask of its script (`country=BR,US`)."""
    def test_the_line_gives_each_script_the_countries_it_declares(self):
        for line, expected in (("aggregator whatjobs country=br,US", "BR,US"), ("aggregator eures country=DE", "DE"),
                               ("aggregator workable country=NZ,NZ", "NZ")):
            with self.subTest(line):
                self.assertEqual(sr.aggregator_reads(line)[0][1], {"KINGS_COUNTRY": expected})
                self.assertTrue(sr.own_reader(line))
        self.assertEqual(sr.aggregator_reads("aggregator whatjobs"), [("whatjobs", {})])

    def test_anything_else_on_the_line_is_an_error(self):
        for line, why in (("aggregator whatjobs city=Recife", "unknown option"),
                          ("aggregator whatjobs country=XX", "does not take 'XX'"),
                          ("aggregator eures country=US", "does not take 'US'"),
                          ("aggregator workable country=Brazil", "does not take 'BRAZIL'"),
                          ("aggregator whatjobs country=", "does not take ''"),
                          ("aggregator whatjobs country=BR country=US", "repeated option"),
                          ("aggregator whatjobs country=BR;rm", "does not take"),
                          ("aggregator whatjobs --country=BR", "unknown option"),
                          ("aggregator remoteok country=BR", "it takes no option")):
            with self.subTest(line), self.assertRaisesRegex(sr.UnknownAggregator, why):
                sr.aggregator_reads(line)

    def test_a_setting_comes_from_the_line_and_never_from_the_runners_environment(self):
        done = mock.Mock(stdout='{"total": null, "jobs": []}')
        with mock.patch.object(sr.subprocess, "run", return_value=done) as run:
            sr.run_code("aggregator whatjobs country=BR\naggregator eures", ".", {"KINGS_COUNTRY": "US"})
        self.assertEqual([c.kwargs["env"].get("KINGS_COUNTRY") for c in run.call_args_list], ["BR", None])

    def test_whatjobs_reads_a_chosen_country_term_by_term_and_deeper(self):
        module = load("whatjobs")
        row = ROWS["whatjobs"]
        old, new = [row(1, n) for n in range(10)], [row(20, n + 10) for n in range(3)]
        answer = self.ANSWERS["whatjobs"]
        result = self.run_script(module, answer([]), answer(old), answer(old), answer(new), since="2026-12-10",
                                 KINGS_COUNTRY="GB")
        sent = [json.loads(c.args[3])["params"] for c in self.asked]
        self.assertEqual([p["name"] for p in sent], ["search_latest_jobs"] + ["search_jobs"] * 3)
        self.assertEqual([p["arguments"].get("chunk_number") for p in sent], [None, 1, 2, 3])
        self.assertNotIn("incomplete", result)
        self.assertEqual(sent[0]["arguments"]["market"], "uk")
        # Two old pages in a row don't end a ranked search.
        self.assertEqual(len(result["jobs"]), 3)
        self.assertNotIn("capped", result)

    def test_whatjobs_past_its_depth_is_capped(self):
        module = load("whatjobs")
        module.DEPTH = 2
        full = self.ANSWERS["whatjobs"]([ROWS["whatjobs"](20, n) for n in range(10)])
        result = self.run_script(module, full, full, full, KINGS_COUNTRY="BR")
        self.assertIn("1 searches filled", result["capped"])
        self.assertNotIn("incomplete", result)

    def test_whatjobs_takes_a_term_with_a_colon_and_counts_a_job_once(self):
        row = dict(ROWS["whatjobs"](20, 1), location="\u2014")
        answer = self.ANSWERS["whatjobs"]
        again = dict(row, url=row["url"] + "?utm_content=b&utm_term=c")
        result = self.run_script(load("whatjobs"), answer([dict(row, url=row["url"] + "?utm_content=a")]),
                                 answer([again]), terms="Lead: Nurse", KINGS_COUNTRY="US")
        self.assertEqual({json.loads(c.args[3])["params"]["arguments"]["keyword"] for c in self.asked}, {"Lead: Nurse"})
        self.assertEqual([j["location"] for j in result["jobs"]], ["US"])

    def test_whatjobs_without_a_country_goes_market_by_market(self):
        module = load("whatjobs")
        module.MARKETS = ["us", "br"]
        self.assertEqual(module.queries(["a", "b", "c", "d", "e"], []),
                         ["us:a,b,c,d", "us:e", "br:a,b,c,d", "br:e"])

    def test_eures_searches_each_country_while_the_requests_reach(self):
        module = load("eures")
        self.assertEqual(module.queries(["a", "b"], ["DE", "PT"]), ["DE:a", "PT:a", "DE:b", "PT:b"])
        module.MAX_REQUESTS = 3
        self.assertEqual(module.queries(["a", "b"], ["DE", "PT"]), [":a", ":b"])

    def test_eures_searches_titles_in_the_chosen_countries_and_is_incomplete_past_its_limits(self):
        module = load("eures")
        body = json.loads(module.build("nurse", 1, "", ["DE", "GR"]))
        self.assertEqual((body["locationCodes"], body["keywords"][0]["specificSearchCode"]), (["de", "el"], "TITLE"))
        self.assertNotIn("locationCodes", json.loads(module.build("nurse", 1, "")))
        module.MAX_REQUESTS = 1
        full = json.dumps({"jvs": [ROWS["eures"](20, 1)], "numberRecords": 900}).encode()
        result = self.run_script(module, full, terms="nurse,welder")
        self.assertIn("never searched: welder", result["incomplete"])
        self.assertNotIn("capped", result)

    def test_workable_splits_a_full_arrangement_by_employment_type_in_each_country(self):
        row = ROWS["workable"]
        answers = [table(99, row(5, 1)), table(40, row(5, 2)), table(30), table(29)] + \
            [table(10, row(5, n)) for n in range(3, 7)]
        result = self.run_script(load("workable"), *answers, KINGS_COUNTRY="BR")
        queries = [asked(c) for c in self.asked]
        self.assertEqual({q["location"] for q in queries}, {"BR"})
        self.assertEqual([q.get("employment_type") for q in queries][4:],
                         ["Full-time", "Part-time", "Contract", "Temporary"])
        self.assertEqual((len(result["jobs"]), "capped" in result), (6, False))


class GoingOn(unittest.TestCase):
    """A shipped script that runs out of its own requests or time is run again from where it stopped."""

    # A stand-in for a shipped script: `_common.read` over pages of one job each, two requests a pass.
    SCRIPT = (
        "# timeout: 600\n"
        "import os, sys, urllib.error\n"
        "sys.path.insert(0, %r)\n"
        "import _common as common\n"
        "def page_of(term, page, deadline):\n"
        "    if page == int(os.environ.get('REFUSE_AT', 0)):\n"
        "        raise urllib.error.HTTPError('u', int(os.environ.get('REFUSAL', 429)), 'no', {}, None)\n"
        "    last = int(os.environ['PAGES'])\n"
        "    return [page], page < last\n"
        "convert = lambda n: {'title': 'Nurse', 'link': 'https://example.com/%%d?utm_x=%%f' %% (min(n, int(os.environ.get('DISTINCT', 99))), os.getpid()),\n"
        "                     'date': None}\n"
        "def main():\n"
        "    result = common.search('paged', page_of, convert, gap=0, max_pages=50, max_requests=2, goes_on=True)\n"
        "    if not os.environ.get('KINGS_RESUME'):\n"
        "        common.capped(result, 'the first answer was full')\n"
        "    return result\n"
        "common.emit(main)\n")

    def test_only_eures_asks_to_be_gone_on_with(self):
        self.assertEqual([p.stem for p in SCRIPTS if sr.goes_on(p.stem)], ["eures"])
        self.assertEqual(sr.most_time("aggregator remotejobs"), 600)
        self.assertEqual(sr.most_time("aggregator eures"), sr.CONTINUED_TIMEOUT)

    def test_remotejobs_and_himalayas_make_one_pass(self):
        for name, limit in (("remotejobs", 90), ("himalayas", 100)):
            with self.subTest(name):
                module = load(name)
                answer = {"data": [ROWS["remotejobs"](5, 1)], "pagination": {"has_more": True}} \
                    if name == "remotejobs" else {"jobs": [ROWS["himalayas"](5, 1)]}
                with mock.patch.object(common, "fetch", return_value=answer) as fetch:
                    result = printed(module, ",".join("t%d" % i for i in range(60)))
                self.assertLessEqual(fetch.call_count, limit)
                self.assertIn("request limit", result["incomplete"])
                self.assertNotIn("more", result)

    def lines(self, *answers, **env):
        """`run_code` over two `aggregator eures` lines answered as given: a dict, a text or an exception each."""
        left = list(answers)

        def run(*args, **kwargs):
            answer = left.pop(0)
            if callable(answer):
                answer = answer(kwargs["env"])
            if isinstance(answer, Exception):
                raise answer
            return mock.Mock(stdout=answer if isinstance(answer, str) else json.dumps(answer))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sr.subprocess, "run", run):
            env = {k: os.path.join(folder, "progress.jsonl") for k in env}
            _, jobs, notes = sr.run_code("aggregator eures\n" * self.count, folder, dict(sr.own_env(), **env), "a,b")
        return jobs, notes

    def cut(self, n, **more):
        return dict({"total": None, "jobs": [{"title": "Nurse", "link": "https://example.com/%d" % n}],
                     "incomplete": "request limit", "resume": {"script": "eures:", "page": n}, "missing": ["a"]}, **more)

    def test_a_resume_point_is_handed_over_only_when_every_incomplete_line_has_one(self):
        self.count = 2
        other = {"total": None, "jobs": [], "incomplete": "page 1 came empty"}
        _, notes = self.lines(self.cut(2), other)
        self.assertNotIn("resume", notes)
        self.assertNotIn("missing", notes)
        _, notes = self.lines(self.cut(2), self.cut(3, missing=["b"]))
        self.assertEqual(([r["page"] for r in notes["resume"]], notes["missing"]), ([2, 3], ["a", "b"]))
        _, notes = self.lines(self.cut(2), {"total": None, "jobs": []})
        self.assertEqual(notes["resume"]["page"], 2)

    def test_a_refused_term_is_among_the_missing_ones(self):
        def page_of(term, page, deadline):
            if term == "c++":
                raise refusal(400)
            return [(20, 1)], True
        with mock.patch.dict(os.environ, {"KINGS_PROGRESS": "", "KINGS_RESUME": "", "KINGS_TERMS": "c++,nurse"}):
            found = common.read("x", ["c++", "nurse"], "", page_of, job, 9, max_requests=3, gap=0, goes_on=True)
        self.assertEqual(found["missing"], ["c++", "nurse"])
        self.assertNotIn("more", found)

    def test_a_later_pass_that_fails_is_said_and_what_was_read_is_kept(self):
        self.count = 1

        def saves_and_dies(env):
            with open(env["KINGS_PROGRESS"], "a") as f:
                f.write(json.dumps({"jobs": [{"title": "Nurse", "link": "https://example.com/9"}],
                                    "resume": {"script": "eures:", "page": 7}}) + "\n")
            return subprocess.TimeoutExpired("x", 1)
        for answer, why in ((saves_and_dies, "timed out"), ("<html>", "could not be read"), ("[]", "no list"),
                            ({"error": "HTTPError: 429"}, "429")):
            with self.subTest(why):
                jobs, notes = self.lines(self.cut(2, more=True), answer, KINGS_PROGRESS="")
                self.assertIn("request limit; a later pass failed", notes["incomplete"])
                self.assertIn(why, notes["incomplete"])
                self.assertEqual((len(jobs), notes["resume"]["page"]), (2, 7) if callable(answer) else (1, 2))

    def go(self, pages, **env):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "paged.py").write_text(self.SCRIPT % str(DIR))
            env = dict(sr.own_env(), PAGES=str(pages), KINGS_PROGRESS=os.path.join(folder, "p"), **env)
            with mock.patch.object(sr, "AGGREGATORS", folder), \
                    mock.patch.object(sr.subprocess, "run", wraps=sr.subprocess.run) as run:
                _, jobs, notes = sr.run_code("aggregator paged", folder, env, "nurse")
        self.passes = [c.kwargs for c in run.call_args_list]
        return jobs, notes

    def test_it_goes_on_and_finishes_and_keeps_an_earlier_cap(self):
        jobs, notes = self.go(5)
        self.assertEqual((len(self.passes), len(jobs)), (3, 5))
        self.assertEqual(notes, {"capped": "the first answer was full"})
        self.assertIn("KINGS_RESUME", self.passes[1]["env"])
        self.assertLessEqual(int(self.passes[1]["env"]["KINGS_SECONDS"]), sr.CONTINUED_TIMEOUT)

    def test_it_stops_at_the_limit_and_carries_where_it_stopped(self):
        jobs, notes = self.go(20)
        self.assertEqual((len(self.passes), len(jobs)), (1 + sr.MORE_PASSES, 8))
        self.assertIn("request limit", notes["incomplete"])
        self.assertEqual((notes["resume"]["page"], notes["missing"]), (9, ["nurse"]))

    def test_no_pass_after_a_refusal(self):
        for code, pages in (("429", 3), ("403", 3), ("400", 2)):
            with self.subTest(code):
                _, notes = self.go(20, REFUSE_AT=str(pages), REFUSAL=code)
                self.assertEqual(len(self.passes), 2 if pages == 3 else 1)
                self.assertIn("incomplete", notes)

    def test_no_pass_when_there_is_no_time_for_one(self):
        with mock.patch.object(sr, "CONTINUED_TIMEOUT", sr.LEAST_PASS - 1):
            _, notes = self.go(20)
        self.assertEqual((len(self.passes), notes["missing"]), (1, ["nurse"]))

    def test_the_same_job_of_two_passes_comes_once(self):
        jobs, _ = self.go(6, DISTINCT="3")
        self.assertEqual((len(self.passes), len(jobs)), (3, 3))


class Answer:
    def __init__(self, *parts):
        self.parts = list(parts)

    def read1(self, size):
        part = self.parts.pop(0) if self.parts else b""
        if isinstance(part, Exception):
            raise part
        return part

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def refusal(code, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://example.com", code, "no", headers, None)


class Requests(unittest.TestCase):
    def fetch(self, *answers, seconds=60):
        with mock.patch.object(common.urllib.request, "urlopen", side_effect=list(answers)) as urlopen, \
                mock.patch.object(common.time, "sleep") as sleep:
            self.urlopen, self.sleep = urlopen, sleep
            return common.fetch("https://example.com", common.deadline_in(seconds))

    def test_retries_a_cut_connection_a_timeout_a_429_and_a_5xx(self):
        for failure in (ConnectionResetError(), TimeoutError(), OSError(), http.client.IncompleteRead(b""),
                        refusal(429), refusal(503), Answer(b"{", ConnectionResetError())):
            with self.subTest(repr(failure)):
                self.assertEqual(self.fetch(failure, Answer(b'{"a"', b": 1}")), {"a": 1})
                self.assertEqual(self.urlopen.call_count, 2)

    def test_waits_what_the_site_asks(self):
        self.fetch(refusal(429, "7"), Answer(b"{}"))
        self.sleep.assert_called_once_with(7)

    def test_gives_up_at_once_on_a_wait_past_the_limit_and_on_a_404(self):
        for failure in (refusal(429, "900"), refusal(404)):
            with self.assertRaises(urllib.error.HTTPError):
                self.fetch(failure)
            self.assertEqual(self.urlopen.call_count, 1)

    def test_three_attempts_at_most(self):
        with self.assertRaises(OSError):
            self.fetch(OSError(), OSError(), OSError(), Answer(b"{}"))
        self.assertEqual(self.urlopen.call_count, 3)

    def test_never_asks_past_the_deadline(self):
        with self.assertRaises(common.OutOfTime):
            self.fetch(Answer(b"{}"), seconds=0)
        self.assertEqual(self.urlopen.call_count, 0)
        with self.assertRaises(OSError):
            self.fetch(OSError(), Answer(b"{}"), seconds=2)  # no time left for the wait before a second try

    def test_an_html_answer_is_an_error_that_says_so(self):
        with self.assertRaisesRegex(ValueError, "not JSON"):
            self.fetch(Answer(b"<!DOCTYPE html>Just a moment..."))


class AggregatorLine(unittest.TestCase):
    """The script line `aggregator <slug>`, which runs the plugin's own file."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        # A stand-in for the shipped folder: these scripts print what they are told, so nothing touches a site.
        shipped = self.dir / "shipped"
        shipped.mkdir()
        (shipped / "echo.py").write_text(
            "# timeout: 333\nimport json, os\nprint(json.dumps({'total': None, 'jobs': [{'title': os.environ["
            "'KINGS_TERMS'], 'link': 'https://example.com/1', 'date': os.environ.get('KINGS_SINCE')}]}))\n")
        (shipped / "broken.py").write_text("print('{\"error\": \"404\"}')\n")
        (shipped / "_helper.py").write_text("")
        answer = {"total": 1, "jobs": [{"title": "Nurse", "link": "https://example.com/1"}], "capped": "500 a search"}
        (shipped / "counted.py").write_text("import json\nprint(json.dumps(%r))\n" % answer)
        (shipped / "empty.py").write_text("print('{\"total\": null, \"jobs\": []}')\n")
        patch = mock.patch.object(sr, "AGGREGATORS", str(shipped))
        patch.start()
        self.addCleanup(patch.stop)
        self.scripts = str(self.dir / "scripts")

    def store(self, source_id, line):
        path = self.dir / (source_id + ".line")
        path.write_text(line + "\n")
        self.cli("set", "--scripts", self.scripts, source_id, str(path))

    def cli(self, *args):
        with mock.patch.object(sys, "argv", ["sources_run.py", *args]), \
                mock.patch("sys.stdout", new_callable=StringIO) as out, \
                mock.patch("sys.stderr", new_callable=StringIO) as err:
            try:
                sr.main()
            except SystemExit as e:
                self.status = e.code
        return out.getvalue() + err.getvalue()

    def run_sources(self, *extra):
        out = str(self.dir / "out")
        with mock.patch.object(sr, "RETRY_PAUSE", 0):
            text = self.cli("run", "--scripts", self.scripts, "--out", out, "--terms", "nurse",
                            "--health", str(self.dir / "health.json"), "--repair", str(self.dir / "repair"), *extra)
        with open(os.path.join(out, "script-results.json")) as f:
            return {r["id"]: r for r in json.load(f)}, text

    def test_runs_the_shipped_file_with_terms_and_date_and_no_approval(self):
        self.store("echo", "aggregator echo")
        results, _ = self.run_sources("--since", "2026-12-01")
        self.assertEqual([(j["title"], j["date"]) for j in results["echo"]["jobs"]], [("nurse", "2026-12-01")])
        self.assertIn("no script waiting", self.cli("pending", "--scripts", self.scripts))
        self.assertIn("needs no approval", self.cli("show", "--scripts", self.scripts, "echo"))
        self.assertIn("approved 0 scripts", self.cli("approve", "--scripts", self.scripts, "echo"))

    def test_a_since_with_a_time_keeps_the_jobs_of_its_day_and_the_script_gets_the_day(self):
        self.store("echo", "aggregator echo")
        for since in ("2026-12-01 01:21", "2026-12-01T23:59:00-03:00"):
            results, _ = self.run_sources("--since", since)
            self.assertEqual([(j["title"], j["date"]) for j in results["echo"]["jobs"]], [("nurse", "2026-12-01")])
        self.assertIn("is not a date", self.run_sources("--since", "yesterday")[1])

    def test_takes_the_time_limit_of_the_shipped_file(self):
        self.assertEqual(sr.time_limit("aggregator echo"), 333)

    def test_an_unknown_slug_or_a_path_is_an_error_and_runs_nothing(self):
        for line in ("aggregator _helper", "aggregator nowhere", "aggregator ../echo", "aggregator"):
            with self.subTest(line):
                with self.assertRaises(sr.UnknownAggregator):
                    sr.aggregators(line)
                self.store("bad", line)
                with mock.patch.object(sr.subprocess, "run") as run:
                    results, _ = self.run_sources()
                run.assert_not_called()
                self.assertTrue(results["bad"]["error"].startswith("unknown aggregator"), results["bad"])

    def test_a_line_mixed_with_code_is_an_own_script(self):
        self.assertIsNone(sr.aggregators("aggregator echo\nimport os\n"))

    def test_a_failing_one_is_never_queued_for_repair_and_says_so(self):
        self.store("broken", "aggregator broken")
        repair = self.dir / "repair"
        repair.mkdir()
        (repair / "broken.json").write_text("{}")  # left by an own script this source had before
        results, text = self.run_sources()
        self.assertTrue(results["broken"]["plugin_script"])
        self.assertIn("update the plugin", text)
        self.assertEqual(list(repair.glob("*.json")), [])

    def test_a_missing_folder_is_that_sources_error_not_the_end_of_the_run(self):
        self.store("echo", "aggregator echo")
        with mock.patch.object(sr, "AGGREGATORS", str(self.dir / "gone")):
            results, _ = self.run_sources()
        self.assertIn("folder is missing", results["echo"]["error"])

    def test_a_ceiling_is_reported_and_is_not_incomplete(self):
        self.store("counted", "aggregator counted")
        results, text = self.run_sources()
        self.assertEqual(results["counted"]["capped"], "500 a search")
        self.assertNotIn("incomplete", results["counted"])
        self.assertIn("CAPPED: counted", text)

    def test_capped_from_a_script_of_the_users_own_is_ignored(self):
        code = "import json\nprint(json.dumps({'total': None, 'jobs': [], 'capped': 'no more'}))\n"
        with tempfile.TemporaryDirectory() as scratch:
            self.assertEqual(sr.run_code(code, scratch)[2], {})

    def test_a_suspect_one_is_marked_and_not_queued(self):
        self.store("counted", "aggregator counted")
        (self.dir / "health.json").write_text(json.dumps({"counted": {"total": 100}}))
        results, _ = self.run_sources()
        self.assertIn("suspect", results["counted"])
        self.assertTrue(results["counted"]["plugin_script"])
        self.assertEqual(list((self.dir / "repair").glob("*.json")), [])

    def test_check_takes_a_date_window(self):
        path = self.dir / "line"
        path.write_text("aggregator echo\n")
        self.assertIn("2026-12-01", self.cli("check", str(path), "--terms", "nurse", "--since", "2026-12-01"))

    def test_listing_nothing_is_counted_like_an_own_script(self):
        self.store("empty", "aggregator empty")
        results, _ = self.run_sources()
        self.assertEqual(results["empty"]["blank_runs"], 1)

    def test_check_runs_it_without_the_approval_note(self):
        path = self.dir / "line"
        path.write_text("aggregator echo\n")
        text = self.cli("check", str(path), "--terms", "nurse")
        self.assertIn("jobs listed: 1", text)
        self.assertNotIn("nobody approved", text)


class WholeBoard(unittest.TestCase):
    def run_board(self, *days, since=""):
        def fetch(url, deadline):
            n = int(url.rsplit("=", 1)[1])
            return {"data": [ROWS["arbeitnow"](d, n * 100 + i) for i, d in enumerate(days[n - 1])],
                    "links": {"next": "more" if n < len(days) else None}}
        with mock.patch.object(common, "fetch", side_effect=fetch):
            return printed(load("arbeitnow"), since=since)

    def test_counts_the_board_only_when_it_read_all_of_it(self):
        result = self.run_board([20], [2])
        self.assertEqual((len(result["jobs"]), result["total"]), (2, 2))

    def test_reads_past_one_old_page_and_counts_nothing_with_a_window(self):
        result = self.run_board([20], [3], [15], [1], [2], [20], since="2026-12-10")
        self.assertEqual((len(result["jobs"]), result["total"]), (2, None))


if __name__ == "__main__":
    unittest.main()
