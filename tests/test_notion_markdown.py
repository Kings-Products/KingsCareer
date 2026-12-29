"""The markdown route: shared keys, the known-link command, the target filter on script results, and the
template and skills that tell a person without Notion what to do."""
import contextlib
import io
import json
import os
import re
import unittest

from notion_support import ProfileCase

import known_links
import link_keys
import target_rule
import vagas_index

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPELINE = """# Pipeline

## Opportunities

| Found | Company | Role | Link | Source | Status | Note |
|---|---|---|---|---|---|---|
| 01/12 | Acme | iOS Dev | https://www.linkedin.com/jobs/view/4481234567/ | LinkedIn | open | |
| 02/12 | Beta | Android Dev | https://boards.greenhouse.io/beta/jobs/55 | Site | applied | |

## Applications

| Date | Company | Role | Channel | Contact | External id | Status | Next step |
|---|---|---|---|---|---|---|---|
| 03/12 | Gamma | Backend | email | | | sent | see https://gamma.io/careers/jobs/77 |

## Outreach

| Date | Person | Company |
|---|---|---|
| 04/12 | https://www.linkedin.com/jobs/view/999999999/ | X |
"""


def run(args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = known_links.main(args)
    return code, out.getvalue().splitlines()


class OneImplementationTest(unittest.TestCase):
    def test_the_notion_scripts_use_the_shared_keys(self):
        self.assertIs(vagas_index.link_key, link_keys.link_key)
        self.assertIs(vagas_index.role_key, link_keys.role_key)
        self.assertIs(vagas_index.company_key, link_keys.company_key)


class KnownLinksTest(ProfileCase):
    def test_known_and_new_from_the_profiles_pipeline(self):
        self.write("pipeline.md", PIPELINE)
        code, lines = run(["https://www.linkedin.com/jobs/view/some-title-4481234567?trk=a", "https://boards.greenhouse.io/beta/jobs/55?gh_src=x",
                           "https://n.io/1", "https://gamma.io/careers/jobs/77"])
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], "KNOWN https://www.linkedin.com/jobs/view/some-title-4481234567?trk=a Acme → iOS Dev")
        self.assertTrue(lines[1].startswith("KNOWN https://boards.greenhouse.io/beta/jobs/55?gh_src=x Beta → Android Dev"))
        self.assertEqual(lines[2], "NEW https://n.io/1")
        self.assertTrue(lines[3].startswith("KNOWN https://gamma.io/careers/jobs/77"))

    def test_other_tables_do_not_count(self):
        self.write("pipeline.md", PIPELINE)
        self.assertEqual(run(["https://www.linkedin.com/jobs/view/999999999/"])[1], ["NEW https://www.linkedin.com/jobs/view/999999999/"])

    def test_a_file_you_already_had_is_read_whole(self):
        old = os.path.join(self.tmp, "log.md")
        with open(old, "w") as f:
            f.write("| Date | Company | Link |\n|---|---|---|\n| 1/1 | Old | https://jobs.lever.co/old/0f0f0f0f-0f0f-0f0f-0f0f-0f0f0f0f0f0f |\n")
        self.assertTrue(run(["https://jobs.lever.co/old/0f0f0f0f-0f0f-0f0f-0f0f-0f0f0f0f0f0f", "--file", old])[1][0].startswith("KNOWN"))

    def test_no_pipeline_file_means_everything_is_new(self):
        self.assertEqual(run(["https://a.io/1"])[1], ["NEW https://a.io/1"])

    def test_no_link_prints_the_usage(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(known_links.main([]), 2)


class TargetFilterTest(ProfileCase):
    rules = "| Target terms | `android`, `kotlin` |\n| Excluded terms | `unity` |\n| Excluded title words | `sales` |\n"

    def test_script_results_keep_only_the_target_titles(self):
        path = os.path.join(self.tmp, "script-results.json")
        results = [{"name": "A", "jobs": [{"title": "Senior Android Engineer", "link": "1"}, {"title": "iOS Developer", "link": "2"},
                                          {"title": "Android Sales Manager", "link": "3"}]}, {"name": "B", "jobs": []}]
        with open(path, "w") as f:
            json.dump(results, f)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(target_rule.main(["filter", path, "--dry-run"]), 0)
        self.assertIn("2 jobs dropped", out.getvalue())
        self.assertEqual(len(json.load(open(path))[0]["jobs"]), 3)
        with contextlib.redirect_stdout(io.StringIO()):
            target_rule.main(["filter", path])
        written = json.load(open(path))
        self.assertEqual([j["link"] for j in written[0]["jobs"]], ["1"])
        self.assertEqual(written[0]["not_target"], ["iOS Developer", "Android Sales Manager"])
        self.assertNotIn("not_target", written[1])


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class TemplateAndSkillsTest(unittest.TestCase):
    def test_process_template_has_every_part_a_person_needs(self):
        text = read("profile-template", "processes.md")
        for word in ("| Status |", "Current phase", "Expectation or offer", "Contract", "## History", "newest first",
                     "## Pending", "## Contacts", "## Overview"):
            self.assertIn(word, text)

    def test_process_log_and_its_agents_have_a_markdown_mode(self):
        self.assertIn("Markdown pipeline", read("skills", "process-log", "SKILL.md"))
        analyst = read("agents", "process-analyst.md")
        self.assertIn("Markdown mode", analyst)
        self.assertRegex(analyst.split("---")[1], r"tools:.*\bEdit\b")
        keeper = read("agents", "history-keeper.md")
        self.assertIn("Markdown mode", keeper)
        self.assertRegex(keeper.split("---")[1], r"tools:.*\bEdit\b")

    def test_the_notion_path_of_process_log_is_still_there(self):
        text = read("skills", "process-log", "SKILL.md")
        for word in ("process-analyst", "history-keeper", "meetings"):
            self.assertIn(word, text)

    def test_opportunity_log_names_the_markdown_route(self):
        text = read("skills", "opportunity-log", "SKILL.md")
        self.assertIn("pipeline-keeper", text.split("## 2.")[0])
        self.assertIn("never stop empty-handed", text)

    def test_readme_documents_the_default_known_link_command_and_processes(self):
        text = read("profile-template", "README.md")
        self.assertIn("known_links.py", text)
        self.assertIn("Processes folder", text)

    def test_notion_page_opens_with_the_three_ways_and_one_template_link_note(self):
        text = read("profile-template", "notion.md")
        self.assertLess(text.index("Three ways"), text.index("## Create the databases"))
        self.assertEqual(text.count("template link: coming soon"), 1)
        for way in ("plugin's Notion template", "Your own Notion", "No Notion"):
            self.assertIn(way, text)

    def test_every_markdown_link_in_the_template_resolves(self):
        folder = os.path.join(ROOT, "profile-template")
        for name in ("README.md", "processes.md", "notion.md"):
            for target in re.findall(r"\]\((?!https?:|#|<)([^)#]+)", read("profile-template", name)):
                self.assertTrue(os.path.exists(os.path.join(folder, target)), f"{name} -> {target}")


if __name__ == "__main__":
    unittest.main()
