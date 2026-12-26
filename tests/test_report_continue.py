"""Going on with a run from its report (`continue`), in both stores, and `prune`."""
import io
import json
import os
import re
import sys
import unittest
from unittest import mock

from report_support import REPORTS_ID, FakeNotion, ReportCase

import notion_store
import proceed
import report
from career_profile import schema
from notion_schema import OPTIONS, PROPERTIES

WAITING = [
    {"title": "Acme → iOS", "url": "https://example.com/1", "need": "log in to the site", "role": "",
     "details": "## Draft\n\n- [ ] a box of its own\n- [x] a ticked one\n\nDear team"},
    {"title": "Beta → iOS", "need": "approve", "role": "", "kind": "review"},
    {"title": "Gamma → iOS", "need": "approve the invitation", "role": "", "step": "invite", "person": "Sam",
     "link": "https://example.com/sam"},
]


class Flows:
    """Run by both stores; a subclass plays the user on the page."""

    def role(self, name, **data):
        path = os.path.join(self.run_dir, "roles", f"{name}.json")
        self.put(f"roles/{name}.json", json.dumps(data or {"result": "waiting", "detail": "needs you"}))
        return path

    def finished(self, waiting=None, settings=None, job="job-apply", note="", status="ok"):
        if settings is not None:
            self.write("reports.json", json.dumps(settings))
        self.report = report.Report()
        ref = self.report.start(job)
        if waiting is None:
            waiting = [dict(item, role=self.role(f"{i}-{ref}")) for i, item in enumerate(WAITING)]
        self.items = waiting
        self.report.save_side(ref, "run", self.run_dir)
        self.close(ref, waiting, job, note)
        return ref

    def close(self, ref, waiting, job="job-apply", note=""):
        os.makedirs(self.report.config.state, exist_ok=True)
        with open(self.report.report_path(ref), "w", encoding="utf-8") as f:
            json.dump({"waiting": waiting, "waiting_note": note}, f)
        self.report.finish(job, ref)

    def go(self, ref="", ok=True):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code = report.main(["continue"] + (["--ref", ref] if ref else []))
        self.said = out.getvalue() + err.getvalue()
        self.assertEqual(code, 0 if ok else 1, self.said)
        return self.said

    def read_role(self, index):
        with open(self.items[index]["role"], encoding="utf-8") as f:
            return json.load(f)

    def files(self):
        found = []
        for item in self.items:
            with open(item["role"], "rb") as f:
                found.append(f.read())
        return found

    def waiting(self, ref):
        return self.report.side(ref, "waiting")

    def command(self, code):
        """A resume command that records its arguments and exits with `code`."""
        self.log = os.path.join(self.tmp, "resumed")
        script = (f"import sys,json; open({self.log!r},'a').write(json.dumps(sys.argv[1:])+'\\n'); "
                  f"print('it says no', file=sys.stderr); sys.exit({code})")
        return {"resume": [sys.executable, "-c", script, "{job}", "ref={ref}"]}

    def test_only_the_ticked_items_go_on_with_their_answers(self):
        ref = self.finished()
        self.assertEqual(self.status(ref), "needs you")
        self.tick(ref, 0)
        self.answer(ref, 0, "use this link: https://example.com/me")
        self.answer(ref, 1, "not this one yet")
        self.tick(ref, 2)
        said = self.go(ref)
        self.assertIn(self.run_dir, said)
        self.assertIn(ref, said)
        first = self.read_role(0)
        self.assertNotIn("result", first)
        self.assertEqual(first["previous"], {"result": "waiting", "detail": "needs you"})
        self.assertEqual(first["user_note"], "use this link: https://example.com/me")
        self.assertEqual((first["released"][:10], first["recorded"]), ("2026-03-01", False))
        self.assertEqual(self.read_role(1), {"result": "waiting", "detail": "needs you"})
        third = self.read_role(2)
        self.assertEqual(third["result"], "waiting")
        self.assertEqual(third["released_steps"], [{"step": "invite", "person": "Sam",
                                                    "link": "https://example.com/sam",
                                                    "released": first["released"]}])
        self.assertEqual(self.status(ref), "in progress")
        kept = self.waiting(ref)
        self.assertEqual(kept["run"], self.run_dir)
        self.assertEqual([item.get("released", False) for item in kept["items"]], [True, False, True])
        self.assertEqual(kept["items"][1]["note"], "not this one yet")

    def test_what_was_written_in_an_item_left_unticked_comes_back(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.answer(ref, 1, "not this one yet")
        self.go(ref)
        self.assertNotIn("not this one yet", self.body(ref))  # the resumed report lost the section
        self.close(ref, self.items[1:2])
        self.assertIn("not this one yet", self.body(ref))
        self.tick(ref, 0)
        self.go(ref)
        self.assertEqual(self.read_role(1)["user_note"], "not this one yet")

    def test_a_second_finish_keeps_ticks_and_answers(self):
        ref = self.finished()
        self.tick(ref, 1)
        self.answer(ref, 1, "mind the date")
        self.close(ref, self.items)
        self.go(ref)
        self.assertEqual(self.read_role(1)["user_note"], "mind the date")
        self.assertNotIn("previous", self.read_role(0))

    def test_none_ticked_closes_as_done_and_keeps_the_page(self):
        ref = self.finished()
        self.answer(ref, 0, "later")
        before = self.files()
        self.assertIn("nothing ticked", self.go(ref))
        self.assertEqual((self.status(ref), self.files()), ("done", before))
        self.assertIn("later", self.body(ref))
        self.assertIn("nothing to continue", self.go(ref))

    def test_an_item_the_user_deleted_is_off(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.tick(ref, 1)
        self.delete(ref, 0)
        self.go(ref)
        self.assertNotIn("previous", self.read_role(0))
        self.assertIn("previous", self.read_role(1))
        self.assertNotIn("user_note", self.read_role(1))

    def test_the_details_are_not_read_as_an_answer(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.go(ref)
        self.assertNotIn("user_note", self.read_role(0))

    def test_resume_command(self):
        ref = self.finished(settings=self.command(0))
        self.tick(ref, 0)
        self.assertIn("resumed (1 ticked)", self.go(ref))
        with open(self.log, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.read()), ["job-apply", f"ref={ref}"])
        self.assertEqual(self.status(ref), "in progress")
        self.assertIn("previous", self.read_role(0))
        self.assertIn("nothing to continue", self.go(ref))

    def test_a_busy_or_failed_resume_leaves_everything_as_it_was(self):
        for code, ok, said in ((75, True, "busy"), (3, False, "exit 3): it says no")):
            ref = self.finished(settings=self.command(code))
            self.tick(ref, 0)
            self.tick(ref, 2)
            self.answer(ref, 0, "go")
            before, page = self.files(), self.body(ref)
            self.assertIn(said, self.go(ref, ok))
            self.assertEqual((self.files(), self.status(ref)), (before, "needs you"))
            self.assertEqual(self.body(ref), page)
            self.assertFalse(any(item.get("released") for item in self.waiting(ref)["items"]))
            self.forget(ref)

    def test_a_command_that_cannot_run(self):
        ref = self.finished(settings={"resume": ["/nowhere/at/all"]})
        self.tick(ref, 0)
        before = self.files()
        self.assertIn("not resumed", self.go(ref, False))
        self.assertEqual(self.files(), before)

    def test_a_role_file_that_no_longer_exists(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.tick(ref, 1)
        os.remove(self.items[0]["role"])
        self.assertIn("not released", self.go(ref))
        self.assertIn("previous", self.read_role(1))
        self.assertFalse(os.path.exists(self.items[0]["role"]))

    def test_nothing_that_can_be_released_keeps_it_waiting(self):
        ref = self.finished()
        self.tick(ref, 0)
        os.remove(self.items[0]["role"])
        self.assertIn("nothing could be released", self.go(ref, False))
        self.assertEqual(self.status(ref), "needs you")

    def test_a_missing_or_malformed_waiting_list(self):
        for content in (None, "not json", "[]", '{"items": 3}', '{"items": ["x"]}'):
            ref = self.finished()
            path = os.path.join(self.report.config.state, f"{ref}.waiting.json")
            os.remove(path)
            if content:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            self.assertIn("no waiting list", self.go(ref, False))
            self.assertEqual(self.status(ref), "needs you")
            self.forget(ref)

    def test_a_flow_that_does_not_continue_closes(self):
        ref = self.finished([{"title": "Acme", "need": "approve"}], job="job-sweep")
        for text in ("Your answer:", "Tick what you released"):
            self.assertNotIn(text, self.body(ref))
        self.assertIn("does not continue", self.go(ref))
        self.assertEqual(self.status(ref), "done")

    def test_another_job_as_a_built_in_one(self):
        ref = self.finished(settings={"flows": {"office": {"as": "job-apply"}}}, job="office")
        self.assertEqual(self.report.config.flow("office")["label"], "Job applications")
        self.tick(ref, 1)
        self.go(ref)
        self.assertIn("previous", self.read_role(1))

    def test_a_choice(self):
        settings = {"flows": {"week": {"label": "Week", "continues": "choice"}}}
        options = [{"value": "mon", "title": "Monday", "checked": True}, {"value": "tue", "title": "Tuesday"},
                   {"title": "no value"}]
        for ticks, values in (((1,), ["mon", "tue"]), ((), ["mon"])):
            ref = self.finished(options, settings, "week", note="Which days?")
            self.assertIn("Which days?", self.body(ref))
            for text in ("Your answer:", "Tick your choice", "no value", "wait for you"):
                self.assertNotIn(text, self.body(ref))
            for index in ticks:
                self.tick(ref, index)
            self.go(ref)
            self.assertEqual(self.report.side(ref, "choice")["values"], values)
            self.assertEqual(self.status(ref), "in progress")
            self.forget(ref)

    def test_a_choice_with_none_ticked_still_resumes_and_a_busy_one_leaves_no_file(self):
        settings = dict(self.command(75), flows={"week": {"continues": "choice"}})
        ref = self.finished([{"value": "mon", "title": "Monday"}], settings, "week")
        self.assertIn("Tick your choice", self.body(ref))
        self.go(ref)
        self.assertIsNone(self.report.side(ref, "choice"))
        self.write("reports.json", json.dumps(dict(self.command(0), flows={"week": {"continues": "choice"}})))
        self.go(ref)
        self.assertEqual(self.report.side(ref, "choice")["values"], [])

    def test_the_kind_names_what_waits(self):
        ref = self.finished([{"title": "A", "need": "faça o login", "kind": "login"},
                             {"title": "B", "need": "log in", "kind": "captcha"}])
        self.assertEqual(self.field(ref, "summary"), "2 wait for you: login and captcha")

    def test_markdown_inside_the_need_is_not_an_answer(self):
        ref = self.finished([{"title": "A", "need": "open **the** [site](https://example.com)",
                              "role": self.role("a")}])
        self.tick(ref, 0)
        self.go_all(ref)
        self.assertNotIn("user_note", self.read_role(0))

    def test_a_resume_that_breaks_halfway_is_undone(self):
        ref = self.finished()
        self.tick(ref, 0)
        before = self.files()
        with mock.patch.object(report.Report, "resume", side_effect=RuntimeError("no network")):
            self.set_to_continue(ref)
            self.assertIn("not continued", self.go(ref, False))
        self.assertEqual(self.files(), before)
        self.assertFalse(any(item.get("released") for item in self.waiting(ref)["items"]))
        self.go(ref)
        self.assertIn("previous", self.read_role(0))

    def test_a_released_role_keeps_how_it_first_ended(self):
        role = self.role("a")
        ref = self.finished([{"title": "A", "need": "x", "role": role}, {"title": "B", "need": "y", "role": role}])
        self.tick(ref, 0)
        self.tick(ref, 1)
        self.go_all(ref)
        self.assertEqual(self.read_role(0)["previous"], {"result": "waiting", "detail": "needs you"})

    def test_a_note_of_an_earlier_release_does_not_stay(self):
        ref = self.finished([{"title": "A", "need": "x",
                              "role": self.role("a", result="waiting", user_note="an old one")}])
        self.tick(ref, 0)
        self.go_all(ref)
        self.assertNotIn("user_note", self.read_role(0))

    def test_an_answer_already_acted_on_is_not_written_again(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.answer(ref, 0, "consumed once")
        self.go_all(ref)
        self.close(ref, self.items)
        self.assertNotIn("consumed once", self.body(ref))

    def test_a_resume_from_elsewhere_keeps_what_was_written(self):
        ref = self.finished()
        self.answer(ref, 1, "written before")
        self.report.resume("job-apply", ref)
        self.close(ref, self.items)
        self.assertIn("written before", self.body(ref))

    def rewrite(self, path, **fields):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(data, **fields), f)

    def resumed(self):
        with open(self.log, encoding="utf-8") as f:
            return len(f.read().splitlines())

    def untick(self, ref, index):
        self.tick(ref, index, False)

    def test_a_role_that_is_not_waiting_is_never_put_back(self):
        sent = {"result": "sent", "detail": "ok", "recorded": True}
        for data, moved in ((sent, False), ({"result": "skipped"}, False), ({}, False),
                            ({"result": "blocked"}, True), ({"previous": {"result": "waiting"}}, True)):
            role = self.role("a", **(data or {"note": 1}))
            ref = self.finished([{"title": "Acme", "need": "verify the e-mail", "role": role}])
            before = self.files()
            self.tick(ref, 0)
            self.go_all(ref)
            self.assertEqual(self.files() != before, moved, data)
            self.assertTrue(self.waiting(ref)["items"][0]["released"])
            if not moved:
                self.assertIn("released 1", self.said)
            self.forget(ref)

    def test_a_resumed_run_does_not_list_the_first_report_again(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.go_all(ref)
        self.report.finish("job-apply", ref)  # no report file: what was not released still waits
        self.assertEqual(self.status(ref), "needs you")
        self.assertEqual([i["title"] for i in self.waiting(ref)["items"]], ["Beta → iOS", "Gamma → iOS"])
        self.assertNotIn("Acme → iOS", self.body(ref))

    def test_a_role_written_by_the_run_is_not_restored(self):
        role = self.role("a")
        script = f"open({role!r}, 'w').write('{{\"result\": \"sent\"}}'); raise SystemExit(1)"
        ref = self.finished([{"title": "Acme", "need": "log in", "role": role}],
                            settings={"resume": [sys.executable, "-c", script]})
        self.tick(ref, 0)
        self.set_to_continue(ref)
        self.assertIn("written since", self.go(ref, False))
        self.assertEqual(self.read_role(0), {"result": "sent"})

    def test_a_command_that_fails_after_the_run_started_undoes_nothing(self):
        ref = self.finished(settings=self.command(0))
        self.tick(ref, 0)

        def started(command, job, ref):
            report.Report().resume(job, ref)
            return 1, "timed out"
        with mock.patch.object(proceed, "run_command", started):
            self.assertIn("after the run started", self.go(ref, False))
        self.assertIn("previous", self.read_role(0))
        self.assertEqual(self.status(ref), "in progress")

    def test_a_status_written_by_someone_else_is_not_put_back(self):
        ref = self.finished(settings=self.command(0))
        self.tick(ref, 0)

        def closed_meanwhile(*args):
            report.Report().store.set_fields(ref, status="done")
            return 1, "no"
        with mock.patch.object(proceed, "run_command", closed_meanwhile):
            self.go(ref, False)
        self.assertEqual(self.status(ref), "done")

    def test_a_command_that_takes_too_long(self):
        ref = self.finished(settings={"resume": [sys.executable, "-c", "import time; time.sleep(8)"]})
        self.tick(ref, 0)
        before = self.files()
        with mock.patch.object(proceed, "TIMEOUT", 0.3):
            self.assertIn("not resumed", self.go(ref, False))
        self.assertEqual((self.files(), self.status(ref)), (before, "needs you"))

    def test_a_second_call_while_one_is_resuming(self):
        ref = self.finished(settings=self.command(0))
        self.tick(ref, 2)
        self.set_to_continue(ref)
        real, calls, seen = proceed.run_command, [], []

        def meanwhile(*args):
            calls.append(1)
            seen.append(self.status(ref))  # taken before the command runs
            if len(calls) == 1:
                seen.append(proceed.go_on(report.Report(), ref, "later"))
                with mock.patch.object(proceed, "fcntl", None):
                    seen.append(proceed.go_on(report.Report(), ref, "later"))
            return real(*args)
        with mock.patch.object(proceed, "run_command", meanwhile):
            self.go(ref)
        self.assertEqual((seen[0], seen[1][0]), ("in progress", True))
        self.assertIn("busy", seen[1][1])
        self.assertIn("nothing to continue", seen[2][1])  # without a lock the status still holds it back
        self.assertEqual((self.resumed(), len(self.read_role(2)["released_steps"])), (1, 1))

    def test_a_released_item_is_not_released_again(self):
        ref = self.finished(settings=self.command(0))
        self.tick(ref, 2)
        self.go_all(ref)
        self.report.store.set_fields(ref, status="needs-you")
        self.set_to_continue(ref)
        self.assertIn("already released", self.go(ref, False))
        self.assertEqual((self.resumed(), len(self.read_role(2)["released_steps"])), (1, 1))

    def test_a_run_that_ended_before_the_command_returned_keeps_its_status(self):
        for code in (0, 75):
            ref = self.finished(settings=self.command(0))
            self.tick(ref, 0)

            def fast(command, job, ref):
                report.Report().resume(job, ref)
                self.close(ref, self.items[1:2])
                return code, ""
            with mock.patch.object(proceed, "run_command", fast):
                self.go(ref, code == 0)
            self.assertEqual(self.status(ref), "needs you")
            self.forget(ref)

    def test_the_report_file_cannot_tick_or_answer(self):
        ref = self.finished([{"title": "Acme", "need": "approve", "role": self.role("a"), "checked": True,
                              "answer": "yes, send it", "note": "yes", "released": True}])
        self.assertNotIn("yes, send it", self.body(ref))
        self.go_all(ref)
        self.assertEqual(self.read_role(0), {"result": "waiting", "detail": "needs you"})
        self.assertEqual(self.status(ref), "done")

    def test_a_tick_stays_only_on_the_same_text(self):
        role = self.role("a")
        item = {"title": "A", "need": "approve the text", "role": role, "details": "text one"}
        for change in ({"details": "text two"}, {"need": "approve another"}):
            ref = self.finished([item])
            self.tick(ref, 0)
            self.answer(ref, 0, "mind it")
            self.close(ref, [dict(item, **change)])
            self.go_all(ref)
            self.assertEqual(self.status(ref), "done", change)
            self.assertIn("mind it", self.body(ref))
            self.forget(ref)

    def test_an_unticked_choice_stays_unticked(self):
        options = [{"value": "a", "title": "A", "checked": True}, {"value": "b", "title": "B"}]
        ref = self.finished(options, {"flows": {"week": {"continues": "choice"}}}, "week")
        self.untick(ref, 0)
        self.tick(ref, 1)
        self.close(ref, options, "week")
        self.go_all(ref)
        self.assertEqual(self.report.side(ref, "choice")["values"], ["b"])

    def test_with_no_item_left_on_the_page_it_keeps_waiting(self):
        settings = {"flows": {"week": {"continues": "choice"}}}
        for job, waiting in (("job-apply", None), ("week", [{"value": "a", "title": "A"}])):
            ref = self.finished(waiting, settings, job)
            self.wipe(ref)
            self.set_to_continue(ref)
            self.assertIn("none of its items is on the page", self.go(ref, False))
            self.assertEqual(self.status(ref), "needs you")
            self.assertIsNone(self.report.side(ref, "choice"))
            self.forget(ref)

    def test_a_resumed_run_without_a_report_file_keeps_ticks_and_answers(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.answer(ref, 1, "not yet")
        self.go_all(ref)
        self.report.finish("job-apply", ref)
        self.tick(ref, 0)
        self.go_all(ref)
        self.assertEqual(self.read_role(1)["user_note"], "not yet")
        self.report.finish("job-apply", ref)
        self.report.finish("job-apply", ref)  # again: nothing released is left to tell by
        self.assertEqual([i["title"] for i in self.waiting(ref)["items"]], ["Gamma → iOS"])

    def test_a_step_already_sent_is_not_released_again(self):
        entry = {"step": "invite", "person": "Sam", "link": "https://example.com/sam"}
        for more, again in ((dict(entry, result="sent"), False), (dict(entry, result="failed"), True),
                            (dict(entry, person="Kim", result="sent"), True)):
            role = self.role("a", result="sent", released_steps=[more])
            ref = self.finished([dict(entry, title="A", need="approve", role=role)])
            before = self.files()
            self.tick(ref, 0)
            self.go_all(ref)
            self.assertEqual(self.files() != before, again, more)
            self.forget(ref)

    def test_a_paused_run_keeps_its_report_file(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.go_all(ref)
        self.leave_report(ref, {"summary": "half way"})
        os.environ["KINGS_JOB_STATUS"] = "paused"
        self.report.finish("job-apply", ref)
        os.environ.pop("KINGS_JOB_STATUS")
        self.report.resume("job-apply", ref)
        self.assertTrue(os.path.exists(self.report.report_path(ref)))

    def test_a_run_never_released_keeps_its_report_file(self):
        ref = self.report_of_a_plain_run()
        self.leave_report(ref, {"summary": "half way"})
        self.report.resume("job-apply", ref)
        self.assertTrue(os.path.exists(self.report.report_path(ref)))

    def report_of_a_plain_run(self):
        self.report = report.Report()
        return self.report.start("job-apply")

    def leave_report(self, ref, data):
        os.makedirs(self.report.config.state, exist_ok=True)
        with open(self.report.report_path(ref), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_a_status_that_cannot_be_put_back_is_said(self):
        for failures, stuck in ((2, False), (99, True)):
            ref = self.finished(settings=self.command(3))
            self.tick(ref, 0)
            self.set_to_continue(ref)
            real, left = self.report.store.__class__.set_fields, [failures]

            def flaky(store, ref, **fields):
                if fields.get("status") == "needs-you" or fields.get("status") == "continue":
                    if left[0]:
                        left[0] -= 1
                        raise RuntimeError("Notion is down")
                return real(store, ref, **fields)
            with mock.patch.object(self.report.store.__class__, "set_fields", flaky), \
                    mock.patch.object(proceed.time, "sleep"):
                said = self.go(ref, False)
            self.assertEqual("set it to Continue again" in said, stuck, said)
            self.assertEqual(self.status(ref) == "in progress", stuck)
            self.forget(ref)

    def test_two_reports_waiting(self):
        first = self.finished()
        items = self.items
        self.clock.tick(1)
        second = self.finished()
        self.tick(second, 0)
        self.items, later = items, self.items
        self.tick(first, 1)
        self.go_all(first, second)
        self.assertIn("previous", self.read_role(1))
        self.items = later
        self.assertIn("previous", self.read_role(0))
        self.assertEqual((self.status(first), self.status(second)), ("in progress", "in progress"))


class MarkdownContinueTest(Flows, ReportCase):
    def set_to_continue(self, ref):
        pass  # asked for in a conversation

    def status(self, ref):
        return self.report.t(self.report.store.read(ref)["status"])

    def field(self, ref, name):
        return self.report.store._load(ref).get(name)

    def body(self, ref):
        with open(self.report.store.location(ref), encoding="utf-8") as f:
            return f.read()

    def forget(self, ref):
        self.clock.tick(1)

    def _edit(self, ref, index, change):
        """`change(lines, at)` on the file, `at` being the line of the item."""
        lines = self.body(ref).split("\n")
        mark = self.waiting(ref)["items"][index]["mark"]
        at = next(i for i, line in enumerate(lines) if mark in line)
        change(lines, at)
        with open(self.report.store.location(ref), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def tick(self, ref, index, on=True):
        def change(lines, at):
            lines[at] = lines[at].replace("- [ ]", "- [x]") if on else lines[at].replace("- [x]", "- [ ]")
        self._edit(ref, index, change)

    def answer(self, ref, index, text):
        def change(lines, at):
            line = next(i for i in range(at, len(lines)) if lines[i].strip().startswith("Your answer:"))
            lines[line] += " " + text
        self._edit(ref, index, change)

    def delete(self, ref, index):
        def change(lines, at):
            end = next(i for i in range(at + 1, len(lines)) if "<!--" in lines[i])
            del lines[at:end]
        self._edit(ref, index, change)

    def wipe(self, ref):
        page = re.sub(r" ?<!--.*?-->", "", self.body(ref))
        with open(self.report.store.location(ref), "w", encoding="utf-8") as f:
            f.write(page)

    def go_all(self, *refs):
        with mock.patch.dict(os.environ, KINGS_JOB_REF=refs[0]):  # the caller's own report, never taken
            self.assertIn("pass --ref", self.go(ok=False))
        for ref in refs:
            self.go(ref)

    def under_the_answer(self, ref, index, *more):
        def change(lines, at):
            line = next(i for i in range(at, len(lines)) if lines[i].strip().startswith("Your answer:"))
            lines[line + 1:line + 1] = more
        self._edit(ref, index, change)

    def test_a_heading_in_an_answer_cuts_nothing(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.tick(ref, 1)
        self.under_the_answer(ref, 0, "## My reasons", "because X")
        self.report.store.set_fields(ref, minutes=1)
        for text in ("because X", "Beta → iOS"):
            self.assertIn(text, self.body(ref))
        self.go(ref)
        self.assertEqual(self.read_role(0)["user_note"], "## My reasons\nbecause X")
        self.assertIn("previous", self.read_role(1))

    def test_an_item_without_its_first_line_gives_nothing_to_the_one_above(self):
        for details in ("Dear team", ""):
            items = [{"title": t, "need": "approve", "role": self.role(t), "details": details} for t in ("A", "B")]
            ref = self.finished(items)
            self.tick(ref, 0)
            self.answer(ref, 1, "words for the other company")

            def first_line_only(lines, at):
                del lines[at]
            self._edit(ref, 1, first_line_only)
            self.assertIn("'A' holds more than one", self.go(ref, False))
            self.assertEqual(self.status(ref), "needs you")
            self.assertNotIn("previous", self.read_role(0))
            self.forget(ref)

    def test_the_details_of_an_item_that_lost_its_first_and_answer_lines_are_not_the_previous_ones_note(self):
        ref = self.finished([{"title": "A", "need": "x", "role": self.role("a")},
                             {"title": "B", "need": "x", "role": self.role("b"), "details": "Dear B, hello"}])
        self.tick(ref, 0)

        def all_but_the_details(lines, at):
            del lines[at]
            del lines[next(i for i in range(at, len(lines)) if "Your answer:" in lines[i])]
        self._edit(ref, 1, all_but_the_details)
        self.assertIn("Dear B, hello", self.body(ref))
        self.go(ref, False)
        self.assertEqual(self.status(ref), "needs you")
        self.assertNotIn("previous", self.read_role(0))

    def test_what_was_read_before_the_lines_got_mixed_is_kept(self):
        ref = self.finished(settings=self.command(75))
        self.tick(ref, 0)
        self.answer(ref, 0, "my own words")
        self.go(ref)

        def first_line_only(lines, at):
            del lines[at]
        self._edit(ref, 1, first_line_only)
        self.go(ref, False)
        self.close(ref, self.items)
        self.assertIn("Your answer: my own words", self.body(ref))

    def test_details_with_the_answer_label_are_not_taken_for_another_item(self):
        ref = self.finished([{"title": "A", "need": "x", "role": self.role("a"), "details": "Your answer: old"}])
        self.tick(ref, 0)
        self.go(ref)
        self.assertIn("previous", self.read_role(0))

    def test_without_the_end_mark_a_heading_ends_the_section(self):
        ref = self.finished()
        page = self.body(ref).replace("<!-- /waiting -->", "")
        with open(self.report.store.location(ref), "w", encoding="utf-8") as f:
            f.write(page)
        self.tick(ref, 2)
        self.report.store.set_fields(ref, minutes=1)
        self.assertEqual(self.body(ref).count("## Status"), 1)
        self.go(ref)
        self.assertNotIn("user_note", self.read_role(2)["released_steps"][0])

    def test_an_answer_equal_to_a_line_of_the_details(self):
        ref = self.finished([{"title": "A", "need": "choose", "role": self.role("a"), "details": "- yes\n- no"},
                             {"title": "B", "need": "x", "role": self.role("b"), "details": "maybe"}])
        self.tick(ref, 0)
        self.under_the_answer(ref, 0, "  - yes", "  maybe")
        self.go(ref)
        self.assertEqual(self.read_role(0)["user_note"], "- yes\nmaybe")

    def test_the_marks_do_not_show_and_the_section_reads_as_meant(self):
        ref = self.finished()
        page = self.body(ref)
        for text in ("Then ask to continue this run.", "- [ ] **[Acme → iOS](https://example.com/1)**: log in",
                     "  - [ ] a box of its own", "  Your answer:", "## Waiting for you"):
            self.assertIn(text, page)
        self.assertEqual(page.count("<!-- item:"), 3)

    def test_later_renders_keep_what_was_written_anywhere_in_the_section(self):
        ref = self.finished()

        def change(lines, at):
            lines[at:at] = ["a remark above the item"]
        self._edit(ref, 0, change)
        self.tick(ref, 0)
        self.answer(ref, 0, "yes")
        self.report.store.set_row(ref, 1, "x")
        self.report.store.set_fields(ref, summary="other")
        for text in ("a remark above the item", "- [x] **[Acme", "Your answer: yes", "other"):
            self.assertIn(text, self.body(ref))
        self.assertEqual(self.body(ref).count("<!-- waiting -->"), 1)

    def test_an_answer_written_outside_the_answer_line(self):
        ref = self.finished()
        self.tick(ref, 1)

        def change(lines, at):
            lines[at] += " on the item line"
            end = next(i for i in range(at + 1, len(lines)) if "<!--" in lines[i])
            lines[end:end] = ["", "and after it, not indented"]
        self._edit(ref, 1, change)
        self.go(ref)
        self.assertEqual(self.read_role(1)["user_note"], "on the item line\nand after it, not indented")


class NotionContinueTest(Flows, ReportCase):
    def setUp(self):
        super().setUp()
        self.write_notion({"data_sources": {"reports": REPORTS_ID}})
        self.fake = FakeNotion()
        patcher = mock.patch.object(notion_store, "api", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def status(self, ref):
        return self.fake.pages[ref]["Status"]["status"]["name"].lower()

    def field(self, ref, key):
        return self.report.store.names.get(self.fake.pages[ref], key)

    def body(self, ref):
        return json.dumps([self.fake.children.get(ref, []),
                           [self.fake.children.get(b["id"], []) for b in self.fake.children.get(ref, [])]],
                          ensure_ascii=False)

    def forget(self, ref):
        self.report.store.set_fields(ref, status="done")

    def todo(self, ref, index):
        return [b for b in self.fake.children[ref] if b["type"] == "to_do"][index]

    def tick(self, ref, index, on=True):
        self.todo(ref, index)["to_do"]["checked"] = on

    def wipe(self, ref):
        for block in self.fake.children[ref]:
            if block["type"] == "to_do":
                block["in_trash"] = True

    def answer(self, ref, index, text):
        last = self.fake.children[self.todo(ref, index)["id"]][-1]
        last["paragraph"]["rich_text"].append({"type": "text", "text": {"content": " " + text}})

    def delete(self, ref, index):
        self.todo(ref, index)["archived"] = True

    def set_to_continue(self, ref):
        self.fake.pages[ref]["Status"] = {"type": "status", "status": {"name": "Continue"}}

    def go_all(self, *refs):
        for ref in refs:
            self.set_to_continue(ref)
        self.go()

    def test_the_section_is_at_the_top_with_the_answer_line_last(self):
        ref = self.finished()
        kinds = [b["type"] for b in self.fake.children[ref]]
        self.assertEqual(kinds[kinds.index("to_do") - 2:][:5], ["heading_2", "paragraph", "to_do", "to_do", "to_do"])
        self.assertIn("status to Continue", self.body(ref))
        inside = self.fake.children[self.todo(ref, 0)["id"]]
        self.assertEqual(inside[-1]["paragraph"]["rich_text"][0]["text"]["content"], "Your answer:")

    def test_every_page_set_to_continue_oldest_first(self):
        refs = []
        for _ in range(3):
            refs.append(self.finished())
            self.tick(refs[-1], 0)
            self.clock.tick(1)
        for ref in reversed(refs):
            self.set_to_continue(ref)
        said = self.go()
        self.assertEqual([said.index(f"{ref}:") for ref in refs], sorted(said.index(f"{ref}:") for ref in refs))
        self.assertEqual([self.status(ref) for ref in refs], ["in progress"] * 3)

    def test_no_network_is_not_a_deleted_item(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.set_to_continue(ref)

        def offline(path, method="GET", body=None):
            if path.startswith("/v1/blocks/") and method == "GET":
                raise RuntimeError("no network")
            return self.fake(path, method, body)
        with mock.patch.object(notion_store, "api", offline):
            self.assertIn("not continued", self.go(ok=False))
        self.assertEqual(self.status(ref), "continue")

    def test_an_edit_inside_an_item_is_the_users_word(self):
        ref = self.finished([{"title": "A", "need": "approve", "role": self.role("a"),
                              "details": "Proposed: 5 years\n\nsame\n\nsame"}])
        self.tick(ref, 0)
        inside = self.fake.children[self.todo(ref, 0)["id"]]
        inside[0]["paragraph"]["rich_text"][0]["text"]["content"] = "Proposed: 3 years"
        self.fake._add(self.todo(ref, 0)["id"], [{"type": "paragraph", "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": "same"}}]}}])
        self.go_all(ref)
        self.assertEqual(self.read_role(0)["user_note"], "Proposed: 3 years\nsame")

    def test_no_read_of_an_item_is_needed_to_keep_its_place(self):
        ref = self.finished()
        real = self.fake

        deleted = []

        def no_reads(path, method="GET", body=None):
            if method == "DELETE":
                deleted.append(path)  # from here on the old blocks are gone
            if deleted and method == "GET" and "children?" in path and "/blocks/" + ref not in path:
                raise RuntimeError("gave up after retries")
            return real(path, method, body)
        with mock.patch.object(notion_store, "api", no_reads):
            self.close(ref, self.items)
        self.tick(ref, 0)
        self.go_all(ref)
        self.assertIn("previous", self.read_role(0))
        self.assertNotIn("user_note", self.read_role(0))

    def test_spaces_notion_normalises_are_no_note(self):
        ref = self.finished([{"title": "A", "need": "approve  the\u00a0text", "role": self.role("a"),
                              "details": "Dear  team,\u00a0hello"}])
        self.tick(ref, 0)
        line = self.todo(ref, 0)["to_do"]["rich_text"]
        line[-1]["text"]["content"] = ": approve the text"
        inside = self.fake.children[self.todo(ref, 0)["id"]]
        inside[0]["paragraph"]["rich_text"][0]["text"]["content"] = "Dear team, hello "
        inside[-1]["paragraph"]["rich_text"][0]["text"]["content"] = "Your\u00a0answer:"
        self.go_all(ref)
        self.assertNotIn("user_note", self.read_role(0))

    def test_a_carried_answer_keeps_its_link(self):
        ref = self.finished()
        self.answer(ref, 1, "see [me](https://example.com/me)")
        self.close(ref, self.items)
        self.tick(ref, 1)
        self.go_all(ref)
        self.assertEqual(self.read_role(1)["user_note"], "see [me](https://example.com/me)")

    def test_a_database_without_the_continue_option(self):
        ref = self.finished()

        def options(path, method="GET", body=None):
            answer = self.fake(path, method, body)
            if path.startswith("/v1/data_sources/") and method == "GET":
                answer["properties"]["Status"]["status"] = {"options": [{"name": "Needs you"}, {"name": "Done"}]}
            return answer
        with mock.patch.object(notion_store, "api", options):
            self.assertIn("no 'Continue' option in 'Status'", self.go(ok=False))
        self.assertEqual(self.status(ref), "needs you")
        live = {"properties": {name: {"type": kind, kind: {"options": [
            {"name": option} for key, option in OPTIONS["reports"]["status"].items() if key != "continue"]}}
            for name, kind in PROPERTIES["reports"].values()}}
        self.assertEqual([p for p in schema("reports").problems(live) if "Continue" in p], [])

    def test_an_item_gone_for_good_and_one_added_inside(self):
        ref = self.finished()
        self.tick(ref, 0)
        self.tick(ref, 1)
        inside = self.todo(ref, 1)
        self.fake._add(inside["id"], [{"type": "paragraph",
                                       "paragraph": {"rich_text": [{"type": "text", "text": {"content": "more"}}]}}])
        self.fake(f"/v1/blocks/{self.todo(ref, 0)['id']}", "DELETE")
        self.go(ref)
        self.assertNotIn("previous", self.read_role(0))
        self.assertEqual(self.read_role(1)["user_note"], "more")


class PruneTest(ReportCase):
    def setUp(self):
        super().setUp()
        self.write_notion({"data_sources": {"reports": REPORTS_ID}})
        self.fake = FakeNotion()
        patcher = mock.patch.object(notion_store, "api", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.write("reports.json", json.dumps({"prune": {"job-sweep": ["sweeps/*.md", "../out/*.md", "link/*.md",
                                                                       "sweeps/*.triage.json"]}}))

    def keep(self, *names):
        for name in names:
            path = os.path.join(self.profile, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()

    def done(self, day, pages=1, job="job-sweep"):
        for _ in range(pages):
            self.clock.now = self.clock.now.replace(month=2, day=day)
            runner = report.Report()
            ref = runner.start(job)
            runner.store.set_fields(ref, status="done")

    def run_prune(self, *args):
        self.clock.now = self.clock.now.replace(month=3, day=1)
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(report.main(["prune", *args]), 0)
        return out.getvalue().splitlines()

    def test_only_days_with_a_done_page_for_every_file(self):
        self.profile = os.path.realpath(os.path.dirname(report.report_config.load().folder))
        outside = os.path.join(os.path.dirname(self.profile), "out")
        os.makedirs(outside, exist_ok=True)
        open(os.path.join(outside, "2026-02-10.md"), "w").close()
        os.symlink(outside, os.path.join(self.profile, "link"))
        self.keep("sweeps/2026-02-10.md", "sweeps/2026-02-10.triage.json", "sweeps/2026-02-11-a.md",
                  "sweeps/2026-02-11-b.md", "sweeps/2026-02-12.md", "sweeps/2026-02-28.md", "sweeps/notes.md",
                  "sweeps/2026-03-01.md")
        self.done(10)
        self.done(11)  # two files, one page
        self.done(12, job="job-apply")
        self.done(28)
        dry = self.run_prune("--dry-run")
        self.assertEqual(dry, ["would delete sweeps/2026-02-10.md", "would delete sweeps/2026-02-10.triage.json"])
        self.assertTrue(os.path.exists(os.path.join(self.profile, "sweeps/2026-02-10.md")))
        self.assertEqual(self.run_prune(), [line.replace("would delete", "deleted") for line in dry])
        self.assertEqual(sorted(os.listdir(os.path.join(self.profile, "sweeps"))),
                         ["2026-02-11-a.md", "2026-02-11-b.md", "2026-02-12.md", "2026-02-28.md", "2026-03-01.md",
                          "notes.md"])
        self.assertTrue(os.path.exists(os.path.join(outside, "2026-02-10.md")))
        self.done(11)
        self.assertEqual(len(self.run_prune()), 2)

    def test_a_day_with_any_run_not_done_stays(self):
        self.keep("sweeps/2026-02-10.md", "sweeps/2026-02-11.md")
        self.done(10)
        for day in (9, 11):
            self.done(day, job="job-apply")  # another job's pages say nothing about this one's files
        for status, day in (("failed", 10),):
            self.clock.now = self.clock.now.replace(month=2, day=day)
            runner = report.Report()
            runner.store.set_fields(runner.start("job-sweep"), status=status)
        self.assertEqual(self.run_prune(), [])

    def test_nothing_to_prune_with_markdown_reports(self):
        self.write_notion({})
        with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(report.main(["prune"]), 0)
        self.assertIn("nothing to prune", out.getvalue())


class SettingsTest(ReportCase):
    def test_refused(self):
        for settings, said in (({"resume": "kings"}, "resume"), ({"resume": []}, "resume"),
                               ({"prune": {"job": "x"}}, "prune"), ({"flows": {"a": {"as": "nope"}}}, "as must be"),
                               ({"flows": {"a": {"continues": "yes"}}}, "continues")):
            with self.assertRaisesRegex(report.report_config.ConfigError, said):
                report.report_config.Config(settings, self.tmp)


if __name__ == "__main__":
    unittest.main()
