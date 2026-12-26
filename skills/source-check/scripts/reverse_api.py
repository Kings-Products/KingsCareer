#!/usr/bin/env python3
"""One held run of the optional reverse-api-engineer on a source's listing page. See ../reverse-api.md.

  reverse_api.py <listing URL> --client <file> [--max-cost USD]

Prints one JSON object: {"status": "found" | "nothing" | "skipped" | "error", "reason", "cost"}. With "found", --client
holds the client the tool wrote, as text to read. Everything else the run captured is deleted, whatever the outcome.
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
LIMIT = 540  # seconds: a shell call of an agent ends at 10 minutes
GOAL = (
    "Fetch every open job of this careers page with title, location, link and posted date, including pagination. "
    "Prefer a JSON API over HTML. Use plain HTTP requests only: no TLS or browser impersonation (httpcloak, "
    "curl-impersonate, curl_cffi, wreq-js), no stealth, no proxies, no requests sent through the browser. Do not log "
    "in and do not try to pass a captcha or a bot check. If the site refuses plain requests, stop and report it blocked."
)


def run(command, cwd, limit):
    """(exit code or None when it ran out of time, stdout). The whole process group ends with it."""
    with open(os.path.join(cwd, "stdout"), "w+", encoding="utf-8") as out, open(os.devnull, "w") as null:
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=null,
                                   start_new_session=True)
        try:
            code = process.wait(limit)
        except subprocess.TimeoutExpired:
            code = None
        finally:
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


def said(status, reason="", cost=None):
    return {"status": status, "reason": reason, "cost": cost}


def find(url, client, max_cost, folder):
    if not shutil.which(TOOL):
        return said("skipped", "not installed")
    code, text = run([TOOL, "agent", "--help"], folder, 60)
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
    if code is None:
        return said("error", f"stopped after {LIMIT // 60} minutes")
    event = result(text)
    if event is None:
        return said("error", f"ended with no result (exit {code})")
    cost = (event.get("usage") or {}).get("total_cost_usd")
    report = event.get("report") or {}
    if report.get("outcome") == "blocked":
        return said("nothing", f"blocked: {report.get('blocked_by') or report.get('reason') or 'no reason given'}", cost)
    needs = (report.get("access") or {}).get("needs")
    if needs in ("browser", "browser_tls"):
        return said("nothing", f"it only works with {needs}, not with plain requests", cost)
    path = event.get("script_path")
    if event.get("status") != "ok" or not path or not os.path.isfile(path):
        return said("nothing", str(event.get("error") or "no client written")[:200], cost)
    shutil.copyfile(path, client)
    return said("found", "", cost)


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
    parser.add_argument("--client", required=True)
    parser.add_argument("--max-cost", type=dollars, default=None)
    opts = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="reverse-api-") as folder:
        print(json.dumps(find(opts.url, os.path.abspath(opts.client), opts.max_cost, folder), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
