"""mode_level.py by its command line: files in, files out, the printed counts and the exit code."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "job-sweep" / "scripts" / "mode_level.py"


def cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args], capture_output=True, text=True)


class ModeLevel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def enrich(self, *jobs):
        """Runs the script on a script-results file holding the jobs; returns the jobs as written back."""
        path = self.dir / "script-results.json"
        path.write_text(json.dumps([{"source": "s", "jobs": list(jobs)}]))
        result = cli(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(path.read_text())[0]["jobs"]

    def one(self, **job):
        return self.enrich(job)[0]

    def test_hybrid_wording_wins_over_remote_and_on_site(self):
        job = self.one(title="iOS Engineer", description="Hybrid, 3 days a week at the office. Remote friendly.")
        self.assertEqual(job["mode"], "hybrid")
        self.assertEqual(self.one(title="Dev", location="Híbrido - São Paulo")["mode"], "hybrid")
        self.assertEqual(self.one(title="Dev", description="Two days per week in the office")["mode"], "hybrid")

    def test_single_wording_sets_the_mode(self):
        self.assertEqual(self.one(title="Dev", location="Remote, Brazil")["mode"], "remote")
        self.assertEqual(self.one(title="Dev", description="Presencial em Recife")["mode"], "on-site")
        self.assertEqual(self.one(title="Dev", header="Work from home")["mode"], "remote")

    def test_conflicting_or_missing_wording_leaves_the_mode_empty_with_a_hint(self):
        both = self.one(title="Dev", description="On-site in Lisbon. Remote on Fridays only for the first month.")
        self.assertNotIn("mode", both)
        self.assertEqual(set(both["hint"]["mode"]), {"on-site", "remote"})
        none = self.one(title="Dev", description="Great team and snacks")
        self.assertNotIn("mode", none)
        self.assertNotIn("hint", none)

    def test_a_mode_already_set_is_kept(self):
        job = self.one(title="Dev", mode="on-site", description="fully remote")
        self.assertEqual(job["mode"], "on-site")

    def test_the_boards_remote_flag_counts_only_without_a_description(self):
        self.assertEqual(self.one(title="Dev", remote=True)["mode"], "remote")
        flagged = self.one(title="Dev", remote=True, description="Office in Lisbon, on-site")
        self.assertEqual(flagged["mode"], "on-site")

    def test_level_from_the_title(self):
        titles = {"Senior iOS Engineer": "senior", "Sênior Dev": "senior", "iOS Developer III": "senior",
                  "Staff Engineer": "staff-lead", "Tech Lead iOS": "staff-lead", "Pleno iOS": "mid",
                  "Engineer II": "mid", "Júnior Developer": "junior", "Estágio em TI": "junior",
                  "Mid/Senior Engineer": "senior", "Pleno/Sênior Dev": "senior"}
        for title, level in titles.items():
            with self.subTest(title=title):
                self.assertEqual(self.one(title=title).get("level"), level)

    def test_an_ambiguous_level_word_is_left_to_the_agent(self):
        for title in ("Staff Nurse", "School Principal", "Lead Teacher", "Lead Generation Specialist", "Regular Teacher",
                      "Principal, Oakwood Tech High"):
            with self.subTest(title=title):
                job = self.one(title=title, description="5+ years of experience")
                self.assertNotIn("level", job)
                self.assertTrue(job["hint"]["level"])

    def test_a_developer_ladder_title_keeps_its_level(self):
        titles = {"Principal Engineer": "staff-lead", "Team Lead": "staff-lead", "Staff iOS Engineer": "staff-lead",
                  "Lead iOS Developer": "staff-lead", "iOS Lead": "staff-lead", "Regular Java Developer": "mid",
                  "Lead Software Engineer II": "staff-lead"}
        for title, level in titles.items():
            with self.subTest(title=title):
                job = self.one(title=title)
                self.assertEqual(job.get("level"), level)
                self.assertNotIn("hint", job)

    def test_another_level_word_in_the_title_decides_over_an_ambiguous_one(self):
        self.assertEqual(self.one(title="Senior Staff Nurse")["level"], "senior")
        self.assertEqual(self.one(title="Staff Nurse II")["level"], "mid")

    def test_a_roman_numeral_closing_any_title_is_a_level(self):
        titles = {"Accountant III": "senior", "Nurse II": "mid", "Teller I (Remote)": "junior",
                  "Nurse II - Night Shift": "mid"}
        for title, level in titles.items():
            with self.subTest(title=title):
                self.assertEqual(self.one(title=title).get("level"), level)
        for title in ("Teacher - Title I", "Driver Class II", "World War II Historian", "Teacher Grade 3"):
            with self.subTest(title=title):
                self.assertNotIn("level", self.one(title=title))

    def test_senior_as_the_people_served_is_not_a_level(self):
        for title in ("Senior High School Teacher", "Senior Care Assistant", "Senior Living Director"):
            with self.subTest(title=title):
                self.assertNotIn("level", self.one(title=title))

    def test_years_of_age_or_of_history_are_not_experience(self):
        for text in ("Applicants must be at least 18 years of age.", "Care for children aged 3 to 5 years.",
                     "She served the city for 20 years.", "Idade mínima: 18 anos de idade.",
                     "Residents are 65 years old. Experience welcome."):
            with self.subTest(text=text):
                self.assertNotIn("level", self.one(title="Teacher", description=text))

    def test_an_architect_is_a_level_only_next_to_software_words(self):
        for title in ("Software Architect", "Solutions Architect", "iOS Architect", "Arquiteto de Software",
                      "Arquiteta de Soluções", "Senior Cloud Architect", "Arquiteto(a) de Software",
                      "Test Lead Android", "Member of Technical Staff (iOS)", "Lead Développeur"):
            with self.subTest(title=title):
                self.assertEqual(self.one(title=title).get("level"), "staff-lead")
        for title in ("Landscape Architect", "Arquiteta de Interiores", "Project Architect"):
            with self.subTest(title=title):
                job = self.one(title=title)
                self.assertNotIn("level", job)
                self.assertTrue(job["hint"]["level"])
        self.assertEqual(self.one(title="Senior Architect")["level"], "senior")

    def test_a_level_word_that_names_something_else(self):
        for title in ("Junior High School Teacher", "Jr. High Math Teacher", "Pharmacist - Mid Shift",
                      "Mid-Shift Supervisor", "Mid-Market Account Executive", "Mid-Wife"):
            with self.subTest(title=title):
                self.assertNotIn("level", self.one(title=title))
        for title in ("Mid iOS Developer", "Mid-level Engineer"):
            with self.subTest(title=title):
                self.assertEqual(self.one(title=title)["level"], "mid")

    def test_a_companys_history_is_not_a_requirement(self):
        for text in ("We have 10+ years of history", "With 12+ years of rich history, we keep growing",
                     "A clinic with 15+ years in business.", "Founded 10+ years ago", "Temos 8+ anos de história"):
            with self.subTest(text=text):
                self.assertNotIn("level", self.one(title="Teacher", description=text))
        for text in ("10+ years of experience", "10+ years in nursing", "5+ years of History teaching",
                     "6+ years of operations work", "5+ years in business development"):
            with self.subTest(text=text):
                self.assertEqual(self.one(title="Teacher", description=text).get("level"), "senior")

    def test_the_ages_of_the_people_served_are_not_experience(self):
        self.assertNotIn("level", self.one(title="Teacher", description="Experience with children aged 3-5 years"))

    def test_years_asked_of_any_profession(self):
        texts = {"5+ years of experience": "senior", "3 years' experience": "mid",
                 "Mínimo 5 anos de experiência": "senior", "Experience: 4+ years": "mid",
                 "5+ years working with Swift": "senior", "5+ years in accounting": "senior",
                 "At least 2 years in a classroom": "junior", "6 years experience in aged care": "senior"}
        for text, level in texts.items():
            with self.subTest(text=text):
                self.assertEqual(self.one(title="Accountant", description=text).get("level"), level)

    def test_level_from_the_years_asked_when_the_title_says_nothing(self):
        self.assertEqual(self.one(title="Engineer", description="5+ years of Swift")["level"], "senior")
        self.assertEqual(self.one(title="Engineer", description="3-4 years of Swift")["level"], "mid")
        self.assertEqual(self.one(title="Engineer", description="1 year of experience")["level"], "junior")
        self.assertEqual(self.one(title="Engineer", description="2 anos de experiência")["level"], "junior")
        self.assertNotIn("level", self.one(title="Engineer", description="Founded 150 years ago"))
        self.assertNotIn("level", self.one(title="Engineer", description="Great team"))

    def test_the_title_wins_over_the_years_and_a_level_already_set_is_kept(self):
        self.assertEqual(self.one(title="Junior Dev", description="8 years of Swift")["level"], "junior")
        self.assertEqual(self.one(title="Senior Dev", level="mid")["level"], "mid")

    def test_the_summary_line_counts_what_was_set(self):
        path = self.dir / "r.json"
        path.write_text(json.dumps([{"jobs": [
            {"title": "Senior Dev", "location": "Remote"},
            {"title": "Dev", "description": "On-site or remote, you choose"},
            {"title": "Dev"}]}]))
        result = cli(path)
        self.assertEqual(result.stdout.strip(), "3 jobs: mode set on 1, level on 1, 1 with mixed mode wording left to the agent")

    def test_the_summary_line_counts_the_ambiguous_level_words(self):
        path = self.dir / "r.json"
        path.write_text(json.dumps([{"jobs": [{"title": "Lead Teacher"}]}]))
        self.assertTrue(cli(path).stdout.strip().endswith("left to the agent, 1 with an ambiguous level word"))

    def test_dry_run_prints_the_counts_and_writes_nothing(self):
        path = self.dir / "r.json"
        before = json.dumps([{"jobs": [{"title": "Senior Dev", "location": "Remote"}]}])
        path.write_text(before)
        result = cli(path, "--dry-run")
        self.assertIn("mode set on 1, level on 1", result.stdout)
        self.assertIn("(dry run)", result.stdout)
        self.assertEqual(path.read_text(), before)

    def test_a_folder_of_cards_is_enriched_in_place(self):
        cards = self.dir / "cards"
        cards.mkdir()
        (cards / "a.json").write_text(json.dumps({"title": "Staff Engineer", "location": "Remote"}))
        (cards / "b.json").write_text(json.dumps({"title": "Dev", "mode": "hybrid"}))
        (cards / "notes.txt").write_text("not a card")
        result = cli(cards)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("2 jobs:"))
        card = json.loads((cards / "a.json").read_text())
        self.assertEqual((card["mode"], card["level"]), ("remote", "staff-lead"))
        self.assertEqual(json.loads((cards / "b.json").read_text()), {"title": "Dev", "mode": "hybrid"})

    def test_dry_run_on_a_folder_writes_nothing(self):
        cards = self.dir / "cards"
        cards.mkdir()
        before = json.dumps({"title": "Staff Engineer", "location": "Remote"})
        (cards / "a.json").write_text(before)
        self.assertIn("(dry run)", cli(cards, "--dry-run").stdout)
        self.assertEqual((cards / "a.json").read_text(), before)

    def test_no_argument_prints_the_usage_and_exits_2(self):
        result = cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("mode_level.py", result.stdout)

    def test_a_missing_file_fails(self):
        self.assertNotEqual(cli(self.dir / "nope.json").returncode, 0)


if __name__ == "__main__":
    unittest.main()
