"""The keyword match of a CV against a posting, and its report contract with the CV agents."""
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

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("cv_match", ROOT / "skills" / "ats-apply" / "scripts" / "cv_match.py")
cv_match = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cv_match)

VOCAB = {
    "terms": {"Python": ["python"], "Go": ["re:\\bgo(?:lang)?\\b"], "Docker": ["docker"], "Kubernetes": ["kubernetes", "k8s"],
              "Unit testing": ["unit test"], "Integration testing": ["integration test"], "gRPC": ["grpc"]},
    "related": [["Unit testing", "Integration testing"], ["Docker", "Kubernetes"]],
}
POSTING = """We need Python and Go.
Experience with Docker is a plus.
No Kubernetes required.
Strong gRPC knowledge. We use Terraform and AWS.
Integration tests are part of the job."""
CV = "Built services in Python. Wrote unit tests."
MASTER = "Worked with Go for two years. Never used gRPC."


def status_of(report):
    return {r["term"]: (r["status"], r["required"]) for r in report["keywords"]["rows"]}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def file(self, name, text):
        path = os.path.join(self.tmp, name)
        Path(path).write_text(text, encoding="utf-8")
        return path

    def report(self, posting=POSTING, cv=CV, master=MASTER, vocab=VOCAB):
        return cv_match.build(self.file("p.txt", posting), self.file("cv.md", cv), vocab,
                              [self.file("m.md", master)] if master else [])


class Sorting(Tmp):
    def test_each_term_lands_in_its_section(self):
        got = status_of(self.report())
        self.assertEqual(got["Python"], ("found", True))
        self.assertEqual(got["Go"], ("master", True))            # only the master file says it
        self.assertEqual(got["Integration testing"], ("near", True))  # the CV says a related term
        self.assertEqual(got["gRPC"], ("missing", True))         # the master file denies it
        self.assertEqual(got["Docker"], ("missing", False))      # "is a plus": preferred

    def test_a_term_the_posting_rules_out_is_not_asked_for(self):
        self.assertNotIn("Kubernetes", status_of(self.report()))

    def test_the_score_counts_a_near_term_as_half(self):
        k = self.report()["keywords"]
        # required: Python found (1), Go master (0), Integration testing near (0.5), gRPC missing (0) -> 1.5 of 4
        self.assertEqual(k["score_required"], 38)
        self.assertEqual(k["score_all"], 30)

    def test_unknown_capitalised_words_are_listed_for_a_look(self):
        self.assertIn("AWS", self.report()["keywords"]["unknown"])
        self.assertNotIn("Python", self.report()["keywords"]["unknown"])

    def test_the_vocabulary_decides_what_exists(self):
        other = {"terms": {"Terraform": ["terraform"]}}
        self.assertEqual(status_of(self.report(vocab=other)), {"Terraform": ("missing", True)})

    def test_extra_words_in_the_vocabulary_extend_the_defaults(self):
        vocab = dict(VOCAB, preferred_words=["wünschenswert"])
        got = status_of(self.report(posting="Docker ist wünschenswert.", vocab=vocab))
        self.assertEqual(got["Docker"], ("missing", False))


class Vocabulary(Tmp):
    def test_the_shipped_template_is_a_valid_vocabulary(self):
        vocab = cv_match.load_vocabulary(str(ROOT / "profile-template" / "cv-vocabulary.json"))
        self.assertGreaterEqual(len(vocab["terms"]), 10)
        self.assertEqual(status_of(self.report(posting="We use Python and docker.", vocab=vocab))["Python"], ("found", True))

    def test_a_bad_vocabulary_stops_with_a_message(self):
        for body in ("not json", "{}", '{"terms": {"A": []}}', '{"terms": {"A": ["a"]}, "related": [["A", "B"]]}'):
            with self.subTest(body=body), self.assertRaises(cv_match.VocabularyError):
                cv_match.load_vocabulary(self.file("v.json", body))
        with self.assertRaises(cv_match.VocabularyError):
            cv_match.load_vocabulary(os.path.join(self.tmp, "missing.json"))

    def test_the_script_ships_no_terms_of_its_own(self):
        self.assertFalse(re.search(r'^VOCAB\s*=', (ROOT / "skills/ats-apply/scripts/cv_match.py").read_text(), re.M))

    def test_a_plain_alias_is_literal_and_re_is_a_regex(self):
        plain = cv_match.compile_vocab({"C++": ["c++"], "Go": ["re:\\bgo(?:lang)?\\b"]})
        self.assertTrue(plain["C++"].search("we write C++ daily"))
        self.assertFalse(plain["C++"].search("we write cpp"))
        self.assertTrue(plain["Go"].search("Golang services"))
        self.assertFalse(plain["Go"].search("going home"))

    def test_the_term_c_does_not_match_c_plus_plus_or_c_sharp(self):
        vocab = cv_match.compile_vocab({"C": ["c"], "C++": ["c++"], "C#": ["c#"]})
        self.assertFalse(vocab["C"].search("We use C++ and C# daily"))
        self.assertTrue(vocab["C"].search("Embedded work in C and Rust"))
        self.assertTrue(vocab["C++"].search("We use C++ daily"))
        self.assertTrue(vocab["C#"].search("We use C# daily"))

    def test_a_single_plus_after_a_term_still_matches(self):
        vocab = cv_match.compile_vocab({"Swift": ["swift"], "HTML": ["html"]})
        self.assertTrue(vocab["Swift"].search("Swift+UIKit apps"))
        self.assertTrue(vocab["HTML"].search("HTML+CSS"))

    def test_the_templates_go_and_rest_do_not_match_ordinary_words(self):
        vocab = cv_match.compile_vocab(cv_match.load_vocabulary(str(ROOT / "profile-template" / "cv-vocabulary.json"))["terms"])
        for text in ("you will go to the office", "the rest of the team", "we go there and rest"):
            for term in ("Go", "REST APIs"):
                with self.subTest(text=text, term=term):
                    self.assertFalse(vocab[term].search(text))
        for text, term in (("Go developer", "Go"), ("Golang services", "Go"), ("REST API design", "REST APIs"),
                           ("RESTful services", "REST APIs"), ("build REST services", "REST APIs")):
            with self.subTest(text=text):
                self.assertTrue(vocab[term].search(text))

    def test_an_invalid_regex_alias_names_the_term_and_the_alias(self):
        for alias in ("re:(unclosed", "re:*star", "re:[a-"):
            with self.subTest(alias=alias), self.assertRaises(cv_match.VocabularyError) as stop:
                cv_match.load_vocabulary(self.file("v.json", json.dumps({"terms": {"Broken": [alias]}})))
            self.assertIn("Broken", str(stop.exception))
            self.assertIn(alias, str(stop.exception))


class Contract(Tmp):
    def test_the_markdown_report_has_exactly_the_contract_sections(self):
        text = cv_match.markdown(self.report())
        headings = re.findall(r"^#{2,3} .+$", text, re.M)
        S = cv_match.SECTIONS
        self.assertEqual(headings, ["## " + S["keywords"], "### " + S["found"], "### " + S["master"], "### " + S["near"],
                                    "### " + S["missing"], "### " + S["unknown"]])

    def test_the_ats_section_comes_first_when_asked(self):
        report = self.report()
        report["ats"] = {"pages": 2, "chars": 900, "email": "a@example.com", "phone": None, "linkedin": None,
                         "headings": ["Summary"], "problems": []}
        self.assertTrue(cv_match.markdown(report).startswith("## ATS\n"))

    def test_the_contract_page_lists_every_section_title(self):
        contract = (ROOT / "skills" / "ats-apply" / "match-report.md").read_text()
        for title in cv_match.SECTIONS.values():
            with self.subTest(title=title):
                self.assertIn("`" + ("## " if title in ("ATS", "Keywords") else "### ") + title + "`", contract)

    def test_each_agent_names_the_sections_the_contract_says_it_reads(self):
        contract = (ROOT / "skills" / "ats-apply" / "match-report.md").read_text()
        rows = re.findall(r"^\| `#{2,3} ([^`]+)` \|[^|]*\| ([^|]+) \|$", contract, re.M)
        self.assertEqual(len(rows), len(cv_match.SECTIONS))
        for title, readers in rows:
            short = re.split(r" \(|,", title)[0]
            for agent in ("cv-tailor", "cv-match-reviewer"):
                if agent in readers:
                    text = " ".join((ROOT / "agents" / (agent + ".md")).read_text().split())
                    with self.subTest(agent=agent, section=short):
                        self.assertTrue(short in text, "%s does not name the section '%s'" % (agent, short))

    def test_the_agents_point_to_the_contract(self):
        for agent in ("cv-tailor", "cv-match-reviewer"):
            self.assertIn("skills/ats-apply/match-report.md", (ROOT / "agents" / (agent + ".md")).read_text())


class Cli(Tmp):
    def test_the_command_prints_the_report_and_json(self):
        args = ["--posting", self.file("p.txt", POSTING), "--cv", self.file("cv.md", CV),
                "--vocabulary", self.file("v.json", json.dumps(VOCAB)), "--master", self.file("m.md", MASTER)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cv_match.main(args), 0)
            self.assertEqual(cv_match.main(args + ["--json"]), 0)
        self.assertIn("## Keywords", out.getvalue())
        self.assertIn('"score_required"', out.getvalue())


if __name__ == "__main__":
    unittest.main()
