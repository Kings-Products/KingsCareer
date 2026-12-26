"""Going on with a run from its report (`continue`), in both stores, and `prune`."""
import io
import json
import os
import sys
import unittest
from unittest import mock

from report_support import REPORTS_ID, FakeNotion, ReportCase

import notion_store
import report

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

    def tick(self, ref, index):
        def change(lines, at):
            lines[at] = lines[at].replace("- [ ]", "- [x]")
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

    def go_all(self, *refs):
        self.assertIn("pass --ref", self.go(ok=False))
        for ref in refs:
            self.go(ref)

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

    def tick(self, ref, index):
        self.todo(ref, index)["to_do"]["checked"] = True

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
