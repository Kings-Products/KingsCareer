"""The LinkedIn Jobs reader and the runner's one-line form for it. Fake responses only: no network, no sleep."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "job-sweep" / "scripts"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lj = load("linkedin_jobs", "linkedin_jobs.py")
sr = load("sources_run", "sources_run.py")


def card(job_id, title, company="Acme Corp", place="Remote", date="2026-12-10"):
    return ('<li><div data-entity-urn="urn:li:jobPosting:%s"><h3 class="base-search-card__title">%s</h3>'
            '<h4 class="base-search-card__subtitle">%s</h4><span class="job-search-card__location">%s</span>'
            '<time datetime="%s">x</time></div></li>' % (job_id, title, company, place, date))


def page(*cards):
    return "<ul>" + "".join(cards) + "</ul>"


class Fake:
    """Answers each search URL by (keywords, start) from a table; anything unlisted is an empty page."""

    def __init__(self, table, status=200):
        self.table, self.status, self.urls = table, status, []

    def __call__(self, url):
        self.urls.append(url)
        keywords = lj.urllib.parse.unquote(url.split("keywords=")[1].split("&")[0])
        start = int(url.rsplit("start=", 1)[1])
        if callable(self.status):
            return self.status(len(self.urls))
        return self.status, url, self.table.get((keywords, start), "")


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pause = os.path.join(self.tmp, "paused.txt")
        patch = mock.patch.dict(os.environ, {"LINKEDIN_PAUSE_FILE": self.pause}, clear=False)
        patch.start()
        self.addCleanup(patch.stop)
        for key in ("KINGS_RESUME", "KINGS_PROGRESS", "KINGS_SINCE"):
            os.environ.pop(key, None)

    def read(self, fake, terms, resume=None, progress=None, mode="remote", since="2026-12-14", location="Worldwide"):
        slept = []
        with mock.patch.object(lj, "fetch", fake):
            jobs, why, _ = lj.read(terms, since, mode, location, 0, resume or {}, progress, sleep=slept.append)
        return jobs, why, slept


class Parsing(Tmp):
    def test_a_card_becomes_a_job_with_its_fields_and_term(self):
        (job,) = lj.parse(page(card(123, "Staff Nurse &amp; Educator", "Acme Corp", "Lisbon, Portugal")), "nurse", True)
        self.assertEqual((job["title"], job["company"], job["location"], job["date"], job["term"]),
                         ("Staff Nurse & Educator", "Acme Corp", "Lisbon, Portugal", "2026-12-10", "nurse"))
        self.assertEqual(job["link"], "https://www.linkedin.com/jobs/view/123/")
        self.assertIs(job["remote"], True)

    def test_a_card_without_an_id_is_skipped(self):
        self.assertEqual(lj.parse("<li><h3>no urn here</h3></li>", "x", False), [])

    def test_the_window_and_the_mode_are_in_the_url(self):
        import datetime
        fake = Fake({})
        self.read(fake, ["welder"], mode="hybrid", since=(datetime.date.today() - datetime.timedelta(days=2)).isoformat())
        self.assertIn("f_TPR=r259200", fake.urls[0])      # today and the two days before: 3 days
        self.assertIn("f_WT=3", fake.urls[0])

    def test_mode_any_adds_no_work_type_filter(self):
        fake = Fake({})
        self.read(fake, ["welder"], mode="any")
        self.assertNotIn("f_WT", fake.urls[0])

    def test_window_seconds_counts_whole_days_and_has_a_floor_and_a_cap(self):
        import datetime
        today = datetime.date(2026, 12, 14)
        self.assertEqual(lj.window_seconds("2026-12-14", today), 86400)
        self.assertEqual(lj.window_seconds("2026-12-12", today), 3 * 86400)
        self.assertEqual(lj.window_seconds("2026-12-12 01:21", today), 3 * 86400)
        self.assertEqual(lj.window_seconds("", today), 86400)
        self.assertEqual(lj.window_seconds("2020-01-01", today), 90 * 86400)


class Relevance(unittest.TestCase):
    def test_it_is_built_from_the_terms_not_from_a_stack(self):
        ok = lj.relevance(["Senior Data Engineer", "analytics"])
        self.assertTrue(ok("Data Platform Lead"))
        self.assertTrue(ok("Analytics Manager"))
        self.assertTrue(ok("Engineer, Payments"))
        self.assertFalse(ok("Barista"))
        self.assertFalse(ok("Database Clerk"))          # whole words only
        self.assertFalse(lj.relevance(["Senior iOS"])("Data Engineer"))

    def test_a_plural_title_is_relevant(self):
        self.assertTrue(lj.relevance(["nurse"])("Registered Nurses"))

    def test_level_words_alone_do_not_make_a_title_relevant(self):
        self.assertFalse(lj.relevance(["Senior Nurse"])("Senior Chef"))

    def test_a_term_of_only_level_words_matches_them(self):
        self.assertTrue(lj.relevance(["Principal"])("Principal, Oakwood High"))
        self.assertFalse(lj.relevance(["Principal"])("Barista"))
        self.assertTrue(lj.relevance(["Team Lead", "Senior"])("Senior Chef"))
        self.assertFalse(lj.relevance(["Senior"])("Anything"))

    def test_a_level_word_that_ends_the_term_is_the_jobs_name(self):
        ok = lj.relevance(["School principal"])
        self.assertTrue(ok("Principal, Oakwood High"))
        self.assertTrue(ok("School Counselor"))
        self.assertFalse(lj.relevance(["Principal engineer"])("Principal, Oakwood High"))

    def test_any_significant_word_keeps_a_developers_title(self):
        ok = lj.relevance(["iOS engineer", "Swift developer"])
        for title in ("Data Engineer", "Developer Advocate", "Lead iOS", "Swift Instructor"):
            self.assertTrue(ok(title), title)

    def test_no_usable_word_accepts_everything(self):
        self.assertTrue(lj.relevance(["of"])("Anything"))


class Pagination(Tmp):
    def test_a_term_ends_at_the_first_empty_page(self):
        fake = Fake({("welder", 0): page(card(1, "MIG Welder"), card(2, "Welder Helper")),
                     ("welder", 10): page(card(3, "Pipe Welder"))})
        jobs, why, _ = self.read(fake, ["welder"])
        self.assertEqual(sorted(jobs), ["https://www.linkedin.com/jobs/view/%d/" % n for n in (1, 2, 3)])
        self.assertIsNone(why)
        self.assertEqual(len(fake.urls), 3)            # offsets 0, 10 and the empty 20

    def test_two_pages_in_a_row_without_a_relevant_title_end_the_term(self):
        fake = Fake({("nurse", 0): page(card(1, "Nurse Practitioner")),
                     ("nurse", 10): page(card(2, "Chef")), ("nurse", 20): page(card(3, "Driver")),
                     ("nurse", 30): page(card(4, "Nurse"))})
        jobs, _, _ = self.read(fake, ["nurse"])
        self.assertEqual(len(fake.urls), 3)            # the third page never opens
        self.assertEqual(len(jobs), 3)

    def test_the_same_posting_found_by_two_terms_keeps_both_terms(self):
        fake = Fake({("welder", 0): page(card(1, "MIG Welder")), ("pipe fitter", 0): page(card(1, "MIG Welder"))})
        jobs, _, _ = self.read(fake, ["welder", "pipe fitter"])
        (job,) = jobs.values()
        self.assertEqual(job["term"], "welder, pipe fitter")

    def test_no_offset_past_the_last_one_the_search_answers(self):
        fake = Fake({("welder", s): page(card(s + 1, "Welder")) for s in range(0, 2000, 10)})
        self.read(fake, ["welder"])
        self.assertEqual(len(fake.urls), 100)           # offsets 0..990

    def test_the_pace_is_kept_between_pages(self):
        fake = Fake({("welder", 0): page(card(1, "Welder"))})
        _, _, slept = self.read(fake, ["welder"])
        self.assertEqual(slept, [0])                    # one pause, after page one, before the empty page


W = "Worldwide|remote|"


class Resume(Tmp):
    def test_a_finished_term_is_skipped_and_an_unfinished_one_continues_at_its_offset(self):
        fake = Fake({("welder", 20): page(card(9, "Welder"))})
        progress = os.path.join(self.tmp, "progress.jsonl")
        jobs, _, _ = self.read(fake, ["welder", "nurse"], resume={W + "welder": 20, W + "nurse": None},
                                progress=progress)
        self.assertTrue(all("keywords=welder" in u for u in fake.urls))
        self.assertIn("start=20", fake.urls[0])
        lines = [json.loads(line) for line in open(progress)]
        self.assertEqual(lines[-1]["resume"], {W + "welder": None, W + "nurse": None})
        self.assertEqual(lines[0]["jobs"][0]["title"], "Welder")

    def test_the_progress_after_each_page_says_where_each_term_goes_next(self):
        fake = Fake({("welder", 0): page(card(1, "Welder")), ("welder", 10): page(card(2, "Welder"))})
        progress = os.path.join(self.tmp, "progress.jsonl")
        self.read(fake, ["welder"], progress=progress)
        steps = [json.loads(line)["resume"][W + "welder"] for line in open(progress)]
        self.assertEqual(steps, [10, 20, None])


    def test_two_lines_of_one_script_never_share_a_resume_point(self):
        fake = Fake({("welder", 30): page(card(9, "Welder"))})
        progress = os.path.join(self.tmp, "progress.jsonl")
        resume = {"Spain|remote|welder": None, "Germany|hybrid|welder": 30}
        self.read(fake, ["welder"], resume=resume, progress=progress, location="Germany", mode="hybrid")
        self.assertIn("start=30", fake.urls[0])
        self.assertEqual(json.loads(open(progress).readlines()[-1])["resume"],
                         {"Spain|remote|welder": None, "Germany|hybrid|welder": None})
        fake = Fake({})
        self.read(fake, ["welder"], resume=resume, location="Spain")
        self.assertEqual(fake.urls, [])                 # Spain's own point says the term is finished


class Refusals(Tmp):
    def test_a_second_429_stops_the_read_and_returns_what_was_read(self):
        replies = {1: (200, "u", page(card(1, "Welder"))), 2: (429, "u", ""), 3: (429, "u", "")}
        fake = Fake({}, status=lambda n: replies[n])
        jobs, why, slept = self.read(fake, ["welder", "nurse"])
        self.assertIn("429", why)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(fake.urls), 3)             # no fourth request, and the next term never starts
        self.assertIn(30, slept)

    def test_a_single_429_waits_and_goes_on(self):
        replies = {1: (429, "u", ""), 2: (200, "u", page(card(1, "Welder")))}
        fake = Fake({}, status=lambda n: replies.get(n, (200, "u", "")))
        jobs, why, slept = self.read(fake, ["welder"])
        self.assertIsNone(why)
        self.assertEqual(len(jobs), 1)
        self.assertIn(30, slept)

    def test_a_login_wall_stops_at_once_without_a_retry(self):
        for reply in ((200, "https://www.linkedin.com/authwall?x", "<html>"), (403, "u", ""), (999, "u", ""),
                      (200, "u", "<html>Please sign in: /uas/login</html>")):
            with self.subTest(reply=reply):
                fake = Fake({}, status=lambda n, r=reply: r)
                jobs, why, _ = self.read(fake, ["welder"])
                self.assertIn("login wall", why)
                self.assertEqual(len(fake.urls), 1)

    def test_a_connection_failure_or_a_5xx_is_incomplete_and_writes_no_pause(self):
        for status in (0, 503):
            with self.subTest(status=status):
                out = io.StringIO()
                fake = Fake({}, status=lambda n, s=status: (s, "u", ""))
                with mock.patch.object(lj, "fetch", fake), mock.patch.object(lj.time, "sleep", lambda s: None), \
                        contextlib.redirect_stdout(out):
                    lj.main(["--terms", "welder", "--pace", "0"])
                result = json.loads(out.getvalue())
                self.assertIn("kept failing", result["incomplete"])
                self.assertNotIn("paused", result)
                self.assertFalse(os.path.exists(self.pause))

    def test_main_writes_the_pause_and_reports_incomplete(self):
        out = io.StringIO()
        fake = Fake({}, status=lambda n: (429, "u", ""))
        with mock.patch.object(lj, "fetch", fake), mock.patch.object(lj.time, "sleep", lambda s: None), \
                contextlib.redirect_stdout(out):
            code = lj.main(["--terms", "welder", "--pace", "0"])
        result = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertIn("paused for today", result["incomplete"])
        self.assertIn("429", result["paused"])
        self.assertTrue(lj.linkedin_pause.read(self.pause))
        self.assertEqual(result["total"], 0)

    def test_nothing_starts_while_the_pause_holds_todays_date(self):
        lj.linkedin_pause.write(self.pause, "searches limited")
        fake = Fake({})
        out = io.StringIO()
        with mock.patch.object(lj, "fetch", fake), contextlib.redirect_stdout(out):
            lj.main(["--terms", "welder"])
        self.assertEqual(fake.urls, [])
        result = json.loads(out.getvalue())
        self.assertIn("paused today: searches limited", result["incomplete"])
        self.assertIn("searches limited", result["paused"])

    def test_a_clean_read_prints_the_contract_shape_and_writes_no_pause(self):
        fake = Fake({("welder", 0): page(card(1, "MIG Welder"))})
        out = io.StringIO()
        with mock.patch.object(lj, "fetch", fake), mock.patch.object(lj.time, "sleep", lambda s: None), \
                contextlib.redirect_stdout(out):
            lj.main(["--terms", "welder", "--since", "2026-12-14", "--location", "Portugal", "--mode", "any"])
        data = json.loads(out.getvalue())
        self.assertEqual((data["total"], len(data["jobs"]), "incomplete" in data), (1, 1, False))
        self.assertIn("location=Portugal", fake.urls[0])
        self.assertFalse(os.path.exists(self.pause))

    def test_no_terms_is_an_error(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(lj.main(["--terms", " , "]), 1)
        self.assertIn("error", json.loads(out.getvalue()))


class RunnerLine(unittest.TestCase):
    def test_valid_lines_give_location_and_mode_with_defaults(self):
        self.assertEqual(sr.linkedin_reads("linkedin_jobs\n"), [("Worldwide", "remote")])
        self.assertEqual(sr.linkedin_reads("# note\nlinkedin_jobs location=São Paulo, Brazil mode=hybrid\n"),
                         [("São Paulo, Brazil", "hybrid")])
        self.assertEqual(sr.linkedin_reads("linkedin_jobs mode=any"), [("Worldwide", "any")])
        self.assertEqual(sr.linkedin_reads("linkedin_jobs location=Germany\nlinkedin_jobs location=Spain mode=on-site"),
                         [("Germany", "remote"), ("Spain", "on-site")])

    def test_anything_else_on_the_line_is_refused(self):
        for line in ("linkedin_jobs --terms x", "linkedin_jobs mode=remote location=X", "linkedin_jobs mode=sideways",
                     "linkedin_jobs location=-x", "linkedin_jobs location=a;b", "linkedin_jobs location=$(id)",
                     "linkedin_jobs location=a=b", "linkedin_jobs https://example.com", "linkedin_jobs extra",
                     "linkedin_jobs location=" + "x" * 80, "linkedin_jobs `id`"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                sr.linkedin_reads(line)

    def test_other_code_is_not_this_form(self):
        self.assertIsNone(sr.linkedin_reads("import os\n"))
        self.assertIsNone(sr.linkedin_reads("linkedin_jobs\nimport os\n"))
        self.assertIsNone(sr.linkedin_reads("ats_list https://a.example\n"))
        self.assertIsNone(sr.ats_boards("linkedin_jobs\n"))

    def test_it_needs_no_approval_but_a_bad_line_does_not_run(self):
        self.assertEqual(sr.approval_state("linkedin_jobs location=Spain\n", None), "trusted")
        self.assertEqual(sr.approval_state("linkedin_jobs --x\n", None), "new")

    def test_the_runner_hands_the_reader_its_terms_and_the_line_options_and_nothing_else(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        fake = os.path.join(tmp, "fake_reader.py")
        Path(fake).write_text('import json, sys\nprint(json.dumps({"total": 1, "jobs": [{"title": "t", "link": "l", "argv": sys.argv[1:]}]}))\n')
        with mock.patch.object(sr, "LINKEDIN_JOBS", fake):
            total, jobs, notes = sr.run_code("linkedin_jobs location=Spain mode=hybrid\n", tmp, terms="welder,nurse")
        self.assertEqual(jobs[0]["argv"], ["--terms", "welder,nurse", "--location=Spain", "--mode", "hybrid"])
        self.assertEqual(notes, {})

    def test_an_incomplete_answer_is_passed_on(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        fake = os.path.join(tmp, "fake_reader.py")
        Path(fake).write_text('import json\nprint(json.dumps({"total": 0, "jobs": [], "incomplete": "cut short"}))\n')
        with mock.patch.object(sr, "LINKEDIN_JOBS", fake):
            self.assertEqual(sr.run_code("linkedin_jobs\n", tmp, terms="x")[2], {"incomplete": "cut short"})


class NoNamedSourcesBesidesLinkedIn(unittest.TestCase):
    def test_the_template_lists_only_linkedin_sources(self):
        text = (ROOT / "profile-template/sources.md").read_text()
        table = text[text.index("## LinkedIn sources"):].split("\n## ")[0]
        names = [line.split("|")[1].strip() for line in table.split("\n") if line.startswith("|")][2:]
        self.assertEqual(len(names), 3)
        self.assertTrue(all(n.startswith("LinkedIn") for n in names), names)

    def test_the_catalog_has_only_linkedin_and_the_platforms(self):
        text = (ROOT / "skills/job-sweep/sources-catalog.md").read_text()
        sections = [line[3:] for line in text.split("\n") if line.startswith("## ")]
        self.assertEqual(len(sections), 2, sections)
        self.assertTrue(sections[0].startswith("LinkedIn"))
        self.assertTrue(sections[1].startswith("Reading a job board"))

    def test_the_catalog_keeps_linkedin_and_says_everything_else_is_the_users(self):
        text = (ROOT / "skills/job-sweep/sources-catalog.md").read_text()
        self.assertIn("linkedin_jobs", text)
        for name in ("LinkedIn Jobs — remote, worldwide", "LinkedIn Jobs — one country, any mode", "LinkedIn — feed and posts"):
            self.assertIn(name, text)
        self.assertIn("is the user's own", text)
        self.assertNotIn("## Aggregators", text)
        self.assertNotIn("## Talent platforms", text)

    def test_the_contract_and_the_schedule_use_the_script_line(self):
        self.assertIn("linkedin_jobs", (ROOT / "skills/job-sweep/script-contract.md").read_text())
        self.assertIn("`linkedin_jobs`", (ROOT / "schedules/job-sweep-linkedin.md").read_text())


if __name__ == "__main__":
    unittest.main()
