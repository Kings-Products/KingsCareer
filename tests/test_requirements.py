"""What each automation needs from the profile: fresh template, partial profiles, things kept elsewhere."""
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
spec = importlib.util.spec_from_file_location("requirements", ROOT / "lib" / "requirements.py")
requirements = importlib.util.module_from_spec(spec)
spec.loader.exec_module(requirements)


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "career"
        shutil.copytree(ROOT / "profile-template", self.folder)
        environment = mock.patch.dict(os.environ, {"CAREER_PROFILE": str(self.folder)})
        environment.start()
        self.addCleanup(environment.stop)

    def edit(self, name, old, new):
        path = self.folder / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def value(self, name, label, value):
        """Replace the value cell of the row whose label starts with `label`."""
        path = self.folder / name
        lines = path.read_text(encoding="utf-8").splitlines()
        at = next(i for i, line in enumerate(lines) if line.startswith("| " + label))
        lines[at] = "| %s | %s |" % (lines[at].split("|")[1].strip(), value)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_it(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = requirements.main(list(args))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def results(self, *names):
        code, out, _ = self.run_it("--json", *names)
        self.assertIn(code, (0, 1))
        return {a["name"]: a for a in json.loads(out)["automations"]}

    def missing(self, name):
        return [item["what"] for item in self.results(name)[name]["missing"]]

    # A nurse who only wants to find jobs.
    def search_only(self):
        self.value("README.md", "Target roles", "`intensive care nurse`")
        self.value("sources.md", "Search terms", "`nurse`, `icu`")

    # A recruiter who fills everything an application and a message need.
    def complete(self):
        self.value("README.md", "Target roles", "`technical recruiter`")
        self.value("sources.md", "Search terms", "`recruiter`")
        self.value("facts.md", "Full name", "Jane Doe")
        self.value("facts.md", "Email for applications", "jane@example.com")
        self.value("facts.md", "Phone for applications", "+1 555 0100")
        (self.folder / "cv.pdf").write_bytes(b"%PDF")
        self.value("README.md", "CV files", "`en: cv.pdf`")
        self.value("README.md", "Application queue (", "`queue/`")
        self.value("README.md", "Discovery log", "`discovery/`")
        self.value("rules.md", "Who gets an invitation note", "hiring managers")
        self.value("rules.md", "Read LinkedIn profiles", "`yes`")
        self.edit("cv/texts.md", "### en\n\n- **Name:**", "### en\n\n- **Name:** Jane Doe")
        self.edit("facts.md", "| 1 | | |", "| 1 | Example Staffing | Recruiter |")
        for name in ("invite.en.md", "dm.en.md", "email.en.html"):
            (self.folder / "templates" / name).write_text("Hi {first_name}, I recruit engineers.\n")
        self.value("README.md", "Job start command", "`run {job}`")
        self.value("README.md", "Apply to the roles that fit", "`on`")


class Fresh(Case):
    def test_everything_that_needs_the_person_is_missing(self):
        code, out, _ = self.run_it()
        self.assertEqual(code, 1)
        results = self.results()
        ready = {name for name, a in results.items() if a["ready"]}
        self.assertEqual(ready, {"source-check", "inbox-triage", "process-log", "opportunity-log", "after-sweep",
                                 "interview-prep", "reply-drafter", "blind-review"})
        self.assertIn("MISSING", out)
        self.assertEqual(self.missing("job-sweep"), ["The roles you are looking for", "Your search terms"])
        self.assertEqual(self.missing("ats-apply"), ["Your full name", "Your email for applications",
                                                     "Your phone number", "Your CV file"])
        self.assertEqual(self.missing("linkedin-outreach"),
                         ["Your invitation note", "Your direct message text", "Who gets an invitation"])
        self.assertEqual(self.missing("application-email"), ["Your application email text", "Your CV file"])

    def test_all_sources_off_is_missing(self):
        self.edit("sources.md", "## Sources turned off\n\n| Source | Why |\n|---|---|\n| | |",
                  "## Sources turned off\n\n| Source | Why |\n|---|---|\n"
                  "| LinkedIn Jobs — remote, worldwide | x |\n| LinkedIn Jobs — one country, any mode | x |\n"
                  "| LinkedIn — feed and posts | x |")
        self.assertIn("At least one source turned on", self.missing("job-sweep"))


class Partial(Case):
    def test_a_search_only_profile_sweeps_and_is_never_asked_for_a_cv(self):
        self.search_only()
        code, out, _ = self.run_it("job-sweep", "job-intake")
        self.assertEqual(code, 0, out)
        self.assertNotIn("CV", out)
        code, out, _ = self.run_it("ats-apply")
        self.assertEqual(code, 1)
        self.assertIn("Your CV file", out)

    def test_a_complete_profile_is_all_ready(self):
        self.complete()
        code, out, _ = self.run_it()
        self.assertEqual(code, 0, out)

    def test_the_role_can_be_written_in_rules_or_sources(self):
        self.value("sources.md", "Search terms", "`teacher`")
        self.value("rules.md", "Role focus", "primary school teaching")
        self.assertEqual(self.missing("job-sweep"), [])
        self.value("rules.md", "Role focus", "")
        self.value("sources.md", "Target rule", "keep primary school teaching")
        self.assertEqual(self.missing("job-sweep"), [])
        self.assertEqual(self.missing("job-intake"), ["The roles you are looking for"])

    def test_a_cv_file_that_does_not_exist_is_missing(self):
        self.complete()
        (self.folder / "cv.pdf").unlink()
        self.assertEqual(self.missing("ats-apply"), ["Your CV file"])

    def test_the_chain_needs_the_queue_of_what_is_on(self):
        self.complete()
        self.value("README.md", "Check new sources after", "`on`")
        self.assertEqual(self.missing("after-sweep"), ["A source queue folder"])


class Elsewhere(Case):
    def test_texts_and_rules_kept_in_notion_are_not_missing(self):
        (self.folder / "notion.json").write_text(json.dumps({"pages": {"texts": "abc", "rules": "def"}}))
        for name in ("linkedin-outreach", "application-email"):
            missing = self.missing(name)
            self.assertNotIn("Your invitation note", missing)
            self.assertNotIn("Your application email text", missing)
            self.assertNotIn("Who gets an invitation", missing)
        self.assertNotIn("The roles you are looking for", self.missing("job-intake"))

    def test_text_rows_pointing_to_another_source_are_not_missing(self):
        self.edit("templates/README.md", "| `invite` | `en` | `invite.en.md` |", "| `invite` | `en` | block `abc123` |")
        self.assertNotIn("Your invitation note", self.missing("linkedin-outreach"))

    def test_cv_texts_in_notion_or_an_own_builder(self):
        self.value("README.md", "CV texts", "`notion: abc123`")
        self.assertEqual(self.missing("cv-build"), [])
        self.value("README.md", "CV texts", "`none`")
        self.value("README.md", "Tailored CV build", "build: `python3 cv/build.py`")
        self.assertEqual(self.missing("cv-build"), [])

    def test_sources_kept_in_a_database(self):
        self.value("README.md", "Target roles", "`nurse`")
        (self.folder / "notion.json").write_text(json.dumps({"data_sources": {"sources": "abc"}}))
        (self.folder / "sources.md").write_text("# Mirror\n\n| Fonte | Ativação |\n|---|---|\n| X | Ativado |\n")
        self.assertEqual(self.missing("job-sweep"), [])

    def test_own_words_in_the_targeting_section_are_not_missing(self):
        self.edit("rules.md", "## Targeting\n", "## Targeting\n\n- Only night shifts in intensive care.\n")
        self.assertNotIn("The roles you are looking for", self.missing("job-intake"))


class NoneAndOld(Case):
    def test_none_answers_an_optional_fact_and_not_a_required_thing(self):
        self.complete()
        self.value("facts.md", "Phone for applications", "none")
        self.assertEqual(self.missing("ats-apply"), [])
        self.value("README.md", "CV files", "`none`")
        self.value("README.md", "Application queue (", "`none`")
        self.assertEqual(self.missing("job-apply"), ["Your CV file", "An application queue"])

    def test_a_profile_without_newer_rows_reports_them_as_unchecked(self):
        self.complete()
        path = self.folder / "README.md"
        path.write_text("\n".join(line for line in path.read_text().splitlines()
                                  if not line.startswith(("| Application queue", "| Discovery log", "| CV files"))))
        for name in ("job-apply", "source-discovery"):
            result = self.results(name)[name]
            self.assertTrue(result["ready"], result)
            self.assertTrue(any(item["why"].startswith("Could not check") for item in result["optional"]))

    def test_a_profile_written_by_hand_is_not_reported_missing(self):
        for path in self.folder.rglob("*.md"):
            path.unlink()
        (self.folder / "README.md").write_text("# Meu perfil\n\n| Cargo | Enfermeira |\n|---|---|\n")
        (self.folder / "facts.md").write_text("Nome: Jane Doe\n")
        self.assertEqual(self.missing("job-intake"), [])
        self.assertEqual(self.missing("ats-apply"), [])


class Interface(Case):
    def test_json_shape(self):
        code, out, _ = self.run_it("--json", "job-sweep")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(set(data), {"profile", "ready", "automations"})
        result = data["automations"][0]
        self.assertEqual(set(result), {"name", "does", "ready", "missing", "optional"})
        for item in result["missing"] + result["optional"]:
            self.assertEqual(set(item), {"what", "where", "why"})
            self.assertTrue(all(item.values()))

    def test_an_unknown_automation_is_bad_usage(self):
        code, _, err = self.run_it("nope")
        self.assertEqual(code, 2)
        self.assertIn("job-sweep", err)

    def test_no_profile_says_where_it_looked_and_how_to_create_one(self):
        shutil.rmtree(self.folder)
        code, out, err = self.run_it()
        self.assertEqual((code, out), (2, ""))
        self.assertIn(str(self.folder), err)
        self.assertIn("profile-template", err)


class Map(unittest.TestCase):
    def test_every_skill_is_in_the_map(self):
        skills = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(sorted(skills - set(requirements.AUTOMATIONS)), [])

    def test_every_item_of_the_map_has_a_text_and_a_check(self):
        for name, (does, required, optional) in requirements.AUTOMATIONS.items():
            for item in required + optional:
                with self.subTest(automation=name, item=item):
                    self.assertIn(item, requirements.ITEMS)
                    self.assertTrue(callable(getattr(requirements.Profile, item, None)))

    def test_a_skill_with_required_items_runs_the_check(self):
        for name, (_, required, _) in requirements.AUTOMATIONS.items():
            path = ROOT / "skills" / name / "SKILL.md"
            if required and path.is_file():
                with self.subTest(skill=name):
                    self.assertIn("requirements.py %s" % name, path.read_text())


if __name__ == "__main__":
    unittest.main()
