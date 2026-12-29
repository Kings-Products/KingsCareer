"""The jobs started after a sweep and after the applications: each setting, the order, and failures."""
import contextlib
import importlib.util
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
spec = importlib.util.spec_from_file_location("after_sweep", ROOT / "lib" / "after_sweep.py")
after_sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(after_sweep)

# The scheduler, as `kings schedule trigger` behaves: a job already running runs again after its finish hook, and
# a disabled one is only reported, both with exit 0. It fails for the jobs listed in `refuse`.
SCHEDULER = """import sys, pathlib
folder = pathlib.Path(__file__).parent
job = sys.argv[1]
def listed(name):
    path = folder / name
    return path.read_text().split() if path.exists() else []
def add(name):
    with open(folder / name, "a") as f:
        f.write(job + "\\n")
if job in listed("refuse"):
    sys.exit("no such job: " + job)
if job in listed("disabled"):
    print(f"'{job}' is disabled; not started")
    sys.exit(0)
if job in listed("running"):
    add("again")
    print(f"'{job}' is running; it runs again when this run ends")
    sys.exit(0)
add("running")
add("started")
"""


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        (self.folder / "scheduler.py").write_text(SCHEDULER)
        environment = mock.patch.dict(os.environ, {"CAREER_PROFILE": str(self.folder),
                                                   "KINGS_HOME": str(self.folder / "nowhere")})
        environment.start()
        self.addCleanup(environment.stop)
        self.profile()

    def profile(self, repair="on", apply="on", sources="on", start=None, last="", after="", extra=()):
        start = f"`{sys.executable} scheduler.py {{job}}`" if start is None else start
        rows = [("Repair the source scripts after a sweep (more)", f"`{repair}`"),
                ("Apply to the roles that fit after a sweep", f"`{apply}`"),
                ("Check new sources after a sweep (the employers, for `source-check`)", f"`{sources}`"),
                ("Job start command (e.g. `scheduler {job}`)", start),
                ("Last sweep of the day", last),
                ("Repair scripts after these sweeps", after),
                ("Repair queue (folder)", "`repair/`"),
                ("Source queue (folder where `source-check` leaves leads)", "`queue/` — company leads"),
                ("Application queue (folder where the roles wait; `none` → report)", "`apply-queue/`"), *extra]
        (self.folder / "README.md").write_text("| Setting | Value |\n|---|---|\n" + "".join(
            f"| {name} | {cell} |\n" for name, cell in rows), encoding="utf-8")

    def put(self, path, data=None):
        path = self.folder / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data or {}))

    def fill(self, repair=True, roles=True, leads=True):
        if repair:
            self.put("repair/a.json")
        if roles:
            self.put("apply-queue/run.json", {"roles": [{}, {}]})
        if leads:
            self.put("queue/zorvanta.json")

    def run_event(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = after_sweep.main(list(args))
        return code, out.getvalue().strip()

    def sweep(self, job="job-sweep", *extra):
        return self.run_event("sweep", "--job", job, *extra)

    def listed(self, name):
        path = self.folder / name
        return path.read_text().split() if path.exists() else []

    def finish(self, job, *extra):
        """A scheduled job ends: its finish hook runs while the job still counts as running, then a trigger that
        arrived meanwhile runs it again. At no point are the two browser jobs running together."""
        event = {"job-apply": "apply", "source-check": "sources"}[job]
        self.assertIn(job, self.listed("running"))
        result = self.run_event(event, *extra)
        running, again = self.listed("running"), self.listed("again")
        if "paused" not in extra:
            if job in again:
                again.remove(job)
                with open(self.folder / "started", "a") as f:
                    f.write(job + "\n")
            else:
                running.remove(job)
        (self.folder / "running").write_text("".join(name + "\n" for name in running))
        (self.folder / "again").write_text("".join(name + "\n" for name in again))
        self.assertFalse({"job-apply", "source-check"} <= set(running), running)
        return result

    def state(self):
        path = self.folder / after_sweep.STATE
        return json.loads(path.read_text()) if path.exists() else None

    def age(self, hours):
        """Time passes and every job that was running died without its finish hook."""
        state = self.state()
        state["started"] -= hours * 3600
        self.put(after_sweep.STATE, state)
        (self.folder / "running").unlink(missing_ok=True)

    def started(self):
        path = self.folder / "started"
        found = path.read_text().split() if path.exists() else []
        path.unlink(missing_ok=True)
        return found


class Settings(Case):
    def test_everything_on_repairs_applies_and_holds_the_source_check(self):
        self.fill()
        code, out = self.sweep()
        self.assertEqual(code, 0)
        self.assertEqual(self.started(), ["source-repair", "job-apply"])
        self.assertIn("source-check waits for job-apply", out)
        self.assertEqual(len(out.splitlines()), 1)

    def test_each_setting_off_leaves_its_job_alone(self):
        self.fill()
        for off, expected in (("repair", ["job-apply"]), ("apply", ["source-repair", "source-check"]),
                              ("sources", ["source-repair", "job-apply"])):
            self.profile(**{off: "off"})
            (self.folder / after_sweep.STATE).unlink(missing_ok=True)
            (self.folder / "running").unlink(missing_ok=True)
            self.sweep()
            self.assertEqual(self.started(), expected, off)

    def test_a_profile_without_the_rows_starts_nothing_and_is_told_once(self):
        (self.folder / "README.md").write_text("| Setting | Value |\n|---|---|\n| Source queue | `queue/` |\n")
        self.fill()
        code, out = self.sweep()
        self.assertEqual((code, self.started()), (0, []))
        self.assertEqual(out.count("no row in the profile index"), 1)
        self.assertIn("Check new sources after a sweep", out)

    def test_the_template_is_all_off_with_no_command(self):
        rows = after_sweep.read_settings((ROOT / "profile-template" / "README.md").read_text(encoding="utf-8"))
        for switch in after_sweep.SWITCHES:
            self.assertIn(switch, rows)
            self.assertFalse(after_sweep.is_on(rows[switch]), switch)
        self.assertIsNone(after_sweep.value(rows[after_sweep.START]))
        self.assertEqual(after_sweep.values(rows[after_sweep.LAST_SWEEP]), [])
        self.assertEqual(after_sweep.values(rows[after_sweep.REPAIR_AFTER]), [])

    def test_empty_queues_start_nothing(self):
        self.put("queue/progress-1.json")
        self.put("queue/failed/old.json")
        self.put("repair/failed/old.json")
        code, out = self.sweep()
        self.assertEqual((code, out, self.started()), (0, "after-sweep: nothing to start", []))

    def test_a_paused_sweep_starts_nothing(self):
        self.fill()
        code, out = self.sweep("job-sweep", "--status", "paused")
        self.assertEqual((code, self.started()), (0, []))
        self.assertIn("paused", out)

    def test_no_command_or_a_dry_run_only_says_what_would_start(self):
        self.fill()
        for start, extra in (("`none` (e.g. `scheduler {job}`)", ()), (None, ("--dry-run",))):
            self.profile(start=start)
            code, out = self.sweep("job-sweep", *extra)
            self.assertEqual((code, self.started()), (0, []))
            self.assertIn("would start job-apply (2 role(s))", out)
            self.assertFalse((self.folder / after_sweep.STATE).exists())

    def test_job_names_can_be_others(self):
        self.fill()
        self.sweep("job-sweep", "--apply-job", "apply-me", "--repair-job", "fix-me")
        self.assertEqual(self.started(), ["fix-me", "apply-me"])


class Order(Case):
    def test_the_source_check_follows_the_applications(self):
        self.fill()
        self.sweep()
        self.started()
        code, _ = self.finish("job-apply")
        self.assertEqual((code, self.started()), (0, ["source-check"]))  # roles left over don't restart it
        self.finish("source-check")
        self.assertEqual(self.started(), [])
        self.assertIsNone(self.state())

    def test_a_paused_job_keeps_the_slot(self):
        self.fill()
        self.sweep()
        self.started()
        self.finish("job-apply", "--status", "paused")
        _, out = self.sweep()
        self.assertEqual(self.started(), [])  # the repair is still running: its own rerun is the scheduler's
        self.assertIn("source-check waits for job-apply", out)
        self.finish("job-apply")
        self.assertEqual(self.started(), ["job-apply"])  # the second sweep asked for it
        self.finish("job-apply")
        self.assertEqual(self.started(), ["source-check"])

    def test_a_sweep_during_the_applications_does_not_trigger_them_again(self):
        self.fill(repair=False)
        self.sweep("morning")
        self.sweep("noon")
        self.assertEqual(self.started(), ["job-apply"])
        self.assertEqual(self.listed("again"), [])
        self.finish("job-apply")
        self.assertEqual(self.started(), ["job-apply"])
        self.finish("job-apply")
        self.assertEqual(self.started(), ["source-check"])

    def test_two_sweeps_while_the_source_check_runs(self):
        self.fill(repair=False, roles=False)
        self.sweep("morning")
        self.assertEqual(self.started(), ["source-check"])
        self.fill(repair=False, leads=False)
        for job in ("noon", "evening"):
            _, out = self.sweep(job)
            self.assertIn("job-apply waits for source-check", out)
        self.assertEqual((self.started(), self.listed("again")), ([], []))
        self.finish("source-check")
        self.assertEqual(self.started(), ["job-apply"])
        self.finish("job-apply")
        self.assertEqual(self.started(), ["source-check"])

    def test_an_application_run_that_stood_down_starts_after_the_source_check(self):
        self.fill(repair=False, roles=False)
        self.sweep()
        self.started()
        self.fill(repair=False, leads=False)
        self.run_event("apply")  # started by hand or by the clock, it saw the source check and stopped
        self.assertEqual(self.started(), [])
        self.finish("source-check")
        self.assertEqual(self.started(), ["job-apply"])

    def test_no_role_to_apply_starts_the_source_check_at_once(self):
        self.fill(repair=False, roles=False)
        self.sweep()
        self.assertEqual(self.started(), ["source-check"])

    def test_only_the_last_sweep_checks_sources_and_named_sweeps_repair(self):
        self.profile(last="`evening`", after="`morning`, `noon`")
        self.fill(roles=False)
        self.sweep("morning")
        self.assertEqual(self.started(), ["source-repair"])
        self.sweep("evening")
        self.assertEqual(self.started(), ["source-check"])

    def test_leads_that_arrive_during_the_applications_are_checked(self):
        self.fill(repair=False, leads=False)
        self.sweep()
        self.put("queue/results/quillomar.json")
        self.started()
        self.finish("job-apply")
        self.assertEqual(self.started(), ["source-check"])

    def test_applications_from_an_earlier_sweep_still_hold_the_source_check(self):
        self.profile(last="`evening`")
        self.fill(repair=False)
        self.sweep("morning")
        self.assertEqual(self.started(), ["job-apply"])
        (self.folder / "apply-queue" / "run.json").unlink()
        self.sweep("evening")
        self.assertEqual(self.started(), [])
        self.finish("job-apply")
        self.assertEqual(self.started(), ["source-check"])

    def test_the_slot_is_read_after_the_roles_are_counted(self):
        state = str(after_sweep.STATE)
        (self.folder / "count.py").write_text(  # the application run ends while the queue is being counted
            f"import pathlib\npathlib.Path({state!r}).unlink()\nprint(2)\n")
        self.profile(repair="off", sources="off",
                     extra=[("Application queue command", f"`{sys.executable} count.py`")])
        self.put(after_sweep.STATE, {"job": "apply", "started": time.time(), "apply": False, "sources": False})
        self.sweep()
        self.assertEqual(self.started(), ["job-apply"])


class Expiry(Case):
    def test_four_days_without_any_finish_hook_still_reaches_both_jobs(self):
        self.fill(repair=False)
        days = []
        for day in range(4):
            if day:
                self.age(24)
            code, out = self.sweep()
            self.assertEqual(code, 0)
            self.assertEqual("never reported its end" in out, bool(day), out)
            days += self.started()
        self.assertEqual(days, ["job-apply", "source-check", "job-apply", "source-check"])

    def test_a_source_check_that_never_reports_does_not_starve_the_applications(self):
        self.fill(repair=False)
        self.sweep()
        self.finish("job-apply")
        self.assertEqual(self.started(), ["job-apply", "source-check"])
        self.sweep()
        self.age(24)
        self.sweep()
        self.assertEqual(self.started(), ["job-apply"])

    def test_a_source_check_that_stood_down_starts_after_the_applications(self):
        self.fill(repair=False)
        self.put(after_sweep.STATE, {"job": "apply", "started": time.time(), "apply": False, "sources": False})
        self.run_event("sources")
        self.assertEqual(self.started(), [])
        self.run_event("apply")
        self.assertIn("source-check", self.started())

    def test_a_late_report_from_the_job_itself_is_not_a_missing_one(self):
        self.fill()
        self.sweep()
        state = self.state()
        state["started"] -= 13 * 3600
        self.put(after_sweep.STATE, state)
        self.started()
        _, out = self.finish("job-apply")
        self.assertNotIn("never reported", out)
        self.assertEqual(self.started(), ["source-check"])


class Failures(Case):
    def test_a_failing_start_does_not_stop_the_others_and_exits_1(self):
        self.fill()
        (self.folder / "refuse").write_text("source-repair job-apply")
        code, out = self.sweep()
        self.assertEqual(code, 1)
        self.assertEqual(self.started(), ["source-check"])  # no applications running, so nothing to wait for
        self.assertIn("source-repair not started (exit 1): no such job", out)
        self.assertEqual(self.state()["job"], "sources")

    def test_a_disabled_job_exits_0_but_takes_no_slot(self):
        self.fill(repair=False)
        (self.folder / "disabled").write_text("job-apply source-check")
        code, out = self.sweep()
        self.assertEqual((code, self.started()), (1, []))
        self.assertIn("job-apply not started (exit 0): 'job-apply' is disabled", out)
        self.assertIsNone(self.state()["job"])

    def test_a_command_that_does_not_exist_or_has_no_job(self):
        self.fill()
        for start in ("`/no/such/scheduler {job}`", "`scheduler trigger`", "`sched 'unclosed {job}`"):
            self.profile(start=start)
            code, out = self.sweep()
            self.assertEqual(code, 1, start)
            self.assertEqual(self.started(), [])

    def test_no_shell_reads_the_command(self):
        self.profile(start=f"`{sys.executable} scheduler.py {{job}} ; touch hacked`")
        self.fill(roles=False, leads=False)
        self.assertEqual(self.sweep()[0], 0)
        self.assertFalse((self.folder / "hacked").exists())

    def test_the_queue_command_counts_the_roles_and_takes_precedence(self):
        (self.folder / "count.py").write_text("import sys\nprint(3 if sys.argv[1:] == ['count'] else 'x')\n")
        command = ("Application queue command (`add`, `list`)", f"`{sys.executable} count.py` — `count [--status …]`")
        self.profile(repair="off", sources="off", extra=[command])
        _, out = self.sweep()
        self.assertEqual(self.started(), ["job-apply"])
        self.assertIn("3 role(s)", out)

    def test_a_queue_command_that_fails_is_reported_and_the_rest_runs(self):
        self.fill()
        self.profile(extra=[("Application queue command", "`false`")])
        code, out = self.sweep()
        self.assertEqual(code, 1)
        self.assertIn("did not answer `count`", out)
        self.assertEqual(self.started(), ["source-repair", "source-check"])


if __name__ == "__main__":
    unittest.main()
