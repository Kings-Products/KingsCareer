# Template: a SHARED board, one account of a recruiting platform that posts for many client employers (a Workable
# account used by an agency, for instance). Copy it, fill the CONFIG block, check it against the page.
#
# The widget feed has no employer field, so the employer is read from the description ("About Acme", "Acme is a ...").
# Two uses, one script:
#   CLIENT = None       -> the whole board, each posting tagged with its employer in "company" (null when the text only
#                          says "our client": never filled with the agency's name, which would make every role look like
#                          one employer's)
#   CLIENT = "Acme"     -> only the postings whose description names that client, for a source that is one employer
#                          living on the shared board (record it as shared, low confidence: the match is a text search)
# One request carries every description (`details=true`); the board's own count is the board's, not the client's.
# timeout: 120
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request

# --- CONFIG -------------------------------------------------------------------------------------------------------
FEED = "https://apply.workable.com/api/v1/widget/accounts/acme?details=true"
CLIENT = None
# ------------------------------------------------------------------------------------------------------------------

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept": "application/json"}
WORD = r"[A-Z][\w&.'-]*"
NAME = r"(%s(?:\s+(?:of\s+|and\s+|&\s+)?%s){0,4})" % (WORD, WORD)
VERB = r"(?:is|are|was|provides?|specializ\w+|offers?|operates?|delivers?|helps?|runs?|builds?|develops?|serves?|seeks?|is looking|is hiring)\b"
# Capitalised words that start a sentence or name a section, never an employer
NOT_A_NAME = {"we", "our", "the", "this", "that", "it", "you", "your", "role", "job", "position", "company", "client",
              "responsibilities", "requirements", "about", "overview", "key", "what", "who", "benefits", "skills", "join"}
PATTERNS = [
    r"\bAbout (?:the company|us)?\s*[:\-]?\s*" + NAME + r"\s+" + VERB,
    r"\bCompany (?:Overview|Profile|Background)\s*[:\-]?\s*(?:About\s+)?" + NAME + r"\s+" + VERB,
    r"\bAbout\s+(?!the\b|us\b|this\b|you\b)" + NAME,
    r"(?:^|[.!?:]\s+)" + NAME + r"\s+" + VERB,
]


def text_of(description):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(description or "")))).strip()


def employer(text):
    """The employer a description names, or None. Heuristic: check a sample before trusting it on a new board."""
    head = text[:1500]
    for pattern in PATTERNS:
        for m in re.finditer(pattern, head):
            # "About Acme Acme is a ..." captures the name twice
            name = re.sub(r"\b(.+?)(?:\s+\1)+\b", r"\1", m.group(1).strip(" .,:;-"))
            if name and name.split()[0].lower() not in NOT_A_NAME and 2 <= len(name) <= 45:
                return name
    return None


def fetch(url=FEED):
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:
            last = str(e)
        time.sleep(4 * (attempt + 1))
    raise RuntimeError(last)


def convert(postings, client=CLIENT):
    jobs = []
    for p in postings:
        text = text_of(p.get("description"))
        if client and not re.search(r"\b%s\b" % re.escape(client), text, re.I):
            continue
        place = ", ".join(x for x in (p.get("city"), p.get("country")) if x) or None
        job = {"title": (p.get("title") or "").strip(), "link": p.get("url") or "https://apply.workable.com/j/%s" % p["shortcode"],
               "location": place, "remote": bool(p.get("telecommuting")), "date": p.get("published_on")}
        if not client:
            job["company"] = employer(text)
        jobs.append(job)
    return jobs


def main():
    postings = fetch().get("jobs")
    if not postings:
        raise RuntimeError("the feed is empty")
    jobs = convert(postings)
    print(json.dumps({"total": len(jobs), "jobs": jobs}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"error": "shared board feed: %s" % e}))
        sys.exit(1)
