# Sólides Vagas (https://vagas.solides.com.br), openings in Brazil, in Portuguese, read through its public MCP server,
# made for programs and without a login: https://solides.com.br/lp/mcp-solides-vagas/
# Keep each job's link as it comes (it says the visit came through the server).
# One search per term of KINGS_TERMS, newest first, back to KINGS_SINCE.
# timeout: 600
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as common  # noqa: E402

API = "https://mcp.solides.com.br/ats/candidate"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
GAP = 1.5
MAX_PAGES = 20        # 50 jobs a page
MAX_REQUESTS = 120
session = {}


def message(method, params, number=1):
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if number:
        body["id"] = number
    return json.dumps(body).encode()


def open_session(deadline):
    """The server answers only inside a session, whose id comes in a header."""
    hello = {"protocolVersion": "2025-03-26", "capabilities": {},
             "clientInfo": {"name": "job-search-script", "version": "1"}}
    request = urllib.request.Request(API, data=message("initialize", hello), headers=dict(common.UA, **HEADERS))
    with urllib.request.urlopen(request, timeout=common.TIMEOUT) as answer:
        session["Mcp-Session-Id"] = answer.headers["Mcp-Session-Id"]
    common.get(API, deadline, dict(HEADERS, **session), message("notifications/initialized", {}, None))


def build(term, page):
    return message("tools/call", {"name": "buscar_vagas", "arguments": {"title": term, "page": page, "take": 50}}, 2)


def parse(body):
    """(rows, whether another page follows). The result is JSON written inside the answer's text."""
    text = body.decode("utf-8", "replace")
    events = [line[5:] for line in text.splitlines() if line.startswith("data:")]
    result = json.loads(events[-1] if events else text)["result"]
    content = result["content"][0]["text"]
    if result.get("isError"):
        raise ValueError(content[:120])
    found = json.loads(content)
    return found["vagas"], found.get("pagina_atual", 0) < found.get("total_paginas", 0)


def convert(row):
    mode = row.get("modalidade")
    return {"title": row["titulo"], "link": row["link_candidatura"], "company": row.get("empresa") or None,
            "location": row.get("local") or None, "remote": mode == "remoto" if mode else None,
            "date": common.day(row.get("publicado_em"))}


def page_of(term, page, deadline):
    if not session:
        open_session(deadline)
    return parse(common.get(API, deadline, dict(HEADERS, **session), build(term, page)))


def main():
    return common.search("solides", page_of, convert, gap=GAP, max_pages=MAX_PAGES, max_requests=MAX_REQUESTS)


if __name__ == "__main__":
    common.emit(main)
