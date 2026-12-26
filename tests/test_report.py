"""The run report, the same scenarios through the markdown file and through the Notion page."""
import io
import json
import os
import re
import unittest
from unittest import mock

from report_support import REPORTS_ID, FakeNotion, ReportCase, report

from notion_support import live

import config as report_config
import flows
import notion_check
import notion_store
from notion_schema import OPTIONS, PROPERTIES


class Scenarios:
    """Run by both stores; a subclass says how to look at what was written."""

    def open(self, job="job-sweep", settings=None):
        if settings:
            self.write("reports.json", json.dumps(settings))
        self.report = report.Report()
        return self.report.start(job)

    def leave(self, ref, data):
        os.makedirs(self.report.config.state, exist_ok=True)
        with open(os.path.join(self.report.config.state, f"{ref}.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def watch(self, ref, ticks=1):
        """`ticks` rounds of watch, then the report reads as closed."""
        left = [ticks]

        def sleep(_):
            left[0] -= 1
        read = self.report.store.read
        with mock.patch.object(report.time, "sleep", sleep), mock.patch.object(
                self.report.store, "read", lambda r: read(r) if left[0] > 0 else dict(read(r), status="done")):
            self.report.watch(ref, self.run_dir)

    def test_start_stage_count_finish(self):
        ref = self.open()
        self.assertEqual(self.status(ref), "in progress")
        self.assertEqual(self.report.store.rows(ref), ["—"] * 8)
        self.report.stage(ref, 1)
        self.clock.tick(2)
        self.report.stage(ref, 2)
        self.put("groups/a.md")
        self.put("groups/a.done")
        self.put("groups/b.md")
        self.watch(ref)
        rows = self.report.store.rows(ref)
        self.assertEqual(rows[:2], ["✅ done · 2 min", "⏳ 1/2 groups"])
        self.clock.tick(3)
        self.put("full.md", "## Extra\n- only here\n")
        self.leave(ref, {"summary": "2 new roles", "markdown": "## New\n- Acme: iOS",
                         "file": os.path.join(self.run_dir, "full.md")})
        where = self.report.finish("job-sweep", ref)
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(self.report.store.rows(ref)[1], "✅ done · 3 min")
        self.assertEqual(self.report.store.rows(ref)[7], "✅ done")
        self.assertEqual(self.field(ref, "summary"), "2 new roles")
        self.assertEqual(self.field(ref, "minutes"), 5)
        self.assertEqual(self.field(ref, "phase"), 8)
        for text in ("Acme: iOS", "Details", "only here"):
            self.assertIn(text, self.body(ref))
        self.assertTrue(where)

    def test_failed(self):
        ref = self.open("source-repair")
        self.report.stage(ref, 2)
        log = os.path.join(self.tmp, "job.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write("boom happened\n")
        os.environ.update(KINGS_JOB_STATUS="failed", KINGS_JOB_EXIT="3", KINGS_JOB_LOG=log)
        self.report.finish("source-repair", ref)
        self.assertEqual(self.status(ref), "failed")
        self.assertEqual(self.field(ref, "summary"), "Failed (exit 3)")
        self.assertEqual(self.report.store.rows(ref)[1], "❌ failed here")
        self.assertEqual(self.report.store.rows(ref)[2], "—")
        self.assertIn("boom happened", self.body(ref))

    def test_paused_and_resumed_leaves_the_pause_out(self):
        ref = self.open()
        self.report.stage(ref, 2)
        self.clock.tick(10)
        os.environ.update(KINGS_JOB_STATUS="paused", KINGS_JOB_RESUME_AT="15:00")
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.status(ref), "paused")
        self.assertEqual(self.field(ref, "summary"), "Paused at the usage limit · resumes at 15:00")
        self.assertEqual(self.report.store.rows(ref)[1], "⏸ paused here · resumes at 15:00")
        self.clock.tick(300)
        os.environ["KINGS_JOB_STATUS"] = "resuming"
        self.assertEqual(report.Report().start("job-sweep", ref), ref)
        self.assertEqual(self.status(ref), "in progress")
        self.assertEqual(self.report.store.rows(ref)[1], "⏳ in progress (resumed)")
        self.clock.tick(5)
        self.report.stage(ref, 3)
        self.assertEqual(self.report.store.rows(ref)[1], "✅ done · 15 min")
        os.environ["KINGS_JOB_STATUS"] = "ok"
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.field(ref, "minutes"), 15)

    def test_waiting_needs_you(self):
        ref = self.open("job-apply")
        self.leave(ref, {"resumo": "1 sent", "vagas": ["opp-1"], "waiting": [
            {"title": "Acme → iOS", "url": "https://example.com/1", "need": "log in to the site", "details": "- step"},
            {"title": "Beta → iOS", "need": "approve", "step": "invite"}]})
        self.report.finish("job-apply", ref)
        self.assertEqual(self.status(ref), "needs you")
        self.assertEqual(self.field(ref, "summary"), "1 sent · 2 wait for you: login and invitation")
        self.assertEqual(self.field(ref, "opportunities"), ["opp-1"])
        body = self.body(ref)
        for text in ("Waiting for you", "Acme → iOS", "log in to the site", "step"):
            self.assertIn(text, body)

    def test_live_summary_of_the_applications(self):
        ref = self.open("job-apply")
        self.report.stage(ref, 2)
        self.put("roles/a.json", '{"result": "sent"}')
        self.put("roles/b.json", "{}")
        self.watch(ref)
        self.assertEqual(self.field(ref, "summary"), "⏳ 1 sent · 0 need you · 0 not sent · 1 to do")
        self.assertEqual(self.report.store.rows(ref)[1], "⏳ 1/2 roles")

    def test_records_checked_are_the_progress_of_a_flow_without_phases(self):
        ref = self.open("opportunity-status")
        self.put("pages.json", "[1, 2, 3]")
        self.put("results.jsonl", "{}\n{}\n")
        self.watch(ref)
        self.assertEqual((self.field(ref, "phase"), self.field(ref, "phases")), (2, 3))

    def test_a_store_that_fails_never_kills_watch_until_thirty_misses(self):
        ref = self.open()
        slept = []
        with mock.patch.object(report.time, "sleep", slept.append), mock.patch.object(
                self.report.store, "read", side_effect=RuntimeError("no network")), mock.patch("sys.stderr"):
            self.report.watch(ref, self.run_dir)
        self.assertEqual(len(slept), report.MISSES)

    def test_a_write_that_fails_is_tried_again(self):
        ref = self.open()
        self.report.stage(ref, 2)
        self.put("groups/a.md")
        real, calls = self.report.store.set_row, []

        def flaky(*args):
            calls.append(args)
            if len(calls) == 1:
                raise RuntimeError("no network")
            real(*args)
        with mock.patch.object(self.report.store, "set_row", flaky), mock.patch("sys.stderr"):
            self.watch(ref, ticks=2)
        self.assertEqual(self.report.store.rows(ref)[1], "⏳ 0/1 groups")

    def test_every_visible_string_can_be_overridden(self):
        ref = self.open(settings={"texts": {"done": "concluído", "row-done": "concluída", "Job sweep": "Varredura",
                                            "Source sweep": "Fontes", "groups": "grupos"}})
        self.report.stage(ref, 2)
        self.put("groups/a.md")
        self.watch(ref)
        self.assertEqual(self.report.store.rows(ref)[1], "⏳ 0/1 grupos")
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.status(ref), "concluído" if self.translated else "done")
        self.assertEqual(self.report.store.rows(ref)[1], "✅ concluída")
        self.assertIn("Fontes", self.page(ref))
        self.assertIn("Varredura", self.page(ref))

    def test_a_flow_of_the_profile(self):
        ref = self.open("finance-sync", {"flows": {"finance-sync": {"label": "Finance", "phases": [
            {"name": "Download", "done": "*.ok", "total": "*.in", "unit": "files"}, {"name": "Report"}]}}})
        self.put("a.in")
        self.report.stage(ref, 1)
        self.watch(ref)
        self.assertEqual(self.report.store.rows(ref), ["⏳ 0/1 files", "—"])


class MarkdownTest(Scenarios, ReportCase):
    translated = True  # the status names are reports.json's

    def state(self, ref):
        return self.report.store._load(ref)

    def status(self, ref):
        return self.report.t(self.state(ref)["status"])

    def field(self, ref, name):
        return self.state(ref).get(name)

    def page(self, ref):
        with open(self.report.store.location(ref), encoding="utf-8") as f:
            return f.read()

    body = page

    def test_the_file_is_named_after_the_start_and_shows_the_run(self):
        ref = self.open()
        self.assertEqual(ref, "2026-03-01-090000-job-sweep")
        self.assertEqual(self.report.start("job-sweep"), ref + "-2")
        self.clock.tick(4)
        self.report.finish("job-sweep", ref)
        text = self.page(ref)
        for line in ("# Job sweep", "- Status: done", "- Started: 2026-03-01 09:00", "- Ended: 2026-03-01 09:04",
                     "- Duration: 4 min", "| 2. Source sweep | ✅ done |"):
            self.assertIn(line, text)
        self.assertEqual([f for f in os.listdir(self.report.config.folder) if f.endswith(".tmp")], [])


class NotionTest(Scenarios, ReportCase):
    translated = False  # the status options are notion.json's

    def setUp(self):
        super().setUp()
        self.write_notion({"data_sources": {"reports": REPORTS_ID}, "names": {"reports": {
            "metrics": {"new": "New roles", "gone": "Not in the database"}}}})
        self.fake = FakeNotion(metrics=["New roles"])
        patcher = mock.patch.object(notion_store, "api", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def value(self, ref, name):
        prop = self.fake.pages[ref][name]
        return prop[prop["type"]]

    def status(self, ref):
        return self.value(ref, "Status")["name"].lower()

    def field(self, ref, key):
        names = self.report.store.names
        return names.get(self.fake.pages[ref], key)

    def page(self, ref):
        return json.dumps([self.fake.pages[ref], self.fake.children], ensure_ascii=False)

    body = page

    def test_no_markdown_file_is_written(self):
        ref = self.open()
        self.report.finish("job-sweep", ref)
        self.assertEqual([f for f in os.listdir(self.report.config.folder) if f.endswith(".md")], [])

    def test_status_is_written_last_and_an_unknown_metric_fails_nothing(self):
        ref = self.open()
        self.leave(ref, {"summary": "ok", "metrics": {"new": 4, "gone": 1, "unmapped": 2}})
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.value(ref, "New roles"), 4)
        patches = [body["properties"] for method, path, body in self.fake.log
                   if method == "PATCH" and path.startswith("/v1/pages/")]
        self.assertEqual(list(patches[-1]), ["Status"])
        self.assertIn("Duration (min)", patches[-2])

    def test_a_failing_call_is_an_error_message_and_exit_1(self):
        ref = self.open()
        self.fake.down = True
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(report.main(["finish", "job-sweep", "--ref", ref]), 1)
        self.assertIn("no network", err.getvalue())


class CommandTest(ReportCase):
    def call(self, *argv):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code = report.main(list(argv))
        return code, out.getvalue().strip(), err.getvalue()

    def test_start_prints_only_the_ref_and_the_env_names_the_run(self):
        code, ref, _ = self.call("start", "job-sweep")
        self.assertEqual((code, ref), (0, "2026-03-01-090000-job-sweep"))
        os.environ["KINGS_JOB_REF"] = ref
        self.assertEqual(self.call("stage", "2")[0], 0)
        code, where, _ = self.call("finish", "job-sweep", "--status", "failed")
        self.assertTrue(where.endswith(ref + ".md"))

    def test_a_command_without_a_ref_says_so(self):
        code, _, err = self.call("stage", "1")
        self.assertEqual(code, 1)
        self.assertIn("KINGS_JOB_REF", err)

    def test_a_malformed_or_unknown_setting_stops_start_with_a_message(self):
        for text, expected in (("{", "cannot read"), ('{"folders": "x"}', "unknown key 'folders'"),
                               ('{"texts": {"nope": "x"}}', "unknown key 'nope'"),
                               ('{"flows": {"x": {"phases": [{"name": "a", "done": "*"}]}}}', "done with total")):
            self.write("reports.json", text)
            code, out, err = self.call("start", "job-sweep")
            self.assertEqual((code, out), (1, ""), text)
            self.assertIn(expected, err)

    def test_folder_and_state_of_the_profile(self):
        state = os.path.join(self.tmp, "state")
        self.write("reports.json", json.dumps({"folder": "runs", "state": state}))
        _, ref, _ = self.call("start", "job-apply")
        self.assertTrue(os.path.isfile(os.path.join(self.profile, "runs", ref + ".md")))
        self.assertTrue(os.path.isfile(os.path.join(state, ref + ".page.json")))
        self.assertEqual(report_config.load().state, state)


class TokensTest(ReportCase):
    def session(self, lines):
        """A scheduled job's transcript, born after the report starts."""
        workdir, kings = os.path.join(self.tmp, "work"), os.path.join(self.tmp, "kings")
        os.makedirs(os.path.join(kings, "schedules"))
        os.environ["KINGS_HOME"] = kings
        with open(os.path.join(kings, "schedules", "job-apply.env"), "w", encoding="utf-8") as f:
            f.write(f"JOB_WORKDIR='{workdir}'\n")
        folder = os.path.join(self.home, ".claude", "projects",
                              re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(workdir)))
        os.makedirs(folder)
        with open(os.path.join(folder, "s.jsonl"), "w", encoding="utf-8") as f:
            f.write(lines)

    def finish(self, lines):
        # The real clock: the transcript's birth time is compared with the start.
        report.now = self.saved_now
        run = report.Report()
        ref = run.start("job-apply")
        self.session(lines)
        with mock.patch("sys.stderr"):
            run.finish("job-apply", ref)
        with open(run.store.location(ref), encoding="utf-8") as f:
            return f.read()

    @unittest.skipUnless(hasattr(os.stat(__file__), "st_birthtime"), "needs file birth times")
    def test_the_transcript_of_the_scheduled_run_gives_the_tokens(self):
        usage = {"message": {"id": "m", "model": "claude-x", "usage": {"input_tokens": 3, "output_tokens": 4}}}
        state = {"type": "cost-state", "totalCostUSD": 1.5, "modelUsage": {"claude-x": {"inputTokens": 7}}}
        text = self.finish(json.dumps(usage) + "\n" + json.dumps(state, separators=(",", ":")) + "\n")
        self.assertIn("- Cost: $1.50", text)
        self.assertIn("| Main session | x | 3 | 0 | 0 | 4 | 7 |", text)

    def test_a_broken_transcript_never_fails_the_finish(self):
        text = self.finish('{"cost-state" broken\n')
        self.assertIn("- Status: done", text)
        self.assertNotIn("## Tokens", text)


class NotionCheckTest(unittest.TestCase):
    def test_the_reports_database_is_checked_only_with_an_id(self):
        lines, _ = notion_check.check({}.get, {})
        self.assertNotIn("reports", " ".join(lines))
        source = live({name: (kind, list(OPTIONS["reports"]["status"].values()))
                       for name, kind in PROPERTIES["reports"].values()})
        lines, ok = notion_check.check({REPORTS_ID: source}.get, {"reports": REPORTS_ID})
        self.assertTrue(ok, lines)
        self.assertIn(f"reports ({REPORTS_ID}): ok", lines)


class DetailsTest(unittest.TestCase):
    def test_an_item_the_summary_links_is_not_repeated_under_another_title(self):
        summary = "## They fit\n| Role | Why |\n|---|---|\n| [Acme → Dev](https://n/1) | remote |"
        details = "## Apply\n- [Acme → Dev](https://n/1) — remote, senior\n- [Other → Dev](https://n/2) — on-site"
        self.assertEqual(report.drop_repeated(summary, details, "details"),
                         "## Apply\n- [Other → Dev](https://n/2) — on-site")

    def test_only_what_the_summary_already_says_is_dropped(self):
        summary = "## New\n- Acme: iOS, remote\n| Role | Pay |\n|---|---|\n| Beta | 10 |\n"
        details = ("# Run\n## New (2)\n- Acme: iOS, remote\n- Acme: another text\n| Role | Pay |\n|---|---|\n"
                   "| Beta | 10 |\n## Empty\n## Sources\n- all read\n")
        self.assertEqual(report.drop_repeated(summary, details, "details"),
                         "# Run\n\n## New (2) (details)\n- Acme: another text\n\n## Sources\n- all read")


class CountTest(ReportCase):
    def test_phase_two_of_source_check_counts_recorded_leads_too(self):
        self.put("b.json", "{}")
        self.put("results/a.json", "{}")  # its lead file was deleted once recorded
        self.put("results/b.json", "{}")
        flow = flows.FLOWS["source-check"]
        self.assertTrue(flows.phase_text(flow, self.run_dir, 2, str).startswith("⏳ 2/2 sources"))


if __name__ == "__main__":
    unittest.main()
