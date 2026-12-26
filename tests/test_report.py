"""The run report, the same scenarios through the markdown file and through the Notion page."""
import datetime
import fcntl
import io
import json
import os
import re
import threading
import time
import unittest
from unittest import mock

from report_support import REPORTS_ID, FakeNotion, ReportCase, report

from notion_support import live

import config as report_config
import flows
import markdown_store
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
        self.assertFalse(self.field(ref, "summary"))
        self.clock.tick(5)
        self.report.stage(ref, 3)
        self.assertEqual(self.report.store.rows(ref)[1], "✅ done · 15 min")
        os.environ["KINGS_JOB_STATUS"] = "ok"
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.field(ref, "minutes"), 15)

    def test_waiting_needs_you(self):
        ref = self.open("job-apply")
        self.leave(ref, {"summary": "1 sent", "opportunities": "opp-1", "waiting": [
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

        def flaky(*args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                raise RuntimeError("no network")
            real(*args, **kwargs)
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


class Closing:
    """What closes a report, and what must not undo it; run by both stores."""

    def test_wrong_types_in_the_report_file_are_said_and_left_out(self):
        ref = self.open("job-apply")
        self.leave(ref, {"summary": ["a"], "markdown": ["b"], "metrics": [1], "waiting": 3, "file": 1,
                         "opportunities": "opp-1"})
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.report.finish("job-apply", ref)
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(self.field(ref, "opportunities"), ["opp-1"])
        for key in ("summary", "markdown", "metrics", "waiting", "file"):
            self.assertIn(f"'{key}' is not", err.getvalue())

    def test_wrong_types_inside_a_waiting_item(self):
        ref = self.open("job-apply")
        self.leave(ref, {"waiting": [{"title": "Acme", "need": None, "details": ["x"]}, "text"],
                         "opportunities": [1]})
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.report.finish("job-apply", ref)
        self.assertEqual(self.status(ref), "needs you")
        for text in ("need is not", "details is not", "'waiting' is not", "'opportunities' is not"):
            self.assertIn(text, err.getvalue())

    def test_the_status_is_written_when_the_content_fails(self):
        ref = self.open("job-apply")
        with mock.patch.object(self.report.store, "write_body", side_effect=TypeError("bad")), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err, mock.patch("sys.stdout"), \
                mock.patch.object(report, "Report", return_value=self.report):
            self.assertEqual(report.main(["finish", "job-apply", "--ref", ref]), 1)
        self.assertEqual(self.status(ref), "done")
        self.assertIn("report incomplete: bad", err.getvalue())

    def test_the_hourglass_never_outlives_the_run(self):
        ref = self.open("job-apply")
        self.put("roles/a.json", '{"result": "sent"}')
        self.watch(ref)
        self.report.finish("job-apply", ref)
        self.assertEqual(self.field(ref, "summary"), "1 sent · 0 need you · 0 not sent")
        ref = self.open("source-repair")
        self.report.store.set_fields(ref, summary="⏳ old")
        self.report.finish("source-repair", ref)
        self.assertFalse(self.field(ref, "summary"))

    def test_a_tick_never_writes_over_a_closed_report_or_a_phase_left(self):
        for close in ("finish", "paused"):
            ref = self.open("job-apply")
            self.report.stage(ref, 2)
            page = self.report.store.read(ref)
            self.put("roles/a.json", "{}")
            self.report.finish("job-apply", ref, "paused" if close == "paused" else "ok")
            before = self.report.store.rows(ref), self.field(ref, "summary")
            self.report.tick(ref, self.run_dir, page, {})
            self.assertEqual((self.report.store.rows(ref), self.field(ref, "summary")), before, close)
        report.Report().resume("job-apply", ref)
        self.report.tick(ref, self.run_dir, self.report.store.read(ref), {})
        self.assertEqual(self.report.store.rows(ref)[1], "⏳ 0/1 roles")
        page = self.report.store.read(ref)
        self.report.stage(ref, 3)
        self.report.tick(ref, self.run_dir, page, {})
        self.assertEqual(self.report.store.rows(ref)[1], "✅ done")

    def test_watch_returns_at_once_on_every_closed_status(self):
        ref = self.open()
        for status in ("done", "failed", "needs-you", "paused"):
            self.report.store.set_fields(ref, status=status)
            with mock.patch.object(report.time, "sleep", side_effect=AssertionError(status)):
                self.report.watch(ref, self.run_dir)

    def test_a_run_that_writes_nothing_for_six_hours_is_closed_as_failed(self):
        self.clock.now = datetime.datetime.now(datetime.timezone.utc)
        ref = self.open()
        self.report.stage(ref, 2)
        self.put("groups/a.md")

        slept = []

        def sleep(_):
            # The run writes every hour for five hours, then nothing more.
            self.clock.tick(60)
            slept.append(1)
            if len(slept) <= 5:
                os.utime(os.path.join(self.run_dir, "groups", "a.md"), (self.clock.now.timestamp(),) * 2)
            assert len(slept) < 30, "watch never closed the report"
        with mock.patch.object(report.time, "sleep", sleep):
            self.report.watch(ref, self.run_dir)
        self.assertEqual(len(slept), 5 + 7)
        # Ended with the last write, five hours in, not when it was noticed.
        self.assertEqual(self.field(ref, "minutes"), 300)
        self.assertEqual(self.status(ref), "failed")
        self.assertEqual(self.field(ref, "summary"), "Stopped: nothing written in the run folder for 6 h")
        self.report.finish("job-sweep", ref, "ok")
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(report.Report().resume("job-sweep", ref), ref)
        self.assertEqual(self.status(ref), "in progress")

    def test_going_back_resets_the_later_phases(self):
        ref = self.open()
        self.report.stage(ref, 2)
        self.clock.tick(5)
        self.report.stage(ref, 4)
        self.clock.tick(5)
        self.report.stage(ref, 2)
        self.assertEqual(self.report.store.rows(ref)[1:4], ["⏳ in progress", "—", "—"])
        self.assertEqual(sorted(self.report.side(ref, "phases")), ["2", "spent"])
        self.clock.tick(1)
        self.report.stage(ref, 4)
        self.assertEqual(self.report.store.rows(ref)[1], "✅ done · 6 min")
        self.assertEqual(self.report.side(ref, "phases")["spent"]["4"], 300)

    def test_going_back_after_a_pause_keeps_every_measured_minute(self):
        ref = self.open()
        for minutes, number in ((0, 1), (5, 2), (120, 5)):
            self.clock.tick(minutes)
            self.report.stage(ref, number)
        self.clock.tick(10)
        self.report.finish("job-sweep", ref, "paused")
        self.clock.tick(60)
        self.report.resume("job-sweep", ref)
        for minutes, number in ((0, 1), (1, 2), (1, 5)):
            self.clock.tick(minutes)
            self.report.stage(ref, number)
        self.clock.tick(5)
        self.report.finish("job-sweep", ref, "ok")
        rows = self.report.store.rows(ref)
        self.assertEqual([rows[0], rows[1], rows[4]], ["✅ done · 6 min", "✅ done · 121 min", "✅ done · 15 min"])

    def test_a_finish_that_did_not_get_through_is_run_again_by_watch(self):
        self.clock.now = datetime.datetime.now(datetime.timezone.utc)
        ref = self.open("job-apply")
        self.report.stage(ref, 2)
        self.clock.tick(3)
        with mock.patch.object(self.report.store, "read", side_effect=RuntimeError("no network")):
            with self.assertRaises(RuntimeError):
                self.report.finish("job-apply", ref, "ok")
        self.assertEqual(self.report.side(ref, "closed")["status"], "ok")
        marker = os.path.join(self.report.config.state, f"{ref}.closed.json")
        os.utime(marker, (self.clock.now.timestamp(),) * 2)
        waited = []

        def sleep(_):
            # The first finish may still be at work: nothing happens until it has had its time.
            waited.append(self.status(ref))
            self.clock.tick(1)
            assert len(waited) < 30
        with mock.patch.object(report.time, "sleep", sleep):
            self.report.watch(ref, self.run_dir)
        self.assertEqual(waited[:3], ["in progress"] * 3)
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(self.field(ref, "minutes"), 3)

    def test_watch_gives_up_on_a_finish_that_never_gets_through(self):
        ref = self.open("job-apply")
        self.report.save_side(ref, "closed", {"status": "ok", "summary": "", "ended": self.clock.now.isoformat()})
        with mock.patch.object(report.os.path, "getmtime", return_value=0), \
                mock.patch.object(report.time, "sleep"), \
                mock.patch.object(self.report, "finish", side_effect=RuntimeError("refused")) as finish:
            self.report.watch(ref, self.run_dir)
        self.assertEqual(finish.call_count, report.RETRIES)

    def test_resume_clears_what_the_end_had_written(self):
        ref = self.open("job-apply")
        self.leave(ref, {"markdown": "old body", "waiting": [{"title": "Old item", "need": "x"}]})
        self.report.finish("job-apply", ref)
        self.report.resume("job-apply", ref)
        for text in ("old body", "Old item"):
            self.assertNotIn(text, self.body(ref))
        self.assertFalse(self.field(ref, "ended"))
        self.assertFalse(self.field(ref, "minutes"))

    def test_the_live_summary_is_written_even_when_the_phase_has_moved(self):
        ref = self.open("job-apply")
        self.report.stage(ref, 2)
        page = self.report.store.read(ref)
        self.put("roles/a.json", '{"result": "sent"}')
        self.report.stage(ref, 3)
        self.report.tick(ref, self.run_dir, page, {})
        self.assertIn("1 sent", self.field(ref, "summary"))

    def test_misses_only_count_in_a_row(self):
        ref = self.open()
        read, answers = self.report.store.read, ([False] * 29 + [True]) * 2 + [False] * 30

        def flaky(r):
            if not answers.pop(0):
                raise RuntimeError("no network")
            return read(r)
        with mock.patch.object(report.time, "sleep"), mock.patch.object(self.report.store, "read", flaky), \
                mock.patch("sys.stderr"):
            self.report.watch(ref, self.run_dir)
        self.assertEqual(answers, [])

    def test_a_run_without_a_report_file_ends_with_the_log(self):
        ref = self.open()
        log = os.path.join(self.tmp, "job.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write("== start\nlast words\n")
        os.environ["KINGS_JOB_LOG"] = log
        self.report.finish("job-sweep", ref)
        self.assertIn("last words", self.body(ref))
        self.assertNotIn("== start", self.body(ref))
        self.assertIn("No report file", self.field(ref, "summary"))

    def test_a_failed_run_shows_the_end_of_the_log_and_nothing_waits(self):
        ref = self.open("job-apply")
        log = os.path.join(self.tmp, "job.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write("it broke\n")
        os.environ["KINGS_JOB_LOG"] = log
        self.leave(ref, {"summary": "s", "waiting": [{"title": "Acme", "need": "approve"}]})
        self.report.finish("job-apply", ref, "failed")
        self.assertEqual(self.status(ref), "failed")
        self.assertIn("it broke", self.body(ref))
        self.assertNotIn("Waiting for you", self.body(ref))

    def test_the_sweep_ends_with_the_table_of_fronts(self):
        ref = self.open()
        self.put("scripts/run-progress.json", json.dumps({"read": 1, "total": 1, "minutes": 3, "fronts": [
            {"name": "Workday wd5", "read": 1, "total": 1, "failed": 0, "minutes": 2}]}))
        self.watch(ref)
        self.report.finish("job-sweep", ref)
        self.assertIn("Workday wd5", self.body(ref).split("Sources read")[1])

    def test_the_old_names_of_the_report_keys_are_not_read(self):
        ref = self.open("job-apply")
        self.leave(ref, {"resumo": "old", "vagas": ["x"], "markdown": "m"})
        self.report.finish("job-apply", ref)
        self.assertFalse(self.field(ref, "summary"))
        self.assertFalse(self.field(ref, "opportunities"))


class MarkdownTest(Scenarios, Closing, ReportCase):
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

    def test_a_state_that_cannot_be_rendered_is_not_kept(self):
        ref = self.open()
        with self.assertRaises(AttributeError):
            self.report.store.set_fields(ref, metrics=[1])
        self.assertNotIn("metrics", self.state(ref))

    def test_a_change_waits_for_the_lock(self):
        ref = self.open()
        with open(os.path.join(self.report.config.state, f"{ref}.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            writer = threading.Thread(target=self.report.store.set_row, args=(ref, 1, "x"), daemon=True)
            writer.start()
            writer.join(0.2)
            self.assertEqual(self.report.store.rows(ref)[0], "—")
        writer.join(5)
        self.assertEqual(self.report.store.rows(ref)[0], "x")

    def test_without_fcntl_the_report_is_still_written(self):
        with mock.patch.object(markdown_store, "fcntl", None):
            ref = self.open()
            self.report.store.set_row(ref, 1, "x")
        self.assertEqual(self.report.store.rows(ref)[0], "x")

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


class NotionTest(Scenarios, Closing, ReportCase):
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

    def test_columns_the_database_lacks_are_not_sent(self):
        for name in ("Cost (USD)", "Summary"):
            del self.fake.types[name]
        ref = self.open()
        self.leave(ref, {"summary": "s"})
        self.report.finish("job-sweep", ref)
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(self.value(ref, "Duration (min)"), 0)

    def test_a_refused_field_costs_only_itself(self):
        ref = self.open("job-apply")
        self.leave(ref, {"summary": "s", "opportunities": ["not an id"]})

        def refuse(path, method="GET", body=None):
            if method == "PATCH" and "/pages/" in path and "Opportunities" in body["properties"]:
                raise RuntimeError("validation_error")
            return self.fake(path, method, body)
        with mock.patch.object(notion_store, "api", refuse), mock.patch("sys.stderr", new_callable=io.StringIO) as err, \
                mock.patch("sys.stdout"):
            self.assertEqual(report.main(["finish", "job-apply", "--ref", ref]), 1)
        self.assertEqual(self.status(ref), "done")
        self.assertEqual(self.field(ref, "summary"), "s")
        self.assertIn("Opportunities: validation_error", err.getvalue())

    def test_a_waiting_item_notion_would_refuse(self):
        ref = self.open("job-apply")
        self.leave(ref, {"waiting": [{"title": "A", "url": "tab open", "need": "x" * 4100}]})
        self.report.finish("job-apply", ref)
        todo = next(b for b in self.fake.children[ref] if b["type"] == "to_do")["to_do"]["rich_text"]
        self.assertIsNone(todo[0]["text"]["link"])
        self.assertTrue(all(len(t["text"]["content"]) <= 2000 for t in todo))
        self.assertEqual(len("".join(t["text"]["content"] for t in todo)), 1 + 2 + 4100)

    def test_a_database_without_a_column_still_opens_a_report(self):
        del self.fake.types["Phases"]
        self.assertTrue(self.open())
        del self.fake.types["Job"]
        with self.assertRaisesRegex(RuntimeError, "no property Job"):
            self.report.start("job-sweep")

    def test_a_long_body_goes_in_parts_and_a_second_finish_replaces_it(self):
        ref = self.open()
        self.leave(ref, {"markdown": "\n".join(f"- item {i}" for i in range(250))})

        def items():
            return [b for b in self.fake.children[ref] if b["type"] == "bulleted_list_item"]
        self.report.finish("job-sweep", ref)
        self.assertEqual(len(items()), 250)
        self.report.finish("job-sweep", ref)
        self.assertEqual(len(items()), 250)
        self.assertEqual(sum(b["type"] == "table" for b in self.fake.children[ref]), 1)

    def test_a_relation_takes_a_hundred_pages(self):
        ref = self.open("job-apply")
        self.leave(ref, {"opportunities": [f"o{i}" for i in range(150)]})
        self.report.finish("job-apply", ref)
        self.assertEqual(len(self.field(ref, "opportunities")), 100)

    def test_a_property_a_report_cannot_do_without(self):
        self.write_notion({"data_sources": {"reports": REPORTS_ID},
                           "names": {"reports": {"properties": {"job": None}}}})
        with self.assertRaisesRegex(SystemExit, "cannot do without"):
            report.Report()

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

    def test_file_prints_where_the_report_file_goes(self):
        _, ref, _ = self.call("start", "job-apply")
        _, path, _ = self.call("file", "--ref", ref)
        self.assertEqual(path, os.path.join(self.profile, "reports", ".state", ref + ".json"))

    def test_a_notion_json_that_cannot_be_read_never_falls_back_to_markdown(self):
        for text in ("{", "[1]"):
            self.write("notion.json", text)
            code, out, err = self.call("start", "job-sweep")
            self.assertEqual((code, out), (1, ""), text)
            self.assertIn("notion.json", err)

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

    @unittest.skipUnless(hasattr(os.stat(__file__), "st_birthtime"), "needs file birth times")
    def test_the_first_session_of_the_run_counts_each_message_once(self):
        def session(tokens):
            usage = {"message": {"id": "m", "model": "claude-x", "usage": {"input_tokens": tokens}}}
            state = {"type": "cost-state", "modelUsage": {"x": {"inputTokens": tokens}}}
            line = json.dumps(usage) + "\n"
            return line + line + json.dumps(state, separators=(",", ":")) + "\n"
        report.now = self.saved_now
        run = report.Report()
        ref = run.start("job-apply")
        self.session(session(11))
        time.sleep(0.02)
        folder = os.path.join(self.home, ".claude", "projects")
        with open(os.path.join(folder, os.listdir(folder)[0], "later.jsonl"), "w", encoding="utf-8") as f:
            f.write(session(99))
        run.finish("job-apply", ref)
        with open(run.store.location(ref), encoding="utf-8") as f:
            self.assertIn("| Main session | x | 11 | 0 | 0 | 0 | 11 |", f.read())

    def test_a_resumed_run_adds_up_its_parts(self):
        paths = []
        for i, tokens in enumerate((5, 7)):
            paths.append(os.path.join(self.tmp, f"{i}.jsonl"))
            with open(paths[-1], "w", encoding="utf-8") as f:
                f.write(json.dumps({"type": "cost-state", "totalCostUSD": 1, "modelUsage": {
                    "x": {"inputTokens": tokens}}}, separators=(",", ":")) + "\n")
        run = report.Report()
        parts = [{"start": "2026-03-01T09:00:00+00:00"}] * 2
        with mock.patch.object(report, "transcript", side_effect=paths):
            total, cost, text = run.run_tokens("job-apply", parts)
        self.assertEqual((total, cost), (12, 2))
        for line in ("Total of 2 parts: **12**", "### Part 1", "### Part 2"):
            self.assertIn(line, text)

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

    def test_the_sweep_row_adds_the_groups_an_agent_reads(self):
        self.put("scripts/run-progress.json", '{"read": 1, "total": 2}')
        self.put("groups/a.md")
        self.put("groups/b.md")
        self.put("groups/a.done")
        self.assertEqual(flows.phase_text(flows.FLOWS["job-sweep"], self.run_dir, 2, str),
                         "⏳ 1/2 sources-by-script · 1/2 agent-groups")

    def test_only_a_numbered_progress_file_is_not_counted(self):
        for path in ("progress-software.json", "progress-2.json", "results/progress-software.json"):
            self.put(path, "{}")
        self.assertEqual(flows.count(self.run_dir, "union:*.json+results/*.json"), 1)
        self.put("roles/progress-ios.json", '{"result": "sent"}')
        self.assertEqual(flows.count(self.run_dir, "roles/*.json"), 1)

    def test_every_lead_falls_in_one_outcome_and_progress_is_not_a_lead(self):
        leads = [{"verdict": "api", "recorded": True, "wants_script": True}, {"verdict": "api", "script": True},
                 {"verdict": "page-ok", "recorded": True}, {"verdict": "browser-only", "recorded": True},
                 {"verdict": "needs-browser"}, {"verdict": "login", "recorded": True}, {"verdict": "no-listing"},
                 {"verdict": "dead", "recorded": True}, {"verdict": "captcha"}, {"verdict": "api"}]
        for i, lead in enumerate(leads):
            self.put(f"results/{i}.json", json.dumps(lead))
        self.put("progress-2.json", '{"done": 1, "total": 2}')
        self.put("results/progress-3.json", "{}")
        flow = flows.FLOWS["source-check"]
        text = flows.phase_text(flow, self.run_dir, 3, str)
        self.assertEqual(text, "⏳ 5/10 sources · recorded: 2 via-api, 1 via-page · 3 browser-only"
                               " · 3 not-recorded · 1 still-waiting")
        self.assertTrue(flows.phase_text(flow, self.run_dir, 2, str).startswith("⏳ 10/10 sources"))


if __name__ == "__main__":
    unittest.main()
