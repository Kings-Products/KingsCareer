"""The run report as one markdown file, `<folder>/<YYYY-MM-DD-HHMMSS>-<job>.md`. Its state is JSON beside the
other run files, and the page is rendered whole from it on every change."""
import collections
import contextlib
import datetime
import json
import os
import re
import uuid

try:
    import fcntl
except ImportError:  # no lock where the system has none
    fcntl = None


# The waiting section as it is in the file, and the mark that starts each of its items: comments, so unseen.
# A heading ends it only when the end mark is gone: an answer may hold one.
END = "<!-- /waiting -->"
SECTION = re.compile(rf"<!-- waiting -->\n(?:.*?{END}|.*?(?=\n## )|.*)", re.S)
MARK = "<!-- item:%s -->"


def write_atomic(path, text):
    """A reader sees the old file or the new one, never half of one. `text` may be bytes."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    with open(temporary, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())
    os.replace(temporary, path)


class MarkdownStore:
    def __init__(self, config):
        self.config = config

    def location(self, ref):
        return os.path.join(self.config.folder, f"{ref}.md")

    def _state_path(self, ref):
        return os.path.join(self.config.state, f"{ref}.page.json")

    def _load(self, ref):
        with open(self._state_path(ref), encoding="utf-8") as f:
            return json.load(f)

    def _save(self, ref, page):
        # Rendered first: a state that cannot be shown is never kept.
        text = self._render(page)
        write_atomic(self._state_path(ref), json.dumps(page, ensure_ascii=False, indent=1))
        write_atomic(self.location(ref), text)

    @contextlib.contextmanager
    def _change(self, ref):
        """`watch` and `stage` are two processes on one page: one change at a time."""
        with open(os.path.join(self.config.state, f"{ref}.lock"), "w") as lock:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)
            page = self._load(ref)
            if page.get("waiting"):
                # The user ticks and writes in the file: what is there now is what gets rendered back.
                found = SECTION.search(self._text(ref))
                if found:
                    page["kept"] = found[0]
            yield page
            self._save(ref, page)

    def _text(self, ref):
        try:
            with open(self.location(ref), encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def ask(self):
        return self.config.t("ask-markdown")

    def answers(self, ref, items):
        """Per item, (ticked, what the user wrote in it), or None when its mark is gone. The text is None when the
        item holds lines of another that lost its first line: whose words these are is not known."""
        text = self._text(ref)
        lines, marked = text.splitlines(), END in text
        label = self.config.t("answer")
        orphans = {line for item in items if MARK % item.get("mark") not in text
                   for line in item.get("lines", [])} - {label}
        out = []
        for item in items:
            mark = MARK % item.get("mark")
            start = next((i for i, line in enumerate(lines) if mark in line), None)
            if start is None:
                out.append(None)
                continue
            first = lines[start].replace(mark, "").strip()
            rendered = collections.Counter(item.get("lines", []))  # each of its own lines, once
            box = re.match(r"(?:[-*+]|\d+\.) \[([ xX]?)\] *", first)
            note = [first[box.end():].replace(item.get("line", ""), "") if box else first]
            answers = -sum(said.startswith(label) for said in item.get("lines", [])[:-1])  # the details' own
            for line in lines[start + 1:]:
                if "<!-- item:" in line or END in line or (not marked and line.startswith("## ")):
                    break
                line = line.strip()
                answers += line.startswith(label)
                if rendered[line]:
                    rendered[line] -= 1
                else:
                    note.append(line.removeprefix(label))
            said = "\n".join(x.strip() for x in note if x.strip())
            # Only an item with an answer line (the last of its own) can tell.
            if item.get("lines", [])[-1:] == [label] and (answers > 1 or orphans.intersection(note)):
                said = None
            out.append((bool(box and box[1] in ("x", "X")), said))
        return out

    def open(self, job, title, phases, started):
        os.makedirs(self.config.state, exist_ok=True)
        base = f"{datetime.datetime.fromisoformat(started):%Y-%m-%d-%H%M%S}-{job}"
        ref, n = base, 1
        while True:
            try:
                open(self._state_path(ref), "x").close()
                break
            except FileExistsError:
                n += 1
                ref = f"{base}-{n}"
        self._save(ref, {"job": job, "title": title, "status": "in-progress", "started": started, "phase": 0,
                         "phases": len(phases), "names": phases, "rows": ["—"] * len(phases)})
        return ref

    def read(self, ref):
        page = self._load(ref)
        return {key: page.get(key) for key in ("job", "status", "phase", "started")}

    def rows(self, ref):
        return self._load(ref)["rows"]

    def set_row(self, ref, number, text, still=None):
        """`still(page)`, asked under the lock, can call the write off."""
        with self._change(ref) as page:
            if not still or still(page):
                page["rows"][number - 1] = text

    def set_fields(self, ref, still=None, **fields):
        with self._change(ref) as page:
            if not still or still(page):
                page.update(fields)

    def write_body(self, ref, markdown, waiting, how="", answer="", choice=False):
        """Returns the waiting items with their place in the file."""
        items = []
        for item in waiting:
            title = item.get("title", "")
            if not choice:
                title = f"[{title}]({item['url']})" if item.get("url") else title
                title = f"**{title}**: {item.get('need', '')}"
            title = " ".join(title.split())
            details = [] if choice else (item.get("details") or "").splitlines()
            lines = [line.strip() for line in details + [answer] if line.strip()]
            items.append(dict(item, mark=uuid.uuid4().hex[:8], line=title, lines=lines))
        with self._change(ref) as page:
            page.update(body=markdown, waiting=items, how=how, answer=answer, choice=choice)
            page.pop("kept", None)
        return items

    def _render(self, page):
        t = self.config.t
        meta = [(t("status"), t(page["status"])), (t("started"), _time(page["started"])),
                (t("ended"), _time(page.get("ended"))),
                (t("duration"), f"{page['minutes']} min" if page.get("minutes") is not None else ""),
                (t("progress"), f"{page['phase']}/{page['phases']}" if page["phases"] and not page["names"] else ""),
                (t("tokens"), f"{page['tokens']:,}" if page.get("tokens") is not None else ""),
                (t("cost"), f"${page['cost']:.2f}" if page.get("cost") is not None else ""),
                (t("opportunities"), ", ".join(map(str, page.get("opportunities") or [])))]
        out = [f"# {page['title']}", ""] + [f"- {name}: {value}" for name, value in meta if value]
        if page.get("summary"):
            out += ["", f"**{t('summary')}:** {page['summary']}"]
        if page.get("metrics"):
            out += ["", f"## {t('metrics')}"] + [f"- {name}: {value}" for name, value in page["metrics"].items()]
        if page.get("waiting"):
            out += ["", f"## {t('waiting')}", "", page.get("kept") or _section(page)]
        if page["names"]:
            out += ["", f"## {t('phases')}", "", f"| {t('phase')} | {t('situation')} |", "|---|---|"]
            out += [f"| {i}. {name} | {_cell(row)} |" for i, (name, row) in enumerate(zip(page["names"], page["rows"]), 1)]
        if page.get("body"):
            out += ["", page["body"].strip()]
        return "\n".join(out) + "\n"


def _section(page):
    out = ["<!-- waiting -->"] + ([page["how"], ""] if page["how"] else [])
    for item in page["waiting"]:
        box = "x" if item.get("checked") else " "
        out.append(f"- [{box}] {item['line']} {MARK % item['mark']}")
        if page["choice"]:
            continue
        out += [f"  {line}" for line in (item.get("details") or "").splitlines()]
        if page["answer"]:
            said = f"{page['answer']} {item.get('answer', '')}".rstrip()
            out += [""] + [f"  {line}" for line in said.splitlines()]
    return "\n".join(out + [END])


def _time(value):
    return f"{datetime.datetime.fromisoformat(value):%Y-%m-%d %H:%M}" if value else ""


def _cell(text):
    return text.replace("|", "\\|").replace("\n", " ")
