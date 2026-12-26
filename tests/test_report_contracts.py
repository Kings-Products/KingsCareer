"""The counters and the flows that feed them change together: what a counter reads is named in the flow's
documentation, and what a script writes is read back through flows.py."""
import json
import os
import unittest
from pathlib import Path

from report_support import ReportCase
from test_same_origin import CreateTest, card

import flows
import sources
import sources_run

ROOT = Path(__file__).resolve().parent.parent
DOCS = {
    "job-sweep": ("skills/job-sweep/SKILL.md", "skills/job-sweep/pipeline-order.md",
                  "skills/job-sweep/scripts/notion/card-format.md", "agents/sweep-verifier.md"),
    "source-check": ("skills/source-check/SKILL.md", "skills/source-check/sources-command.md",
                     "agents/source-validator.md"),
    "source-repair": ("skills/source-check/SKILL.md",),
    "job-apply": ("skills/job-apply/SKILL.md",),
    "opportunity-status": ("schedules/opportunity-status.md",),
}
# (flow, file a counter reads) -> how the flow's documentation names it
FILES = {
    ("job-sweep", "groups/*.md"): "groups/<name>.md",
    ("job-sweep", "groups/*.done"): "groups/<name>.done",
    ("job-sweep", "groups/reroute-*.md"): "groups/reroute-<n>.md",
    ("job-sweep", "groups/reroute-*.done"): "groups/reroute-<n>.done",
    ("job-sweep", "verify/*[0-9].[lt][ix]*t"): "verify/list<n>.txt",
    ("job-sweep", "verify/*[0-9].done"): "verify/list<n>.done",
    ("job-sweep", "cards/*.json"): "cards/*.json",
    ("source-check", "results/*.json"): "results/*.json",
    ("source-check", "*.json"): "<queue>/*.json",
    ("source-repair", "*.json"): "<run folder>/*.json",
    ("job-apply", "roles/*.json"): "roles/*.json",
    ("opportunity-status", "results.jsonl"): "results.jsonl",
    ("opportunity-status", "pages.json"): "pages.json",
}
# Fields read by the counts that are written beside the phase's own.
EXTRA_FIELDS = {"job-sweep": ("read", "total", "fronts"), "source-check": ("verdict", "script", "recorded"),
                "job-apply": ("result",)}
EXTRA_FILES = {"job-sweep": ("run-progress.json",), "source-check": ("progress-<phase>.json",)}


def specs(flow):
    for _, counter in flow["phases"]:
        if counter:
            yield from counter[:2]
    yield from flow.get("bar", ())


def read_by(spec):
    """(files, fields) of one counter."""
    kind, _, name = spec.partition(":")
    if kind == "json":
        pattern, _, test = name.partition(":")
        return [pattern], [part.partition("=")[0] for part in test.split("&")]
    if kind == "union":
        return name.split("+"), []
    return [name if kind in ("lines", "items") else spec], []


def docs(job):
    return "\n".join((ROOT / path).read_text() for path in DOCS[job])


class DocumentationTest(unittest.TestCase):
    def test_every_flow_and_counted_file_is_in_the_table(self):
        self.assertEqual(set(DOCS), set(flows.FLOWS))
        found = {(job, f) for job, flow in flows.FLOWS.items() for spec in specs(flow) for f in read_by(spec)[0]}
        self.assertEqual(found, set(FILES))

    def test_the_documentation_names_every_counted_file(self):
        for (job, pattern), name in FILES.items():
            with self.subTest(job=job, pattern=pattern):
                self.assertIn(name, docs(job))
        for job, names in EXTRA_FILES.items():
            for name in names:
                with self.subTest(job=job, name=name):
                    self.assertIn(name, docs(job))

    def test_the_documentation_names_every_counted_field(self):
        for job, flow in flows.FLOWS.items():
            fields = {f for spec in specs(flow) for f in read_by(spec)[1]} | set(EXTRA_FIELDS.get(job, ()))
            text = docs(job)
            for field in fields:
                with self.subTest(job=job, field=field):
                    self.assertRegex(text, rf'[`"]{field}[`"]')

    def test_every_phase_has_its_number_in_the_flows_documentation(self):
        for job, flow in flows.FLOWS.items():
            if flow["phases"]:
                with self.subTest(job=job):
                    self.assertIn(f"· {len(flow['phases'])} ", docs(job).replace("\n", " "))


class ScriptsTest(ReportCase):
    """The files the plugin's own scripts write, produced by their code."""

    def row(self, job, number):
        return flows.phase_text(flows.FLOWS[job], self.run_dir, number, str)

    def test_the_runner_progress_of_the_sources(self):
        os.makedirs(os.path.join(self.run_dir, "scripts"))
        progress = sources_run.Progress(os.path.join(self.run_dir, "scripts", "run-progress.json"), 3, 0,
                                        {"a": "Workday wd5", "b": sources_run.OTHER_SOURCES, "c": "Workday wd5"},
                                        {"a": 2.0})
        progress.retry(1)
        self.assertEqual(self.row("job-sweep", 2), "⏳ 0/3 sources-by-script (Workday wd5 1/2 · Other sources 0/1) "
                                                    "(second-try: 0/1)")
        section = flows.fronts_section(self.run_dir, str)
        self.assertIn("| Workday wd5 | 1/2 | - | 2 min |", section)
        self.assertIn(sources_run.OTHER_SOURCES, flows.FRONTS)
        self.assertEqual(progress.state["total"], 3)

    def test_a_push_marks_the_leads_and_keeps_its_progress(self):
        for name in ("a", "b"):
            self.put(f"results/{name}.json", json.dumps({"verdict": "api", "wants_script": True}))
        updates = [{"result": os.path.join(self.run_dir, "results", "a.json"), "script": "s.py"}]
        push = sources.Progress(os.path.join(self.run_dir, "progress-4.json"), updates)
        push.step(updates[0], written=True)
        self.assertEqual(self.row("source-check", 3).split(" · ")[0], "⏳ 1/2 sources")
        scripts = self.row("source-check", 4)
        self.assertTrue(scripts.startswith("⏳ 1/2 scripts"), scripts)
        self.assertIn("1 via-api", scripts)
        self.assertTrue(scripts.endswith("1/1 sources"), scripts)

    def test_the_create_script_marks_the_cards_it_recorded(self):
        sweep = CreateTest("test_a_known_origin_adds_the_aggregators_link_and_no_page")
        sweep.setUp()
        try:
            sweep.put(a=card(via=[]), b=card(via=[], link="https://example.com/jobs/2", apply="gone"))
            sweep.create([])
            self.run_dir = sweep.run_dir
            self.assertEqual(self.row("job-sweep", 7), "⏳ 1/2 roles")
        finally:
            sweep.tearDown()

    def test_the_scheduled_applications_go_on_with_released_items(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        for doc in (("schedules", "job-apply.md"), ("skills", "job-apply", "SKILL.md")):
            with open(os.path.join(root, *doc), encoding="utf-8") as f:
                text = f.read()
            for needed in ("<state>/", ".waiting.json", "`released`", "KINGS_JOB_REF"):
                self.assertIn(needed, text, doc)


if __name__ == "__main__":
    unittest.main()
