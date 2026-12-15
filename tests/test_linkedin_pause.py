"""The LinkedIn pause file, and the contract that every LinkedIn skill and schedule checks it first."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import linkedin_pause  # noqa: E402

TODAY, YESTERDAY = "2026-12-14", "2026-12-13"
# Everything that reads or sends on LinkedIn on its own initiative: each must run the check before it starts.
CHECKED_BY = ["skills/job-sweep/SKILL.md", "skills/job-apply/SKILL.md", "skills/source-discovery/SKILL.md",
              "skills/linkedin-outreach/SKILL.md", "skills/reply-drafter/SKILL.md", "skills/job-intake/SKILL.md",
              "skills/blind-review/SKILL.md", "schedules/job-sweep.md", "schedules/job-sweep-linkedin.md",
              "schedules/job-apply.md", "schedules/opportunity-status.md"]


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = linkedin_pause.main(list(argv))
    return code, out.getvalue().strip()


class PauseFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "nested", "paused.txt")

    def test_no_file_is_clear(self):
        self.assertEqual(run("--file", self.path, "status"), (0, "clear"))

    def test_a_written_pause_is_paused_today_with_its_warning(self):
        linkedin_pause.write(self.path, "unusual traffic from your account")
        code, out = run("--file", self.path, "status")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("paused "), out)
        self.assertIn("unusual traffic from your account", out)

    def test_an_older_date_is_over(self):
        os.makedirs(os.path.dirname(self.path))
        Path(self.path).write_text(YESTERDAY + "\nsearch limit reached\n")
        self.assertIsNone(linkedin_pause.read(self.path, today=TODAY))
        self.assertEqual(linkedin_pause.read(self.path, today=YESTERDAY), (YESTERDAY, "search limit reached"))

    def test_the_first_warning_of_the_day_is_kept(self):
        self.assertTrue(linkedin_pause.write(self.path, "first", today=TODAY))
        self.assertFalse(linkedin_pause.write(self.path, "second", today=TODAY))
        self.assertEqual(linkedin_pause.read(self.path, today=TODAY), (TODAY, "first"))

    def test_a_new_day_replaces_an_old_pause(self):
        linkedin_pause.write(self.path, "old", today=YESTERDAY)
        self.assertTrue(linkedin_pause.write(self.path, "new", today=TODAY))
        self.assertEqual(linkedin_pause.read(self.path, today=TODAY), (TODAY, "new"))

    def test_the_default_is_a_file_in_the_profile_and_the_variable_overrides_it(self):
        env = {k: v for k, v in os.environ.items() if k != "LINKEDIN_PAUSE_FILE"}
        with mock.patch.dict(os.environ, {**env, "CAREER_PROFILE": self.tmp}, clear=True):
            self.assertEqual(linkedin_pause.pause_path(), os.path.join(self.tmp, "linkedin-paused.txt"))
            with mock.patch.dict(os.environ, {"LINKEDIN_PAUSE_FILE": self.path}):
                self.assertEqual(linkedin_pause.pause_path(), self.path)

    def test_an_empty_file_is_not_a_pause(self):
        os.makedirs(os.path.dirname(self.path))
        Path(self.path).write_text("")
        self.assertIsNone(linkedin_pause.read(self.path, today=TODAY))


class OnlyPauseFilesAreWritten(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_write_refuses_to_replace_a_file_that_is_not_a_pause_file(self):
        path = os.path.join(self.tmp, "notes.txt")
        Path(path).write_text("my notes\n")
        with self.assertRaises(linkedin_pause.PauseFileError):
            linkedin_pause.write(path, "x", today=TODAY)
        self.assertEqual(Path(path).read_text(), "my notes\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(linkedin_pause.main(["--file", path, "write", "x"]), 1)
        self.assertIn("not a pause file", err.getvalue())

    def test_an_old_pause_and_an_empty_file_are_replaced(self):
        old, empty = os.path.join(self.tmp, "old.txt"), os.path.join(self.tmp, "empty.txt")
        Path(old).write_text(YESTERDAY + "\nwarning\n")
        Path(empty).write_text("")
        for path in (old, empty):
            self.assertTrue(linkedin_pause.write(path, "new", today=TODAY))

    def test_the_path_comes_from_the_profile_index_when_nothing_else_names_it(self):
        Path(self.tmp, "README.md").write_text("| Setting | Value |\n|---|---|\n"
                                              "| LinkedIn pause file (explanation) | `state/pause.txt` (the default) |\n")
        env = {k: v for k, v in os.environ.items() if k != "LINKEDIN_PAUSE_FILE"}
        with mock.patch.dict(os.environ, {**env, "CAREER_PROFILE": self.tmp}, clear=True):
            self.assertEqual(linkedin_pause.pause_path(), os.path.join(self.tmp, "state", "pause.txt"))

    def test_the_index_can_be_a_file_that_is_not_called_readme(self):
        Path(self.tmp, "index.md").write_text("| LinkedIn pause file | `elsewhere/p.txt` |\n")
        env = {k: v for k, v in os.environ.items() if k != "LINKEDIN_PAUSE_FILE"}
        with mock.patch.dict(os.environ, {**env, "CAREER_PROFILE": os.path.join(self.tmp, "index.md")}, clear=True):
            self.assertEqual(linkedin_pause.pause_path(), os.path.join(self.tmp, "elsewhere", "p.txt"))

    def test_the_settings_rules_allow_only_status_and_write(self):
        text = (ROOT / "schedules" / "README.md").read_text()
        self.assertNotIn("linkedin_pause.py *", text)
        self.assertIn("linkedin_pause.py status)", text)
        self.assertIn("linkedin_pause.py write *)", text)

    def test_no_skill_or_schedule_calls_it_with_a_path_or_any_other_command(self):
        import re
        for path in list((ROOT / "skills").rglob("*.md")) + list((ROOT / "schedules").glob("*.md")):
            for call in re.findall(r"linkedin_pause\.py\s+([a-z-]+|\S)", path.read_text()):
                with self.subTest(file=str(path), call=call):
                    self.assertIn(call, ("status", "write"))


class EverySkillChecksIt(unittest.TestCase):
    def test_each_linkedin_skill_and_schedule_runs_the_check_first(self):
        for rel in CHECKED_BY:
            with self.subTest(file=rel):
                self.assertIn("linkedin_pause.py", (ROOT / rel).read_text())

    def test_the_profile_index_names_the_file_and_its_default(self):
        index = (ROOT / "profile-template" / "README.md").read_text()
        self.assertIn("LinkedIn pause file", index)
        self.assertIn("linkedin-paused.txt", index)
        self.assertEqual(linkedin_pause.DEFAULT_NAME, "linkedin-paused.txt")


if __name__ == "__main__":
    unittest.main()
