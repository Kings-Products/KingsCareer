"""First run of a new user: the profile template, the pre-setup hook and the profile resolver.

Everything runs against temporary folders and a fake HOME; the real profile is never read, and no
call reaches Notion (the API reader is replaced).
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "pre_setup.py")
TEMPLATE = os.path.join(ROOT, "profile-template")
sys.path.insert(0, os.path.join(ROOT, "lib"))
import career_profile_path  # noqa: E402


class FakeHome(unittest.TestCase):
    """A temporary HOME, an empty project folder and a clean environment."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.project)
        env = {k: v for k, v in os.environ.items() if k not in ("CAREER_PROFILE", "KINGS_HOME")}
        env.update(HOME=self.home, CLAUDE_PROJECT_DIR=self.project, KINGS_HOME=os.path.join(self.tmp, "kings"))
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.default_profile = os.path.join(self.home, ".kings-ai", "career")

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def load_hook(self, api):
        """The hook module, with `notion_api.api` replaced for the rest of the test: no process is started."""
        fake = mock.MagicMock()
        fake.api = api
        patcher = mock.patch.dict(sys.modules, {"notion_api": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location("pre_setup_under_test", HOOK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def copy_template(self, where):
        shutil.copytree(TEMPLATE, where)
        return where


class TemplateNotion(FakeHome):
    def test_template_values_are_empty_strings(self):
        with open(os.path.join(TEMPLATE, "notion.json"), encoding="utf-8") as f:
            data = json.load(f)
        for group in data.values():
            for key, value in group.items():
                self.assertEqual(value, "", key)

    def test_template_notion_json_makes_no_notion_call(self):
        profile = self.copy_template(self.default_profile)
        api = mock.Mock(side_effect=AssertionError("Notion was called"))
        hook = self.load_hook(api)
        with mock.patch("subprocess.run", side_effect=AssertionError("a process was started")):
            self.assertFalse(hook.refresh())
        api.assert_not_called()
        self.assertFalse(os.path.exists(os.path.join(profile, ".cache")))

    def test_placeholder_values_are_ignored(self):
        profile = self.copy_template(self.default_profile)
        self.write(os.path.join(profile, "notion.json"), json.dumps(
            {"pages": {"texts": "<optional: id of your texts page>", "rules": "  <id>"}}))
        api = mock.Mock(side_effect=AssertionError("Notion was called"))
        hook = self.load_hook(api)
        self.assertFalse(hook.refresh())
        api.assert_not_called()

    def test_a_real_id_next_to_a_placeholder_is_read(self):
        profile = self.copy_template(self.default_profile)
        self.write(os.path.join(profile, "notion.json"), json.dumps(
            {"pages": {"texts": "abc123", "rules": "<optional: id of your application rules page>"}}))
        api = mock.Mock(return_value={"markdown": "# Texts"})
        hook = self.load_hook(api)
        self.assertTrue(hook.refresh())
        api.assert_called_once_with("v1/pages/abc123/markdown")
        self.assertTrue(os.path.exists(os.path.join(profile, ".cache", "texts.md")))


class FailureStamp(FakeHome):
    def hook_input(self):
        return io.StringIO(json.dumps({"tool_input": {"skill": "kings-career:job-intake"}}))

    def run_hook(self, hook):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", self.hook_input()), contextlib.redirect_stdout(out):
            hook.main(["--hook"])
        return out.getvalue()

    def setup_notion_profile(self):
        profile = self.copy_template(self.default_profile)
        self.write(os.path.join(profile, "notion.json"), json.dumps({"pages": {"texts": "abc123"}}))
        return profile

    def test_a_failed_refresh_is_not_retried_on_the_next_skill_start(self):
        profile = self.setup_notion_profile()
        api = mock.Mock(side_effect=RuntimeError("ntn is not logged in"))
        hook = self.load_hook(api)
        self.assertEqual(self.run_hook(hook), "")
        self.assertEqual(api.call_count, 1)
        self.assertTrue(os.path.exists(os.path.join(profile, ".cache", ".failed")))
        self.assertEqual(self.run_hook(hook), "")
        self.assertEqual(api.call_count, 1)

    def test_the_failure_stamp_expires(self):
        profile = self.setup_notion_profile()
        api = mock.Mock(side_effect=RuntimeError("down"))
        hook = self.load_hook(api)
        self.run_hook(hook)
        stamp = os.path.join(profile, ".cache", ".failed")
        old = time.time() - hook.FAIL_TTL - 10
        os.utime(stamp, (old, old))
        self.run_hook(hook)
        self.assertEqual(api.call_count, 2)

    def test_success_clears_the_failure_stamp(self):
        profile = self.setup_notion_profile()
        hook = self.load_hook(mock.Mock(return_value={"markdown": "# Texts"}))
        os.makedirs(os.path.join(profile, ".cache"))
        self.write(os.path.join(profile, ".cache", ".failed"), "")
        self.assertTrue(hook.refresh())
        self.assertFalse(os.path.exists(os.path.join(profile, ".cache", ".failed")))

    def test_markdown_only_profile_is_silent_and_writes_nothing(self):
        profile = self.copy_template(self.default_profile)
        hook = self.load_hook(mock.Mock(side_effect=AssertionError("Notion was called")))
        self.assertEqual(self.run_hook(hook), "")
        self.assertFalse(os.path.exists(os.path.join(profile, ".cache")))


class ProfileResolution(FakeHome):
    def folder(self, name):
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        return path

    def test_default_when_nothing_is_set(self):
        self.assertEqual(career_profile_path.profile_dir(), self.default_profile)

    def test_environment_variable_wins(self):
        env_folder = self.folder("from-env")
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: %s\n" % self.folder("from-project"))
        self.write(os.path.join(self.home, ".claude", "CLAUDE.md"), "CAREER_PROFILE: %s\n" % self.folder("from-home"))
        with mock.patch.dict(os.environ, {"CAREER_PROFILE": env_folder}):
            self.assertEqual(career_profile_path.profile_dir(), env_folder)

    def test_project_claude_md_before_the_global_one(self):
        project_folder = self.folder("from-project")
        self.write(os.path.join(self.project, "CLAUDE.md"), "# Notes\nCAREER_PROFILE: %s\n" % project_folder)
        self.write(os.path.join(self.home, ".claude", "CLAUDE.md"), "CAREER_PROFILE: %s\n" % self.folder("from-home"))
        self.assertEqual(career_profile_path.profile_dir(), project_folder)

    def test_project_agents_md_is_read(self):
        folder = self.folder("from-agents")
        self.write(os.path.join(self.project, "CLAUDE.md"), "# Notes\n")
        self.write(os.path.join(self.project, "AGENTS.md"), "CAREER_PROFILE: %s\n" % folder)
        self.assertEqual(career_profile_path.profile_dir(), folder)

    def test_agents_md_inside_the_claude_folder(self):
        folder = self.folder("from-claude-agents")
        self.write(os.path.join(self.project, ".claude", "AGENTS.md"), "CAREER_PROFILE: %s\n" % folder)
        self.assertEqual(career_profile_path.profile_dir(), folder)
        root_folder = self.folder("from-root-agents")
        self.write(os.path.join(self.project, "AGENTS.md"), "CAREER_PROFILE: %s\n" % root_folder)
        self.assertEqual(career_profile_path.profile_dir(), root_folder)

    def test_project_claude_md_before_agents_md(self):
        claude_folder = self.folder("from-claude")
        self.write(os.path.join(self.project, ".claude", "CLAUDE.md"), "CAREER_PROFILE: %s\n" % claude_folder)
        self.write(os.path.join(self.project, "AGENTS.md"), "CAREER_PROFILE: %s\n" % self.folder("from-agents"))
        self.assertEqual(career_profile_path.profile_dir(), claude_folder)
        root_folder = self.folder("from-root-claude")
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: %s\n" % root_folder)
        self.assertEqual(career_profile_path.profile_dir(), root_folder)

    def test_project_agents_md_before_the_global_claude_md(self):
        folder = self.folder("from-agents")
        self.write(os.path.join(self.project, "AGENTS.md"), "CAREER_PROFILE: %s\n" % folder)
        self.write(os.path.join(self.home, ".claude", "CLAUDE.md"), "CAREER_PROFILE: %s\n" % self.folder("from-home"))
        self.assertEqual(career_profile_path.profile_dir(), folder)

    def test_global_claude_md_before_the_default(self):
        home_folder = self.folder("from-home")
        self.write(os.path.join(self.home, ".claude", "CLAUDE.md"), "- `CAREER_PROFILE:` `%s`\n" % home_folder)
        self.assertEqual(career_profile_path.profile_dir(), home_folder)

    def test_a_named_paths_table_row(self):
        folder = self.folder("from-table")
        self.write(os.path.join(self.home, ".claude", "CLAUDE.md"),
                   "| Name | Path |\n|---|---|\n| `CAREER_PROFILE` | `%s/README.md` |\n" % folder)
        self.assertEqual(career_profile_path.profile_dir(), folder)

    def test_a_readme_path_means_its_folder(self):
        folder = self.folder("with-readme")
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: %s/README.md\n" % folder)
        self.assertEqual(career_profile_path.profile_dir(), folder)
        with mock.patch.dict(os.environ, {"CAREER_PROFILE": os.path.join(folder, "README.md")}):
            self.assertEqual(career_profile_path.profile_dir(), folder)

    def test_home_shortcut_in_the_value(self):
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: ~/career/README.md\n")
        self.assertEqual(career_profile_path.profile_dir(), os.path.join(self.home, "career"))

    def test_an_example_value_is_not_a_setting(self):
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: <path>/README.md\n")
        self.assertEqual(career_profile_path.profile_dir(), self.default_profile)

    def test_missing_profile_folder_does_not_raise(self):
        with mock.patch.dict(os.environ, {"CAREER_PROFILE": os.path.join(self.tmp, "nowhere")}):
            self.assertEqual(career_profile_path.profile_dir(), os.path.join(self.tmp, "nowhere"))

    def test_the_hook_reads_the_profile_the_resolver_finds(self):
        folder = self.folder("elsewhere")
        self.write(os.path.join(folder, "notion.json"), json.dumps({"pages": {"texts": "abc123"}}))
        self.write(os.path.join(self.project, "CLAUDE.md"), "CAREER_PROFILE: %s/README.md\n" % folder)
        api = mock.Mock(return_value={"markdown": "# Texts"})
        self.assertTrue(self.load_hook(api).refresh())
        self.assertTrue(os.path.exists(os.path.join(folder, ".cache", "texts.md")))


class HookWithoutProfile(FakeHome):
    def test_exits_zero_and_prints_nothing(self):
        env = dict(os.environ)
        done = subprocess.run(
            [sys.executable, "-I", HOOK, "--hook"],
            input=json.dumps({"tool_input": {"skill": "kings-career:job-intake"}}),
            capture_output=True, text=True, env=env, cwd=self.project)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertEqual(done.stderr, "")
        self.assertFalse(os.path.exists(self.default_profile))

    def test_a_skill_of_another_plugin_does_nothing(self):
        done = subprocess.run(
            [sys.executable, "-I", HOOK, "--hook"],
            input=json.dumps({"tool_input": {"skill": "other:skill"}}),
            capture_output=True, text=True, env=dict(os.environ), cwd=self.project)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))


class Python39Support(unittest.TestCase):
    def test_no_use_of_the_3_11_utc_alias(self):
        # datetime.UTC exists only from Python 3.11; the plugin promises 3.9+.
        banned = ("datetime." + "UTC", "import " + "UTC")
        found = []
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
            for name in files:
                path = os.path.join(folder, name)
                if name.endswith(".py") and os.path.abspath(path) != os.path.abspath(__file__):
                    with open(path, encoding="utf-8") as f:
                        for number, line in enumerate(f, 1):
                            if any(token in line for token in banned) and not line.lstrip().startswith("#"):
                                found.append("%s:%d" % (os.path.relpath(path, ROOT), number))
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
