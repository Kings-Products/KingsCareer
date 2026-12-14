"""Date helpers of fetch_posting.py: they must run on every Python the plugin supports (3.9+)."""
import contextlib
import importlib.util
import io
import json
import os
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


if __name__ == "__main__":
    unittest.main()
