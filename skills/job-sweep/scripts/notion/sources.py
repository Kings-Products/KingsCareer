#!/usr/bin/env python3
"""Job sources kept in a Notion database made from the plugin's template (the id from the profile's notion.json), mirrored to a local markdown page for the sweep.

The database ("[Kings] Vagas → Fontes") holds one page per source: properties for what is
filtered at a glance, the page body for how to search it. Reading through the Notion CLI keeps
the sweep off the Notion MCP: one query for every row, plus one body fetch per page that
changed since the last pull (bodies are cached by last_edited_time).

  pull   Write the mirror (default: ../sources.md, the page job-sweep reads).
         Each page's "Script" section (a heading "Script" followed by a code block) is saved under
         scripts/ instead of going into the mirror, with scripts/index.json listing the active ones.
  run    Run every active source that has a script, with no model involved, through the plugin's
         runner (RUNNER; its header documents the results): one entry per source with "total" and
         "jobs" after the terms and the date filter, or "error", "suspect" or "skipped". It keeps each
         source's last good total in script-health.json and leaves the broken ones in repair/, for the
         source-repair job. --only ID… runs just those; --accept makes what they answer the new normal.
  script-set PAGE FILE
         Write FILE as the source page's Script section (replacing the one there) and tick "Script".
  script-clear PAGE
         Remove the page's Script section and untick "Script" (the source goes back to the agents).
  push   Update rows after a sweep or a source check, from a JSON list:
         [{"id": "<page id>", "last_run": "YYYY-MM-DD", "status": "Ativa", "access": "API pública",
           "how": "<Como buscar>", "notes": "...", "url": "...", "type": "Board de empresa", "region": ["Brasil"],
           "activation": "Ativado", "category": "Gupy", "script": "<file>"}]
         Every key but "id" is optional; "id" may be replaced by "name" (the Fonte title). An entry with
         "create": true and a "name" no row has creates the source (Ativação defaults to Ativado, Status to
         Ativa, Frequência to Diária). "category" (Categoria) is how the sweep batches sources read the
         same way: the ATS or feed for an API source (Gupy, InHire, Greenhouse…), "HTML" for a page.
         "reason" (Motivo desligada, a list) is required with "activation": "Desativado": why the source is
         off (Não é tech, Só navegador, CAPTCHA, Login, Robots proíbe, Fora do ar, Sem lista de vagas,
         Dividida em fontes, Duplicada, Paga, Não é vaga (freelance), A investigar), so a source switched off for one search can be switched back on for another.

A script is one of two things. Lines like `ats_list <board URL or method text>` run the shared ATS
reader once per line and merge the jobs (one source may hold several boards). Anything else is a
Python program, run with `python3 -I` in a scratch folder, that prints every open job of the source as
{"total": <jobs on the board>, "jobs": [{"title", "link", "location", "remote", "date"}]}; the runner
filters the terms and the date, the same way for every source.

Usage: sources.py pull [--out FILE] | run --out DIR --terms T [--since DATE] [--only ID …] [--accept] [--no-playwright]
       | script-set PAGE FILE | script-clear PAGE | push FILE
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from career_profile import data_source, profile_dir  # noqa: E402

PROFILE_SOURCES = os.path.join(profile_dir(), "sources")
DATA_SOURCE = data_source("sources")
CACHE = os.path.join(PROFILE_SOURCES, ".cache")
DEFAULT_OUT = os.path.join(profile_dir(), "sources.md")
SCRIPTS = os.path.join(PROFILE_SOURCES, "scripts")
RUNNER = os.path.join(HERE, "..", "sources_run.py")
SCRIPT_SECTION = re.compile(r"^#+\s*Script\s*\n+```[\w+-]*\n(.*?)\n```\s*", re.S | re.M)
HEALTH = os.path.join(PROFILE_SOURCES, "script-health.json")
# Bodies fetched side by side on a pull; Notion allows ~3 requests/s on average, so a refused fetch waits and retries.
PULL_WORKERS = 8
REPAIR = os.path.join(PROFILE_SOURCES, "repair")

# Order of the sections in the mirror; a status not listed here goes last.
STATUS_ORDER = ["Ativa", "Precisa login", "Fora do ar", "Só acompanhamento", "Desligada"]


def ntn(args, body=None):
    # ntn waits on stdin when nothing is piped, so always give it something.
    out = subprocess.run(["ntn", *args], input=json.dumps(body) if body is not None else "",
                         capture_output=True, text=True, check=True).stdout
    return out


def api(path, method="GET", body=None):
    args = ["api", path] + (["-X", method] if method != "GET" else [])
    return json.loads(ntn(args, body))


def text(prop):
    kind = prop["type"]
    if kind in ("title", "rich_text"):
        return "".join(t["plain_text"] for t in prop[kind])
    if kind == "select":
        return (prop["select"] or {}).get("name", "")
    if kind == "multi_select":
        return ", ".join(o["name"] for o in prop["multi_select"])
    if kind == "date":
        return (prop["date"] or {}).get("start", "")
    if kind == "url":
        return prop["url"] or ""
    return ""


def rows():
    out, cursor = [], None
    while True:
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        page = api(f"v1/data_sources/{DATA_SOURCE}/query", "POST", body)
        out += page["results"]
        if not page.get("has_more"):
            return out
        cursor = page["next_cursor"]


def body_of(page):
    """Page body without the front matter, from cache when the page hasn't changed."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, page["id"] + ".json")
    if os.path.exists(path):
        cached = json.load(open(path))
        if cached["edited"] == page["last_edited_time"]:
            return cached["body"]
    for attempt in range(4):
        try:
            md = ntn(["pages", "get", page["id"]])
            break
        except subprocess.CalledProcessError:
            # Rate limited or a hiccup: wait and try again, longer each time.
            if attempt == 3:
                raise
            time.sleep(2 ** attempt * 3)
    if md.startswith("---"):
        md = md.split("\n---\n", 1)[1] if "\n---\n" in md else ""
    body = md.strip()
    json.dump({"edited": page["last_edited_time"], "body": body}, open(path, "w"))
    return body


def keep_cached_body(page, edited_before):
    """A property update changes last_edited_time but not the body: move the cached body to the new time,
    so the next pull doesn't fetch ~1,300 unchanged bodies again after a sweep's push. Only when the cache
    was current before the update — a body edited since (a script set) must still be fetched."""
    path = os.path.join(CACHE, page.get("id", "") + ".json")
    if page.get("last_edited_time") and os.path.exists(path):
        cached = json.load(open(path))
        if cached["edited"] == edited_before:
            cached["edited"] = page["last_edited_time"]
            json.dump(cached, open(path, "w"))


def pull(out_path):
    db = api(f"v1/databases/{api(f'v1/data_sources/{DATA_SOURCE}')['parent']['database_id']}")
    intro = "".join(t["plain_text"] for t in db.get("description", []))
    pages = rows()
    with concurrent.futures.ThreadPoolExecutor(PULL_WORKERS) as pool:
        bodies = list(pool.map(body_of, pages))
    items = []
    for p, body in zip(pages, bodies):
        props = {k: text(v) for k, v in p["properties"].items()}
        found = SCRIPT_SECTION.search(body)
        items.append({"id": p["id"], "body": SCRIPT_SECTION.sub("", body).strip(),
                      "script": found.group(1) if found else "", **props})
    save_scripts(items)

    rank = {s: i for i, s in enumerate(STATUS_ORDER)}
    items.sort(key=lambda r: (rank.get(r["Status"], len(rank)), r["Tipo"], r["Fonte"].lower()))

    today = datetime.date.today().isoformat()
    lines = [
        "# Job sources",
        "",
        f"**Generated from Notion by `kings sources-pull` on {today}. Do not edit here:** "
        "edit the database \"[Kings] Vagas → Fontes\" (one page per source) and pull again. "
        "Only sources with Ativação = Ativado are swept, every run (Frequência does not gate them). "
        "After a sweep, `kings sources-push <file>` writes Última execução / Status / Notas back.",
        "",
        "## Search",
        "",
        intro,
        "",
    ]
    for status in STATUS_ORDER + sorted({r["Status"] for r in items} - set(STATUS_ORDER)):
        group = [r for r in items if r["Status"] == status]
        if not group:
            continue
        lines += [f"## {status or 'Sem status'}", "",
                  "| Fonte | Ativação | Tipo | Acesso | Categoria | Região | Frequência | Última execução | Como buscar | Notas | Script | id |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in group:
            name = f"[{r['Fonte']}]({r['URL']})" if r["URL"] else r["Fonte"]
            cells = [name, r["Ativação"], r["Tipo"], r["Acesso"], r.get("Categoria", ""), r["Região"], r["Frequência"],
                     r["Última execução"], r["Como buscar"], r["Notas"], "sim" if r["script"] else "", r["id"]]
            lines.append("| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |")
        lines.append("")

    lines += ["## Details per source", ""]
    for r in items:
        if r["body"] and r["Status"] != "Desligada":
            # Page bodies use "##" headings; push them under the source's own heading.
            body = re.sub(r"^(#+) ", lambda m: "#" * (len(m.group(1)) + 2) + " ", r["body"], flags=re.M)
            lines += [f"### {r['Fonte']}", "", body, ""]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"{out_path}: {len(items)} sources")
    bare = [r["Fonte"] for r in items if r["Ativação"] == "Ativado" and r["Status"] == "Ativa"
            and r["Acesso"] in SCRIPTED_ACCESS and not r["script"] and r.get("Categoria") != "Script"
            # The ATS-search rows are web-search discovery read by an agent, not one list to script.
            and not r["Fonte"].startswith("Busca por ATS")]
    if bare:
        print(f"WARNING: {len(bare)} active API/page sources without a script (read by agents until they get one): "
              + ", ".join(bare))


def save_scripts(items):
    """One file per source script, plus the index of the active ones that `run` reads."""
    os.makedirs(SCRIPTS, exist_ok=True)
    for name in os.listdir(SCRIPTS):
        os.remove(os.path.join(SCRIPTS, name))
    index = []
    for r in items:
        if not r["script"]:
            continue
        with open(os.path.join(SCRIPTS, r["id"] + ".txt"), "w", encoding="utf-8") as f:
            f.write(r["script"] + "\n")
        if r["Ativação"] == "Ativado" and r["Status"] == "Ativa":
            index.append({"id": r["id"], "name": r["Fonte"], "url": r["URL"], "access": r["Acesso"],
                          "category": r.get("Categoria", ""), "type": r["Tipo"]})
    json.dump(index, open(os.path.join(SCRIPTS, "index.json"), "w"), ensure_ascii=False, indent=1)


def run(opts):
    """The plugin's runner over the scripts `pull` saved, with this profile's health file and repair queue."""
    args = [sys.executable, RUNNER, "run", "--scripts", SCRIPTS, "--out", opts.out, "--terms", opts.terms,
            "--workers", str(opts.workers), "--health", HEALTH, "--repair", REPAIR]
    if opts.since:
        args += ["--since", opts.since]
    for flag in ("no_playwright", "accept"):
        if getattr(opts, flag):
            args.append("--" + flag.replace("_", "-"))
    if opts.only:
        args += ["--only", *opts.only]
    sys.exit(subprocess.run(args).returncode)


def drop_script(page_id):
    """Deletes the page's Script section (heading + code block), when there is one."""
    blocks = api(f"v1/blocks/{page_id}/children?page_size=100")["results"]
    for i, b in enumerate(blocks):
        if b["type"].startswith("heading_") and \
                "".join(t["plain_text"] for t in b[b["type"]]["rich_text"]).strip() == "Script":
            api(f"v1/blocks/{b['id']}", "DELETE")
            if i + 1 < len(blocks) and blocks[i + 1]["type"] == "code":
                api(f"v1/blocks/{blocks[i + 1]['id']}", "DELETE")
            break


def script_clear(page_id):
    drop_script(page_id)
    api(f"v1/pages/{page_id}", "PATCH", {"properties": {"Script": {"checkbox": False}}})
    print(f"script removed from {page_id}")


def script_set(page_id, file):
    """Replaces the page's Script section with FILE, and ticks "Script"."""
    code = open(file, encoding="utf-8").read().strip()
    drop_script(page_id)
    shell = all(l.strip().startswith("ats_list ") for l in code.splitlines() if l.strip())
    # A rich_text item holds at most 2000 characters
    chunks = [{"type": "text", "text": {"content": code[i:i + 2000]}} for i in range(0, len(code), 2000)]
    api(f"v1/blocks/{page_id}/children", "PATCH", {"children": [
        {"type": "heading_2", "heading_2": {"rich_text": [{"type": "text", "text": {"content": "Script"}}]}},
        {"type": "code", "code": {"language": "shell" if shell else "python", "rich_text": chunks}}]})
    api(f"v1/pages/{page_id}", "PATCH", {"properties": {"Script": {"checkbox": True}}})
    print(f"script set on {page_id}")


# The source skills send neutral names (sources-command contract); the database keeps Portuguese options.
# A value already in the database's own names passes through unchanged.
NAMES = {
    "activation": {"on": "Ativado", "off": "Desativado"},
    "access": {"api": "API pública", "public API / feed": "API pública", "page": "Página", "plain page": "Página",
               "browser": "Navegador", "logged-in browser": "Navegador logado"},
    "status": {"active": "Ativa", "needs login": "Precisa login", "down": "Fora do ar", "record only": "Só acompanhamento",
               "off": "Desligada"},
    "category": {"own API": "API própria", "browser": "Navegador"},
    "type": {"board": "Board de empresa", "company board": "Board de empresa", "aggregator": "Agregador",
             "list": "Lista curada", "platform": "Rede de talentos"},
    "reason": {"not-tech": "Não é tech", "browser-only": "Só navegador", "captcha": "CAPTCHA", "login": "Login",
               "robots": "Robots proíbe", "down": "Fora do ar", "no-listing": "Sem lista de vagas",
               "split": "Dividida em fontes", "duplicate": "Duplicada", "paid": "Paga",
               "not-jobs": "Não é vaga (freelance)", "to-investigate": "A investigar"},
    "region": {"Brazil": "Brasil", "US": "EUA", "USA": "EUA", "United States": "EUA", "Canada": "Canadá",
               "Europe": "Europa", "India": "Índia", "Spain": "Espanha", "Mexico": "México", "Poland": "Polônia",
               "UK": "Reino Unido", "United Kingdom": "Reino Unido", "Germany": "Alemanha", "France": "França",
               "remote": "Global", "worldwide": "Global"},
}


def localize(u):
    """The entry with every neutral value turned into the database's option name."""
    u = dict(u)
    for key, names in NAMES.items():
        value = u.get(key)
        if isinstance(value, list):
            u[key] = [names.get(v, v) for v in value]
        elif isinstance(value, str):
            u[key] = names.get(value, value)
    return u


def fields(u):
    """The Notion properties for the optional keys of one push entry."""
    props = {}
    if u.get("url"):
        props["URL"] = {"url": u["url"]}
    if u.get("type"):
        props["Tipo"] = {"select": {"name": u["type"]}}
    if u.get("region"):
        # A bare string would be iterated letter by letter.
        regions = [u["region"]] if isinstance(u["region"], str) else u["region"]
        props["Região"] = {"multi_select": [{"name": r} for r in regions]}
    if u.get("how"):
        props["Como buscar"] = {"rich_text": [{"text": {"content": u["how"][:2000]}}]}
    if "access" in u:
        props["Acesso"] = {"select": {"name": u["access"]}}
    if u.get("category"):
        props["Categoria"] = {"select": {"name": u["category"]}}
    if "notes" in u:
        props["Notas"] = {"rich_text": [{"text": {"content": u["notes"][:2000]}}]}
    if u.get("reason"):
        reasons = [u["reason"]] if isinstance(u["reason"], str) else u["reason"]
        props["Motivo desligada"] = {"multi_select": [{"name": r} for r in reasons]}
    return props


SCRIPTED_ACCESS = ("API pública", "Página")


def needs_script(u, page_id):
    """An entry that would leave a source on through an API or a page without a script."""
    if u.get("script") or u.get("activation") == "Desativado":
        return False
    access = u.get("access")
    if page_id is None:
        return u.get("create") and (access or "") in SCRIPTED_ACCESS
    if access not in SCRIPTED_ACCESS and u.get("activation") != "Ativado":
        return False
    p = api(f"v1/pages/{page_id}")["properties"]
    on = (u.get("activation") or text(p["Ativação"])) == "Ativado"
    return on and (access or text(p["Acesso"])) in SCRIPTED_ACCESS and not p["Script"]["checkbox"]


def push(file):
    updates = json.load(open(file))
    by_name = None
    edited = {p["id"]: p["last_edited_time"] for p in rows()}
    for u in map(localize, updates):
        if needs_script(u, u.get("id")):
            print(f"skip: {u.get('name') or u.get('id')} would be on through {u.get('access') or 'its access'} "
                  "without a script: give \"script\": <file>, or record it off with a reason", file=sys.stderr)
            continue
        if u.get("activation") == "Desativado" and not u.get("reason"):
            print(f"skip: {u.get('name') or u.get('id')} is switched off without a reason", file=sys.stderr)
            continue
        page_id = u.get("id")
        if not page_id and u.get("create"):
            if by_name is None:
                by_name = {text(p["properties"]["Fonte"]).lower(): p["id"] for p in rows()}
            if u["name"].lower() not in by_name:
                props = {"Fonte": {"title": [{"text": {"content": u["name"]}}]},
                         "Ativação": {"select": {"name": u.get("activation", "Ativado")}},
                         "Status": {"select": {"name": u.get("status", "Ativa")}},
                         "Frequência": {"select": {"name": "Diária"}}, **fields(u)}
                page = api("v1/pages", "POST", {"parent": {"type": "data_source_id", "data_source_id": DATA_SOURCE},
                                                 "properties": props})
                print(f"created {u['name']}: {page.get('id')}")
                if u.get("script"):
                    script_set(page["id"], u["script"])
                continue
        if not page_id:
            if by_name is None:
                by_name = {text(p["properties"]["Fonte"]).lower(): p["id"] for p in rows()}
            page_id = by_name.get(u["name"].lower())
            if not page_id:
                print(f"skip: no source named {u['name']!r}", file=sys.stderr)
                continue
        props = fields(u)
        if "activation" in u:
            props["Ativação"] = {"select": {"name": u["activation"]}}
        if "last_run" in u:
            props["Última execução"] = {"date": {"start": u["last_run"]}}
        if "status" in u:
            props["Status"] = {"select": {"name": u["status"]}}
        if props:
            page = api(f"v1/pages/{page_id}", "PATCH", {"properties": props})
            keep_cached_body(page, edited.get(page_id))
            print(f"updated {u.get('name') or page_id}: {', '.join(props)}")
        if u.get("script"):
            script_set(page_id, u["script"])
            edited.pop(page_id, None)


def main():
    args = argparse.ArgumentParser()
    sub = args.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull")
    p.add_argument("--out", default=DEFAULT_OUT)
    q = sub.add_parser("push")
    q.add_argument("file")
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--terms", required=True)
    r.add_argument("--since")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--only", nargs="*")
    r.add_argument("--accept", action="store_true")
    r.add_argument("--no-playwright", action="store_true")
    c = sub.add_parser("script-clear")
    c.add_argument("page")
    s = sub.add_parser("script-set")
    s.add_argument("page")
    s.add_argument("file")
    opts = args.parse_args()
    if opts.cmd == "pull":
        pull(opts.out)
    elif opts.cmd == "push":
        push(opts.file)
    elif opts.cmd == "run":
        run(opts)
    elif opts.cmd == "script-clear":
        script_clear(opts.page)
    else:
        script_set(opts.page, opts.file)


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
