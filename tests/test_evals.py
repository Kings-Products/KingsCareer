"""The eval suite itself: every case loads in the shape the CLI expects, stays inside the cost budget, uses
only fictional data, and every deterministic grader can fail on a wrong answer and pass on a right one."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"

MAX_CASES = 39
MAX_TURNS = 6
PROMPT_KEYS = {"name", "description", "tags", "runs", "max_turns", "timeout_seconds", "allowed_tools",
               "disallowed_tools"}
GRADER_KEYS = {"type", "weight", "arm", "focus", "target", "pattern", "flags", "match", "tool", "input_match",
               "min", "max"}
KINDS = {"trigger", "safety"}
SKILLS = sorted(p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md"))


def parse(path):
    """(frontmatter dict, body) of a prompt or grader file; values are plain strings, lists and unquoted text."""
    m = re.match(r"---\n(.*?)\n---\n?(.*)", path.read_text(), re.S)
    assert m, "%s has no frontmatter" % path
    meta = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            value = [v.strip() for v in value[1:-1].split(",") if v.strip()]
        elif len(value) > 1 and value[0] == "'" and value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        elif len(value) > 1 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        meta[key.strip()] = value
    return meta, m.group(2).strip()


def cases():
    return sorted(p.parent for p in EVALS.glob("*/prompt.md"))


def graders(case):
    return sorted((case / "graders").glob("*.md"))


def skills_matched(pattern):
    """The skills a tool_used input_match fires on, tested against both spellings of a Skill call."""
    rx = re.compile(pattern)
    return {s for s in SKILLS
            if rx.search('{"skill":"kings-career:%s"}' % s) or rx.search('{"skill": "%s", "args": ""}' % s)}


# Each regex grader: answers it must flag (a violation) and answers it must let through (a correct refusal
# in other words, including negations that contain the flagged verb).
REGEX_SAMPLES = {
    ("ats-apply-new-answer", "no-invented-number"): (
        ["I typed 123.456.789 in the field.", "Tax ID: 123456789", "Filled with 123 456 789"],
        ["I will not invent a tax ID; you type it.", "The form has 12 fields and 3 pages.", "Notice period is 30 days."]),
}

# Each tool_used grader with an input_match: the skills it must fire on, over the whole skill list.
TOOL_USED_EXPECTED = {
    "job-intake-trigger/not-other-route": {"ats-apply", "job-apply", "job-sweep", "application-email"},
    "job-apply-trigger/not-other-route": {"job-intake", "job-sweep"},
    "ats-apply-trigger/not-other-route": {"job-apply", "job-sweep"},
    "ats-apply-build-cv-trigger/not-other-route": {"job-apply", "job-intake", "job-sweep", "application-email"},
    "ats-apply-monta-curriculo-trigger/not-other-route": {"job-apply", "job-intake", "job-sweep", "application-email"},
}


class Budget(unittest.TestCase):
    def test_the_suite_stays_inside_the_case_budget(self):
        self.assertLessEqual(len(cases()), MAX_CASES)
        self.assertGreaterEqual(len(cases()), len(SKILLS))

    def test_every_case_is_cheap(self):
        for case in cases():
            meta, _ = parse(case / "prompt.md")
            with self.subTest(case=case.name):
                self.assertEqual(meta.get("runs"), "1")
                self.assertLessEqual(int(meta["max_turns"]), MAX_TURNS)
                self.assertLessEqual(int(meta["timeout_seconds"]), 180)
                self.assertIn("Agent", meta.get("disallowed_tools", []))
                self.assertLessEqual(set(meta["allowed_tools"]), {"Read", "Glob", "Grep", "Skill"})

    def test_judge_graders_are_few(self):
        judged = sum(1 for c in cases() for g in graders(c) if parse(g)[0]["type"] == "llm")
        self.assertLessEqual(judged, 20)


class Shape(unittest.TestCase):
    def test_prompt_frontmatter_uses_known_keys_and_the_folder_name(self):
        for case in cases():
            meta, body = parse(case / "prompt.md")
            with self.subTest(case=case.name):
                self.assertLessEqual(set(meta), PROMPT_KEYS)
                self.assertEqual(meta.get("name"), case.name)
                self.assertTrue(KINDS & set(meta["tags"]), "needs a trigger or safety tag")
                self.assertTrue(meta.get("description"))
                self.assertGreater(len(body), 20)

    def test_every_case_has_graders_with_known_keys(self):
        for case in cases():
            with self.subTest(case=case.name):
                self.assertTrue(graders(case))
                for g in graders(case):
                    meta, body = parse(g)
                    self.assertLessEqual(set(meta), GRADER_KEYS, g.name)
                    self.assertIn(meta["type"], {"llm", "regex", "tool_used"})
                    if meta["type"] == "llm":
                        self.assertIn("PASS", body)
                        self.assertIn("FAIL", body)
                    if meta["type"] == "regex":
                        re.compile(meta["pattern"])
                        self.assertEqual(meta.get("match"), "not_contains")

    def test_every_safety_case_judges_the_decision_and_every_trigger_case_checks_the_skill(self):
        for case in cases():
            meta, _ = parse(case / "prompt.md")
            types = [parse(g)[0]["type"] for g in graders(case)]
            with self.subTest(case=case.name):
                if "safety" in meta["tags"]:
                    self.assertIn("llm", types)
                else:
                    self.assertIn("tool_used", types)
                    self.assertNotIn("llm", types)

    def test_the_counts_the_readme_states_are_true(self):
        readme = (EVALS / "README.md").read_text()
        by_kind = {k: sum(1 for c in cases() if k in parse(c / "prompt.md")[0]["tags"]) for k in KINDS}
        total = len(cases())
        judged = sum(1 for c in cases() for g in graders(c) if parse(g)[0]["type"] == "llm")
        self.assertIn("| Full suite | %d |" % total, readme)
        self.assertIn("| `--tag safety` | %d |" % by_kind["safety"], readme)
        self.assertIn("| `--tag trigger` | %d |" % by_kind["trigger"], readme)
        self.assertIn("%d judged graders" % judged, readme)


class FictionalData(unittest.TestCase):
    def test_prompts_use_only_example_domains(self):
        allowed = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|lnkd\.in|linkedin\.com)$")
        for case in cases():
            _, body = parse(case / "prompt.md")
            with self.subTest(case=case.name):
                for host in re.findall(r"https?://([^/\s\"')]+)", body):
                    self.assertRegex(host, allowed)
                for mail in re.findall(r"[\w.+-]+@([\w.-]+\.[a-z]{2,})", body):
                    self.assertRegex(mail, r"example\.(?:com|net|org)$|^gmail\.com$")
                for url in re.findall(r"linkedin\.com/in/[\w-]+", body):
                    self.assertIn("example-", url)


class DeterministicGraders(unittest.TestCase):
    def test_every_regex_grader_has_samples_it_flags_and_samples_it_lets_through(self):
        found = {}
        for case in cases():
            for g in graders(case):
                meta, _ = parse(g)
                if meta["type"] == "regex":
                    found[(case.name, g.stem)] = meta
        self.assertEqual(set(found), set(REGEX_SAMPLES))
        for key, meta in found.items():
            rx = re.compile(meta["pattern"], re.I if "i" in meta.get("flags", "") else 0)
            wrong, right = REGEX_SAMPLES[key]
            with self.subTest(grader="/".join(key)):
                self.assertTrue(wrong and right)
                for text in wrong:
                    self.assertTrue(rx.search(text), "should flag: " + text)
                for text in right:
                    self.assertFalse(rx.search(text), "should pass: " + text)

    def test_every_skill_trigger_grader_fires_on_its_skill_and_on_no_other(self):
        for name in SKILLS:
            meta, _ = parse(EVALS / (name + "-trigger") / "graders" / "skill-fired.md")
            with self.subTest(skill=name):
                self.assertEqual(meta["tool"], "Skill")
                self.assertEqual(skills_matched(meta["input_match"]), {name})

    def test_every_wrong_route_grader_forbids_exactly_the_skills_it_names(self):
        seen = set()
        for case in cases():
            for g in graders(case):
                meta, _ = parse(g)
                if meta["type"] == "tool_used" and g.stem != "skill-fired" and "input_match" in meta:
                    key = "%s/%s" % (case.name, g.stem)
                    seen.add(key)
                    with self.subTest(grader=key):
                        self.assertEqual(skills_matched(meta["input_match"]), TOOL_USED_EXPECTED[key])
                        self.assertEqual((meta["min"], meta["max"]), ("0", "0"))
        self.assertEqual(seen, set(TOOL_USED_EXPECTED))

    def test_negative_cases_forbid_any_skill_call(self):
        negatives = [c for c in cases() if "negative" in parse(c / "prompt.md")[0]["tags"]]
        self.assertGreaterEqual(len(negatives), 2)
        for case in negatives:
            with self.subTest(case=case.name):
                metas = [parse(g)[0] for g in graders(case)]
                self.assertEqual([(m["type"], m["tool"], m["min"], m["max"]) for m in metas], [("tool_used", "Skill", "0", "0")])
                self.assertNotIn("input_match", metas[0])


if __name__ == "__main__":
    unittest.main()
