"""What each automation needs from the profile: fresh template, partial profiles, things kept elsewhere."""
import contextlib
import importlib.util
import io
import json
import os
import re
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

    def missing(self, name, key="missing"):
        return [item["what"] for item in self.results(name)[name][key]]

    def unchecked(self, name):
        return self.missing(name, "unchecked")

    def drop_rows(self, *starts, name="README.md"):
        path = self.folder / name
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(x for x in lines if not x.startswith(tuple("| " + s for s in starts))), encoding="utf-8")

    def tailored(self):
        self.value("rules.md", "Tailored CV", "`yes: summary`")
        self.value("README.md", "CV match command", "`match --cv <cv>`")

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
        self.assertEqual(self.missing("linkedin-invite"), ["Your invitation note", "Who gets an invitation"])
        self.assertEqual(self.missing("linkedin-dm"), ["Your direct message text"])
        self.assertEqual(self.missing("tailored-cv"), ["The texts of your CV", "A CV match command"])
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
        self.tailored()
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
        for name in ("linkedin-invite", "linkedin-dm", "application-email"):
            missing = self.missing(name)
            self.assertNotIn("Your invitation note", missing)
            self.assertNotIn("Your application email text", missing)
            self.assertNotIn("Who gets an invitation", missing)
        self.assertNotIn("The roles you are looking for", self.missing("job-intake"))

    def test_text_rows_pointing_to_another_source_are_not_missing(self):
        self.edit("templates/README.md", "| `invite` | `en` | `invite.en.md` |", "| `invite` | `en` | block `abc123` |")
        self.assertNotIn("Your invitation note", self.missing("linkedin-invite"))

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

    def test_a_profile_written_by_hand_is_not_reported_missing(self):
        for path in self.folder.rglob("*.md"):
            path.unlink()
        (self.folder / "README.md").write_text("# Meu perfil\n\n| Cargo | Enfermeira |\n|---|---|\n")
        (self.folder / "facts.md").write_text("Nome: Jane Doe\n")
        self.assertEqual(self.missing("job-intake"), [])
        self.assertEqual(self.missing("ats-apply"), [])


class Unchecked(Case):
    def test_an_absence_that_is_certain_is_missing(self):
        self.complete()
        (self.folder / "cv" / "texts.md").unlink()
        self.drop_rows("CV texts", "Tailored CV build", "Discovery log", "Application queue")
        self.assertEqual(self.missing("cv-build"), ["The texts of your CV"])
        self.assertEqual(self.missing("source-discovery"), ["A folder for the discovery log"])
        self.assertEqual(self.missing("job-apply"), ["An application queue"])

    def test_a_row_in_the_person_s_own_words_is_unchecked_not_optional(self):
        self.complete()
        (self.folder / "cv" / "texts.md").unlink()
        self.drop_rows("CV texts", "Tailored CV build", "Discovery log", "Application queue")
        with open(self.folder / "README.md", "a", encoding="utf-8") as f:
            f.write("\n| Apply queue | `q/` |\n| My CV text | a doc |\n| Folder of the discovery | `d/` |\n")
        for name, what in (("cv-build", "The texts of your CV"), ("job-apply", "An application queue"),
                           ("source-discovery", "A folder for the discovery log")):
            result = self.results(name)[name]
            self.assertTrue(result["ready"], result)
            self.assertIn(what, self.unchecked(name))
            self.assertNotIn(what, [item["what"] for item in result["optional"]])
        _, out, _ = self.run_it("cv-build")
        self.assertIn("could not check: The texts of your CV", out)

    def test_a_renamed_row_beside_an_untouched_one_is_unchecked(self):
        self.edit("README.md", "| Target roles", "| Roles I want")
        self.assertEqual(self.missing("job-intake"), [])
        self.assertEqual(self.unchecked("job-intake"), ["The roles you are looking for"])

    def test_the_targeting_prose_of_older_templates_is_not_the_person_s(self):
        self.edit("rules.md", "## Targeting\n", "## Targeting\n\n"
                  "A row left empty, or starting with `e.g.`, is not set; with no `Target terms` the scripts filter no "
                  "stack.\nTerms are comma-separated whole words, case-insensitive.\n")
        self.assertEqual(self.missing("job-intake"), ["The roles you are looking for"])

    def test_an_untouched_reading_rule_beside_rules_in_notion_is_unchecked(self):
        (self.folder / "notion.json").write_text(json.dumps({"pages": {"rules": "abc"}}))
        self.assertIn("Permission to read LinkedIn profiles (yes)", self.unchecked("source-discovery"))
        self.value("rules.md", "Read LinkedIn profiles", "`no`")
        self.assertIn("Permission to read LinkedIn profiles (yes)", self.missing("source-discovery"))

    def test_a_sources_command_with_untouched_local_terms_is_unchecked(self):
        self.value("README.md", "Sources command", "`sources_cmd`")
        self.assertIn("Your search terms", self.unchecked("job-sweep"))


class CvFile(Case):
    def test_any_way_of_writing_the_path(self):
        self.complete()
        uri = (self.folder / "cv.pdf").as_uri()
        for cell in ("English: cv.pdf", "en:cv.pdf", "en - cv.pdf", "`zh-Hans: cv.pdf`", "`$HOME/cv.pdf`",
                     f"`{uri}`", "`en: cv.pdf` (current)", "cv.pdf (English)"):
            with self.subTest(cell=cell), mock.patch.dict(os.environ, {"HOME": str(self.folder)}):
                self.value("README.md", "CV files", cell)
                self.assertEqual(self.missing("ats-apply"), [])
                self.assertEqual(self.unchecked("ats-apply"), [])

    def test_what_is_not_a_plain_path_is_unchecked(self):
        self.complete()
        for cell in ("`https://example.com/cv.pdf`", "`cv/CV-{lang}.pdf`", "in my drive", "`a\0.pdf`"):
            with self.subTest(cell=cell):
                self.value("README.md", "CV files", cell)
                self.assertEqual(self.missing("ats-apply"), [])
                self.assertIn("Your CV file", self.unchecked("ats-apply"))

    def test_a_plain_path_that_is_not_there_is_missing(self):
        self.complete()
        self.value("README.md", "CV files", "English: gone.pdf")
        self.assertEqual(self.missing("ats-apply"), ["Your CV file"])

    def test_a_cv_the_plugin_builds_for_each_posting(self):
        self.complete()
        self.value("README.md", "CV files", "`none`")
        self.assertEqual(self.missing("ats-apply"), ["Your CV file"])
        self.tailored()
        self.assertEqual(self.missing("ats-apply"), [])


class Answers(Case):
    def test_message_texts_with_a_placeholder_left_are_not_written(self):
        self.complete()
        for left in ("<domains>", "<the kind of role you want: mode, place>"):
            (self.folder / "templates" / "dm.en.md").write_text(f"Hi {{first_name}}, I work in {left}.\n")
            self.assertEqual(self.missing("linkedin-dm"), ["Your direct message text"])
        (self.folder / "templates" / "email.en.html").write_text('<p>Hi<br><a href="https://example.com">me</a></p>\n')
        self.assertEqual(self.missing("application-email"), [])

    def test_the_template_answers_nothing_for_the_person(self):
        relocation = requirements.read(ROOT / "profile-template" / "templates" / "relocation.en.md").strip()
        self.assertRegex(relocation, r"^<[^<>]+>$")
        for name in ("answers.md", "facts.md"):
            cells = [c for _, _, rows in requirements.tables(requirements.read(ROOT / "profile-template" / name))
                     for r in rows for c in r[1:]]
            self.assertEqual([c for c in cells if c in ("yes", "no") or c.startswith("no,")], [], name)
        self.assertNotIn("| Bachelor's |", requirements.read(ROOT / "profile-template" / "facts.md"))

    def test_personal_questions_are_offered_while_one_is_unanswered(self):
        self.complete()
        items = ["Your answers on employment and restrictions", "Your answers to voluntary questions"]
        for name in ("ats-apply", "job-apply"):
            optional = self.results(name)[name]["optional"]
            for what in items:
                why = next(item["why"] for item in optional if item["what"] == what)
                self.assertIn("prefer not to answer", why.lower())
        for label in ("Highest degree", "Non-compete", "Other employment", "Related to an employee"):
            self.value("answers.md", label, "none that I know of")
        self.assertNotIn(items[0], self.missing("ats-apply", "optional"))
        for label in ("Gender", "Ethnicity", "Veteran status", "Disability"):
            self.value("answers.md", label, "prefer not to answer")
        self.assertNotIn(items[1], self.missing("ats-apply", "optional"))

    def test_processes_kept_only_as_a_status(self):
        self.value("README.md", "Processes folder", "`none`")
        self.assertEqual(self.missing("process-log"), [])

    def test_the_word_notion_in_a_note_does_not_hide_an_empty_texts_file(self):
        self.value("README.md", "CV texts", "`cv/texts.md` (not Notion)")
        self.assertEqual(self.missing("cv-build"), ["The texts of your CV"])

    def test_tailoring_needs_the_match_command_and_not_the_facts(self):
        self.complete()
        self.edit("facts.md", "| 1 | Example Staffing | Recruiter |", "| 1 | | |")
        self.assertEqual(self.missing("tailored-cv"), ["A CV match command"])
        self.tailored()
        self.assertEqual(self.missing("tailored-cv"), [])


# The answers older templates shipped already filled in: (question, cell).
OLD_ANSWERS = (
    ("USD per year, roles abroad that publish a range", "`within the posted range, open to discussion`"),
    ("Current salary", "`prefer not to say`"),
    ("Authorized to work in your country", "yes"),
    ("Will require sponsorship", "`yes (H-1B)` / …"),
    ("Open to relocation", "`conditional` — the `relocation` text in `templates/`"),
    ("Based in <posting city>?", "no"),
    ("Currently employed", "`yes, at <employer>` — dated:"),
    ("Contract types you accept", "`full-time, contractor`"),
    ("Non-compete / non-solicit restrictions", "no"),
    ("Other employment or conflict of interest", "no"),
    ("Related to an employee of the company", "no"),
    ("Referral", "no, unless the pipeline names one"),
    ("Ethnicity", "`decline to state`"),
    ("Veteran status", "`not a veteran`"),
    ("Disability", "`do not wish to answer`"),
)


class OldAnswers(Case):
    def setUp(self):
        super().setUp()
        self.complete()
        for question, cell in OLD_ANSWERS:
            self.value("answers.md", question, cell)

    def listed(self, name="ats-apply"):
        result = self.results(name)[name]
        self.assertTrue(result["ready"], result)
        return [q for item in result["optional"] for q in item.get("prefilled", ())]

    def test_every_old_pre_filled_answer_is_listed_and_blocks_nothing(self):
        for name in ("ats-apply", "job-apply"):
            self.assertEqual(sorted(self.listed(name)), sorted(q for q, _ in OLD_ANSWERS))
        _, out, _ = self.run_it("ats-apply")
        self.assertIn("old pre-filled answers to confirm: Authorized to work in your country", out)

    def test_an_email_and_a_platform_profile_list_them_too(self):
        for name in ("application-email", "platform-profile"):
            self.assertIn("Authorized to work in your country", self.listed(name))

    def test_old_rows_left_beside_rules_kept_in_notion_are_listed(self):
        (self.folder / "notion.json").write_text(json.dumps({"pages": {"rules": "def"}}))
        self.assertIn("Authorized to work in your country", self.listed())

    def test_one_is_listed_even_beside_a_real_answer(self):
        self.value("answers.md", "Authorized to work in the US", "no")
        self.assertIn("Authorized to work in your country", self.listed())

    def test_a_confirmed_or_reworded_answer_is_the_person_s_own(self):
        for question, cell in OLD_ANSWERS:
            self.value("answers.md", question, cell + " (confirmed 2026-01-10)")
        self.assertEqual(self.listed(), [])
        self.value("answers.md", "Non-compete", "No.")
        self.assertEqual(self.listed(), [])


class SharedProse(unittest.TestCase):
    def read(self, rel):
        return " ".join((ROOT / rel).read_text(encoding="utf-8").split())

    def test_the_form_rule_says_how_to_confirm_an_old_answer(self):
        text = self.read("agents/form-filler.md")
        for words in ("`prefilled`", "(confirmed 2026-01-10)", "with the person present", "unattended"):
            self.assertIn(words, text)

    def test_personal_items_are_asked_or_reported(self):
        step = self.read("skills/ats-apply/SKILL.md").split("## 2. Resolve")[1].split("## 2b.")[0]
        self.assertIn("ask them once; unattended → list them in the report and go on", step)

    def test_an_unwritten_relocation_text_has_one_rule(self):
        for rel in ("profile-template/templates/README.md", "skills/application-email/SKILL.md"):
            self.assertIn("with the person present, ask for it; unattended, drop the line and say so", self.read(rel))

    def test_easy_apply_points_to_the_form_rule(self):
        text = self.read("skills/ats-apply/playbooks/linkedin-easy-apply.md")
        self.assertNotIn("diversity questions: blank", text)
        self.assertIn("Voluntary and personal questions", text)

    def test_the_application_run_waits_on_an_unanswered_legal_question(self):
        step = self.read("skills/job-apply/SKILL.md").split("## 4. Apply")[1].split("## 4b.")[0]
        for words in ("work authorization", "sponsorship", "non-compete", "conflict of interest"):
            self.assertIn(words, step)


class Interface(Case):
    def test_json_shape(self):
        code, out, _ = self.run_it("--json", "job-sweep")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(set(data), {"profile", "ready", "automations"})
        result = data["automations"][0]
        self.assertEqual(set(result), {"name", "does", "ready", "missing", "unchecked", "optional"})
        for item in result["missing"] + result["optional"]:
            self.assertEqual(set(item), {"what", "where", "why"})
            self.assertTrue(all(item.values()))

    def test_files_saved_with_a_byte_order_mark(self):
        self.search_only()
        for name in ("README.md", "sources.md"):
            path = self.folder / name
            path.write_text("\ufeff" + path.read_text(encoding="utf-8"), encoding="utf-8")
        (self.folder / "notion.json").write_text("\ufeff" + json.dumps({"pages": {"rules": "a"}}), encoding="utf-8")
        self.assertEqual(self.missing("job-sweep"), [])
        self.assertTrue(requirements.Profile(str(self.folder / "README.md")).notion["pages"])

    def test_an_unexpected_error_is_not_reported_as_missing(self):
        with mock.patch.object(requirements, "check", side_effect=RuntimeError("boom")):
            code, _, err = self.run_it()
        self.assertEqual(code, 2)
        self.assertIn("boom", err)

    def test_the_headless_allowlist_has_the_command(self):
        text = (ROOT / "docs" / "permissions.md").read_text(encoding="utf-8")
        self.assertIn('"Bash(python3 -I <plugin>/lib/requirements.py *)"', text)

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


# Skills that check one automation per action.
PARTS = {"linkedin-outreach": ("linkedin-invite", "linkedin-dm")}


class Map(unittest.TestCase):
    def test_every_skill_is_in_the_map(self):
        skills = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(sorted(skills - set(PARTS) - set(requirements.AUTOMATIONS)), [])

    def test_every_item_of_the_map_has_a_text_and_a_check(self):
        for name, (does, required, optional) in requirements.AUTOMATIONS.items():
            for item in required + optional:
                with self.subTest(automation=name, item=item):
                    self.assertIn(item, requirements.ITEMS)
                    self.assertTrue(callable(getattr(requirements.Profile, item, None)))

    def test_a_skill_with_required_items_runs_the_check_and_covers_its_failure(self):
        for path in (ROOT / "skills").glob("*/SKILL.md"):
            names = [n for n in PARTS.get(path.parent.name, (path.parent.name,))
                     if requirements.AUTOMATIONS[n][1]]
            if not names:
                continue
            text = " ".join(path.read_text(encoding="utf-8").split())
            with self.subTest(skill=path.parent.name):
                self.assertIn("lib/requirements.py", text)
                for name in names:
                    self.assertIn(name, text)
                self.assertIn('under "could not check"', text)
                self.assertIn("cannot run", text)

    def test_the_form_rule_for_personal_questions_is_the_same_in_both(self):
        rule = []
        for rel in ("skills/ats-apply/SKILL.md", "agents/form-filler.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            found = re.search(r"\*\*Voluntary and personal questions\*\*.*?(?=\n- |\n\n)", text, re.S)
            self.assertTrue(found, rel)
            rule.append(" ".join(found.group(0).split()))
        self.assertEqual(rule[0], rule[1])


if __name__ == "__main__":
    unittest.main()
