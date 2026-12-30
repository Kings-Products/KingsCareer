"""The queues: one way to work through all of them, and no item lost or given twice."""
import contextlib
import io
import json
import os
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
        found = json.loads(self.run_it(action, queue, *more))
        return [Path(p).stem for p in found["new"]], [Path(p).stem for p in found["still_waiting"]], found["closed"]

    def live(self, queue="sources"):
        return self.run_it("live", queue).split()[0]


class Working(Case):
    def test_goes_on_until_the_queue_is_empty(self):
        self.add("a", "b")
        self.assertEqual(self.look("open"), (["a", "b"], [], False))
        (self.folder / "sources/a.json").unlink()
        self.add("c")
        self.assertEqual(self.look("more"), (["c"], ["b"], False))
        self.assertEqual(self.look("more"), ([], ["b", "c"], False))
        self.assertEqual(self.look("close"), ([], ["b", "c"], True))

    def test_the_last_look_takes_what_just_arrived_and_the_run_goes_on(self):
        self.look("open")
        self.add("a")
        self.assertEqual(self.look("close"), (["a"], [], False))
        self.assertEqual(self.live(), "live")
        (self.folder / "sources/a.json").unlink()
        self.assertEqual(self.look("close"), ([], [], True))
        self.assertEqual(self.live(), "free")

    def test_an_item_that_came_back_is_new_again(self):
        self.add("a")
        self.look("open")
        (self.folder / "sources/a.json").unlink()
        self.look("more")
        self.add("a")
        self.assertEqual(self.look("more"), (["a"], [], False))

    def test_a_new_run_gets_what_the_last_one_left(self):
        self.add("a")
        self.look("open")
        self.look("close")
        self.assertEqual(self.look("open"), (["a"], [], False))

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

    def test_a_second_run_is_warned(self):
        self.look("open")
        self.look("open")
        self.assertIn("never closed", self.err.getvalue())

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
        self.assertEqual(self.look("close"), (["late"], [], False))

    def test_a_failed_command_never_stops_the_run(self):
        (self.folder / "broken").touch()
        self.add("a")
        self.assertEqual(self.look("open")[0], ["a"])
        self.assertIn("may run once more", self.err.getvalue())

    def test_a_queue_with_no_job_drops_nothing(self):
        self.look("open", "recruiters")
        self.assertEqual(self.caught(), [])

    def test_the_chain_forgets_what_its_running_job_already_takes(self):
        self.index(("Job start command", "`start {job}`"))
        state = self.folder / ".cache/after-sweep.json"
        state.parent.mkdir()
        state.write_text(json.dumps({"job": "sources", "started": time.time(), "apply": True, "sources": True}))
        self.look("more")
        self.assertEqual({k: json.loads(state.read_text())[k] for k in ("job", "apply", "sources")},
                         {"job": "sources", "apply": True, "sources": False})
        self.look("more", "applications")  # not in the slot: its request stays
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
