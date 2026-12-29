"""The source-script templates: they compile, stop where they say and read an employer out of a description. Fake data only."""
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

DIR = Path(__file__).resolve().parent.parent / "skills" / "job-sweep" / "script-templates"


def load(name):
    spec = importlib.util.spec_from_file_location(name, DIR / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NewestFirst(unittest.TestCase):
    def setUp(self):
        self.t = load("newest_first_since")

    def pages(self, *dates_per_page):
        calls = []

        def fetch(url):
            calls.append(url)
            n = int(url.rsplit("=", 1)[1])
            rows = [{"title": "Role", "applyUrl": "https://x.test/%d-%d" % (n, i), "createdAt": d + "T00:00:00Z"}
                    for i, d in enumerate(dates_per_page[n - 1])] if n <= len(dates_per_page) else []
            return {"jobs": rows, "totalPages": len(dates_per_page)}
        return fetch, calls

    def test_stops_at_the_first_posting_older_than_since_and_reads_no_further_page(self):
        fetch, calls = self.pages(["2026-12-20", "2026-12-19"], ["2026-12-18", "2026-12-01"], ["2026-11-01"])
        jobs, _ = self.t.read("2026-12-10", fetch, gap=0)
        self.assertEqual([j["date"] for j in jobs], ["2026-12-20", "2026-12-19", "2026-12-18"])
        self.assertEqual(len(calls), 2)

    def test_reads_every_page_when_nothing_is_old_and_stops_at_the_last(self):
        fetch, calls = self.pages(["2026-12-20"], ["2026-12-19"])
        jobs, _ = self.t.read("2026-12-01", fetch, gap=0)
        self.assertEqual((len(jobs), len(calls)), (2, 2))

    def test_a_posting_repeated_on_two_pages_counts_once(self):
        def fetch(url):
            return {"jobs": [{"applyUrl": "https://x.test/1", "createdAt": "2026-12-20"}], "totalPages": 2}
        jobs, _ = self.t.read("2026-12-01", fetch, gap=0)
        self.assertEqual(len(jobs), 1)


class NewestFirstTotal(unittest.TestCase):
    def test_the_total_is_the_boards_own_count_or_null_never_the_number_read(self):
        t = load("newest_first_since")

        def fetch(url):
            return {"jobs": [{"applyUrl": "https://x.test/1", "createdAt": "2026-12-20"}], "count": 9000,
                    "totalPages": 1}
        self.assertIsNone(t.read("2026-12-01", fetch, gap=0)[1])
        with mock.patch.object(t, "TOTAL", "count"):
            self.assertEqual(t.read("2026-12-01", fetch, gap=0)[1], 9000)


class SharedBoard(unittest.TestCase):
    def setUp(self):
        self.t = load("shared_board_by_client")

    def test_employer_comes_from_the_description_and_is_none_for_an_anonymous_client(self):
        self.assertEqual(self.t.employer("About Globex Corporation Globex Corporation is a logistics firm"), "Globex Corporation")
        self.assertEqual(self.t.employer("Company Overview: Initech provides payroll software."), "Initech")
        self.assertIsNone(self.t.employer("Our client is a leading bank looking for an analyst."))

    def test_a_client_filter_keeps_only_the_postings_that_name_it(self):
        postings = [{"title": "A", "shortcode": "1", "description": "<p>About Initech Initech is a firm</p>"},
                    {"title": "B", "shortcode": "2", "description": "<p>About Globex</p>"}]
        jobs = self.t.convert(postings, client="Initech")
        self.assertEqual([j["title"] for j in jobs], ["A"])
        self.assertNotIn("company", jobs[0])

    def test_without_a_client_every_posting_is_tagged_with_its_employer(self):
        jobs = self.t.convert([{"title": "A", "shortcode": "1", "description": "About Initech Initech is a firm"}], client=None)
        self.assertEqual(jobs[0]["company"], "Initech")
        self.assertEqual(jobs[0]["link"], "https://apply.workable.com/j/1")

    def test_a_feed_that_answers_nothing_is_an_error_not_an_empty_board(self):
        with mock.patch.object(self.t, "fetch", return_value={"jobs": []}), self.assertRaises(RuntimeError):
            self.t.main()


if __name__ == "__main__":
    unittest.main()
