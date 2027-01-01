"""Date helpers of fetch_posting.py: they must run on every Python the plugin supports (3.9+)."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "skills", "opportunity-log", "scripts", "fetch_posting.py")

spec = importlib.util.spec_from_file_location("fetch_posting", SCRIPT)
fetch_posting = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_posting)

JAN_15_2024_MS = 1705276800000  # 2024-01-15T00:00:00Z


class DateHelpers(unittest.TestCase):
    def test_iso_from_ms(self):
        self.assertEqual(fetch_posting.iso_from_ms(JAN_15_2024_MS), "2024-01-15")

    def test_iso_from_ms_empty(self):
        self.assertIsNone(fetch_posting.iso_from_ms(0))
        self.assertIsNone(fetch_posting.iso_from_ms(None))

    def test_a_closed_linkedin_posting_is_marked(self):
        mark = '<figure class="closed-job topcard__flavor-row">No longer accepting applications</figure>'
        body = '<h2 class="top-card-layout__title">iOS Engineer</h2>%s<div class="show-more-less-html__markup">%s</div>'
        for page, closed in ((body % (mark, "Text"), True), (body % ("", "Text"), False), (body % ("", "closed-job"), False)):
            with mock.patch.object(fetch_posting, "get", return_value=page):
                self.assertIs(fetch_posting.linkedin_job("https://www.linkedin.com/jobs/view/1")["closed"], closed)

    def test_linkedin_post_date_reads_the_id(self):
        post_id = JAN_15_2024_MS << 22
        url = "https://www.linkedin.com/posts/someone_hiring-activity-%d-AbCd" % post_id
        self.assertEqual(fetch_posting.linkedin_post_date(url), "2024-01-15")

    def test_linkedin_post_date_without_an_id(self):
        self.assertIsNone(fetch_posting.linkedin_post_date("https://www.linkedin.com/in/someone"))

    def test_post_date_option_prints_the_date(self):
        url = "https://www.linkedin.com/feed/update/urn:li:activity:%d" % (JAN_15_2024_MS << 22)
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["fetch_posting.py", "--post-date", url]), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            fetch_posting.main()
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), "2024-01-15")

    def test_readers_that_stamp_a_date(self):
        # Eightfold and Hacker News build posted_at from epoch seconds.
        eightfold = json.dumps({"name": "Engineer", "location": "Remote", "job_description": "<p>Text</p>",
                                "t_create": JAN_15_2024_MS // 1000})
        with mock.patch.object(fetch_posting, "get", return_value=eightfold):
            card = fetch_posting.eightfold("https://apply.example.com/careers/job/123")
        self.assertEqual(card["posted_at"], "2024-01-15")

        item = json.dumps({"text": "Acme | Engineer | Remote", "time": JAN_15_2024_MS // 1000, "by": "someone"})
        with mock.patch.object(fetch_posting, "get", return_value=item):
            card = fetch_posting.hacker_news("https://news.ycombinator.com/item?id=1")
        self.assertEqual(card["posted_at"], "2024-01-15")


def job_page(top):
    return ('<h2 class="top-card-layout__title">Nurse</h2>%s<span class="topcard__flavor topcard__flavor--bullet">'
            'Lisbon</span><div class="show-more-less-html__markup"><p>Care.</p></div>' % top)


class LinkedinRefusal(unittest.TestCase):
    def test_a_refusal_is_said_in_the_answer(self):
        for status, want in ((429, "refused"), (999, "refused"), (403, "refused"), (404, "unsupported source")):
            error = subprocess.CalledProcessError(22, "curl", stderr=b"curl: (22) The requested URL returned error: %d" % status)
            out = io.StringIO()
            with self.subTest(status), mock.patch.object(fetch_posting, "get", side_effect=error), \
                    mock.patch.object(sys, "argv", ["fetch_posting.py", "https://www.linkedin.com/jobs/view/4012345678"]), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                fetch_posting.main()
            self.assertEqual(json.loads(out.getvalue())["error"], want)


class LinkedinJob(unittest.TestCase):
    ADDRESS = ("https://de.linkedin.com/jobs/view/nurse-%E2%80%93-night-at-example-4012345678"
               "?position=1&refId=a%3D%3D&trackingId=Ab-3cd")

    def test_a_country_address_with_a_query_reads_the_anonymous_page_of_its_id(self):
        with mock.patch.object(fetch_posting, "get", return_value=job_page("")) as get:
            self.assertEqual(fetch_posting.linkedin_job(self.ADDRESS)["title"], "Nurse")
        get.assert_called_once_with("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4012345678")

    def test_the_employer_is_read_with_or_without_a_page_of_its_own(self):
        for top, want in (('<span class="topcard__flavor"><a class="topcard__org-name-link topcard__flavor--black-link" '
                           'href="https://www.linkedin.com/company/example">\n  Example &amp; Co\n</a></span>', "Example & Co"),
                          ('<span class="topcard__flavor">\n  Example Clinic\n</span>', "Example Clinic"),
                          ("", None)):
            with self.subTest(want), mock.patch.object(fetch_posting, "get", return_value=job_page(top)):
                card = fetch_posting.linkedin_job(self.ADDRESS)
                self.assertEqual((card["company"], card["location"]), (want, "Lisbon"))

    def test_a_refusal_ends_the_try_with_no_other_reader_asking_again(self):
        for argv in ([self.ADDRESS], ["--supports", self.ADDRESS]):
            with self.subTest(argv[0]), mock.patch.object(fetch_posting, "get", side_effect=OSError("429")) as get, \
                    mock.patch.object(sys, "argv", ["fetch_posting.py", *argv]), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as raised:
                fetch_posting.main()
            self.assertEqual((raised.exception.code, get.call_count), (2, 1))


if __name__ == "__main__":
    unittest.main()
