"""The plugin's shape: manifests parse, every skill has a trigger eval, named skills and agents exist,
relative links resolve and no personal absolute path is committed."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "results", "__pycache__", "node_modules"}


def files(*suffixes):
    return sorted(p for p in ROOT.rglob("*") if p.is_file() and p.suffix in suffixes
                  and not SKIP_DIRS & set(p.relative_to(ROOT).parts))


def frontmatter(text):
    """The `key: value` lines between the first two `---` lines (no nesting needed here)."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line and not line.startswith(" ")) if m else {}


def skill_names(root=ROOT):
    return sorted(p.parent.name for p in (root / "skills").glob("*/SKILL.md"))


def agent_names(root=ROOT):
    return sorted(p.stem for p in (root / "agents").glob("*.md"))


def dangling_references(text, skills, agents):
    """Names a document calls a skill or an agent that do not exist: `x` agent, `x` skill, kings-career:x,
    agents/x.md, skills/x/."""
    known = set(skills) | set(agents)
    patterns = [r"`([a-z][a-z0-9-]+)`\s+(?:agent|skill)\b", r"\b(?:agent|skill)\s+`([a-z][a-z0-9-]+)`",
                r"kings-career:([a-z][a-z0-9-]+)", r"\bagents/([a-z0-9-]+)\.md", r"\bskills/([a-z0-9-]+)/"]
    return sorted({name for p in patterns for name in re.findall(p, text) if name not in known})


def broken_links(path, text):
    """Relative markdown links of one document whose target does not exist."""
    broken = []
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    for target in re.findall(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text):
        if re.match(r"[a-z][a-z0-9+.-]*:|#|/|<", target, re.I):
            continue
        if not (path.parent / target.split("#", 1)[0]).exists():
            broken.append(target)
    return broken


PERSONAL_PATH = re.compile(r"(?:/Users/[A-Za-z0-9._-]+|(?:^|[\s\"'`(=:])/home/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[^\\\s]+)")


def personal_paths(text):
    return [m.group(0).strip() for m in PERSONAL_PATH.finditer(text)]


class Manifests(unittest.TestCase):
    def test_plugin_json_parses_and_names_the_plugin(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest["name"], "kings-career")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(manifest["description"].strip())

    def test_every_json_file_parses(self):
        found = files(".json")
        self.assertTrue(found)
        for path in found:
            with self.subTest(path=str(path.relative_to(ROOT))):
                json.loads(path.read_text())

    def test_the_hook_runs_a_script_that_exists(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        commands = [h["command"] for group in hooks.values() for entry in group for h in entry["hooks"]]
        self.assertTrue(commands)
        for command in commands:
            script = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\.py)", command)
            self.assertTrue(script, command)
            self.assertTrue((ROOT / script.group(1)).is_file(), script.group(1))


class SkillsAndAgents(unittest.TestCase):
    def test_every_skill_and_agent_names_itself_after_its_folder_or_file(self):
        self.assertTrue(skill_names() and agent_names())
        for name in skill_names():
            meta = frontmatter((ROOT / "skills" / name / "SKILL.md").read_text())
            with self.subTest(skill=name):
                self.assertEqual(meta.get("name", "").strip(), name)
                self.assertTrue(meta.get("description", "").strip())
        for name in agent_names():
            meta = frontmatter((ROOT / "agents" / (name + ".md")).read_text())
            with self.subTest(agent=name):
                self.assertEqual(meta.get("name", "").strip(), name)
                self.assertTrue(meta.get("description", "").strip())

    def test_every_skill_has_a_trigger_eval_that_checks_for_that_skill(self):
        for name in skill_names():
            case = ROOT / "evals" / (name + "-trigger")
            with self.subTest(skill=name):
                self.assertTrue((case / "prompt.md").is_file(), "no evals/%s-trigger/prompt.md" % name)
                graders = [g.read_text() for g in (case / "graders").glob("*.md")]
                firing = [g for g in graders if re.search(r"^tool: Skill$", g, re.M) and re.search(r"^min: 0$", g, re.M) is None
                          and "input_match" in g]
                self.assertTrue(any(re.search(r"\(\?:kings-career:\)\?%s\"" % re.escape(name), g) for g in firing),
                                "no grader requires a call of the %s skill" % name)

    def test_every_skill_or_agent_a_document_names_exists(self):
        skills, agents = skill_names(), agent_names()
        scanned = 0
        for path in files(".md"):
            rel = path.relative_to(ROOT)
            if rel.parts[0] == "evals" or rel.name == "RELEASES.md":
                continue
            scanned += 1
            with self.subTest(path=str(rel)):
                self.assertEqual(dangling_references(path.read_text(), skills, agents), [])
        self.assertGreater(scanned, 20)

    def test_the_reference_scan_finds_a_missing_name(self):
        text = "Hand it to the `ghost-keeper` agent, then the `phantom` skill, see agents/spectre.md and kings-career:wraith."
        self.assertEqual(dangling_references(text, ["real"], ["real-agent"]),
                         ["ghost-keeper", "phantom", "spectre", "wraith"])
        self.assertEqual(dangling_references("`real` skill and the `real-agent` agent", ["real"], ["real-agent"]), [])


class Links(unittest.TestCase):
    def test_every_relative_link_resolves(self):
        checked = 0
        for path in files(".md"):
            text = path.read_text()
            checked += len(re.findall(r"\]\(", text))
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(broken_links(path, text), [])
        self.assertGreater(checked, 20)

    def test_the_link_scan_finds_a_broken_link_and_skips_the_others(self):
        text = ("[ok](SKILL.md) [web](https://example.com/x) [anchor](#top) [mail](mailto:a@example.com) "
                "[gone](missing/file.md#part) [also](../nope.md)\n```\n[code](not/checked.md)\n```")
        self.assertEqual(broken_links(ROOT / "skills" / "job-sweep" / "SKILL.md", text),
                         ["missing/file.md#part", "../nope.md"])


class PersonalData(unittest.TestCase):
    def test_no_personal_absolute_path_is_committed(self):
        for path in files(".md", ".json", ".py", ".yml", ".yaml", ".sh", ".txt"):
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(personal_paths(path.read_text()), [])

    def test_the_path_scan_finds_home_folders_and_ignores_url_paths(self):
        # Built from pieces so this file does not trip the scan it tests.
        users, home, win = "/Us" + "ers/", "/ho" + "me/", "C:" + "\\Us" + "ers\\"
        self.assertEqual(personal_paths("see %ssomeone/Documents/x" % users), [users + "someone"])
        self.assertEqual(personal_paths('path "%ssomeone/x"' % home), ['"' + home + "someone"])
        self.assertEqual(personal_paths(win + "someone\\x"), [win + "someone"])
        self.assertEqual(personal_paths("https://careers.example.com/home/requisition/1 and <site>/home/x"), [])
        self.assertEqual(personal_paths("~/.kings-ai/career/README.md"), [])

if __name__ == "__main__":
    unittest.main()
