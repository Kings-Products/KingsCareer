"""Cross-file contracts of the plugin: every playbook is reachable, every schedule is listed, the sweep's order
and verifier are named once and pointed at, and the opt-in recruiter step stays off by default."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class Playbooks(unittest.TestCase):
    def test_every_playbook_is_linked_from_the_ats_apply_table(self):
        table = read("skills/ats-apply/SKILL.md")
        linked = set(re.findall(r"\]\(playbooks/([a-z0-9-]+)\.md\)", table))
        found = {p.stem for p in (ROOT / "skills/ats-apply/playbooks").glob("*.md")}
        self.assertEqual(sorted(found - linked), [])
        self.assertEqual(sorted(linked - found), [])

    def test_a_playbook_names_a_platform_and_stays_short(self):
        for path in (ROOT / "skills/ats-apply/playbooks").glob("*.md"):
            text = path.read_text()
            with self.subTest(playbook=path.name):
                self.assertTrue(text.startswith("# "), "the first line is the platform's title")
                self.assertLess(len(text.splitlines()), 120)

    def test_the_generic_playbook_explains_the_upload_folder_rule(self):
        text = read("skills/ats-apply/playbooks/generic.md")
        self.assertIn("file_upload", text)
        self.assertRegex(text, r"outside the folders shared")


class Schedules(unittest.TestCase):
    def test_every_schedule_is_listed_in_the_schedules_readme(self):
        readme = read("schedules/README.md")
        for path in (ROOT / "schedules").glob("*.md"):
            if path.name != "README.md":
                with self.subTest(schedule=path.name):
                    self.assertIn("(%s)" % path.name, readme)

    def test_the_readme_lists_the_status_schedule(self):
        self.assertIn("schedules/opportunity-status.md", read("README.md"))


class SweepOrder(unittest.TestCase):
    def test_the_order_document_is_pointed_at_and_names_the_verifier(self):
        self.assertIn("pipeline-order.md", read("skills/job-sweep/SKILL.md"))
        self.assertIn("pipeline-order.md", read("schedules/job-sweep.md"))
        self.assertIn("agents/sweep-verifier.md", read("skills/job-sweep/pipeline-order.md"))
        self.assertTrue((ROOT / "agents/sweep-verifier.md").is_file())

    def test_the_order_lists_every_step_script_that_exists(self):
        order = read("skills/job-sweep/pipeline-order.md")
        for script in set(re.findall(r"scripts/(?:notion/)?([a-z_]+\.py)", order)):
            with self.subTest(script=script):
                self.assertTrue(list((ROOT / "skills").rglob(script)), script)

    def test_nobody_calls_the_verifier_by_a_bare_role(self):
        for path in list((ROOT / "skills").rglob("*")) + list((ROOT / "agents").glob("*.md")) + list((ROOT / "schedules").glob("*.md")):
            if path.suffix not in (".md", ".py"):
                continue
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertEqual(re.findall(r"(?<!sweep-)\bverifier agents?\b", path.read_text()), [])


class OptInRecruiterStep(unittest.TestCase):
    def test_the_discovery_rules_are_off_by_default(self):
        rules = read("profile-template/rules.md")
        self.assertRegex(rules, r"Read LinkedIn profiles to discover sources[^\n]*`no` \(default\)")
        self.assertRegex(rules, r"After each application, find the company's recruiters[^\n]*`no` \(default\)")

    def test_the_job_apply_step_needs_both_rules_and_a_clear_pause(self):
        step = read("skills/job-apply/SKILL.md").split("## 4c.")[1].split("## 5.")[0]
        self.assertIn("both", step)
        self.assertIn("pause", step)
        self.assertIn("`no` by default", step)


class RepliesAndInvitations(unittest.TestCase):
    def test_a_send_rereads_the_conversation_first(self):
        self.assertRegex(read("skills/reply-drafter/SKILL.md"), r"re-read the conversation, right before sending")
        self.assertIn("reply-drafter", read("skills/linkedin-outreach/SKILL.md").split("## 3b.")[1].split("## 4.")[0])

    def test_no_standard_note_for_someone_already_in_a_conversation(self):
        self.assertIn("without the standard note", read("skills/linkedin-outreach/SKILL.md"))
        self.assertIn("already talking to you", read("profile-template/rules.md"))


class ScriptApprovalSetting(unittest.TestCase):
    NAME = "Approve new and changed source scripts"

    def test_the_template_asks_by_default_and_the_flows_read_the_setting(self):
        rules = (ROOT / "profile-template/rules.md").read_text()
        row = next(line for line in rules.split("\n") if line.startswith("| " + self.NAME))
        self.assertIn("`ask` (default", row)
        for rel in ("skills/source-check/SKILL.md", "skills/job-sweep/script-contract.md"):
            text = " ".join((ROOT / rel).read_text().split())
            self.assertIn(self.NAME, text, rel)
        for rel in ("schedules/source-repair.md", "schedules/source-queue.md", "docs/permissions.md"):
            self.assertIn("`automatic`", (ROOT / rel).read_text(), rel)

    def test_automatic_says_it_approves_every_script_including_a_shared_database(self):
        for rel in ("profile-template/rules.md", "skills/job-sweep/script-contract.md", "docs/permissions.md", "README.md"):
            text = " ".join(read(rel).split())
            with self.subTest(file=rel):
                self.assertIn("someone else can edit", text)
                self.assertIn("only one who edits", text)
        self.assertIn("`ask` (default", read("profile-template/rules.md"))


class UpgradeFrom130(unittest.TestCase):
    def test_a_row_of_a_removed_catalog_method_goes_to_source_check_and_the_report_says_so(self):
        sweep = " ".join(read("skills/job-sweep/SKILL.md").split())
        self.assertIn("catalog method that no longer exists", sweep)
        self.assertIn("source-check", sweep[sweep.index("catalog method that no longer exists"):][:500])
        self.assertIn("the report says", sweep)
        self.assertIn("Upgrading from 1.3.0", read("README.md"))


class ValidatorInput(unittest.TestCase):
    def test_the_field_reaches_every_validator_and_comes_back_for_a_lead(self):
        skill = " ".join(read("skills/source-check/SKILL.md").split())
        for part in (skill[skill.index("## 3. Validate"):skill.index("**Reverse API engineering**")],
                     skill[skill.index("## 3c. Run the queue"):skill.index("## 4. Record")]):
            self.assertIn("`FIELD`", part)
        self.assertIn('lead sent as a `SOURCE` also gets `"field"`', read("agents/source-validator.md"))


class QueueRun(unittest.TestCase):
    def test_validators_write_their_results_and_the_run_records_after_each_batch(self):
        skill = " ".join(read("skills/source-check/SKILL.md").split())
        part = skill[skill.index("## 3c. Run the queue"):skill.index("## 4. Record")]
        for text in ("writes `<queue>/results/<lead file name>` itself", "never the record",
                     "Record after each batch, not once at the end", "delete **its lead file**",
                     "never ends with validated leads unrecorded", "`wants_script`", "`recorded`"):
            self.assertIn(text, part)
        self.assertNotIn("Record the entries once, at the end", part)
        self.assertIn("results folder", read("agents/source-validator.md"))
        self.assertIn("Write", read("agents/source-validator.md").split("---")[1])


if __name__ == "__main__":
    unittest.main()


class PermissionsPage(unittest.TestCase):
    def test_the_permissions_page_lists_the_check_rule_and_the_pause_rules(self):
        text = read("docs/permissions.md")
        self.assertIn("Bash(python3 -I *sources_run.py check *)", text)
        self.assertIn("linkedin_pause.py status", text)
        self.assertIn("linkedin_pause.py write *", text)

    def test_the_schedules_readme_and_the_readme_link_to_it_without_repeating_the_rules(self):
        self.assertIn("../docs/permissions.md", read("schedules/README.md"))
        self.assertIn("docs/permissions.md", read("README.md"))
        self.assertNotIn("sources_run.py check", read("schedules/README.md"))
