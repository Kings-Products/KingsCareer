"""The held run of reverse-api-engineer: never without its sandbox, always ends, and leaves only the client behind."""
import contextlib
import glob
import importlib.util
import io
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "reverse_api", ROOT / "skills" / "source-check" / "scripts" / "reverse_api.py")
reverse_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reverse_api)

URL = "https://careers.example.com/jobs?a=1&b=2"
# A stand-in for the tool: it writes down each call and does what FAKE says.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
fake = json.loads(os.environ["FAKE"])
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as f:
    f.write(json.dumps(args) + "\n")
if "--help" in args:
    print(fake.get("help", "--headless --sandbox --max-cost USD"))
    sys.exit()
if "--dry-run" in args:
    sys.exit(fake.get("dry", 0))
if fake.get("sleep"):
    open(os.environ["CALLS"] + ".pid", "w").write(str(os.getpid()))
    try:
        time.sleep(fake["sleep"])
    except KeyboardInterrupt:
        print(json.dumps({"event": "result", "status": "error", "error_kind": "interrupted", "usage": {"total_cost_usd": 0.9}}))
        sys.exit(1)
runs = args[args.index("-o") + 1]
os.makedirs(runs)
path = os.path.join(runs, "api_client.py")
open(path, "w").write("the client")
print("noise")
if "result" in fake:
    print(json.dumps(dict({"event": "result", "status": "ok", "script_path": path}, **fake["result"])))
print(json.dumps({"event": "log"}))
'''


class ReverseApi(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.calls = os.path.join(self.folder, "calls")
        self.scratch = os.path.join(self.folder, "scratch")
        os.mkdir(self.scratch)
        for name in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):  # main() takes them over
            self.addCleanup(signal.signal, name, signal.getsignal(name))
        tool = os.path.join(self.folder, reverse_api.TOOL)
        Path(tool).write_text(FAKE)
        os.chmod(tool, os.stat(tool).st_mode | stat.S_IXUSR)

    def go(self, fake, *args, path=None):
        path = f"{self.folder}{os.pathsep}{os.environ['PATH']}" if path is None else path
        env = {"FAKE": json.dumps(fake), "CALLS": self.calls, "PATH": path}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, "tempdir", self.scratch), \
                contextlib.redirect_stdout(out):
            self.assertEqual(reverse_api.main([URL, *args]), 0)
        self.assertEqual(glob.glob(self.scratch + "/*"), [], "captured files left behind")
        return json.loads(out.getvalue())

    def commands(self):
        if not os.path.exists(self.calls):
            return []
        return [json.loads(line) for line in Path(self.calls).read_text().splitlines()]

    def test_the_client_and_what_the_report_says_come_back_with_the_cost(self):
        said = self.go({"result": {"usage": {"total_cost_usd": 0.34},
                                   "report": {"endpoints": [{"url": "u"}], "sample": [1]}}})
        self.assertEqual(said, {"status": "found", "reason": "", "cost": 0.34, "ran": True, "client": "the client",
                                "report": {"endpoints": [{"url": "u"}]}})

    def test_it_is_always_held_headless_and_told_not_to_pass_for_a_browser(self):
        self.go({"result": {}})
        for args in self.commands()[1:]:
            self.assertEqual(args[:3], ["agent", "--headless", "--sandbox"])
            self.assertEqual(args[args.index("-u") + 1], URL)
            self.assertIn("no TLS or browser impersonation", args[args.index("-p") + 1])

    def test_no_limit_unless_given(self):
        self.go({"result": {}})
        self.go({"result": {}}, "--max-cost", "none")
        self.assertFalse(any("--max-cost" in args for args in self.commands()))
        self.go({"result": {}}, "--max-cost", "0.75")
        last = self.commands()[-1]
        self.assertEqual(last[last.index("--max-cost") + 1], "0.75")

    def test_a_version_that_cannot_be_held_is_never_run(self):
        said = self.go({"help": "--headless --max-cost", "result": {}})
        self.assertEqual((said["status"], said["reason"]), ("skipped", "this version has no --sandbox"))
        self.assertEqual(len(self.commands()), 1)

    def test_a_limit_the_version_does_not_know_is_not_ignored(self):
        fake = {"help": "--headless --sandbox", "result": {}}
        self.assertEqual(self.go(fake, "--max-cost", "1")["status"], "skipped")
        self.assertEqual(self.go(fake)["status"], "found")

    def test_skipped_when_missing_or_not_ready(self):
        self.assertEqual(self.go({}, path=self.scratch)["reason"], "not installed")
        self.assertEqual(self.go({"dry": 1})["status"], "skipped")
        self.assertEqual(len(self.commands()), 2, "nothing paid was started")

    def test_a_client_that_needs_more_than_plain_requests_is_discarded(self):
        for needs in ("browser_tls", "browser"):
            said = self.go({"result": {"report": {"access": {"needs": needs}}, "usage": {"total_cost_usd": 0.2}}})
            self.assertEqual((said["status"], said["cost"], "client" in said), ("nothing", 0.2, False))
        self.assertEqual(self.go({"result": {"report": {"outcome": "blocked", "blocked_by": "challenge"}}})["reason"],
                         "blocked: challenge")
        for needs in ("http", "session", None):  # whose session it is, the agent reads in the client
            self.assertEqual(self.go({"result": {"report": {"access": {"needs": needs}}}})["status"], "found")

    def test_a_run_that_hangs_or_dies_ends_as_an_error(self):
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # as a shell leaves it for a background command
        with mock.patch.object(reverse_api, "LIMIT", 4):
            said = self.go({"sleep": 30})
        self.assertEqual((said["status"], said["cost"], said["ran"]), ("error", 0.9, True))
        self.assertIn("no result", self.go({})["reason"])

    def test_a_site_that_is_down_is_tried_again_another_day(self):
        for why, ran in (("site_down", False), ("timeout", False), ("login", True)):
            said = self.go({"result": {"report": {"outcome": "blocked", "blocked_by": why}}})
            self.assertEqual((said["status"], said["ran"]), ("nothing", ran), why)

    def test_only_a_failure_that_says_something_about_the_site_counts_as_ran(self):
        for kind, ran in (("network", False), ("engine_failure", False), (None, False), ("budget_exceeded", True)):
            said = self.go({"result": {"status": "error", "error_kind": kind, "error": "x", "script_path": None}})
            self.assertEqual((said["status"], said["ran"]), ("error", ran), kind)

    def test_stopped_from_outside_it_ends_the_paid_run_and_deletes_the_capture(self):
        env = dict(os.environ, FAKE=json.dumps({"sleep": 60}), CALLS=self.calls, TMPDIR=self.scratch,
                   PATH=f"{self.folder}{os.pathsep}{os.environ['PATH']}")
        script = subprocess.Popen([sys.executable, "-I", reverse_api.__file__, URL], env=env, stdout=subprocess.DEVNULL)
        self.addCleanup(script.kill)
        pid = Path(self.calls + ".pid")
        for _ in range(200):
            if pid.exists() and pid.read_text():
                break
            time.sleep(0.05)
        script.send_signal(signal.SIGTERM)
        self.assertEqual(script.wait(10), 128 + signal.SIGTERM)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)
        self.assertEqual(os.listdir(self.scratch), [])

    def test_an_address_the_shell_could_run_is_refused(self):
        for url in ("https://a.example.com/$(id)", "https://a.example.com/`id`", "file:///etc/passwd", "https://a b"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                reverse_api.main([url])


if __name__ == "__main__":
    unittest.main()
