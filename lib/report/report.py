#!/usr/bin/env python3
"""A run's report: opened when the run starts, updated while it goes and closed at the end. A markdown file in the
profile, or a Notion page when `notion.json` sets `data_sources.reports`. See README.md beside this file.

  report.py start <job>                    opens a report and prints its ref
  report.py stage <n> [--ref REF]          the run moved to phase n
  report.py watch <run dir> [--ref REF]    counts the running phase's files every minute, until the report closes
  report.py finish <job> [--ref REF] [--status ok|failed|paused]
  report.py file [--ref REF]               prints where the run leaves its report file, before finish
  report.py continue [--ref REF]           goes on with what the user ticked in a report that waits for them
  report.py prune [--dry-run]              deletes local files whose run already has a done Notion page

The ref is --ref, else KINGS_JOB_REF. A scheduler also passes KINGS_JOB_STATUS (ok, failed, paused, resuming),
KINGS_JOB_EXIT, KINGS_JOB_LOG and KINGS_JOB_RESUME_AT.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as report_config  # noqa: E402  also puts lib/ and the Notion scripts on the path
import flows  # noqa: E402
import proceed  # noqa: E402
from career_profile import data_source_or_none, profile_dir  # noqa: E402
from markdown_store import MarkdownStore, write_atomic  # noqa: E402

MISSES = 30  # unanswered reads in a row that end `watch`
STALL = 6 * 3600  # seconds with nothing written in the run folder that end it, and the report as failed
RETRY = 900  # seconds `watch` gives a finish before running it again: a slow Notion can take minutes
RETRIES = 5  # runs of a finish that never gets through before `watch` gives up
# The keys of a report file and their types.
KEYS = {"summary": str, "markdown": str, "file": str, "opportunities": list, "metrics": dict, "waiting": list,
        "waiting_note": str}


def now():
    return datetime.datetime.now().astimezone()


def parse(value):
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def env(name):
    return os.environ.get(f"KINGS_JOB_{name}", "").strip()


def warn(message):
    print(message, file=sys.stderr)


def checked(found):
    """A report file with what has the wrong type coerced or left out, each said on stderr."""
    out = {}
    for key, kind in KEYS.items():
        value = found.get(key)
        if key == "opportunities" and isinstance(value, str):
            value = [value]
        if isinstance(value, kind):
            out[key] = value
        elif value is not None:
            warn(f"report file: '{key}' is not a {kind.__name__}, left out")
    for key, kind in (("opportunities", str), ("waiting", dict)):
        items = out.get(key, [])
        out[key] = [item for item in items if isinstance(item, kind)]
        if len(out[key]) < len(items):
            warn(f"report file: an entry of '{key}' is not a {kind.__name__}, left out")
    for item in out["waiting"]:
        for key in [k for k, v in item.items() if not isinstance(v, bool if k == "checked" else str)]:
            warn(f"report file: 'waiting' {key} is not a text, left out")
            del item[key]
    return {key: value for key, value in out.items() if value}


def last_write(folder):
    """When something was last written in the folder; 0 when it cannot be told."""
    last = 0
    for root, _, names in os.walk(folder):
        for path in [root] + [os.path.join(root, name) for name in names]:
            try:
                last = max(last, os.path.getmtime(path))
            except OSError:
                pass
    return last


class Report:
    def __init__(self, config=None):
        self.config = config or report_config.load()
        # A notion.json that cannot be read must not turn a Notion report into a file.
        notion = os.path.join(profile_dir(), "notion.json")
        if os.path.exists(notion):
            try:
                flows.read_json(notion).get("data_sources")
            except (OSError, ValueError, AttributeError) as error:
                raise report_config.ConfigError(f"cannot read {notion}: {error}")
        if data_source_or_none("reports"):
            from notion_store import NotionStore
            self.store = NotionStore(self.config)
        else:
            self.store = MarkdownStore(self.config)
        self.t = self.config.t
        self.incomplete = False  # a part of a finished report could not be written

    # run state beside the report: <state>/<ref>.parts.json, .phases.json, .run.json, .closed.json

    def side(self, ref, kind, default=None):
        try:
            return flows.read_json(os.path.join(self.config.state, f"{ref}.{kind}.json"))
        except (OSError, ValueError):
            return default

    def save_side(self, ref, kind, value):
        write_atomic(os.path.join(self.config.state, f"{ref}.{kind}.json"), json.dumps(value))

    # phases

    def seconds(self, times, phase, until):
        """Seconds of a phase: what was banked ("spent") plus, for the running one, the time since it started."""
        total = times.get("spent", {}).get(str(phase), 0)
        if str(phase) in times:
            total += max(0, (until - parse(times[str(phase)])).total_seconds())
        return total

    def bank(self, times, until):
        """The times with every phase's seconds kept and none running."""
        phases = set(times.get("spent", {})) | {key for key in times if key.isdigit()}
        return {"spent": {key: self.seconds(times, int(key), until) for key in phases}}

    def done_row(self, times, phase, until):
        total = self.seconds(times, phase, until)
        return f"✅ {self.t('row-done')}" + (f" · {max(1, round(total / 60))} min" if total else "")

    # commands

    def start(self, job, ref=""):
        if env("STATUS") == "resuming" and ref:
            return self.resume(job, ref)
        flow, when = self.config.flow(job), now().isoformat()
        ref = self.store.open(job, self.t(flow["label"]), [self.t(name) for name, _ in flow["phases"]], when)
        self.save_side(ref, "parts", [{"start": when}])
        return ref

    def resume(self, job, ref):
        """A paused run starts again: the same report back in progress, the time of the pause left out."""
        self.save_side(ref, "closed", False)
        # After a release, what the earlier run listed as waiting is not listed again by this one. A run that was
        # only paused keeps its file.
        if any(item.get("released") for item in self.waiting_items(ref)) and self.store.read(ref)["status"] != "paused" and os.path.exists(self.report_path(ref)):
            os.replace(self.report_path(ref), os.path.join(self.config.state, f"{ref}.previous.json"))
        parts = self.side(ref, "parts", [])
        until = parse(parts[-1]["end"]) if parts and parts[-1].get("end") else now()
        times = self.bank(self.side(ref, "phases", {}), until)
        phases, phase = len(self.config.flow(job)["phases"]), self.store.read(ref)["phase"]
        self.save_side(ref, "parts", parts + [{"start": now().isoformat()}])
        if 0 < phase <= phases:
            # The phase that was running counts again from here.
            times[str(phase)] = now().isoformat()
            self.store.set_row(ref, phase, f"⏳ {self.t('row-resumed')}")
        self.save_side(ref, "phases", times)
        proceed.read_waiting(self, ref)  # the page loses the section: keep what the user wrote in it
        self.store.set_fields(ref, summary="", ended=None, minutes=None, status="in-progress")
        try:
            self.store.write_body(ref, "", [])
        except (OSError, RuntimeError) as error:  # the next finish replaces the body anyway
            warn(f"old report body not removed: {error}")
        return ref

    def waiting_items(self, ref):
        """The items of `<ref>.waiting.json`; [] without a usable list."""
        waiting = self.side(ref, "waiting")
        items = waiting.get("items") if isinstance(waiting, dict) else None
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    def stage(self, ref, number):
        when = now()
        times = self.bank(self.side(ref, "phases", {}), when)
        for i, row in enumerate(self.store.rows(ref), 1):
            if i < number and not row.startswith("✅"):
                self.store.set_row(ref, i, self.done_row(times, i, when))
            elif i == number:
                self.store.set_row(ref, i, f"⏳ {self.t('row-running')}")
            elif i > number and row != "—":
                self.store.set_row(ref, i, "—")
        times[str(number)] = when.isoformat()
        self.save_side(ref, "phases", times)
        self.store.set_fields(ref, phase=number)

    def watch(self, ref, run, interval=60):
        # The end of the run reads the same folder, for the report.
        self.save_side(ref, "run", os.path.abspath(run))
        missed, retried, written, started = 0, 0, {}, now().timestamp()
        while missed < MISSES:
            try:
                page = self.store.read(ref)
                missed = 0
            except Exception as error:  # no network, a timeout: skip this minute
                missed += 1
                print(f"report not read: {error}", file=sys.stderr)
                time.sleep(interval)
                continue
            if page["status"] != "in-progress":
                return
            try:
                closed = self.side(ref, "closed")
                if closed:  # a finish that did not get through, once it has had its time
                    marker = os.path.join(self.config.state, f"{ref}.closed.json")
                    if now().timestamp() - os.path.getmtime(marker) > RETRY:
                        if retried == RETRIES:
                            return warn("report not closed: finish never got through")
                        retried += 1
                        self.finish(page["job"], ref, closed["status"], closed["summary"], parse(closed["ended"]))
                        return
                elif now().timestamp() - max(started, last_write(run)) > STALL:
                    # The run ended with its last write, not now.
                    begun = parse(self.side(ref, "parts", [{"start": page["started"]}])[-1]["start"])
                    ended = max(begun, datetime.datetime.fromtimestamp(last_write(run)).astimezone())
                    self.finish(page["job"], ref, "failed", self.t("stalled", n=round(STALL / 3600)), ended)
                    return
                else:
                    self.tick(ref, run, page, written)
            except Exception as error:  # the next minute writes it
                print(f"report not updated: {error}", file=sys.stderr)
            time.sleep(interval)

    def tick(self, ref, run, page, written):
        flow, number = self.config.flow(page["job"]), page["phase"]

        def running(_):  # nothing is written over a closed report
            return not self.side(ref, "closed")

        def same(current):  # nor onto a phase the run has left
            return running(current) and current["phase"] == number

        if flow.get("bar"):
            pair = tuple(flows.count(run, spec) for spec in flow["bar"])
            if pair[1] and pair != written.get("bar"):
                self.store.set_fields(ref, still=running, phase=pair[0], phases=pair[1])
                written["bar"] = pair
            return
        if flow.get("live"):
            live = flow["live"](run, self.t)
            if live and live != written.get("live"):
                self.store.set_fields(ref, still=running, summary=f"⏳ {live}")
                written["live"] = live
        text = flows.phase_text(flow, run, number, self.t)
        if text and (number, text) != written.get("row"):
            self.store.set_row(ref, number, text, still=same)
            written["row"] = (number, text)

    def finish(self, job, ref, status="", summary="", ended=None):
        status, ended = status or env("STATUS") or "ok", ended or now()
        self.save_side(ref, "closed", {"status": status, "summary": summary, "ended": ended.isoformat()})
        page = self.store.read(ref)
        if status == "paused":
            return self.pause(job, ref, page, ended)
        ok = status == "ok"
        parts = self.side(ref, "parts") or [{"start": page["started"] or ended.isoformat()}]
        parts[-1]["end"] = ended.isoformat()
        self.save_side(ref, "parts", parts)
        # A resumed run counts the time it ran, not the pause.
        minutes = round(sum((parse(p["end"]) - parse(p["start"])).total_seconds() for p in parts if p.get("end")) / 60)
        fields = {"status": "done" if ok else "failed", "ended": ended.isoformat(), "minutes": minutes,
                  "summary": summary}
        try:
            self.content(job, ref, page, parts, fields, ended)
        except Exception as error:  # the report still closes
            self.incomplete = True
            warn(f"report incomplete: {error}")
        self.store.set_fields(ref, **fields)
        return self.store.location(ref)

    def content(self, job, ref, page, parts, fields, ended):
        """The rows and the body of a finished report; what goes in its properties is added to `fields`."""
        ok, t, flow = fields["status"] == "done", self.t, self.config.flow(job)
        left = self.report_file(ref)
        waiting = left.get("waiting", []) if ok else []
        continues = flow.get("continues")
        choice = continues == "choice"
        if ok and not left and continues == "roles" and len(parts) > 1:
            # A resumed run that left no report file: what nobody released is still waiting.
            gone = ("mark", "line", "lines", "block", "own", "note", "answer", "checked")
            waiting = [{k: v for k, v in item.items() if k not in gone}
                       for item in self.waiting_items(ref) if not item.get("released")]
        if choice and any(not item.get("value") for item in waiting):
            warn("report file: a 'waiting' option without a value, left out")
            waiting = [item for item in waiting if item.get("value")]
        for item in waiting:
            # The model writes the report file: only the user's page ticks or answers.
            for key in ("answer", "note", "released") + (() if choice else ("checked",)):
                item.pop(key, None)
        run = self.side(ref, "run")
        summary = fields["summary"] or left.get("summary", "")
        if not ok and not summary:
            summary = t("failed-summary") + (f" (exit {env('EXIT')})" if env("EXIT") else "")
        if not summary and run and flow.get("live"):
            summary = flow["live"](run, t)
        if waiting:
            if not choice:
                summary = " · ".join(filter(None, [summary, self.waiting_summary(waiting)]))
            fields["status"] = "needs-you"
        fields["summary"] = summary
        markdown = left.get("markdown", "")
        if job == "job-sweep" and run:
            markdown += flows.fronts_section(run, t)
        full = os.path.expanduser(left.get("file", ""))
        if full and os.path.isfile(full):
            with open(full, encoding="utf-8", errors="ignore") as f:
                details = drop_repeated(markdown, f.read(), t("details-suffix"))
            if details:
                markdown += f"\n## {t('details')}\n{details}"
        log = env("LOG")
        lines = []
        if log and os.path.isfile(log):
            with open(log, encoding="utf-8", errors="ignore") as f:
                lines = [line for line in f.read().splitlines() if line.strip()]
        if not left and ok:
            # A run that left no report file still told its result in its last words, which are in the log.
            tail = [line for line in lines if not line.startswith("== ")][-40:]
            if tail:
                fields["summary"] = t("no-report")
                markdown = f"## {t('log-end')}\n" + "\n".join(tail)
        try:
            tokens = self.run_tokens(job, parts)
        except Exception as error:  # the section is a bonus: it never fails the report
            tokens = None
            warn(f"tokens not read: {error}")
        if tokens:
            fields.update(tokens=tokens[0], cost=round(tokens[1], 2))
            markdown += "\n" + tokens[2]
        if not ok:
            markdown += f"\n## {t('failure')}\n" + (f"Exit {env('EXIT') or '?'} · log: {log}\n" if log else "")
            markdown += "\n".join(lines[-15:])
        fields.update({key: left[key] for key in ("opportunities", "metrics") if key in left})
        # Without phases the page's first table, if any, belongs to the body.
        rows = self.store.rows(ref) if flow["phases"] else []
        times = self.side(ref, "phases", {})
        for i, row in enumerate(rows, 1):
            if ok or i < page["phase"]:
                if not row.startswith("✅") or i == page["phase"]:
                    self.store.set_row(ref, i, self.done_row(times, i, ended))
            elif i == page["phase"]:
                self.store.set_row(ref, i, f"❌ {t('row-failed')}")
        if ok and rows:
            fields["phase"] = len(rows)
        how = left.get("waiting_note", "")
        if not how and continues:
            how = f"{t('how-choice' if choice else 'how-roles')} {self.store.ask()}"
        if waiting:
            waiting = proceed.carry(self, ref, waiting, choice)
        items = self.store.write_body(ref, markdown.strip(), waiting, how,
                                      t("answer") if continues == "roles" else "", choice)
        if waiting:
            self.save_side(ref, "waiting", {"run": run or "", "items": items})
        elif ok:
            self.save_side(ref, "waiting", None)

    def pause(self, job, ref, page, ended):
        """Stopped by the usage limit: paused, with when it resumes; nothing of the report yet."""
        parts = self.side(ref, "parts")
        if parts:
            parts[-1]["end"] = ended.isoformat()
            self.save_side(ref, "parts", parts)
        resumes = self.t("resumes", time=env("RESUME_AT")) if env("RESUME_AT") else ""
        if 0 < page["phase"] <= len(self.config.flow(job)["phases"]):
            self.store.set_row(ref, page["phase"], " · ".join(filter(None, [f"⏸ {self.t('row-paused')}", resumes])))
        self.store.set_fields(ref, summary=" · ".join(filter(None, [self.t("paused-summary"), resumes])),
                              status="paused")
        return self.store.location(ref)

    def report_path(self, ref):
        return os.path.join(self.config.state, f"{ref}.json")

    def report_file(self, ref):
        """What the run left at <state>/<ref>.json; {} without one or when it cannot be read."""
        path = self.report_path(ref)
        if not os.path.exists(path):
            return {}
        try:
            found = flows.read_json(path)
            if isinstance(found, dict):
                return checked(found)
            warn(f"report file is not an object: {path}")
        except (OSError, ValueError) as error:
            warn(f"report file not read: {path}: {error}")
        return {}

    def waiting_summary(self, items):
        """Short enough for a notification: how many items wait and what kinds of thing they need."""
        def kind(item):
            if item.get("kind") in ("login", "captcha", "review", "invite"):
                return item["kind"]  # `need` can be in any language
            if item.get("step") == "invite":
                return "invite"
            need = item.get("need", "")
            if re.search(r"captcha", need, re.I):
                return "captcha"
            return "login" if re.search(r"\b(log ?in|sign ?(in|up)|account|password|register)\b", need, re.I) else "review"
        found = {kind(i) for i in items}
        kinds = [self.t(k) for k in ("login", "captcha", "review", "invite") if k in found]
        listed = kinds[0] if len(kinds) == 1 else f"{', '.join(kinds[:-1])} {self.t('and')} {kinds[-1]}"
        return self.t("waiting-one" if len(items) == 1 else "waiting-many", n=len(items), kinds=listed)

    def go_on(self, ref=""):
        """`continue`: one report, or every one the user set to continue. False when one failed."""
        if not ref and not hasattr(self.store, "to_continue"):
            warn("report continue: pass --ref")
            return False
        went = True
        for each in [ref] if ref else self.store.to_continue():
            try:
                ok, message = proceed.go_on(self, each, now().isoformat(timespec="minutes"))
            except (OSError, RuntimeError, ValueError, KeyError) as error:  # the others still go
                ok, message = False, f"{each}: not continued: {error}"
            print(message, file=sys.stdout if ok else sys.stderr)
            went = went and ok
        return went

    # tokens

    def run_tokens(self, job, parts):
        """(tokens, cost, markdown) of the run, summed over its parts; None without a transcript."""
        paths = []
        for part in parts:
            path = transcript(job, parse(part["start"]))
            if path and path not in paths:
                paths.append(path)
        reports = [r for r in (self.token_report(p) for p in paths) if r]
        if len(reports) < 2:
            return reports[0] if reports else None
        sections = [r[2].replace(f"## {self.t('tokens')}", f"### {self.t('part')} {i}", 1)
                    for i, r in enumerate(reports, 1)]
        total, cost = sum(r[0] for r in reports), sum(r[1] for r in reports)
        head = f"## {self.t('tokens')}\n- {self.t('parts-total', n=len(reports))}: **{total:,}** · ${cost:.2f}"
        return total, cost, "\n".join([head] + sections)

    def token_report(self, path):
        """The session's totals from its closing `cost-state` line, and one row per agent from its transcript."""
        state = None
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"cost-state"' in line:
                    state = json.loads(line)
        if not state:
            return None
        t = self.t
        models = state.get("modelUsage") or {}
        keys = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")

        def count(used):
            return sum(used.get(k, 0) for k in keys)

        total, cost = sum(count(u) for u in models.values()), state.get("totalCostUSD") or 0
        lines = [f"## {t('tokens')}", f"- {t('tokens-total')}: **{total:,}** · ${cost:.2f}",
                 f"- {t('tokens-by-model')}: " + "; ".join(f"{m} {count(u):,} (${u.get('costUSD', 0):.2f})"
                                                          for m, u in models.items()),
                 f"| {t('agent')} | {t('model')} | {t('input')} | {t('cache-write')} | {t('cache-read')} | "
                 f"{t('output')} | {t('tokens-total')} |", "|---|---|---|---|---|---|---|"]
        rows = [(t("main-session"), *usage(path))]
        for meta in sorted(glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "*.meta.json"))):
            info = flows.read_json(meta)
            name = info.get("agentType", "agent").split(":")[-1]
            rows.append((f"{name} — {info.get('description', '')}".strip(" —"),
                         *usage(meta[:-len(".meta.json")] + ".jsonl")))
        for name, model, used in sorted(rows, key=lambda r: -sum(r[2].values())):
            lines.append(f"| {name} | {model.replace('claude-', '')} | "
                         + " | ".join(f"{used[k]:,}" for k in ("input", "cache_write", "cache_read", "output"))
                         + f" | {sum(used.values()):,} |")
        return total, cost, "\n".join(lines)


def transcript(job, started):
    """The run's main transcript: the first session of the scheduled job's workdir born after the run started."""
    home = os.path.expanduser(os.environ.get("KINGS_HOME") or "~/.kingsScripts")
    conf = os.path.join(home, "schedules", f"{job}.env")
    if not os.path.exists(conf):
        return None
    with open(conf, encoding="utf-8") as f:
        workdir = next((line.split("=", 1)[1].strip().strip("'") for line in f if line.startswith("JOB_WORKDIR=")), "")
    if not workdir:
        return None
    folder = os.path.expanduser("~/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(workdir)))
    # Birth time: the others change on every write, so a longer run of another job would match.

    def born(path):
        return os.stat(path).st_birthtime

    runs = [f for f in glob.glob(os.path.join(folder, "*.jsonl")) if born(f) >= started.timestamp() - 60]
    return min(runs, key=born) if runs else None


def usage(path):
    """(model, tokens) of one transcript, each API message counted once (streamed entries repeat its usage)."""
    seen, total, model = set(), {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0}, ""
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            message = json.loads(line).get("message") or {}
            if not message.get("usage") or message.get("id") in seen:
                continue
            seen.add(message.get("id"))
            used, model = message["usage"], message.get("model") or model
            total["input"] += used.get("input_tokens", 0)
            total["cache_write"] += used.get("cache_creation_input_tokens", 0)
            total["cache_read"] += used.get("cache_read_input_tokens", 0)
            total["output"] += used.get("output_tokens", 0)
    return model, total


def _units(markdown):
    """The document in pieces: a title, a whole table, or a line with the indented lines under it."""
    out = []
    for line in markdown.splitlines():
        if not line.strip():
            continue
        if out and (line.startswith((" ", "\t")) or line.startswith("|") and out[-1].startswith("|")):
            out[-1] += "\n" + line
        else:
            out.append(line)
    return out


def _level(unit):
    found = re.match(r"(#{1,3}) ", unit)
    return len(found[1]) if found else 0


def _section(unit):
    return re.sub(r"\s*\([^)]*\)\s*$", "", unit.lstrip("# ")).strip().lower()


def _linked(unit):
    """The names a unit links to a page of their own."""
    return {name.strip() for name in re.findall(r"\[([^\]]+)\]\([^)]+\)", unit)}


def _said(unit):
    """(what a unit talks about, everything it says): the first cell of each table row, the name that opens a
    bullet or a line; and one normalized line per row or line."""
    lines = [re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line) for line in unit.splitlines()]
    if unit.startswith("|"):
        rows = [line for line in lines if not re.fullmatch(r"[|\s:-]+", line)]
        names = {row.strip("| ").split("|")[0].strip() for row in rows[1:]}
    else:
        names = {re.split(r": | — ", re.sub(r"^([-*]|\d+\.) ", "", lines[0]), maxsplit=1)[0].strip()}
    texts = {re.sub(r"\W+", " ", line).strip().lower() for line in lines}
    return names - {""}, texts - {""}


def drop_repeated(summary, details, suffix):
    """The full report without what the summary above it already shows under the same title, and in the same
    words, so no detail is lost. An item the summary links goes in any words and under any title: its page has the
    rest. A title left with nothing under it goes; one the summary also has gets `suffix`."""
    shown, said, linked, current = {}, set(), _linked(summary), ""
    for unit in _units(summary):
        if _level(unit):
            current = _section(unit)
            shown.setdefault(current, set())
        else:
            names, texts = _said(unit)
            shown.setdefault(current, set()).update(names)
            said |= texts
    kept, current = [], ""
    for unit in _units(details):
        if _level(unit):
            current = _section(unit)
        else:
            names, texts = _said(unit)
            if names and names <= linked or current in shown and names <= shown[current] and texts <= said:
                continue
        kept.append(unit)
    result = []
    for unit in reversed(kept):
        level = _level(unit)
        if level and (not result or 0 < _level(result[-1]) <= level):
            continue
        result.append(unit)
    out = [f"{u} ({suffix})" if _level(u) and _section(u) in shown else u for u in reversed(result)]
    return "\n".join("\n" + u if _level(u) or u.startswith("|") else u for u in out).strip()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="report.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, argument in (("start", "job"), ("stage", "number"), ("watch", "run"), ("finish", "job")):
        sub = commands.add_parser(name)
        sub.add_argument(argument, type=int if name == "stage" else str)
        sub.add_argument("--ref", default="")
        if name == "watch":
            sub.add_argument("--interval", type=float, default=60, help=argparse.SUPPRESS)
        if name == "finish":
            sub.add_argument("--status", choices=("ok", "failed", "paused"), default="")
    commands.add_parser("file").add_argument("--ref", default="")
    commands.add_parser("continue").add_argument("--ref", default="")
    commands.add_parser("prune").add_argument("--dry-run", action="store_true")
    opts = parser.parse_args(argv)
    ref = getattr(opts, "ref", "") or env("REF")
    if opts.command not in ("start", "continue", "prune") and not ref:
        print("no report named: pass --ref or set KINGS_JOB_REF", file=sys.stderr)
        return 1
    try:
        report = Report()
        if opts.command == "continue":
            # Never KINGS_JOB_REF: the scheduled job that calls this has a report of its own.
            return 0 if report.go_on(opts.ref) else 1
        if opts.command == "prune":
            if not hasattr(report.store, "days"):
                print("nothing to prune: the reports are the local files")
            else:
                for line in proceed.prune(report, now(), opts.dry_run):
                    print(line)
        elif opts.command == "file":
            print(report.report_path(ref))
        elif opts.command == "start":
            print(report.start(opts.job, ref))
        elif opts.command == "stage":
            report.stage(ref, opts.number)
        elif opts.command == "watch":
            report.watch(ref, opts.run, opts.interval)
        else:
            print(report.finish(opts.job, ref, opts.status))
            if report.incomplete or getattr(report.store, "incomplete", False):
                return 1
    except (report_config.ConfigError, OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"report {opts.command}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
