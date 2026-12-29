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
}


class EveryScript(unittest.TestCase):
    def test_there_is_one_fake_posting_for_each_script(self):
        self.assertEqual(sorted(ROWS), [p.stem for p in SCRIPTS])

    def test_is_generic_with_terms_of_unrelated_professions(self):
        for path in SCRIPTS + [DIR / "_common.py"]:
            with self.subTest(path.stem):
                self.assertEqual(generic_check.report(path.read_text(), TERMS), [])

    def test_parses_as_python_3_9_and_imports_only_the_standard_library(self):
        allowed = {"_common", "datetime", "email", "http", "json", "os", "re", "sys", "time", "urllib"}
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
                self.assertTrue(origin.BOARDS.search(host), host)
                labels = host.split(".")
                names = {company_leads.key("".join(labels)), company_leads.key(labels[0])}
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
                self.assertEqual((job["title"], job["link"], job["company"], job["date"]),
                                 ("Nurse", "https://example.com/1", "Initech", "2026-12-05"))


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

    def test_takes_the_time_limit_of_the_shipped_file(self):
        self.assertEqual(sr.time_limit("aggregator echo"), 333)

    def test_an_unknown_slug_or_a_path_is_an_error_and_runs_nothing(self):
        for line in ("aggregator _helper", "aggregator nowhere", "aggregator ../echo", "aggregator echo extra", "aggregator"):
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
