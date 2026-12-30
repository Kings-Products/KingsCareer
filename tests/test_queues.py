"""The queues: one way to work through all of them, and no item lost or given twice."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import queues  # noqa: E402

CAUGHT_UP = """import pathlib, sys
folder = pathlib.Path(__file__).parent
with open(folder / "caught", "a") as f:
    f.write(sys.argv[1] + "\\n")
state = folder / ".cache/queues/sources.json"
(folder / "seen").write_text(state.read_text() if state.exists() else "")
late = folder / "late"
if late.exists():  # an item that arrives between the request being dropped and the look
    late.rename(folder / "sources" / "late.json")
sys.exit(1 if (folder / "broken").exists() else 0)
"""
COMMAND = """import pathlib, sys
print((pathlib.Path(__file__).parent / "records.json").read_text())
sys.exit(1 if (pathlib.Path(__file__).parent / "down").exists() else 0)
"""


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        (self.folder / "caught.py").write_text(CAUGHT_UP)
        (self.folder / "command.py").write_text(COMMAND)
        for name in ("sources", "repair", "roles", "log/handed"):
            (self.folder / name).mkdir(parents=True)
        environment = mock.patch.dict(os.environ, {"CAREER_PROFILE": str(self.folder)})
        environment.start()
        self.addCleanup(environment.stop)
        self.index()

    def index(self, *extra):
        rows = [("Source queue (folder)", "`sources/`"), ("Repair queue", "`repair/`"),
                ("Application queue", "`roles/`"), ("Discovery log", "`log/`"),
                ("Job caught-up command", f"`{sys.executable} caught.py {{job}}`"), *extra]
        (self.folder / "README.md").write_text("| Setting | Value |\n|---|---|\n" + "".join(
            f"| {name} | {value} |\n" for name, value in rows))

    def add(self, *names, folder="sources"):
        for name in names:
            (self.folder / folder / f"{name}.json").write_text("{}")

    def run_it(self, *args, code=0):
        out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(self.err):
            self.assertEqual(queues.main(list(args)), code, self.err.getvalue())
        return out.getvalue()

    def look(self, action, queue="sources", *more):
        """(new, pending, tried, closed), by the names of the files."""
        found = json.loads(self.run_it(action, queue, *more))
        return tuple([Path(p).stem for p in found[k]] for k in ("new", "pending", "tried")) + (found["closed"],)

    def done(self, *names):
        for name in names:
            (self.folder / "sources" / f"{name}.json").unlink()

    def state(self, queue="sources"):
        return json.loads((self.folder / f".cache/queues/{queue}.json").read_text())

    def live(self, queue="sources"):
        return self.run_it("live", queue).split()[0]


class Working(Case):
    def test_goes_on_until_the_queue_is_empty(self):
        self.add("a", "b")
        self.assertEqual(self.look("open"), (["a", "b"], [], [], False))
        self.done("a")
        self.add("c")
        self.assertEqual(self.look("more"), (["c"], ["b"], [], False))
        self.done("b", "c")
        self.assertEqual(self.look("close"), ([], [], [], True))

    def test_never_closes_with_work_not_done(self):
        self.add("a", "b")
        self.look("open")
        self.done("a")
        self.assertEqual(self.look("close"), ([], ["b"], [], False))
        self.assertEqual(self.live(), "live")

    def test_a_tried_item_stays_and_does_not_hold_the_run(self):
        self.add("a")
        path = json.loads(self.run_it("open", "sources"))["new"][0]
        self.run_it("tried", "sources", path)
        self.assertEqual(self.look("close"), ([], [], ["a"], True))
        self.assertEqual(self.look("open"), (["a"], [], [], False))

    def test_a_tried_item_written_again_is_new(self):
        self.add("a")
        self.look("open")
        self.run_it("tried", "sources", "a.json")
        os.utime(self.folder / "sources/a.json", (1, 1))
        self.assertEqual(self.look("close"), (["a"], [], [], False))

    def test_tried_says_what_is_not_in_the_queue(self):
        self.look("open")
        self.assertIn("nothing.json", self.run_it("tried", "sources", "nothing.json"))

    def test_the_last_look_takes_what_just_arrived_and_the_run_goes_on(self):
        self.look("open")
        self.add("a")
        self.assertEqual(self.look("close"), (["a"], [], [], False))
        self.assertEqual(self.live(), "live")
        self.done("a")
        self.assertEqual(self.look("close"), ([], [], [], True))
        self.assertEqual(self.live(), "free")

    def test_looking_with_no_run_open_is_an_error(self):
        self.run_it("more", "sources", code=1)
        self.assertIn("`open` first", self.err.getvalue())

    def test_only_leads_are_items(self):
        self.add("a", ".hidden", "progress-2")
        (self.folder / "sources/failed").mkdir()
        self.add("old", folder="sources/failed")
        self.assertEqual(self.look("open")[0], ["a"])

    def test_every_folder_queue_reads_its_own_folder(self):
        for queue, folder in (("applications", "roles"), ("repair", "repair"), ("recruiters", "log/handed")):
            self.add(queue, folder=folder)
            self.assertEqual(self.look("open", queue)[0], [queue])

    def test_stop_ends_the_run_and_leaves_the_items(self):
        self.look("open")
        self.add("a")
        self.run_it("stop", "sources")
        self.assertEqual(self.live(), "free")
        self.assertTrue((self.folder / "sources/a.json").exists())


class Live(Case):
    def test_free_before_and_live_while_a_run_works(self):
        self.assertEqual(self.live(), "free")
        self.look("open")
        self.assertEqual((self.live(), self.live("applications")), ("live", "free"))

    def test_a_run_that_never_closed_stops_counting(self):
        self.look("open")
        later = time.time() + queues.LIVE_HOURS * 3600 + 1
        with mock.patch.object(queues.time, "time", return_value=later):
            self.assertEqual(self.live(), "free")

    def test_a_second_run_is_refused_and_given_nothing(self):
        self.add("a")
        self.look("open")
        for more in ((), ("--scheduled",)):
            self.assertEqual(self.run_it("open", "sources", *more, code=3), "")
        self.assertEqual(self.look("more"), ([], ["a"], [], False))
        self.assertEqual(self.look("open", "sources", "--take-over"), (["a"], [], [], False))

    def test_a_scheduled_run_goes_on_after_its_own_pause_and_a_conversation_waits(self):
        self.add("a")
        self.look("open", "sources", "--scheduled")
        self.assertEqual(self.look("open", "sources", "--scheduled"), (["a"], [], [], False))
        self.run_it("open", "sources", code=3)

    def test_the_time_counts_from_the_last_look(self):
        start = time.time()
        with mock.patch.object(queues.time, "time", return_value=start - queues.LIVE_HOURS * 3600):
            self.look("open")
        self.assertEqual(self.live(), "free")
        self.look("more")
        self.assertEqual(self.live(), "live")

    def test_a_damaged_state_is_a_free_queue(self):
        (self.folder / ".cache/queues").mkdir(parents=True)
        (self.folder / ".cache/queues/sources.json").write_text("[1")
        self.assertEqual(self.live(), "free")


class Requests(Case):
    def caught(self):
        path = self.folder / "caught"
        return path.read_text().split() if path.exists() else []

    def test_each_look_drops_the_requests_of_its_job(self):
        self.look("open")
        self.look("more")
        self.look("close", "sources", "--job", "my-sources")
        self.assertEqual(self.caught(), ["source-check", "source-check", "my-sources"])

    def test_the_request_is_dropped_before_the_look_never_after(self):
        self.look("open")
        (self.folder / "late").write_text("{}")
        self.assertEqual(self.look("close"), (["late"], [], [], False))
        self.assertFalse(json.loads((self.folder / "seen").read_text())["open"])  # an adder already found it free

    def test_a_failed_command_never_stops_the_run(self):
        (self.folder / "broken").touch()
        self.add("a")
        self.assertEqual(self.look("open")[0], ["a"])
        self.assertIn("may run once more", self.err.getvalue())

    def test_a_queue_with_no_job_drops_nothing(self):
        self.look("open", "recruiters")
        self.assertEqual(self.caught(), [])

    def test_a_queue_that_cannot_be_read_keeps_its_request(self):
        self.index(("Application queue command", f"`{sys.executable} command.py`"))
        (self.folder / "records.json").write_text("[]")
        self.look("open", "applications")
        (self.folder / "down").touch()
        self.run_it("close", "applications", code=1)
        self.assertEqual(self.caught(), ["job-apply"])  # only the one of `open`
        self.assertEqual(self.live("applications"), "live")
        (self.folder / "down").unlink()
        self.assertTrue(json.loads(self.run_it("close", "applications"))["closed"])

    def end(self, *args):
        """The finish hook of the source check."""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            queues.after_sweep.main(["sources", *args])
        return out.getvalue()

    def chain(self):
        self.index(("Job start command", f"`{sys.executable} -c pass {{job}}`"), ("Check new sources after a sweep", "`on`"))

    def test_a_scheduled_run_that_died_with_what_arrived_is_asked_for_again(self):
        self.chain()
        self.look("open", "sources", "--scheduled")
        self.add("a")
        self.look("more")
        self.assertIn("started source-check", self.end())
        self.assertEqual(self.live(), "free")

    def test_a_scheduled_run_that_died_with_its_first_list_is_not(self):
        self.chain()
        self.add("a")
        self.look("open", "sources", "--scheduled")
        self.assertNotIn("started", self.end())
        self.assertEqual(self.live(), "free")

    def test_what_arrived_and_was_done_owes_nothing(self):
        self.chain()
        self.add("a")
        self.look("open", "sources", "--scheduled")
        self.add("b")
        self.look("more")
        self.done("b")
        self.look("more")
        self.assertNotIn("started", self.end())

    def test_a_debt_is_paid_once(self):
        self.chain()
        self.look("open", "sources", "--scheduled")
        self.add("a")
        self.look("more")
        self.assertIn("started", self.end())
        self.assertNotIn("started", self.end())  # the new run died before `open`

    def test_a_run_that_goes_on_after_a_pause_keeps_its_debt(self):
        self.chain()
        self.look("open", "sources", "--scheduled")
        self.add("a")
        self.look("more")
        self.look("open", "sources", "--scheduled")
        self.assertIn("started", self.end())

    def test_a_look_that_failed_after_its_request_was_dropped_is_owed(self):
        self.chain()
        self.look("open", "sources", "--scheduled")
        self.add("a")
        with mock.patch.object(queues, "items_of", side_effect=RuntimeError("down")):
            self.run_it("more", "sources", code=1)
        self.assertIn("started", self.end())

    def test_a_dry_run_changes_no_queue(self):
        self.chain()
        self.look("open", "sources", "--scheduled")
        self.end("--dry-run")
        self.assertEqual(self.live(), "live")

    def test_the_applications_hook_frees_the_recruiters_without_owing_a_run(self):
        self.index(("Job start command", f"`{sys.executable} -c pass {{job}}`"),
                   ("Apply to the roles that fit after a sweep", "`on`"))
        self.add("role", folder="roles")
        self.look("open", "recruiters", "--scheduled")
        self.add("people", folder="log/handed")
        self.look("more", "recruiters")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            queues.after_sweep.main(["apply"])
        self.assertNotIn("started", out.getvalue())
        self.assertEqual(self.live("recruiters"), "free")

    def test_a_job_refused_by_a_conversation_starts_when_the_conversation_ends(self):
        self.chain()
        for leave in ("close", "stop"):
            self.add("a")
            self.look("open")
            self.assertIn("waits for a conversation", self.end())
            self.assertEqual(self.live(), "live")
            if leave == "close":
                self.run_it("tried", "sources", "a.json")
            self.run_it(leave, "sources")
            self.assertIn("started source-check", self.err.getvalue(), leave)
            (self.folder / ".cache/after-sweep.json").unlink()

    def test_a_conversation_that_ends_starts_nothing_nobody_asked_for(self):
        self.chain()
        self.add("a")
        self.look("open")
        self.run_it("stop", "sources")
        self.assertNotIn("started", self.err.getvalue())

    def test_ask_goes_through_the_browser_slot(self):
        self.chain()
        self.add("a")
        state = self.folder / ".cache/after-sweep.json"
        state.parent.mkdir()
        state.write_text(json.dumps({"job": "apply", "started": time.time(), "apply": False, "sources": False}))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(queues.after_sweep.main(["ask", "--queue", "sources"]), 0)
            self.assertIn("source-check waits for job-apply", out.getvalue())
            self.assertEqual(queues.after_sweep.main(["ask", "--queue", "applications"]), 1)
            self.assertIn("is off", out.getvalue())
        self.assertTrue(json.loads(state.read_text())["sources"])

    def test_the_chain_forgets_what_its_running_job_already_takes(self):
        self.index(("Job start command", "`start {job}`"))
        state = self.folder / ".cache/after-sweep.json"
        state.parent.mkdir()
        state.write_text(json.dumps({"job": "sources", "started": time.time(), "apply": True, "sources": True}))
        self.look("open")
        self.assertEqual({k: json.loads(state.read_text())[k] for k in ("job", "apply", "sources")},
                         {"job": "sources", "apply": True, "sources": False})
        self.look("open", "applications")  # not in the slot: its request stays
        self.assertTrue(json.loads(state.read_text())["apply"])


class Command(Case):
    def setUp(self):
        super().setUp()
        self.index(("Application queue command", f"`{sys.executable} command.py`"))

    def records(self, *ids):
        (self.folder / "records.json").write_text(json.dumps([{"id": i, "title": f"Role {i}"} for i in ids]))

    def test_the_command_goes_before_the_folder(self):
        self.add("file", folder="roles")
        self.records("1")
        found = json.loads(self.run_it("open", "applications"))
        self.assertEqual(found["new"], [{"id": "1", "title": "Role 1"}])
        self.records("1", "2")
        self.assertEqual([r["id"] for r in json.loads(self.run_it("more", "applications"))["new"]], ["2"])

    def test_a_command_that_fails_is_an_error_and_never_an_empty_queue(self):
        self.records()
        (self.folder / "down").touch()
        self.assertEqual(self.run_it("open", "applications", code=1), "")
        self.assertIn("can't be read", self.err.getvalue())
        self.assertEqual(self.live("applications"), "free")

    def test_an_answer_that_is_not_a_list_is_an_error(self):
        (self.folder / "records.json").write_text("nothing queued")
        self.run_it("open", "applications", code=1)

    def test_an_id_is_marked_tried(self):
        self.records("1", "2")
        self.run_it("open", "applications")
        self.run_it("tried", "applications", "1")
        found = json.loads(self.run_it("close", "applications"))
        self.assertEqual(([r["id"] for r in found["pending"]], [r["id"] for r in found["tried"]]), (["2"], ["1"]))


class Console(Case):
    def test_a_name_the_console_cannot_write_is_still_given(self):
        self.add("東京")
        done = subprocess.run([sys.executable, str(ROOT / "lib/queues.py"), "open", "sources"], capture_output=True,
                              env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("東京", done.stdout.decode("utf-8"))


class Map(Case):
    def test_the_page_and_the_script_have_the_same_queues(self):
        self.assertIn(queues.table(), (ROOT / "lib/queues.md").read_text(encoding="utf-8"))

    def test_the_map_says_where_each_queue_is_in_the_profile(self):
        self.assertIn(str(self.folder / "sources"), self.run_it("map"))

    def test_the_rows_are_in_the_profile_template(self):
        rows = queues.after_sweep.read_settings((ROOT / "profile-template/README.md").read_text(encoding="utf-8"))
        names = [q[key].lower() for q in queues.QUEUES.values() for key in ("row", "command_row") if key in q]
        self.assertEqual([n for n in names + [queues.CAUGHT_UP] if n not in rows], [])

    def test_the_skill_of_each_queue_opens_and_closes_it(self):
        for name, skill in (("applications", "job-apply"), ("sources", "source-check"), ("repair", "source-check"),
                            ("recruiters", "source-discovery")):
            text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"`{skill}`", queues.QUEUES[name]["worked_by"])
            for action in ("open", "close"):
                self.assertIn(f"queues.py {action} {name}", text)
            self.assertIn("lib/queues.md", text)

    def test_a_queue_the_index_does_not_name_is_an_error(self):
        (self.folder / "README.md").write_text("| Source queue | `none` |\n")
        self.run_it("open", "sources", code=1)
        self.assertIn("names no Source queue", self.err.getvalue())


if __name__ == "__main__":
    unittest.main()
