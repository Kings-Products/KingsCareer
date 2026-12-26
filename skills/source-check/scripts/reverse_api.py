#!/usr/bin/env python3
"""One held run of the optional reverse-api-engineer on a source's listing page. See ../reverse-api.md.

  reverse_api.py <listing URL> [--max-cost USD]

Prints one JSON object: {"status": "found" | "nothing" | "skipped" | "error", "reason", "cost", "ran"}. `ran` is true
when a retry would only pay again for the same answer; `cost` is null when unknown. With "found" also `report`, what
the tool says about the call, and `client`, the text of the client it wrote. No file is left behind.
The tool always runs in its own sandbox with a separate headless browser; a version that cannot is "skipped".
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile

TOOL = "reverse-api-engineer"
LIMIT = 470  # seconds of the paid run: with the checks before it, under the 10 minutes of an agent's shell call
GRACE = 15  # seconds the tool has to save its result once told to stop
LEADS = ("endpoints", "pagination", "items", "access", "notes")  # what its report says about the call
LONGEST = 20000  # characters of the client that are printed
GOAL = (
    "Fetch every open job of this careers page with title, location, link and posted date, including pagination. "
    "Prefer a JSON API over HTML. Use plain HTTP requests only: no TLS or browser impersonation (httpcloak, "
    "curl-impersonate, curl_cffi, wreq-js), no stealth, no proxies, no requests sent through the browser. Do not log "
    "in and do not try to pass a captcha or a bot check. If the site refuses plain requests, stop and report it blocked."
)


def stop(process, seconds):
    """Asks it to stop, so it also ends the helpers it started in sessions of their own."""
    if process.poll() is None:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(seconds)
        except subprocess.TimeoutExpired:
            pass


def run(command, cwd, limit):
    """(exit code or None when it ran out of time, stdout). The whole process group ends with it."""
    with open(os.path.join(cwd, "stdout"), "w+", encoding="utf-8") as out:
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            code = process.wait(limit)
        except subprocess.TimeoutExpired:
            code = None
            stop(process, GRACE)  # it still says what it spent
        finally:
            stop(process, 2)
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass  # it already ended
            process.wait()
        out.seek(0)
        return code, out.read()


def result(stdout):
    """The last `result` event of the tool's NDJSON, or None."""
    for line in reversed(stdout.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("event") == "result":
            return event
    return None


def said(status, reason="", cost=None, ran=False, **more):
    return dict({"status": status, "reason": reason, "cost": cost, "ran": ran}, **more)


def find(url, max_cost, folder):
    if not hasattr(os, "killpg"):
        return said("skipped", "not on Windows")
    if not shutil.which(TOOL):
        return said("skipped", "not installed")
    code, text = run([TOOL, "agent", "--help"], folder, 30)
    missing = [flag for flag in ("--headless", "--sandbox") + (("--max-cost",) if max_cost else ())
               if not re.search(re.escape(flag) + r"\b", text)]
    if code or missing:
        return said("skipped", f"this version has no {' or '.join(missing)}" if missing else "the tool does not start")
    command = [TOOL, "agent", "--headless", "--sandbox", "-p", GOAL, "-u", url]
    code, _ = run(command + ["--dry-run"], folder, 60)
    if code != 0:
        return said("skipped", f"its own check fails here: {TOOL} agent --headless --sandbox --dry-run says why")
    limit = ["--max-cost", str(max_cost)] if max_cost else []
    code, text = run(command + limit + ["--json-stream", "-o", os.path.join(folder, "runs")], folder, LIMIT)
    event = result(text) or {}
    cost = (event.get("usage") or {}).get("total_cost_usd")
    if code is None:
        return said("error", f"stopped after {LIMIT // 60} minutes", cost, True)
    if not event:
        return said("error", f"ended with no result (exit {code})")
    report = event.get("report") or {}
    if report.get("outcome") == "blocked":
        why = report.get("blocked_by") or report.get("reason") or "no reason given"
        # A site that is down today says nothing about how it is read.
        return said("nothing", f"blocked: {why}", cost, why not in ("dns", "timeout", "site_down"))
    needs = (report.get("access") or {}).get("needs")
    if needs in ("browser", "browser_tls"):
        return said("nothing", f"it only works with {needs}, not with plain requests", cost, True)
    if event.get("status") != "ok":
        kind = event.get("error_kind") or "unknown"
        # Out of budget is an answer; no network, no sign-in or a crash says nothing about the site.
        return said("error", f"{kind}: {event.get('error') or ''}"[:200], cost, "budget" in kind)
    path = event.get("script_path")
    if not path or not os.path.isfile(path):
        return said("nothing", "no client written", cost, True)
    with open(path, encoding="utf-8", errors="replace") as f:
        client = f.read(LONGEST)
    return said("found", "", cost, True, report={key: report[key] for key in LEADS if report.get(key)}, client=client)


def web_address(value):
    if not re.fullmatch(r"https?://[^\s'\"`$\\<>]+", value):
        raise argparse.ArgumentTypeError("an http(s) address with no spaces, quotes, $ or backticks")
    return value


def dollars(value):
    if value.strip().lower() in ("", "none"):
        return None
    number = float(value)
    if not 0 < number < float("inf"):
        raise argparse.ArgumentTypeError("an amount in USD above zero, or none")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", type=web_address)
    parser.add_argument("--max-cost", type=dollars, default=None)
    opts = parser.parse_args(argv)
    # Told to stop (a shell timeout, a stopped job), it still ends the paid run and deletes the capture. SIGINT too: a
    # shell starts background commands with it ignored, and the tool would inherit that and not hear `run` stop it.
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda number, _: sys.exit(128 + number))
    with tempfile.TemporaryDirectory(prefix="reverse-api-") as folder:
        print(json.dumps(find(opts.url, opts.max_cost, folder), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
