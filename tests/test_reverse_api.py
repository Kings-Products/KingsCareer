"""The held run of reverse-api-engineer: never without its sandbox, always ends, and leaves only the client behind."""
import contextlib
import glob
import importlib.util
import io
import json
import os
import stat
import tempfile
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
    time.sleep(fake["sleep"])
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
        self.client = os.path.join(self.folder, "client.txt")
        self.calls = os.path.join(self.folder, "calls")
        self.scratch = os.path.join(self.folder, "scratch")
        os.mkdir(self.scratch)
        tool = os.path.join(self.folder, reverse_api.TOOL)
        Path(tool).write_text(FAKE)
        os.chmod(tool, os.stat(tool).st_mode | stat.S_IXUSR)

    def go(self, fake, *args, path=None):
        path = f"{self.folder}{os.pathsep}{os.environ['PATH']}" if path is None else path
        env = {"FAKE": json.dumps(fake), "CALLS": self.calls, "PATH": path}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, "tempdir", self.scratch), \
                contextlib.redirect_stdout(out):
            self.assertEqual(reverse_api.main([URL, "--client", self.client, *args]), 0)
        self.assertEqual(glob.glob(self.scratch + "/*"), [], "captured files left behind")
        return json.loads(out.getvalue())

    def commands(self):
        if not os.path.exists(self.calls):
            return []
        return [json.loads(line) for line in Path(self.calls).read_text().splitlines()]

    def test_the_client_is_kept_with_its_cost(self):
        said = self.go({"result": {"usage": {"total_cost_usd": 0.34}}})
        self.assertEqual(said, {"status": "found", "reason": "", "cost": 0.34})
        self.assertEqual(Path(self.client).read_text(), "the client")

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
            self.assertEqual((said["status"], said["cost"]), ("nothing", 0.2))
        self.assertEqual(self.go({"result": {"report": {"outcome": "blocked", "blocked_by": "challenge"}}})["reason"],
                         "blocked: challenge")
        self.assertFalse(os.path.exists(self.client))
        for needs in ("http", "session", None):  # whose session it is, the agent reads in the client
            self.assertEqual(self.go({"result": {"report": {"access": {"needs": needs}}}})["status"], "found")

    def test_a_run_that_hangs_or_dies_ends_as_an_error(self):
        with mock.patch.object(reverse_api, "LIMIT", 1):
            self.assertEqual(self.go({"sleep": 30})["status"], "error")
        self.assertIn("no result", self.go({})["reason"])
        self.assertEqual(self.go({"result": {"status": "error", "error": "x", "script_path": None}})["status"], "nothing")

    def test_an_address_the_shell_could_run_is_refused(self):
        for url in ("https://a.example.com/$(id)", "https://a.example.com/`id`", "file:///etc/passwd", "https://a b"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                reverse_api.main([url, "--client", self.client])


if __name__ == "__main__":
    unittest.main()
