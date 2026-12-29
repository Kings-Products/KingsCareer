"""The bundled aggregator scripts: generic, documented, Python 3.9, and they read a made-up answer. No network."""
import ast
import datetime
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parent.parent / "skills" / "job-sweep"
DIR = SKILL / "aggregators"
sys.path.insert(0, str(SKILL / "scripts"))
import generic_check  # noqa: E402
import sources_run as sr  # noqa: E402

TERMS = "nurse,accountant,data analyst,java developer,recruiter"
SCRIPTS = sorted(DIR.glob("*.py"))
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
        for path in SCRIPTS:
            with self.subTest(path.stem):
                self.assertEqual(generic_check.report(path.read_text(), TERMS), [])

    def test_parses_as_python_3_9_and_imports_only_the_standard_library(self):
        for path in SCRIPTS:
            with self.subTest(path.stem):
                tree = ast.parse(path.read_text(), feature_version=(3, 9))
                names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
                self.assertEqual(names - {"datetime", "json", "os", "re", "sys", "time", "urllib"}, set())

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


class SearchedBoards(unittest.TestCase):
    def test_one_encoded_search_per_term(self):
        answers = {"himalayas": {"jobs": []}, "4dayweek": {"data": []}, "remotefirstjobs": {"jobs": []},
                   "remotejobs": {"data": [], "pagination": {}}}
        for name in SEARCHED:
            with self.subTest(name):
                module, urls = load(name), []
                with mock.patch.object(module, "fetch", side_effect=lambda url: urls.append(url) or answers[name]):
                    module.read(["data analyst", "c++"], "", gap=0)
                self.assertEqual(len(urls), 2)
                self.assertIn("=data+analyst", urls[0])
                self.assertIn("=c%2B%2B", urls[1])

    def test_stops_at_a_page_older_than_the_window(self):
        for name in SEARCHED:
            with self.subTest(name):
                module, pages = load(name), []

                def page_of(term, page):
                    pages.append(page)
                    return [ROWS[name](20 if page == 1 else 2, page)], True
                jobs, why = module.read(["nurse"], "2026-12-10", page_of=page_of, gap=0)
                self.assertEqual((pages, len(jobs), why), ([1, 2], 1, None))

    def test_a_job_the_api_only_now_shows_keeps_no_date_so_the_runner_does_not_drop_it(self):
        for name in SEARCHED:
            module = load(name)
            if not module.DELAY_DAYS:
                continue
            with self.subTest(name):
                row = ROWS[name](10 - module.DELAY_DAYS, 1)
                jobs, _ = module.read(["nurse"], "2026-12-10", page_of=lambda t, p: ([row], False), gap=0)
                self.assertEqual([j["date"] for j in jobs], [None])

    def test_a_cap_is_reported_and_every_term_gets_its_first_page(self):
        for name in SEARCHED:
            with self.subTest(name):
                module, asked = load(name), []

                def page_of(term, page):
                    asked.append((term, page))
                    return [ROWS[name](20, len(asked))], True
                with mock.patch.object(module, "MAX_REQUESTS", 3):
                    jobs, why = module.read(["nurse", "welder"], "", page_of=page_of, gap=0)
                self.assertEqual(asked, [("nurse", 1), ("welder", 1), ("nurse", 2)])
                self.assertEqual(len(jobs), 3)
                self.assertIn("2 of 2", why)
                with mock.patch.object(module, "MAX_PAGES", 2):
                    self.assertIn("more than 2 pages", module.read(["nurse"], "", page_of=page_of, gap=0)[1])

    def test_without_terms_it_says_so_and_searches_nothing(self):
        for name in SEARCHED:
            with self.subTest(name):
                module = load(name)
                with mock.patch.dict(os.environ, {"KINGS_TERMS": ""}), mock.patch.object(module, "fetch") as fetch:
                    with self.assertRaises(ValueError):
                        module.main()
                fetch.assert_not_called()

    def test_prints_the_contracts_shape(self):
        answers = {"himalayas": [{"jobs": [ROWS["himalayas"](5, 1)]}, {"jobs": []}],
                   "4dayweek": [{"data": [ROWS["4dayweek"](5, 1)], "has_more": False}],
                   "remotejobs": [{"data": [ROWS["remotejobs"](5, 1)], "pagination": {"has_more": False}}],
                   "remotefirstjobs": [{"jobs": [ROWS["remotefirstjobs"](5, 1)]}]}
        for name in SEARCHED:
            with self.subTest(name):
                module = load(name)
                with mock.patch.dict(os.environ, {"KINGS_TERMS": "nurse", "KINGS_SINCE": ""}), \
                        mock.patch.object(module, "fetch", side_effect=answers[name]), \
                        mock.patch.object(module.time, "sleep"), \
                        mock.patch("sys.stdout", new_callable=StringIO) as out:
                    module.main()
                result = json.loads(out.getvalue())
                self.assertIsNone(result["total"])
                self.assertEqual([j["company"] for j in result["jobs"]], ["Initech"])
                self.assertNotIn("incomplete", result)

    def test_4dayweek_takes_the_company_from_the_address_when_the_posting_has_none(self):
        row = {"url": "https://example.com/job/clerk-at-initech-labs-0a1b2c3d", "company": None}
        self.assertEqual(load("4dayweek").convert(row)["company"], "Initech Labs")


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
        for line in ("aggregator nowhere", "aggregator ../echo", "aggregator echo extra", "aggregator"):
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
    def setUp(self):
        self.t = load("arbeitnow")

    def pages(self, *days):
        def fetch(url):
            n = int(url.rsplit("=", 1)[1])
            return {"data": [ROWS["arbeitnow"](d, n * 100 + i) for i, d in enumerate(days[n - 1])],
                    "links": {"next": "more" if n < len(days) else None}}
        return fetch

    def test_counts_the_board_only_when_it_read_all_of_it(self):
        jobs, why, total = self.t.read("", self.pages([20], [2]), gap=0)
        self.assertEqual((len(jobs), why, total), (2, None, 2))

    def test_reads_back_to_the_window_and_counts_nothing(self):
        jobs, why, total = self.t.read("2026-12-10", self.pages([20, 2], [3], [1]), gap=0)
        self.assertEqual((len(jobs), why, total), (1, None, None))

    def test_the_page_cap_is_reported(self):
        with mock.patch.object(self.t, "MAX_PAGES", 1):
            self.assertIn("more than 1", self.t.read("", self.pages([20], [2]), gap=0)[1])


if __name__ == "__main__":
    unittest.main()
