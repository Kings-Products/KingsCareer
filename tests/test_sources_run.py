"""Tests of the source script runner: approval of scripts, the ats_list form, partial lists and the
behaviour the sweep depends on. Standard library only; no network (the ATS reader is replaced by a fake)."""
import argparse
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "skills", "job-sweep", "scripts", "sources_run.py")
spec = importlib.util.spec_from_file_location("sources_run", RUNNER)
sr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sr)

# Stands in for ats_list.py: records its arguments and answers with fixed jobs.
FAKE_ATS = '''
import json, os, sys
with open(os.environ["FAKE_ARGV_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
out = {"total": 3, "jobs": [{"title": "iOS Engineer", "link": "https://j/1"},
                            {"title": "Chef", "link": "https://j/2"},
                            {"title": "Biosciences Lead", "link": "https://j/3"}]}
if "big" in sys.argv[1]:
    out["incomplete"] = "only the first 1000 are listed"
print(json.dumps(out))
'''


def marker_script(marker, total=1):
    return ('open(%r, "a").write("ran\\n")\nimport json\n'
            'print(json.dumps({"total": %d, "jobs": [{"title": "iOS Dev", "link": "https://o/1"}]}))\n'
            % (marker, total))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.scripts = os.path.join(self.tmp, "profile", "scripts")
        os.makedirs(self.scripts)
        self.approvals = os.path.join(self.tmp, "profile", "script-approvals.json")
        self.marker = os.path.join(self.tmp, "marker")
        self.argv_log = os.path.join(self.tmp, "argv.log")
        fake = os.path.join(self.tmp, "fake_ats.py")
        with open(fake, "w") as f:
            f.write(FAKE_ATS)
        self.patches = [(sr, "ATS_LIST", sr.ATS_LIST), (sr, "RETRY_PAUSE", sr.RETRY_PAUSE)]
        sr.ATS_LIST, sr.RETRY_PAUSE = fake, 0
        self.addCleanup(self.restore)
        os.environ["FAKE_ARGV_LOG"] = self.argv_log
        self.addCleanup(os.environ.pop, "FAKE_ARGV_LOG", None)
        self.index = []

    def restore(self):
        for mod, name, value in self.patches:
            setattr(mod, name, value)

    def add(self, source_id, code, **extra):
        with open(os.path.join(self.scripts, source_id + ".txt"), "w") as f:
            f.write(code)
        self.index = [s for s in self.index if s["id"] != source_id]
        self.index.append(dict({"id": source_id, "name": source_id.upper(), "url": "https://%s.example" % source_id,
                                "type": "board", "active": True}, **extra))
        with open(os.path.join(self.scripts, "index.json"), "w") as f:
            json.dump(self.index, f)

    def opts(self, **kw):
        base = dict(scripts=self.scripts, out=os.path.join(self.tmp, "out"), terms="ios", board_terms="", since=None, known=None,
                    workers=2, health=None, repair=None, no_playwright=True, only=None, accept=False, proof="",
                    approvals=self.approvals, detach=False, ids=[], all=False, id=None, url="", type="")
        base.update(kw)
        return argparse.Namespace(**base)

    def call(self, fn, **kw):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(self.opts(**kw))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def run_all(self, **kw):
        code, out, _ = self.call(sr.run, **kw)
        with open(os.path.join(self.tmp, "out", "script-results.json")) as f:
            return {r["id"]: r for r in json.load(f)}, out

    def ran(self):
        return os.path.exists(self.marker)

    def argv_calls(self):
        if not os.path.exists(self.argv_log):
            return []
        with open(self.argv_log) as f:
            return [json.loads(line) for line in f]


class BoardTermsTests(Base):
    CODE = "import json, os\nprint(json.dumps({'total': 1, 'jobs': [{'title': 'iOS ' + os.environ.get('KINGS_BOARD_TERMS', '-'), " \
           "'link': 'https://o/1'}]}))\n"

    def test_the_terms_for_large_boards_reach_the_reader_only_when_given(self):
        for given, seen in (("", "iOS -"), ("ios,swift", "iOS ios,swift")):
            with mock.patch.dict(os.environ):
                os.environ.pop("KINGS_BOARD_TERMS", None)
                self.add("own", self.CODE)
                self.call(sr.approve, ids=["own"])
                results, _ = self.run_all(board_terms=given)
            self.assertEqual(results["own"]["jobs"][0]["title"], seen)


class ApprovalTests(Base):
    def test_unapproved_script_never_executes(self):
        self.add("own", marker_script(self.marker))
        results, out = self.run_all()
        self.assertFalse(self.ran())
        self.assertEqual(results["own"]["pending-approval"], "new")
        self.assertNotIn("error", results["own"])
        self.assertIn("1 pending approval", out)

    def test_approved_script_runs(self):
        self.add("own", marker_script(self.marker))
        self.assertEqual(self.call(sr.approve, ids=["own"])[1].strip(), "approved 1 script")
        results, _ = self.run_all()
        self.assertTrue(self.ran())
        self.assertEqual([j["link"] for j in results["own"]["jobs"]], ["https://o/1"])

    def test_changed_content_needs_approval_again(self):
        self.add("own", marker_script(self.marker))
        self.call(sr.approve, ids=["own"])
        self.add("own", marker_script(self.marker) + "# one more line\n")
        results, _ = self.run_all()
        self.assertFalse(self.ran())
        self.assertEqual(results["own"]["pending-approval"], "changed")

    def test_ats_list_lines_run_without_approval(self):
        self.add("board", "# a board\nats_list https://boards.example/acme\n")
        results, _ = self.run_all()
        self.assertEqual(results["board"]["total"], 3)
        self.assertEqual(len(self.argv_calls()), 1)

    def test_bad_ats_list_arguments_are_refused(self):
        for line in ("ats_list --help", "ats_list https://a.example https://b.example", "ats_list acme",
                     "ats_list https://a.example\x00x", "ats_list -o https://a.example", "ats_list"):
            with self.subTest(line=line):
                self.add("bad", line + "\n")
                results, _ = self.run_all()
                self.assertIn("pending-approval", results["bad"])
                self.assertEqual(self.argv_calls(), [])

    def test_ats_boards_only_for_pure_ats_scripts(self):
        self.assertEqual(sr.ats_boards("ats_list https://a.example/x\nats_list https://b.example/y"),
                         ["https://a.example/x", "https://b.example/y"])
        self.assertIsNone(sr.ats_boards("import os\n"))
        self.assertIsNone(sr.ats_boards("ats_list https://a.example\nimport os\n"))
        with self.assertRaises(ValueError):
            sr.ats_boards("ats_list --x")

    def test_pending_lists_new_and_changed(self):
        self.add("a", marker_script(self.marker))
        self.add("b", marker_script(self.marker, total=2))
        self.add("c", "ats_list https://boards.example/c\n")
        self.call(sr.approve, ids=["b"])
        self.add("b", marker_script(self.marker, total=3))
        _, out, _ = self.call(sr.pending)
        self.assertEqual(sorted(out.splitlines()), ["a\tA\tnew", "b\tB\tchanged"])

    def test_show_prints_code_and_diff(self):
        self.add("a", "print('one')\n")
        self.call(sr.approve, ids=["a"])
        _, out, _ = self.call(sr.show, id="a")
        self.assertIn("approved on", out)
        self.add("a", "print('two')\n")
        _, out, _ = self.call(sr.show, id="a")
        self.assertIn("-print('one')", out)
        self.assertIn("+print('two')", out)
        self.assertIn("changed since it was approved", out)

    def test_approve_all_is_a_baseline_and_counts(self):
        self.add("a", marker_script(self.marker))
        self.add("b", "print(1)\n")
        self.add("board", "ats_list https://boards.example/c\n")
        self.add("off", "print(2)\n", active=False)
        self.assertEqual(self.call(sr.approve, all=True)[1].strip(), "approved 2 scripts")
        self.assertEqual(self.call(sr.approve, all=True)[1].strip(), "approved 0 scripts")
        self.assertEqual(self.call(sr.pending)[1].strip(), "no script waiting for approval")

    def test_approve_unknown_id_fails(self):
        self.add("a", "print(1)\n")
        code, _, err = self.call(sr.approve, ids=["nope"])
        self.assertEqual(code, 1)
        self.assertIn("nope", err)
        self.assertFalse(os.path.exists(self.approvals))

    def test_corrupt_approvals_fail_closed(self):
        self.add("own", marker_script(self.marker))
        self.add("board", "ats_list https://boards.example/c\n")
        for bad in ("{not json", '{"approved": []}', json.dumps(
                {"approved": {"own": {"sha256": "0" * 64, "date": "2026-01-01", "code": "print(1)"}}})):
            with self.subTest(bad=bad[:20]):
                with open(self.approvals, "w") as f:
                    f.write(bad)
                code, _, err = self.call(sr.run)
                self.assertEqual(code, 2)
                self.assertIn("corrupt", err)
                self.assertFalse(self.ran())
                self.assertEqual(self.argv_calls(), [])
                self.assertEqual(self.call(sr.approve, ids=["own"])[0], 2)
                self.assertEqual(self.call(sr.pending)[0], 2)

    def test_approvals_are_written_atomically_and_beside_the_scripts_folder(self):
        self.add("own", marker_script(self.marker))
        default = argparse.Namespace(scripts=self.scripts, approvals=None)
        self.assertEqual(sr.approvals_path(default), self.approvals)
        self.call(sr.approve, ids=["own"])
        self.assertEqual(os.listdir(os.path.dirname(self.approvals)).count("script-approvals.json"), 1)
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.approvals)) if f.endswith(".tmp")], [])
        with open(self.approvals) as f:
            entry = json.load(f)["approved"]["own"]
        self.assertEqual(entry["sha256"], sr.digest(marker_script(self.marker)))
        self.assertEqual(entry["code"], marker_script(self.marker))

    def test_pending_is_neither_repair_nor_health_failure(self):
        self.add("own", marker_script(self.marker))
        health, repair = os.path.join(self.tmp, "health.json"), os.path.join(self.tmp, "repair")
        with open(health, "w") as f:
            json.dump({"own": {"name": "OWN", "total": 40, "ok": "2026-01-01"}}, f)
        self.run_all(health=health, repair=repair)
        with open(health) as f:
            self.assertEqual(json.load(f), {"own": {"name": "OWN", "total": 40, "ok": "2026-01-01"}})
        self.assertEqual(os.listdir(repair) if os.path.isdir(repair) else [], [])

    def test_check_refuses_bad_ats_list_and_warns_before_running_code(self):
        bad = os.path.join(self.tmp, "bad.txt")
        with open(bad, "w") as f:
            f.write("ats_list --help\n")
        code, out, _ = self.call(sr.check, file=bad, terms="")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        own = os.path.join(self.tmp, "own.txt")
        with open(own, "w") as f:
            f.write(marker_script(self.marker))
        _, out, err = self.call(sr.check, file=own, terms="ios")
        self.assertTrue(self.ran())
        self.assertIn("nobody approved it", err)
        self.assertIn("total: 1", out)

    def test_check_of_an_ats_list_script_lists_the_whole_board_whatever_the_terms(self):
        src = os.path.join(self.tmp, "board.txt")
        with open(src, "w") as f:
            f.write("ats_list https://boards.example/c\n")
        self.call(sr.check, file=src, terms="ios")
        self.assertEqual(self.argv_calls(), [["https://boards.example/c"]])

    def test_set_never_approves(self):
        src = os.path.join(self.tmp, "new.txt")
        with open(src, "w") as f:
            f.write(marker_script(self.marker))
        ns = self.opts(id="own", file=src, name=None, url=None, type=None, category=None, off=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sr.set_script(ns)
        self.assertIn("approval", out.getvalue())
        self.assertFalse(os.path.exists(self.approvals))


class LinkedinReaderTests(Base):
    """The plugin's own `linkedin_jobs` lines: no approval, the terms reach the reader, a pause is its own result."""

    def fake_reader(self, out, log=True):
        path = os.path.join(self.tmp, "fake_li.py")
        with open(path, "w") as f:
            f.write("import json, os, sys\nopen(os.environ.get('FAKE_ARGV_LOG', os.devnull), 'a').write("
                    "json.dumps(sys.argv[1:]) + chr(10))\nprint(json.dumps(%r))\n" % (out,))
        self.patches.append((sr, "LINKEDIN_JOBS", sr.LINKEDIN_JOBS))
        sr.LINKEDIN_JOBS = path

    def line_file(self, text="linkedin_jobs\n"):
        path = os.path.join(self.tmp, "li.txt")
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_check_passes_the_terms_to_the_plugins_own_reader_and_does_not_warn_about_approval(self):
        self.fake_reader({"total": 1, "jobs": [{"title": "x", "link": "https://l/1"}]})
        _, out, err = self.call(sr.check, file=self.line_file(), terms="x")
        self.assertEqual(self.argv_calls()[0][:2], ["--terms", "x"])
        self.assertNotIn("nobody approved", err)
        self.assertIn("total: 1", out)

    def test_set_and_approve_treat_it_like_the_other_own_reader(self):
        src = self.line_file("linkedin_jobs location=Spain\n")
        ns = self.opts(id="li", file=src, name=None, url=None, type=None, category=None, off=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sr.set_script(ns)
        self.assertNotIn("approval", out.getvalue())
        self.assertEqual(self.call(sr.approve, all=True)[1].strip(), "approved 0 scripts")
        self.assertEqual(self.call(sr.approve, ids=["li"])[1].strip(), "approved 0 scripts")
        self.assertFalse(os.path.exists(self.approvals) and "li" in json.load(open(self.approvals))["approved"])

    def test_the_exemption_stays_strict(self):
        for code in ("linkedin_jobs\nimport os\n", "linkedin_jobs\nats_list https://a.example\n", "print(1)\n"):
            self.assertFalse(sr.own_reader(code), code)
        with self.assertRaises(ValueError):
            sr.own_reader("linkedin_jobs --x\n")

    def test_a_paused_run_is_neither_suspect_nor_repair_nor_a_new_health_total(self):
        self.fake_reader({"total": 0, "jobs": [{"title": "iOS Dev", "link": "https://l/1"}],
                          "incomplete": "LinkedIn refused", "paused": "HTTP 429 twice"})
        self.add("li", "linkedin_jobs\n")
        health, repair = os.path.join(self.tmp, "health.json"), os.path.join(self.tmp, "repair")
        with open(health, "w") as f:
            json.dump({"li": {"name": "LI", "total": 90, "ok": "2026-01-01"}}, f)
        results, out = self.run_all(health=health, repair=repair)
        r = results["li"]
        self.assertEqual(r["paused"], "HTTP 429 twice")
        self.assertNotIn("suspect", r)
        self.assertNotIn("incomplete", r)
        self.assertEqual([j["link"] for j in r["jobs"]], ["https://l/1"])       # what was read is kept as a card
        self.assertEqual(os.listdir(repair) if os.path.isdir(repair) else [], [])
        self.assertEqual(json.load(open(health))["li"]["total"], 90)
        self.assertIn("1 paused (LinkedIn)", out)
        self.assertIn("PAUSED: LI", out)
        self.assertIn("0 suspect", out)

    def test_a_linkedin_source_that_only_failed_to_connect_is_incomplete_not_paused(self):
        self.fake_reader({"total": 2, "jobs": [], "incomplete": "LinkedIn kept failing (HTTP 503); no pause written"})
        self.add("li", "linkedin_jobs\n")
        r = self.run_all()[0]["li"]
        self.assertIn("kept failing", r["incomplete"])
        self.assertNotIn("paused", r)

    def test_the_default_time_limit_is_600_seconds_for_linkedin_and_an_explicit_one_wins(self):
        self.assertEqual(sr.time_limit("linkedin_jobs\n"), 600)
        self.assertEqual(sr.time_limit("# timeout: 120\nlinkedin_jobs\n"), 120)
        self.assertEqual(sr.time_limit("ats_list https://a.example\n"), 180)
        self.assertEqual(sr.time_limit("print(1)\n"), 180)

    def test_each_line_carries_on_from_the_points_the_one_before_saved(self):
        path = os.path.join(self.tmp, "fake_li.py")
        with open(path, "w") as f:
            f.write("import json, os, sys\nlog = open(os.environ['FAKE_ARGV_LOG'], 'a')\n"
                    "log.write(os.environ.get('KINGS_RESUME', '-') + chr(10))\n"
                    "open(os.environ['KINGS_PROGRESS'], 'a').write(json.dumps({'resume': {sys.argv[5]: None}}) + chr(10))\n"
                    "print(json.dumps({'total': 0, 'jobs': []}))\n")
        self.patches.append((sr, "LINKEDIN_JOBS", sr.LINKEDIN_JOBS))
        sr.LINKEDIN_JOBS = path
        with tempfile.TemporaryDirectory() as scratch:
            env = sr.script_env(scratch, None, {"old": 5})
            sr.run_code("linkedin_jobs location=A\nlinkedin_jobs location=B\n", scratch, env, "t")
        first, second = [line.strip() for line in open(self.argv_log)]
        self.assertEqual(json.loads(first), {"old": 5})
        self.assertEqual(json.loads(second), {"remote": None})


class InheritedResumeTests(Base):
    """A scheduler may export its own KINGS_RESUME; a script only gets the runner's."""
    CODE = ("import json, os\nseen = os.environ.get('KINGS_RESUME', 'none')\n"
            "print(json.dumps({'total': 1, 'jobs': [{'title': seen, 'link': 'https://a.example/1'}]}))\n")

    def seen(self, env):
        with tempfile.TemporaryDirectory() as scratch, mock.patch.dict(os.environ, KINGS_RESUME="0"):
            return sr.run_code(self.CODE, scratch, env(scratch) if env else None)[1][0]["title"]

    def test_the_schedulers_value_never_reaches_a_script(self):
        self.assertEqual(self.seen(lambda s: sr.script_env(s, None, None)), "none")
        self.assertEqual(self.seen(None), "none")

    def test_check_does_not_pass_it_either(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "script.py")
            with open(path, "w") as f:
                f.write(self.CODE)
            done = subprocess.run([sys.executable, "-I", RUNNER, "check", path, "--terms", "none"], text=True,
                                  capture_output=True, env=dict(os.environ, KINGS_RESUME="0"))
        self.assertIn("none", done.stdout, done.stderr)

    def test_the_runners_own_point_does(self):
        self.assertEqual(self.seen(lambda s: sr.script_env(s, None, {"page": 3})), '{"page": 3}')


class ListCompletenessTests(Base):
    def test_terms_are_passed_to_ats_list(self):
        self.add("board", "ats_list https://boards.example/acme\n")
        results, _ = self.run_all(terms="ios,swift")
        self.assertEqual(self.argv_calls(), [["https://boards.example/acme", "--terms", "ios,swift"]])
        # The runner still filters by whole words afterwards: "Biosciences" never matches "ios".
        self.assertEqual([j["title"] for j in results["board"]["jobs"]], ["iOS Engineer"])
        self.assertEqual(results["board"]["total"], 3)

    def test_ats_list_incomplete_is_marked_not_complete(self):
        self.add("big", "ats_list https://big.example/acme\n")
        results, out = self.run_all()
        self.assertIn("1000", results["big"]["incomplete"])
        self.assertNotIn("error", results["big"])
        self.assertIn("1 incomplete", out)

    def test_own_script_with_fewer_jobs_than_total_is_not_marked(self):
        # An aggregator may count the whole site and list only what it searched.
        self.add("own", marker_script(self.marker, total=5))
        self.call(sr.approve, ids=["own"])
        results, _ = self.run_all()
        self.assertNotIn("incomplete", results["own"])
        self.assertEqual(len(results["own"]["jobs"]), 1)

    def test_own_script_can_say_its_list_is_incomplete(self):
        code = 'import json\nprint(json.dumps({"total": 9, "jobs": [], "incomplete": "page 2 failed"}))\n'
        self.add("own", code)
        self.call(sr.approve, ids=["own"])
        results, _ = self.run_all()
        self.assertEqual(results["own"]["incomplete"], "page 2 failed")

    def test_complete_list_has_no_mark(self):
        self.add("own", marker_script(self.marker))
        self.call(sr.approve, ids=["own"])
        results, _ = self.run_all()
        self.assertNotIn("incomplete", results["own"])


class ReaderTests(unittest.TestCase):
    def test_every_ats_list_reader_that_can_stop_early_flags_it(self):
        path = os.path.join(ROOT, "skills", "job-sweep", "scripts", "ats_list.py")
        spec = importlib.util.spec_from_file_location("ats_list", path)
        ats = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ats)
        pages = {"1": {"data": [{"id": 1, "title": "iOS"}], "totalPages": 2}}
        ats.get_json = lambda url, *a: pages.get(url.rsplit("page=", 1)[-1])
        del ats.INCOMPLETE[:]
        jobs = ats.solides("acme")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(ats.INCOMPLETE), 1)

        def workday_page(url, *a, **kw):
            body = json.loads(a[a.index("-d") + 1])
            return {"total": 1500, "jobPostings": [{"title": "t", "externalPath": "/j/%d" % body["offset"]}]}
        ats.get_json = workday_page
        ats.WORKDAY_GAP = 0
        del ats.INCOMPLETE[:]
        jobs, total = ats.workday("acme.wd1.myworkdayjobs.com/site")
        self.assertEqual(total, 1500)
        self.assertTrue(any("1000" in why for why in ats.INCOMPLETE))


class BehaviourTests(Base):
    def approve_add(self, source_id, code, **extra):
        self.add(source_id, code, **extra)
        self.call(sr.approve, ids=[source_id])

    def test_terms_reach_a_python_script_in_run_and_check(self):
        code = ('import json, os\n'
                'print(json.dumps({"total": 1, "jobs": [{"title": os.environ["KINGS_TERMS"], "link": "https://t/1"}]}))\n')
        self.approve_add("search", code)
        results, _ = self.run_all(terms="ios,swift")
        self.assertEqual(results["search"]["jobs"][0]["title"], "ios,swift")
        path = os.path.join(self.tmp, "s.py")
        with open(path, "w") as f:
            f.write(code)
        _, out, _ = self.call(sr.check, file=path, terms="ios,swift")
        self.assertIn("ios,swift", out)

    def test_terms_option_beats_a_kings_terms_already_in_the_shell(self):
        code = ('import json, os\n'
                'print(json.dumps({"total": 1, "jobs": [{"title": os.environ["KINGS_TERMS"], "link": "https://t/1"}]}))\n')
        self.approve_add("search", code)
        with mock.patch.dict(os.environ, {"KINGS_TERMS": "stale"}):
            results, _ = self.run_all(terms="ios,swift")
        self.assertEqual(results["search"]["jobs"][0]["title"], "ios,swift")

    def progress(self):
        with open(os.path.join(self.tmp, "out", "run-progress.json")) as f:
            return json.load(f)

    def test_progress_counts_every_source_run_and_the_second_try(self):
        self.add("a", "ats_list https://jobs.lever.co/a\n")
        self.approve_add("broken", "print('no json')\n")
        self.add("waiting", "print('never run')\n")
        self.run_all()
        state = self.progress()
        self.assertEqual({k: state[k] for k in ("read", "total", "retry", "reading", "finished")},
                         {"read": 2, "total": 2, "retry": {"read": 1, "total": 1}, "reading": [], "finished": True})

    def test_progress_moves_while_the_run_is_on(self):
        seen = []
        real = sr.Progress.save
        with mock.patch.object(sr.Progress, "save", lambda p: (real(p), seen.append(self.progress()["read"]))):
            for name in ("a", "b", "c"):
                self.add(name, "ats_list https://jobs.lever.co/%s\n" % name)
            self.run_all()
        self.assertEqual(sorted(set(seen)), [0, 1, 2, 3])
        self.assertEqual(seen, sorted(seen))

    def test_a_progress_that_cannot_be_written_never_stops_the_run(self):
        self.add("a", "ats_list https://jobs.lever.co/a\n")
        os.makedirs(os.path.join(self.tmp, "out", "run-progress.json"))
        results, _ = self.run_all()
        self.assertEqual(results["a"]["total"], 3)

    def stop_after(self, wanted, **kw):
        """Runs until `wanted` was read, then dies as a killed run would."""
        real = sr.save_json

        def dying(path, data):
            if path.endswith("script-results.json"):
                raise KeyboardInterrupt
            real(path, data)
        path = os.path.join(self.scripts, "index.json")
        real(path, [s for s in self.index if s["id"] in wanted])
        with mock.patch.object(sr, "save_json", dying), self.assertRaises(KeyboardInterrupt):
            self.call(sr.run, **kw)
        real(path, self.index)

    def test_a_stopped_run_goes_on_from_what_it_read(self):
        self.approve_add("a", marker_script(self.marker))
        self.add("b", "ats_list https://jobs.lever.co/b\n")
        self.stop_after(["a"])
        results, out = self.run_all()
        with open(self.marker) as f:
            self.assertEqual(f.read(), "ran\n")
        self.assertEqual(set(results), {"a", "b"})
        self.assertEqual(len(results["a"]["jobs"]), 1)
        self.assertIn("1 sources already read", out)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "out", "finished.jsonl")))

    def test_a_stopped_run_with_other_terms_is_read_again(self):
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["a"])
        self.run_all(terms="ios,swift")
        with open(self.marker) as f:
            self.assertEqual(f.read(), "ran\nran\n")

    def test_a_cut_line_and_a_failure_are_read_again(self):
        tries = os.path.join(self.tmp, "tries")
        self.approve_add("broken", "open(%r, 'a').write('x')\nprint('no json')\n" % tries)
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["broken", "a"])
        with open(tries) as f:
            before = len(f.read())
        with open(os.path.join(self.tmp, "out", "finished.jsonl"), "a") as f:
            f.write('\n[["ios", null, "x"], {"id": "a", "jo')
        with open(os.path.join(self.tmp, "out", "finished.jsonl"), "ab") as f:
            f.write(b"caf\xc3")
        results, _ = self.run_all()
        self.assertIn("error", results["broken"])
        with open(tries) as f:
            self.assertGreater(len(f.read()), before)
        with open(self.marker) as f:
            self.assertEqual(f.read(), "ran\n")

    def runs(self):
        with open(self.marker) as f:
            return f.read().count("ran")

    def test_another_window_or_another_script_is_read_again(self):
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["a"], since="2026-01-01")
        self.run_all(since="2026-01-02")
        self.assertEqual(self.runs(), 2)
        self.stop_after(["a"])
        self.approve_add("a", marker_script(self.marker) + "# changed\n")
        self.run_all()
        self.assertEqual(self.runs(), 4)

    def test_what_a_run_left_a_day_ago_is_read_again(self):
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["a"])
        os.utime(os.path.join(self.tmp, "out", "finished.jsonl"), (1, 1))
        self.run_all()
        self.assertEqual(self.runs(), 2)

    def test_a_resumed_run_drops_the_links_that_became_known_meanwhile(self):
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["a"])
        known = os.path.join(self.tmp, "known.md")
        with open(known, "w") as f:
            f.write("https://o/1\n")
        results, _ = self.run_all(known=[known])
        self.assertEqual((results["a"]["jobs"], results["a"]["known"]), ([], 1))

    def test_a_run_of_one_source_keeps_what_a_stopped_run_read(self):
        self.approve_add("a", marker_script(self.marker))
        self.stop_after(["a"])
        self.call(sr.run, only=["a"])
        self.assertEqual(self.runs(), 2)
        self.run_all()
        self.assertEqual(self.runs(), 2)

    def test_a_second_run_on_the_same_folder_is_refused(self):
        self.approve_add("a", marker_script(self.marker))
        os.makedirs(os.path.join(self.tmp, "out"))
        sr.save_json(os.path.join(self.tmp, "out", "run-progress.json"), {"read": 0, "total": 1, "pid": 1})
        with mock.patch.object(sr, "alive", lambda pid: True):
            self.assertEqual(self.call(sr.run)[0], 2)
        self.assertFalse(os.path.exists(self.marker))
        self.assertFalse(sr.alive(os.getpid()))  # a process that is not a run

    def test_the_progress_names_the_source_being_read_and_how_long_it_may_take(self):
        progress = sr.Progress(os.path.join(self.tmp, "p.json"), 1)
        progress.start("Slow Board", 1200)
        state = sr.load_json(os.path.join(self.tmp, "p.json"), {})
        self.assertEqual((state["reading"], state["patience"]), (["Slow Board"], 1200))
        progress.start("Quick Board", 180)
        self.assertEqual(progress.state["patience"], 1200)

    def test_a_paused_source_is_read_again_by_the_run_that_goes_on(self):
        finished = sr.Finished(os.path.join(self.tmp, "f.jsonl"), {"a": "x"}, argparse.Namespace(terms="ios", board_terms="", since=None, only=None))
        finished.add({"id": "a", "jobs": [], "paused": "today"}, 1)
        self.assertFalse(os.path.exists(finished.path))

    def test_stalled_counts_from_the_last_source_not_from_the_call(self):
        state = {"read": 1, "total": 3, "pid": 1, "reading": ["Slow"], "patience": 6000, "moved": time.time() - 7000}
        self.assertEqual(self.wait_for(state, at_most=0)[0], 3)
        self.assertEqual(self.wait_for(dict(state, moved=time.time() - 6000), at_most=0)[0], 4)

    def test_a_malformed_line_is_the_error_of_its_source_only(self):
        self.assertEqual(sr.most_time("ats_list acme extra\n"), sr.SCRIPT_TIMEOUT)
        self.assertEqual(sr.most_time("ats_list https://jobs.lever.co/a\nats_list https://jobs.lever.co/b\n"), 2 * sr.SCRIPT_TIMEOUT)

    def test_a_detached_run_leads_its_own_group_and_is_not_started_twice(self):
        self.approve_add("a", "import time\ntime.sleep(30)\n")
        out = os.path.join(self.tmp, "out")
        argv = ["sources_run.py", "run", "--scripts", self.scripts, "--out", out, "--terms", "ios",
                "--approvals", self.approvals, "--no-playwright", "--detach"]
        with mock.patch.object(sys, "argv", argv):
            self.call(sr.run, detach=True)
            pid = self.progress()["pid"]
            self.addCleanup(lambda: os.killpg(pid, 9))
            self.assertEqual(os.getpgid(pid), pid)
            self.assertIn("already running", self.call(sr.run, detach=True)[1])
        self.assertEqual(self.progress()["pid"], pid)

    def test_a_plain_run_drops_the_log_of_an_earlier_one(self):
        self.add("a", "ats_list https://jobs.lever.co/a\n")
        log = os.path.join(self.tmp, "out", "run.log")
        os.makedirs(os.path.dirname(log))
        open(log, "w").close()
        self.run_all()
        self.assertFalse(os.path.exists(log))

    def test_a_blocked_ip_ends_the_workday_boards_early(self):
        with open(sr.ATS_LIST, "w") as f:
            f.write('import os\nopen(os.environ["FAKE_ARGV_LOG"], "a").write("x")\nprint(\'{"error": "blocked"}\')\n')
        for i in range(30):
            self.add("w%d" % i, "ats_list https://w%d.wd1.myworkdayjobs.com/x\n" % i)
        repair = os.path.join(self.tmp, "repair")
        os.makedirs(repair)
        results, _ = self.run_all(repair=repair)
        with open(self.argv_log) as f:
            self.assertLessEqual(len(f.read()), (sr.REFUSED_IN_A_ROW + sr.WORKDAY_READERS))
        self.assertTrue(all("error" in r and r["jobs"] == [] for r in results.values()))
        broken = {r["id"] for r in results.values() if "not_tried" not in r}
        self.assertEqual({f[:-5] for f in os.listdir(repair)}, broken)

    def test_dead_workday_boards_among_healthy_ones_never_stop_the_second_try(self):
        with open(sr.ATS_LIST, "w") as f:
            f.write("""import json, os, sys
seen = sys.argv[1].replace("/", "_")
path = os.path.join(%r, seen)
first = not os.path.exists(path)
open(path, "w").close()
if "dead" in seen or ("flaky" in seen and first):
    print(json.dumps({"error": "no answer"}))
else:
    print(json.dumps({"total": None, "jobs": [{"title": "iOS Dev", "link": sys.argv[1]}]}))
""" % self.tmp)
        with mock.patch.object(sr, "WORKDAY_READERS", 1):
            for i in range(10):
                self.add("dead%d" % i, "ats_list https://dead%d.wd1.myworkdayjobs.com/x\n" % i)
                self.add("fine%d" % i, "ats_list https://fine%d.wd1.myworkdayjobs.com/x\n" % i)
            self.add("flaky", "ats_list https://flaky.wd1.myworkdayjobs.com/x\n")
            results, _ = self.run_all()
        self.assertEqual(len(results["flaky"]["jobs"]), 1)
        self.assertFalse([r for r in results.values() if "not_tried" in r])

    def wait_for(self, state, alive=True, **kw):
        os.makedirs(os.path.join(self.tmp, "out"), exist_ok=True)
        sr.save_json(os.path.join(self.tmp, "out", "run-progress.json"), state)
        with mock.patch.object(sr, "WAIT_POLL", 0), mock.patch.object(sr, "alive", lambda pid: alive):
            return self.call(sr.wait, **dict({"stalled": 1, "at_most": 1}, **kw))[:2]

    def test_wait_tells_finished_stopped_stalled_and_still_working(self):
        going = {"read": 1, "total": 3, "pid": os.getpid(), "reading": ["Slow Board"]}
        self.assertEqual(self.wait_for(dict(going, finished=True))[0], 0)
        code, out = self.wait_for(going, alive=False)
        self.assertEqual((code, "STOPPED" in out), (3, True))
        code, out = self.wait_for(dict(going, read=0, total=0), alive=False)
        self.assertEqual((code, "NOT STARTED" in out), (2, True))
        self.assertEqual(self.wait_for(dict(going, patience=600), stalled=0, at_most=0)[0], 4)
        code, out = self.wait_for(going, stalled=0)
        self.assertEqual((code, "STALLED" in out, "Slow Board" in out), (3, True, True))
        self.assertEqual(self.wait_for(going, at_most=0)[0], 4)

    def test_a_run_that_ends_between_the_two_looks_is_finished(self):
        path = os.path.join(self.tmp, "out", "run-progress.json")
        going = {"read": 1, "total": 1, "pid": 1}

        def ends(pid):
            sr.save_json(path, dict(going, finished=True))
            return False
        sr.save_json(path, going)
        with mock.patch.object(sr, "alive", ends):
            self.assertEqual(self.call(sr.wait, stalled=1, at_most=1)[0], 0)

    def test_a_detached_run_ends_on_its_own(self):
        self.approve_add("a", marker_script(self.marker))
        out = os.path.join(self.tmp, "out")
        argv = ["sources_run.py", "run", "--scripts", self.scripts, "--out", out, "--terms", "ios",
                "--approvals", self.approvals, "--no-playwright", "--detach"]
        with mock.patch.object(sys, "argv", argv):
            self.call(sr.run, detach=True)
        with mock.patch.object(sr, "WAIT_POLL", 0.1):
            code, log, _ = self.call(sr.wait, stalled=1, at_most=1)
        self.assertEqual(code, 0)
        self.assertIn("1 sources by script: 1 ok", log)

    def test_a_board_that_was_searched_not_counted_is_never_suspect(self):
        null = 'import json\nprint(json.dumps({"total": None, "jobs": [{"title": "iOS", "link": "https://o/1"}]}))\n'
        with open(sr.ATS_LIST, "w") as f:
            f.write(null)
        self.add("a", "ats_list https://a.wd1.myworkdayjobs.com/x\n")
        self.approve_add("own", null)
        health = os.path.join(self.tmp, "health.json")
        sr.save_json(health, {"a": {"name": "A", "total": 500, "ok": "2026-01-01"}})
        results, out = self.run_all(health=health)
        self.assertNotIn("suspect", results["a"])
        self.assertNotIn("total", results["a"])
        self.assertIn("2 ok", out)
        self.assertNotIn("error", results["own"])
        self.assertEqual(sr.load_json(health, {})["a"]["total"], 500)

    def test_an_own_script_that_searched_is_never_suspect_over_an_old_count(self):
        self.approve_add("own", 'import json\nprint(json.dumps({"total": None, "jobs": []}))\n')
        health = os.path.join(self.tmp, "health.json")
        sr.save_json(health, {"own": {"name": "OWN", "total": 500, "ok": "2026-01-01"}})
        repair = os.path.join(self.tmp, "repair")
        results, out = self.run_all(health=health, repair=repair)
        self.assertFalse({"error", "suspect", "total", "unconfirmed"} & set(results["own"]))
        self.assertIn("1 ok", out)
        self.assertFalse(os.path.exists(os.path.join(repair, "own.json")))

    def test_an_answer_with_no_total_key_is_still_broken(self):
        self.approve_add("own", 'print(\'{"jobs": []}\')\n')
        results, _ = self.run_all()
        self.assertIn("total", results["own"]["error"])

    def test_fronts_split_the_progress_and_count_a_recovered_source_as_read(self):
        with mock.patch.object(sr, "OWN_FRONT", 2):
            for name, cluster in (("a", "wd1"), ("b", "wd1"), ("c", "wd3")):
                self.add(name, "ats_list https://%s.%s.myworkdayjobs.com/x\n" % (name, cluster))
            self.add("d", "ats_list https://jobs.lever.co/d\n")
            self.approve_add("broken", "print('no json')\n")
            self.approve_add("flaky", "import os\nif os.path.exists(%r): print('{\"total\": 0, \"jobs\": []}')\nopen(%r, 'w')\n"
                             % (self.marker, self.marker))
            _, out = self.run_all()
        fronts = [(f["name"], f["read"], f["total"], f["failed"]) for f in self.progress()["fronts"]]
        self.assertEqual(fronts, [("Workday (other servers)", 1, 1, 0), ("Workday wd1", 2, 2, 0), ("Other sources", 3, 3, 1)])
        self.assertIn("FRONT: Workday wd1 — 2 of 2 sources", out)

    def test_fronts_of_a_resumed_run_count_what_was_already_read(self):
        self.add("a", "ats_list https://jobs.lever.co/a\n")
        self.add("b", "ats_list https://jobs.lever.co/b\n")
        self.stop_after(["a"])
        self.run_all()
        front = self.progress()["fronts"][0]
        self.assertEqual((front["read"], front["total"]), (2, 2))

    def test_a_workday_board_has_more_time_than_another(self):
        self.assertEqual(sr.time_limit("ats_list https://a.wd1.myworkdayjobs.com/x\n"), sr.WORKDAY_TIMEOUT)
        self.assertEqual(sr.time_limit("ats_list https://jobs.lever.co/a\n"), sr.SCRIPT_TIMEOUT)

    def test_every_form_of_a_workday_address_is_recognized(self):
        for code in ("https://a.wd5.myworkdayjobs.com/x", "https://wd5.myworkdaysite.com/recruiting/a/x",
                     'f"https://{tenant}.wd5.myworkdayjobs.com"', "https://A.WD5.MyWorkdayJobs.com/x"):
            self.assertEqual(sr.LANE.search(code).group(1).lower(), "wd5", code)

    def test_workday_clusters_are_spread_over_the_run_and_read_by_few(self):
        order = sr.spread([("a", i) for i in range(4)] + [("b", i) for i in range(2)], lambda s: s[0])
        self.assertEqual([s[0] for s in order], ["a", "b", "a", "a", "b", "a"])
        self.assertEqual(sr.spread([], len), [])
        for i in (0, 3, 6, 1, 4, 7, 2, 5, 8):
            self.add("w%d" % i, "ats_list https://w%d.wd%d.myworkdayjobs.com/x\n" % (i, i % 3))
        now, most, lock, real, first = [0], [0], threading.Lock(), sr.run_one, []

        def one(*a):
            with lock:
                first.append(int(a[0]["id"][1]) % 3)
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.02)
            result = real(*a)
            with lock:
                now[0] -= 1
            return result
        with mock.patch.object(sr, "run_one", one):
            results, _ = self.run_all()
        self.assertEqual(len(results), 9)
        self.assertLessEqual(most[0], sr.WORKDAY_READERS)
        first.clear()
        with mock.patch.object(sr, "run_one", one), mock.patch.object(sr, "WORKDAY_READERS", 1):
            self.run_all()
        self.assertEqual(set(first[:3]), {0, 1, 2})

    def test_the_retry_reads_a_workday_cluster_one_board_at_a_time(self):
        lanes = []
        real = sr.by_site
        own = mock.patch.object(sr, "OWN_FRONT", 2)
        own.start()
        self.addCleanup(own.stop)
        for name, cluster in (("a", "wd1"), ("a2", "wd1"), ("b", "wd5"), ("c", "wd3")):
            url = "https://%s.%s.myworkdayjobs.com/x" % (name, cluster)
            self.approve_add(name, "# %s\nprint('no json')\n" % url, url=url)
        with mock.patch.object(sr, "by_site", lambda src, key, *a: (lanes.append({key(s) for s in src}), real(src, key, *a))[1]):
            self.run_all()
        self.assertEqual(lanes, [set(), {"Workday wd1", "Workday (other servers)"}])

    def test_normalize_ignores_session_and_view_parameters(self):
        base = sr.normalize("https://careers.example.com/job?id=1")
        for extra in ("locale=en_US", "jsessionid=ABC", "sessionid=9", "page=2", "sort=date", "q=ios", "query=ios",
                      "keyword=ios", "keywords=ios", "location=Remote", "_s.crb=abc%3D"):
            self.assertEqual(base, sr.normalize("https://careers.example.com/job?id=1&" + extra), extra)

    def test_normalize_keeps_a_posting_id_whatever_it_is_called(self):
        a = sr.normalize("https://careers.example.com/job?jobReferenceCode=123")
        b = sr.normalize("https://careers.example.com/job?jobReferenceCode=124")
        self.assertNotEqual(a, b)

    def test_normalize_drops_tracking_parameters(self):
        base = sr.normalize("https://www.example.com/job/1/?id=9")
        self.assertEqual(base, sr.normalize("http://example.com/job/1?id=9&utm_source=x&gh_src=y&source=z&ref=w&trk=1"))

    def test_links_differing_by_id_are_not_known_from_each_other(self):
        self.approve_add("ids", 'import json\nprint(json.dumps({"total": 2, "jobs": [{"title": "iOS A", '
                         '"link": "https://c.example/job?code=1"}, {"title": "iOS B", "link": "https://c.example/job?code=2"}]}))\n')
        known = os.path.join(self.tmp, "known.md")
        with open(known, "w") as f:
            f.write("https://c.example/job?code=1&utm_medium=mail\n")
        results, _ = self.run_all(known=[known])
        self.assertEqual([j["link"] for j in results["ids"]["jobs"]], ["https://c.example/job?code=2"])
        self.assertEqual(results["ids"]["known"], 1)

    def test_term_filter_matches_whole_words_any_case(self):
        match = sr.term_filter("ios,swift")
        self.assertTrue(match("Senior IOS Engineer"))
        self.assertTrue(match("Swift/iOS dev"))
        self.assertFalse(match("Biosciences"))
        self.assertTrue(sr.term_filter("")("anything"))

    def test_term_filter_matches_plurals_and_either_separator_like_the_targeting(self):
        match = sr.term_filter("nurse,full stack,rn")
        for title in ("Registered Nurses", "Nurse", "Full-Stack Lead", "RN - Night"):
            self.assertTrue(match(title), title)
        self.assertFalse(match("Nursery Assistant"))
        self.assertFalse(match("RNs"))  # under 4 letters an "s" makes another word

    def test_failure_is_retried_and_resumes_where_it_stopped(self):
        code = ('import json, os, sys\n'
                'if "KINGS_RESUME" not in os.environ:\n'
                '    open(os.environ["KINGS_PROGRESS"], "a").write(json.dumps({"jobs": [{"title": "iOS A", '
                '"link": "https://x/1"}], "resume": {"page": 2}}) + "\\n")\n'
                '    print(json.dumps({"error": "boom"})); sys.exit(1)\n'
                'print(json.dumps({"total": 2, "jobs": [{"title": "iOS B", "link": "https://x/2"}]}))\n')
        self.approve_add("flaky", code)
        results, out = self.run_all()
        r = results["flaky"]
        self.assertNotIn("error", r)
        self.assertTrue(r["retried"])
        self.assertEqual(r["first_error"], "bad output: boom")
        self.assertEqual(sorted(j["link"] for j in r["jobs"]), ["https://x/1", "https://x/2"])
        self.assertIn("RECOVERED", out)

    def test_script_that_always_fails_keeps_what_it_read(self):
        code = ('import json, os, sys\n'
                'open(os.environ["KINGS_PROGRESS"], "a").write(json.dumps({"jobs": [{"title": "iOS A", '
                '"link": "https://x/1"}], "resume": {"page": 2}}) + "\\n")\n'
                'print(json.dumps({"error": "boom"})); sys.exit(1)\n')
        self.approve_add("broken", code)
        repair = os.path.join(self.tmp, "repair")
        results, out = self.run_all(repair=repair)
        r = results["broken"]
        self.assertIn("error", r)
        self.assertEqual(r["partial"]["resume"], {"page": 2})
        self.assertEqual([j["link"] for j in r["jobs"]], ["https://x/1"])
        self.assertTrue(os.path.exists(os.path.join(repair, "broken.json")))
        self.assertIn("FAILED", out)

    def test_far_fewer_openings_than_usual_is_suspect(self):
        self.approve_add("drop", marker_script(self.marker, total=1))
        health, repair = os.path.join(self.tmp, "health.json"), os.path.join(self.tmp, "repair")
        with open(health, "w") as f:
            json.dump({"drop": {"name": "DROP", "total": 40, "ok": "2026-01-01"}}, f)
        results, _ = self.run_all(health=health, repair=repair)
        self.assertIn("suspect", results["drop"])
        with open(os.path.join(repair, "drop.json")) as f:
            self.assertEqual(json.load(f)["kind"], "suspect")
        with open(health) as f:
            self.assertEqual(json.load(f)["drop"]["total"], 40)

    def health_run(self, entry, total=0, **opts):
        self.approve_add("zero", marker_script(self.marker, total=total))
        health, repair = os.path.join(self.tmp, "health.json"), os.path.join(self.tmp, "repair")
        if entry is not None:
            with open(health, "w") as f:
                json.dump({"zero": entry}, f)
        results, out = self.run_all(health=health, repair=repair, **opts)
        queue = os.path.join(repair, "zero.json")
        with open(health) as f:
            kept = json.load(f)["zero"]
        with open(queue) if os.path.exists(queue) else contextlib.nullcontext() as f:
            return results["zero"], kept, json.load(f) if f else None, out

    @staticmethod
    def ago(days):
        return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

    def test_an_empty_board_is_named_and_queued_after_a_few_days(self):
        result, kept, queued, out = self.health_run(None)
        self.assertTrue(result["unconfirmed"])
        self.assertIsNone(queued)
        self.assertIn("ZERO", out.split("empty boards nobody confirmed", 1)[1])
        _, _, queued, _ = self.health_run({"total": 0, "zero_since": self.ago(sr.EMPTY_DAYS)})
        self.assertEqual(queued["kind"], "empty")
        _, _, queued, _ = self.health_run({"total": 0, "zero_since": self.ago(9)})
        self.assertEqual(queued["kind"], "empty", "reading 0 again must not clear the queue")
        _, kept, queued, _ = self.health_run({"total": 0, "zero_since": self.ago(9)}, total=1)
        self.assertIsNone(queued)
        self.assertNotIn("zero_since", kept)

    def test_zero_is_accepted_only_with_a_proof_and_for_a_while(self):
        good = {"total": 100, "ok": self.ago(1)}
        result, kept, queued, _ = self.health_run(good, accept=True, only=["zero"])
        self.assertIn("suspect", result)
        self.assertEqual((kept["total"], queued["kind"]), (100, "suspect"))
        result, kept, queued, _ = self.health_run(good, accept=True, only=["zero"], proof="page says no openings")
        self.assertNotIn("unconfirmed", result)
        self.assertEqual((kept["total"], kept["proof"], queued), (0, "page says no openings", None))
        proven = {"total": 0, "zero_since": self.ago(90), "proof": "page", "proof_on": self.ago(5)}
        self.assertNotIn("unconfirmed", self.health_run(proven)[0])
        self.assertEqual(self.health_run(dict(proven, proof_on=self.ago(sr.PROOF_DAYS)))[2]["kind"], "empty")

    def test_only_a_few_empty_boards_enter_the_queue_per_run(self):
        ids = ["z%d" % i for i in range(sr.EMPTY_PER_RUN + 2)]
        for i in ids:
            self.approve_add(i, marker_script(self.marker, total=0))
        health, repair = os.path.join(self.tmp, "health.json"), os.path.join(self.tmp, "repair")
        with open(health, "w") as f:
            json.dump({i: {"total": 0, "zero_since": self.ago(9)} for i in ids}, f)
        self.run_all(health=health, repair=repair)
        self.assertEqual(len(os.listdir(repair)), sr.EMPTY_PER_RUN)
        self.run_all(health=health, repair=repair)
        self.assertEqual(len(os.listdir(repair)), len(ids))

    def test_known_links_are_counted_and_left_out(self):
        self.approve_add("own", marker_script(self.marker))
        known = os.path.join(self.tmp, "pipeline.md")
        with open(known, "w") as f:
            f.write("seen https://www.o/1/ already")
        results, _ = self.run_all(known=[known])
        self.assertEqual((results["own"]["jobs"], results["own"]["known"]), ([], 1))


def answer(total, jobs=0):
    listed = [{"title": "iOS Dev", "link": "https://o/%d" % i} for i in range(jobs)]
    return "print(%r)\n" % json.dumps({"total": total, "jobs": listed})


def ago(days):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class BlankReadTests(Base):
    """An own script that lists no job without saying the board is empty: counted by day, then probed."""

    approve_add = BehaviourTests.approve_add

    def setUp(self):
        super().setUp()
        self.health = os.path.join(self.tmp, "health.json")
        self.repair = os.path.join(self.tmp, "repair")
        self.queued = os.path.join(self.repair, "own.json")
        self.seen = os.path.join(self.tmp, "seen")

    def script(self, total=None, probe="1", listing="0"):
        """A search that lists `listing` jobs for the run's terms and does `probe` for the probe's."""
        return ("import json, os\nterms, since = os.environ['KINGS_TERMS'], os.environ.get('KINGS_SINCE', '')\n"
                "open(%r, 'a').write(terms + '|' + since + '\\n')\n"
                "n = %s if terms.startswith('manager') else %s\n"
                "print(json.dumps({'total': %r, 'jobs': [{'title': 'ios', 'link': 'https://o/%%d' %% i} "
                "for i in range(n)]}))\n" % (self.seen, probe, listing, total))

    def before(self, **entry):
        """The health entry an earlier day left: by default two days with no job."""
        entry = dict({"blank": 2, "blank_on": ago(1)}, **entry)
        sr.save_json(self.health, {"own": entry})

    def read(self, **kw):
        results, out = self.run_all(health=self.health, repair=self.repair, **kw)
        return results["own"], out

    def probes(self):
        if not os.path.exists(self.seen):
            return []
        with open(self.seen) as f:
            return [line for line in f.read().splitlines() if line.startswith("manager")]

    def kept(self):
        return sr.load_json(self.health, {})["own"]

    def test_runs_of_the_same_day_count_once(self):
        self.approve_add("own", self.script())
        for _ in range(4):
            result, out = self.read()
        self.assertEqual((self.kept()["blank"], self.probes()), (1, []))
        self.assertNotIn("ok", self.kept())
        self.assertIn("1 scripts listed no job (checked with broad terms after 3 days in a row)", out)
        with open(os.path.join(self.tmp, "out", "empty.tsv")) as f:
            self.assertEqual(f.read(), "")

    def test_a_quiet_field_passes_the_probe_and_is_left_alone_for_a_week(self):
        for total in (None, 5000):
            with self.subTest(total=total):
                self.before()
                open(self.seen, "w").close()
                self.approve_add("own", self.script(total))
                result, _ = self.read()
                self.assertEqual((result["jobs"], "suspect" in result), ([], False))
                self.assertEqual(self.probes(), [sr.PROBE_TERMS + ",ios|" + ago(30)])
                self.assertEqual((self.kept()["passed_on"], self.kept()["ok"]), (ago(0), ago(0)))
                self.assertNotIn("blank", self.kept())
                self.before(passed_on=ago(6), ok=ago(6))
                self.read()
                self.assertEqual((len(self.probes()), self.kept()["ok"]), (1, ago(6)))
                self.before(passed_on=ago(7))
                self.read()
                self.assertEqual(len(self.probes()), 2)

    def test_suspect_only_after_empty_probes_on_two_days(self):
        self.approve_add("own", self.script(probe="0"))
        self.before()
        for _ in range(2):
            result, _ = self.read()
        self.assertEqual(("suspect" in result, self.kept()["failed"]), (False, 1))
        self.assertFalse(os.path.exists(self.queued))
        self.before(failed=1, failed_on=ago(1))
        result, _ = self.read()
        self.assertIn("probes on 2 days", result["suspect"])
        self.assertEqual(sr.load_json(self.queued, {})["kind"], "suspect")

    def test_a_probe_that_fails_or_is_refused_concludes_nothing(self):
        slow = "# timeout: 1\nimport os, time\nif os.environ['KINGS_TERMS'].startswith('manager'): time.sleep(5)\n"
        refused = ("import os\nif os.environ['KINGS_TERMS'].startswith('manager'):\n"
                   "    print('{\"error\": \"HTTP 429\"}')\n    raise SystemExit(1)\n")
        for first in (slow, refused):
            with self.subTest(first=first):
                self.approve_add("own", first + "print('{\"total\": null, \"jobs\": []}')\n".replace("null", "7"))
                self.before(failed=1, failed_on=ago(1))
                result, _ = self.read()
                self.assertFalse({"suspect", "error"} & set(result))
                self.assertEqual((result["probe"], self.kept()["failed"], self.kept()["blank"]), ("unknown", 1, 3))

    def test_jobs_saved_as_progress_count_as_listed(self):
        self.approve_add("own", "import json, os\nif os.environ['KINGS_TERMS'].startswith('manager'):\n"
                                "    open(os.environ['KINGS_PROGRESS'], 'a').write(json.dumps("
                                "{'jobs': [{'title': 'a', 'link': 'https://o/1'}]}) + '\\n')\n"
                                "    raise SystemExit(1)\nprint(json.dumps({'total': 7, 'jobs': []}))\n")
        self.before()
        result, _ = self.read()
        self.assertEqual((result["probe"], result["jobs"], "blank" in self.kept()), ("listed", [], False))

    def test_the_probe_decides_at_once_whether_a_queued_repair_leaves(self):
        for probe, stays in (("0", True), ("2", False)):
            with self.subTest(probe=probe):
                sr.save_json(self.health, {"own": {"passed_on": ago(1)}})
                sr.save_json(self.queued, {"id": "own", "attempts": 1})
                self.approve_add("own", self.script(probe=probe))
                self.read()
                self.assertEqual(os.path.exists(self.queued), stays)

    def test_at_most_the_cap_is_probed_longest_empty_first(self):
        health = {}
        for i in range(4):
            self.approve_add("own%d" % i, self.script(probe="0"))
            health["own%d" % i] = {"blank": 2 + i, "blank_on": ago(1)}
        health["own0"].update(failed=2, failed_on=ago(1))  # already suspect, whether it has a turn or not
        sr.save_json(self.health, health)
        with mock.patch.object(sr, "MAX_PROBES", 2):
            results, _ = self.run_all(health=self.health)
        self.assertEqual(sorted(i for i, r in results.items() if "probe" in r), ["own2", "own3"])
        self.assertEqual(sorted(i for i, r in results.items() if "suspect" in r), ["own0"])

    def test_queued_repairs_then_the_longest_unprobed_take_the_probes(self):
        for i in range(4):
            self.approve_add("own%d" % i, self.script(probe="int('x')"))
        days = {"blank_on": ago(1)}
        sr.save_json(self.health, {"own0": dict(days, blank=9, probed_on=ago(1)),
                                   "own1": dict(days, blank=3, probed_on=ago(5)), "own2": dict(days, blank=3),
                                   "own3": dict(days, blank=1, probed_on=ago(0))})
        sr.save_json(os.path.join(self.repair, "own3.json"), {"id": "own3"})
        with mock.patch.object(sr, "MAX_PROBES", 2):
            results, _ = self.run_all(health=self.health, repair=self.repair)
            self.assertEqual(sorted(i for i, r in results.items() if "probe" in r), ["own2", "own3"])
            self.assertEqual(sr.load_json(self.health, {})["own2"]["probed_on"], ago(0))
            results, _ = self.run_all(health=self.health, repair=self.repair)
        self.assertEqual(sorted(i for i, r in results.items() if "probe" in r), ["own1", "own3"])

    def test_accepting_a_smaller_count_sticks(self):
        self.approve_add("own", self.script(total=100, probe="0"))
        sr.save_json(self.health, {"own": {"total": 500}})
        self.assertIn("suspect", self.read()[0])
        self.assertEqual(self.kept()["total"], 500)
        self.read(accept=True, only=["own"])
        self.assertEqual(self.kept()["total"], 100)
        self.assertNotIn("suspect", self.read()[0])

    def test_a_drop_in_the_count_is_flagged_while_no_job_is_ever_listed(self):
        self.approve_add("own", self.script(total=1000))
        self.read()
        self.assertEqual(self.kept()["total"], 1000)
        self.assertNotIn("ok", self.kept())
        self.approve_add("own", self.script(total=100))
        self.assertIn("100 openings, 1000", self.read()[0]["suspect"])

    def test_accept_holds_for_the_proof_days(self):
        self.approve_add("own", self.script(probe="0"))
        self.before(failed=2, failed_on=ago(1))
        sr.save_json(self.queued, {"id": "own"})
        result, _ = self.read(accept=True, only=["own"])
        self.assertEqual(("suspect" in result, self.probes(), self.kept()["accepted_on"]), (False, [], ago(0)))
        self.assertFalse(os.path.exists(self.queued))
        self.before(accepted_on=ago(sr.PROOF_DAYS - 1))
        result, _ = self.read()
        self.assertEqual(("suspect" in result, self.probes()), (False, []))
        self.before(accepted_on=ago(sr.PROOF_DAYS))
        self.read()
        self.assertEqual(len(self.probes()), 1)

    def test_a_listed_job_starts_the_count_again(self):
        self.approve_add("own", self.script(listing="1"))
        self.before(total=500, failed=1)
        self.read()
        self.assertEqual((self.probes(), self.kept()["total"], self.kept()["ok"]), ([], 500, ago(0)))
        self.assertFalse({"blank", "failed"} & set(self.kept()))

    def test_the_plugins_readers_are_never_counted_or_probed(self):
        with open(sr.ATS_LIST, "w") as f:
            f.write('import os, sys\nopen(os.environ["FAKE_ARGV_LOG"], "a").write("x")\n'
                    'print(\'{"total": %s, "jobs": []}\' % ("null" if "workday" in sys.argv[1] else 200))\n')
        self.add("ats", "ats_list https://jobs.lever.co/a\n")
        self.add("wd", "ats_list https://a.wd1.myworkdayjobs.com/x\n")
        sr.save_json(self.health, {i: {"name": i, "total": 200, "ok": ago(9), "blank": 9} for i in ("ats", "wd")})
        sr.save_json(os.path.join(self.repair, "wd.json"), {"id": "wd"})
        results, out = self.run_all(health=self.health, repair=self.repair)
        with open(self.argv_log) as f:
            self.assertEqual(f.read(), "xx")
        self.assertFalse([r for r in results.values() if {"suspect", "probe", "blank_runs"} & set(r)])
        self.assertNotIn("listed no job", out)
        health = sr.load_json(self.health, {})
        self.assertEqual((health["ats"]["ok"], health["wd"]["ok"]), (ago(0), ago(9)))
        self.assertFalse(os.path.exists(os.path.join(self.repair, "wd.json")))

    def test_a_script_that_says_error_is_not_probed(self):
        self.approve_add("own", "print('{\"error\": \"404\"}')\n")
        self.before()
        result, _ = self.read()
        self.assertIn("404", result["error"])
        self.assertNotIn("probe", result)

    def test_check_warns_about_a_searched_script_with_no_job(self):
        path = os.path.join(self.tmp, "new.py")
        for total, jobs, warned in ((None, 0, True), (7, 0, True), (0, 0, False), (None, 1, False)):
            with open(path, "w") as f:
                f.write(answer(total, jobs))
            with self.subTest(total=total, jobs=jobs):
                self.assertEqual("no job listed" in self.call(sr.check, file=path)[1], warned)


FIXED = 'import json\nQ = "?q=welder"\nprint(json.dumps({"total": None, "jobs": []}))\n'
WARNING = "NOT GENERIC line 2: fixed filter q: welder"


class NotGenericTests(Base):
    """A script that holds a term: said by check, set, approve, pending and lint; refused only when the switch is on."""

    def refusing(self):
        return mock.patch.object(sr, "REFUSE_NOT_GENERIC", True)

    def script_file(self, code=FIXED):
        path = os.path.join(self.tmp, "new.py")
        with open(path, "w") as f:
            f.write(code)
        return path

    def set_opts(self, **kw):
        return dict(dict(id="s", file=self.script_file(), name=None, url=None, type=None, category=None, off=False), **kw)

    def approved(self):
        return sorted(sr.load_approvals(self.approvals))

    def test_today_it_only_warns(self):
        code, out, _ = self.call(sr.check, file=self.script_file())
        self.assertEqual((code, WARNING in out, "total: not counted" in out), (0, True, True))
        code, out, _ = self.call(sr.set_script, **self.set_opts())
        self.assertEqual((code, "s: " + WARNING in out), (0, True))
        code, out, err = self.call(sr.pending)
        self.assertEqual((code, out, "s: " + WARNING in err), (0, "s\ts\tnew\n", True))
        code, out, _ = self.call(sr.approve, all=True)
        self.assertEqual((code, "s: " + WARNING in out, self.approved()), (0, True, ["s"]))

    def test_when_it_refuses(self):
        with self.refusing():
            self.assertEqual(self.call(sr.check, file=self.script_file())[0], 1)
            code, out, _ = self.call(sr.set_script, **self.set_opts())
            self.assertEqual((code, os.path.exists(os.path.join(self.scripts, "s.txt"))), (1, False))
            self.add("bad", FIXED)
            self.add("good", "print(1)\n")
            out, err = self.call(sr.pending)[1:]
            self.assertIn("bad: " + WARNING, err)
            self.assertIn("bad\tBAD\tnot generic", out)
            self.assertIn("good\tGOOD\tnew", out)
            for kw in ({"all": True}, {"ids": ["bad"]}):
                code, out, err = self.call(sr.approve, **kw)
                self.assertIn("bad: not approved", err)
                self.assertEqual((code, self.approved()), (1, ["good"]))
            out = self.run_all()[1]
            self.assertIn("BAD — script new, not run (an agent reads the source); it can't be approved until fixed, "
                          + WARNING, out)

    def test_check_reads_the_url_it_is_given(self):
        clean = self.script_file("print('{\"total\": null, \"jobs\": [{\"title\": \"a\", \"link\": \"l\"}]}')\n"
                                 .replace("null", "1"))
        with self.refusing():
            code, out, _ = self.call(sr.check, file=clean, url="https://a.example/jobs?q=welder")
        self.assertEqual((code, "NOT GENERIC source URL" in out), (1, True))

    def test_lint_says_it_got_no_terms_and_survives_what_it_cannot_read(self):
        with open(os.path.join(self.scripts, "latin.txt"), "wb") as f:
            f.write(b"# caf\xe9\n")
        self.add("bad", FIXED)
        code, out, _ = self.call(sr.lint, terms="")
        self.assertEqual(code, 1)
        self.assertIn("NOTE: no --terms given", out)
        self.assertIn("latin (latin): not read", out)
        self.assertIn("1 scripts read, 1 not generic, 1 not read", out)
        self.assertNotIn("NOTE: no --terms", self.call(sr.lint, terms="welder")[1])
        code, _, err = self.call(sr.lint, terms="x", scripts=os.path.join(self.tmp, "nowhere"))
        self.assertEqual((code, "no scripts folder" in err), (2, True))

    def test_the_source_url_of_the_index_is_read_too(self):
        self.add("a", "print(1)\n", url="https://a.example/jobs?q=welder")
        self.assertIn("a: NOT GENERIC source URL", self.call(sr.pending)[2])

    def test_lint_reads_the_folder_runs_nothing_and_exits_1(self):
        self.add("bad", "open(%r, 'w')\n" % self.marker + FIXED, active=False)
        self.add("good", "print(1)\n")
        self.add("li", "linkedin_jobs location=Spain\n")
        self.add("ats", "ats_list https://a.example/jobs?q=welder\n")
        code, out, _ = self.call(sr.lint, terms="")
        self.assertEqual(code, 1)
        self.assertIn("bad (BAD): NOT GENERIC line 3", out)
        self.assertIn("4 scripts read, 1 not generic", out)
        self.assertFalse(os.path.exists(self.marker))
        os.remove(os.path.join(self.scripts, "bad.txt"))
        self.assertEqual(self.call(sr.lint, terms="")[0], 0)

    def test_the_command_line_takes_the_terms(self):
        self.add("a", 'U = "https://a.example/jobs/welder"\n')
        run = subprocess.run([sys.executable, "-I", RUNNER, "lint", "--scripts", self.scripts, "--terms", "welder"],
                             capture_output=True, text=True)
        self.assertEqual((run.returncode, "term in the path" in run.stdout), (1, True))


def listing(*companies):
    jobs = [dict({"title": "iOS Dev %d" % n, "link": "https://o/%d" % n}, **({"company": c} if c else {}))
            for n, c in enumerate(companies)]
    return "import json\nprint(json.dumps(%r))\n" % {"total": len(jobs), "jobs": jobs}


class EmployerTests(Base):
    def test_check_counts_the_named_jobs_and_warns_only_a_source_with_many_employers(self):
        path = os.path.join(self.tmp, "s.py")
        for companies, kind, count, warned in ((("Acme", None), "aggregator", "1 of 2", False),
                                               ((None, None), "Aggregator", "0 of 2", True),
                                               ((None,), "platform", "0 of 1", True),
                                               ((None,), "board", "0 of 1", False),
                                               ((None,), "", "0 of 1", False)):
            with self.subTest(kind=kind, companies=companies):
                with open(path, "w") as f:
                    f.write(listing(*companies))
                code, out, _ = self.call(sr.check, file=path, type=kind)
                self.assertEqual(code, 0)
                self.assertIn("company: %s jobs name one" % count, out)
                self.assertEqual("WARNING: no job names its employer" in out, warned)

    def test_a_renamed_type_option_still_warns_and_stays_as_it_is(self):
        renamed = mock.Mock(option_key=lambda group, name: {"Agregador": "aggregator"}.get(name, name))
        self.add("bare", listing(None), type="Agregador")
        self.call(sr.approve, ids=["bare"])
        with mock.patch("target_rule.schema", return_value=renamed):
            results, out = self.run_all()
        self.assertEqual(results["bare"]["type"], "Agregador")
        self.assertIn("return `company` if the answer has it: BARE\n", out)

    def test_with_no_type_the_readers_lines_say_it(self):
        self.assertTrue(sr.many_employers("", "linkedin_jobs"))
        self.assertFalse(sr.many_employers("board", "linkedin_jobs"))
        self.assertFalse(sr.many_employers("", "ats_list https://acme.example.com"))

    def test_only_a_text_names_an_employer(self):
        self.assertEqual(sr.employers([{"company": "Acme"}, {"company": {"name": "x"}}, {"company": "  "}, {}]), 1)

    def test_run_keeps_the_employer_and_names_the_sources_without_one(self):
        self.add("named", listing("Acme", None), type="aggregator")
        self.add("bare", listing(None), type="list")
        self.add("own", listing(None), type="board")
        for source_id in ("named", "bare", "own"):
            self.call(sr.approve, ids=[source_id])
        results, out = self.run_all()
        self.assertEqual([j.get("company") for j in results["named"]["jobs"]], ["Acme", None])
        self.assertIn("company: 1 of 3 jobs from sources with many employers name one", out)
        self.assertIn("return `company` if the answer has it: BARE\n", out)


if __name__ == "__main__":
    unittest.main()
