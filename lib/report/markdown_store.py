"""The run report as one markdown file, `<folder>/<YYYY-MM-DD-HHMMSS>-<job>.md`. Its state is JSON beside the
other run files, and the page is rendered whole from it on every change."""
import contextlib
import datetime
import json
import os

try:
    import fcntl
except ImportError:  # no lock where the system has none
    fcntl = None


def write_atomic(path, text):
    """A reader sees the old file or the new one, never half of one."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        f.write(text)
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
            yield page
            self._save(ref, page)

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

    def write_body(self, ref, markdown, waiting):
        self.set_fields(ref, body=markdown, waiting=waiting)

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
            out += ["", f"## {t('waiting')}"]
            for item in page["waiting"]:
                title = f"[{item.get('title', '')}]({item['url']})" if item.get("url") else item.get("title", "")
                out.append(f"- [ ] **{title}**: {item.get('need', '')}")
                out += [f"  {line}" for line in (item.get("details") or "").splitlines()]
        if page["names"]:
            out += ["", f"## {t('phases')}", "", f"| {t('phase')} | {t('situation')} |", "|---|---|"]
            out += [f"| {i}. {name} | {_cell(row)} |" for i, (name, row) in enumerate(zip(page["names"], page["rows"]), 1)]
        if page.get("body"):
            out += ["", page["body"].strip()]
        return "\n".join(out) + "\n"


def _time(value):
    return f"{datetime.datetime.fromisoformat(value):%Y-%m-%d %H:%M}" if value else ""


def _cell(text):
    return text.replace("|", "\\|").replace("\n", " ")
