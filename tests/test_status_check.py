"""The periodic status check: a verdict only with evidence, never a reopened record, markdown through the keeper."""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from notion_support import ProfileCase, select, title, url

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("status_check", ROOT / "skills" / "opportunity-log" / "scripts" / "status_check.py")
status_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status_check)

TODAY = datetime.date(2026, 12, 14)


def answers(table):
    """A fake `fetch`: URL prefix -> (status, final url, body); anything else is a 404-less 0."""
    def get(url_, host=None, tries=2, headers=()):
        for prefix, reply in table.items():
            if url_.startswith(prefix):
                status, body = reply[0], reply[1]
                return status, (reply[2] if len(reply) > 2 else url_), body
        return 0, url_, ""
    return get


def verdict(record, table, **kw):
    return status_check.verdict(record, get=answers(table), today=TODAY, **kw)


REC = {"title": "Acme → Backend Engineer", "post": "", "created": "2026-12-01"}
PAGE = "<html><body><h1>Backend Engineer</h1><p>Apply now. We build things.</p></body></html>"


class Verdicts(unittest.TestCase):
    def test_an_ats_api_404_closes_and_a_200_keeps_open(self):
        link = "https://boards.greenhouse.io/acme/jobs/123"
        self.assertEqual(verdict({**REC, "link": link}, {"https://boards-api.greenhouse.io/v1/boards/acme/jobs/123": (404, "")})[0], "closed")
        self.assertEqual(verdict({**REC, "link": link}, {"https://boards-api.greenhouse.io/v1/boards/acme/jobs/123": (200, "{}")})[0], "open")

    def test_a_listed_ashby_job_is_open_and_an_absent_one_is_closed(self):
        link = "https://jobs.ashbyhq.com/acme/0b1c2d3e-0000-0000-0000-000000000001"
        board = json.dumps({"jobs": [{"id": "0b1c2d3e-0000-0000-0000-000000000001", "isListed": True}]})
        self.assertEqual(verdict({**REC, "link": link}, {"https://api.ashbyhq.com/": (200, board)})[0], "open")
        self.assertEqual(verdict({**REC, "link": link}, {"https://api.ashbyhq.com/": (200, json.dumps({"jobs": []}))})[0], "closed")

    def test_a_closed_phrase_in_the_page_closes_with_the_phrase_as_evidence(self):
        got = verdict({**REC, "link": "https://careers.example.com/jobs/1"},
                      {"https://careers.example.com": (200, "<p>Sorry, this job is no longer accepting applications.</p>")})
        self.assertEqual(got[0], "closed")
        self.assertIn("no longer accepting", got[1])

    def test_a_general_phrase_closes_only_when_the_title_is_gone(self):
        link = {**REC, "link": "https://careers.example.com/jobs/1"}
        notice = "<p>Your session has expired.</p>"
        self.assertEqual(verdict(link, {"https://careers.example.com": (200, PAGE + notice)})[0], "open")
        gone = "<p>The page you are looking for does not exist.</p>"
        self.assertEqual(verdict(link, {"https://careers.example.com": (200, gone)})[0], "closed")

    def test_a_page_with_the_title_is_open(self):
        self.assertEqual(verdict({**REC, "link": "https://careers.example.com/jobs/1"},
                                 {"https://careers.example.com": (200, PAGE)})[0], "open")

    def test_a_redirect_from_a_deep_link_to_a_list_page_closes(self):
        got = verdict({**REC, "link": "https://careers.example.com/jobs/senior/98765"},
                      {"https://careers.example.com": (200, "<p>All our open roles</p>", "https://careers.example.com/jobs")})
        self.assertEqual(got[0], "closed")

    def test_a_refusal_or_a_challenge_is_never_a_reason_to_close(self):
        link = {**REC, "link": "https://careers.example.com/jobs/1"}
        for reply in ((403, ""), (429, ""), (503, ""), (0, ""), (200, "<title>Just a moment...</title>")):
            with self.subTest(reply=reply):
                self.assertEqual(verdict(link, {"https://careers.example.com": reply})[0], "unverified")

    def test_a_login_wall_and_an_unrelated_page_stay_unverified(self):
        link = {**REC, "link": "https://careers.example.com/jobs/1"}
        self.assertEqual(verdict(link, {"https://careers.example.com": (200, PAGE, "https://careers.example.com/login")})[0], "unverified")
        self.assertEqual(verdict(link, {"https://careers.example.com": (200, "<p>Welcome to our site, nothing about the role.</p>")})[0], "unverified")

    def test_a_post_without_a_link_expires_only_after_three_weeks(self):
        post = {**REC, "link": "", "post": "https://www.linkedin.com/posts/someone-activity-1"}
        self.assertEqual(verdict({**post, "created": "2026-11-20"}, {})[0], "expired")
        self.assertEqual(verdict({**post, "created": "2026-12-10"}, {})[0], "unverified")
        self.assertEqual(verdict({**REC, "link": "", "post": ""}, {})[0], "unverified")

    def test_a_paused_linkedin_is_not_asked(self):
        with mock.patch.object(status_check.linkedin_pause, "read", return_value=("2026-12-14", "limit")):
            got = status_check.verdict({**REC, "link": "https://www.linkedin.com/jobs/view/4400000001/"},
                                       get=lambda *a, **k: self.fail("a request was made"), today=TODAY)
        self.assertEqual(got[0], "unverified")
        self.assertIn("paused", got[1])


class LooseEvidence(unittest.TestCase):
    LINK = {**REC, "link": "https://careers.example.com/jobs/1"}

    def page(self, sentence):
        return f"<h1>Backend Engineer</h1><p>{sentence}</p><a class='apply'>Apply</a>"

    def test_ordinary_sentences_never_close_a_page_that_shows_the_role(self):
        for sentence in ("We are not accepting applications from recruitment agencies.",
                         "This position has been designated as fully remote.",
                         "This posting stays up until applications are closed.",
                         "We are no longer accepting applications by e-mail, use the button."):
            with self.subTest(sentence=sentence):
                got = verdict(self.LINK, {"https://careers.example.com": (200, self.page(sentence))})
                self.assertIn(got[0], ("open", "unverified"))

    def test_a_loose_phrase_with_the_title_on_the_page_is_unverified(self):
        got = verdict(self.LINK, {"https://careers.example.com": (200, self.page("We are no longer accepting applications by e-mail."))})
        self.assertEqual(got[0], "unverified")

    def test_a_full_sentence_about_this_job_closes_even_with_the_title_on_the_page(self):
        for sentence in ("This job is no longer accepting applications.", "This position has been filled.",
                         "This job has expired."):
            with self.subTest(sentence=sentence):
                self.assertEqual(verdict(self.LINK, {"https://careers.example.com": (200, self.page(sentence))})[0], "closed")

    def test_a_redirect_that_still_shows_the_role_is_not_closed(self):
        link = {**REC, "link": "https://careers.example.com/jobs/senior/98765"}
        got = verdict(link, {"https://careers.example.com": (200, PAGE, "https://careers.example.com/jobs")})
        self.assertEqual(got[0], "open")

    def test_conditional_or_longer_sentences_do_not_close_a_page_that_shows_the_role(self):
        for sentence in ("We accept applications until this position has been filled.",
                         "If this job has expired, please check our site.",
                         "This position is no longer open to agency submissions."):
            with self.subTest(sentence=sentence):
                self.assertEqual(verdict(self.LINK, {"https://careers.example.com": (200, self.page(sentence))})[0], "unverified")

    def test_a_vacancy_filled_sentence_closes(self):
        got = verdict(self.LINK, {"https://careers.example.com": (200, self.page("This vacancy has been filled"))})
        self.assertEqual(got[0], "closed")

    def test_a_title_is_matched_as_whole_words_not_inside_other_words(self):
        self.assertFalse(status_check.title_in("Acme → Senior iOS Engineer", "our curiosity drives us"))
        self.assertFalse(status_check.title_in("Acme → Senior Data Engineer", "metadata and databases"))
        self.assertTrue(status_check.title_in("Acme → Senior iOS Engineer", "we hire ios developers"))
        self.assertTrue(status_check.title_in("Acme → Lead iOS Developer", "we hire ios developers"))
        # Outside the developer ladder the word is part of the job's name.
        self.assertFalse(status_check.title_in("Acme → Lead Nurse", "open roles | nurse |"))

    def test_a_dead_link_redirected_to_a_list_page_with_a_weak_title_match_is_never_open(self):
        link = {**REC, "title": "Acme → Senior iOS Engineer", "link": "https://careers.example.com/jobs/senior/98765"}
        weak = "<p>Our careers: iOS, Android and web. We value curiosity.</p>"
        got = verdict(link, {"https://careers.example.com": (200, weak, "https://careers.example.com/careers")})
        self.assertEqual(got[0], "unverified")
        gone = "<p>Our careers: Android and web. We value curiosity.</p>"
        self.assertEqual(verdict(link, {"https://careers.example.com": (200, gone, "https://careers.example.com/careers")})[0], "closed")

    def test_an_ashby_job_hidden_from_the_list_is_open_by_its_direct_link(self):
        link = "https://jobs.ashbyhq.com/acme/0b1c2d3e-0000-0000-0000-000000000001"
        board = json.dumps({"jobs": [{"id": "0b1c2d3e-0000-0000-0000-000000000001", "isListed": False}]})
        self.assertEqual(verdict({**REC, "link": link}, {"https://api.ashbyhq.com/": (200, board)})[0], "open")

    def test_a_json_answer_of_several_megabytes_is_not_cut(self):
        big = json.dumps({"jobs": [{"id": str(i), "jobUrl": "x" * 100} for i in range(30000)]})
        self.assertGreater(len(big), 3_000_000)
        run = mock.Mock(stdout=(big + "\n200 https://api.ashbyhq.com/x").encode())
        with mock.patch.object(status_check.subprocess, "run", return_value=run), mock.patch.object(status_check, "throttle"):
            self.assertEqual(len(status_check.fetch("https://api.ashbyhq.com/x")[2]), len(big))


class LinkedinVerdicts(unittest.TestCase):
    LINK = {**REC, "link": "https://www.linkedin.com/jobs/view/4400000001/"}
    CARD = "<h2 class='top-card-layout__title'>Backend Engineer</h2>"

    def setUp(self):
        status_check.linkedin_refused[0] = False
        self.addCleanup(status_check.linkedin_refused.__setitem__, 0, False)

    def test_when_the_pause_cannot_be_written_linkedin_is_still_not_asked_again(self):
        asked = []
        with mock.patch.object(status_check.linkedin_pause, "read", return_value=None), \
                mock.patch.object(status_check.linkedin_pause, "write", side_effect=OSError("read-only")), \
                mock.patch.object(status_check, "fetch", side_effect=lambda *a, **k: asked.append(1) or (429, "u", "")):
            first = status_check.verdict(self.LINK, today=TODAY)
            second = status_check.verdict(self.LINK, today=TODAY)
        self.assertEqual((first[0], second[0], len(asked)), ("unverified", "unverified", 1))

    def run_with(self, reply):
        with mock.patch.object(status_check.linkedin_pause, "read", return_value=None), \
                mock.patch.object(status_check.linkedin_pause, "write") as write, \
                mock.patch.object(status_check, "fetch", return_value=reply):
            return status_check.verdict(self.LINK, today=TODAY), write

    def test_a_title_without_the_apply_button_is_unverified_never_closed(self):
        got, _ = self.run_with((200, "u", self.CARD))
        self.assertEqual(got[0], "unverified")

    def test_a_title_with_the_apply_button_is_open(self):
        got, _ = self.run_with((200, "u", self.CARD + "<button class='apply-button'>"))
        self.assertEqual(got[0], "open")

    def test_the_first_refusal_writes_the_pause(self):
        got, write = self.run_with((429, "u", ""))
        self.assertEqual(got[0], "unverified")
        write.assert_called_once()

    def test_a_login_wall_answered_with_200_is_a_refusal_too(self):
        got, write = self.run_with((200, "https://www.linkedin.com/authwall?x=1", ""))
        self.assertEqual(got[0], "unverified")
        write.assert_called_once()


class Transitions(unittest.TestCase):
    def test_only_open_records_move_and_a_closed_one_never_returns_to_active(self):
        self.assertEqual(status_check.transition({"status": "active", "verdict": "closed"}), "closed")
        self.assertEqual(status_check.transition({"status": "not-checked", "verdict": "open"}), "active")
        self.assertEqual(status_check.transition({"status": "active", "verdict": "unverified"}), None)
        for before in ("closed", "expired"):
            for found in ("open", "closed", "expired", "unverified"):
                with self.subTest(before=before, verdict=found):
                    self.assertIsNone(status_check.transition({"status": before, "verdict": found}))


PIPELINE = """## Opportunities

| Found | Company | Role | Link | Source | Location / mode | Status | Note |
|---|---|---|---|---|---|---|---|
| 2026-12-01 | Acme | Backend Engineer | https://careers.example.com/jobs/1 | sweep | Remote | open | |
| 2026-11-01 | Globex | Data Engineer | https://careers.example.com/jobs/2 | sweep | Remote | closed | |
| 2026-11-02 | Initech | SRE | https://careers.example.com/jobs/3 | sweep | Remote | applied | |

## Applications

| Date | Company | Role | Channel | Contact | External id | Status | Next step |
|---|---|---|---|---|---|---|---|
| 2026-12-02 | Acme | Backend Engineer | site | | | open | |
"""


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, name):
        return os.path.join(self.tmp, name)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status_check.main(list(argv))
        return out.getvalue(), err.getvalue()

    def test_markdown_exports_only_open_opportunity_rows(self):
        Path(self.path("pipeline.md")).write_text(PIPELINE)
        self.run_cli("export", "--pipeline", "markdown", "--file", self.path("pipeline.md"), "--out", self.path("pages.json"))
        with open(self.path("pages.json")) as f:
            rows = json.load(f)
        self.assertEqual([r["title"] for r in rows], ["Acme → Backend Engineer"])
        self.assertEqual(rows[0]["link"], "https://careers.example.com/jobs/1")

    def test_check_is_resumable_and_never_asks_twice(self):
        rows = [{"id": "a", "title": "Acme → Backend Engineer", "link": "https://careers.example.com/jobs/1", "post": "",
                 "created": "", "status": "active"}]
        with open(self.path("pages.json"), "w") as f:
            json.dump(rows, f)
        calls = []
        with mock.patch.object(status_check, "fetch", lambda *a, **k: calls.append(a) or (200, a[0], PAGE)):
            self.run_cli("check", self.path("pages.json"), "--out", self.path("r.jsonl"), "--workers", "1")
            self.run_cli("check", self.path("pages.json"), "--out", self.path("r.jsonl"), "--workers", "1")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(Path(self.path("r.jsonl")).read_text().splitlines()), 1)

    def test_markdown_apply_writes_nothing_and_prints_keeper_calls_for_closed_rows_only(self):
        results = [{"id": "https://careers.example.com/jobs/1", "title": "Acme → Backend Engineer", "link": "https://careers.example.com/jobs/1",
                    "status": "active", "verdict": "closed", "evidence": "HTTP 404"},
                   {"id": "x", "title": "B → C", "link": "https://careers.example.com/jobs/9", "status": "active", "verdict": "open", "evidence": "ok"}]
        Path(self.path("r.jsonl")).write_text("\n".join(json.dumps(r) for r in results))
        before = os.listdir(self.tmp)
        out, _ = self.run_cli("apply", self.path("r.jsonl"), "--pipeline", "markdown")
        calls = json.loads(out)
        self.assertEqual(os.listdir(self.tmp), before)
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["EVENT"], calls[0]["TABLE"], calls[0]["STATUS"]), ("status", "opportunities", "closed"))
        self.assertIn("HTTP 404", calls[0]["NOTE"])

    def test_the_report_starts_with_the_summary_line(self):
        rows = [{"id": "1", "title": "A → B", "link": "https://x.example.com/1", "status": "active", "verdict": "closed", "evidence": "HTTP 404"},
                {"id": "2", "title": "C → D", "link": "https://y.example.com/2", "status": "active", "verdict": "unverified", "evidence": "HTTP 403 (refused)"},
                {"id": "3", "title": "E → F", "link": "https://z.example.com/3", "status": "active", "verdict": "open", "evidence": "ok"}]
        Path(self.path("r.jsonl")).write_text("\n".join(json.dumps(r) for r in rows))
        out, _ = self.run_cli("report", self.path("r.jsonl"))
        self.assertEqual(out.splitlines()[0], "Summary: 3 checked · 1 closed · 1 unconfirmed")


class FakeNotion:
    """A data source with pages; GET /v1/pages/<id>, PATCH, and the query filter on the status property."""

    def __init__(self, pages):
        self.pages, self.patches = pages, []

    def __call__(self, path, method="GET", body=None):
        if path.endswith("/query"):
            wanted = {f["select"]["equals"] for f in body["filter"]["or"]}
            hits = [p for p in self.pages.values() if p["properties"]["Status"]["select"]["name"] in wanted]
            return {"results": hits, "has_more": False}
        pid = path.rsplit("/", 1)[-1]
        if method == "PATCH":
            self.patches.append((pid, body))
            return {"object": "page"}
        return self.pages[pid]


def page(pid, status, name="Acme → Backend Engineer", link="https://careers.example.com/jobs/1"):
    return {"id": pid, "properties": {"Title": title(name), "Link": url(link), "Post": url(None), "Posted on": {"type": "date", "date": {"start": "2026-12-01"}},
                                       "Status": select(status)}}


class NotionApply(ProfileCase):
    def run_apply(self, fake, records, *flags):
        path = os.path.join(self.tmp, "r.jsonl")
        Path(path).write_text("\n".join(json.dumps(r) for r in records))
        out = io.StringIO()
        with mock.patch("notion_api.api", fake), contextlib.redirect_stdout(out):
            status_check.main(["apply", path, *flags])
        return out.getvalue()

    def test_export_takes_only_active_and_not_checked_pages(self):
        fake = FakeNotion({"a": page("a", "Active"), "b": page("b", "Closed"), "c": page("c", "Not checked"), "d": page("d", "Expired")})
        with mock.patch("notion_api.api", fake):
            rows = status_check.export_notion()
        self.assertEqual(sorted(r["id"] for r in rows), ["a", "c"])
        self.assertEqual({r["id"]: r["status"] for r in rows}, {"a": "active", "c": "not-checked"})

    def test_a_dry_run_writes_nothing(self):
        fake = FakeNotion({"a": page("a", "Active")})
        out = self.run_apply(fake, [{"id": "a", "title": "t", "link": "l", "status": "active", "verdict": "closed", "evidence": "e"}])
        self.assertEqual(fake.patches, [])
        self.assertIn("would set a active -> closed", out)

    def test_yes_writes_the_status_and_the_checked_date(self):
        fake = FakeNotion({"a": page("a", "Active")})
        self.run_apply(fake, [{"id": "a", "title": "t", "link": "l", "status": "active", "verdict": "closed", "evidence": "e"}], "--yes")
        (pid, body), = fake.patches
        self.assertEqual(body["properties"]["Status"], {"select": {"name": "Closed"}})
        self.assertEqual(body["properties"]["Checked on"], {"date": {"start": datetime.date.today().isoformat()}})

    def test_a_page_closed_meanwhile_is_never_reopened(self):
        fake = FakeNotion({"a": page("a", "Closed")})
        out = self.run_apply(fake, [{"id": "a", "title": "t", "link": "l", "status": "active", "verdict": "open", "evidence": "e"}], "--yes")
        self.assertEqual(fake.patches, [])
        self.assertIn("never reopened", out)

    def test_an_unverified_record_is_left_alone(self):
        fake = FakeNotion({"a": page("a", "Active")})
        self.run_apply(fake, [{"id": "a", "title": "t", "link": "l", "status": "active", "verdict": "unverified", "evidence": "403"}], "--yes")
        self.assertEqual(fake.patches, [])


class Contract(unittest.TestCase):
    def test_the_schedule_and_the_skill_point_at_the_script_and_its_rules(self):
        schedule = (ROOT / "schedules" / "opportunity-status.md").read_text()
        for word in ("status_check.py", "export", "check", "apply", "pipeline-keeper", "never reopened"):
            self.assertIn(word, schedule)
        self.assertIn("status_check.py", (ROOT / "skills" / "opportunity-log" / "SKILL.md").read_text())
        self.assertIn("opportunity-status.md", (ROOT / "schedules" / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
