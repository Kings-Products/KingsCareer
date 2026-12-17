import os
import subprocess
import sys
import unittest
from unittest import mock

import notion_support  # noqa: F401  puts the Notion scripts on the path
import notion_api


def answer(stdout="", stderr=""):
    return subprocess.CompletedProcess([], 0, stdout, stderr)


class ApiTest(unittest.TestCase):
    def call(self, *answers, **kwargs):
        with mock.patch("notion_api.subprocess.run", side_effect=answers) as run, \
                mock.patch("notion_api.time.sleep"):
            return notion_api.api("/v1/pages/p1", **kwargs), run.call_count

    def test_a_read_with_no_answer_is_tried_again(self):
        self.assertEqual(self.call(answer(), answer('{"id": "p1"}')), ({"id": "p1"}, 2))

    def test_a_read_that_never_answers_fails(self):
        with self.assertRaises(RuntimeError):
            self.call(*[answer()] * 5)

    def test_a_write_with_no_answer_is_not_repeated(self):
        self.assertEqual(self.call(answer(), method="DELETE"), ({}, 1))


class ScriptCardsTest(unittest.TestCase):
    def test_it_starts_on_its_own(self):
        script = os.path.join(os.path.dirname(notion_api.__file__), "script_cards.py")
        run = subprocess.run([sys.executable, "-I", script, os.devnull], capture_output=True, text=True)
        self.assertNotIn("ModuleNotFoundError", run.stderr)


if __name__ == "__main__":
    unittest.main()
