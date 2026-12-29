#!/usr/bin/env python3
"""Builds the CV, one HTML and one PDF per language, from the file or page that holds the candidate's approved texts.

  cv_build.py (--from <texts.md> | --page <notion page id>) [--lang <code>]... [--template <file.html>]
              [--education-first] [--compact] [--name <output name>] [--browser <path>] [--out <dir>]

The texts are one `## ` block per CV section, in the order of the CV, each with its text per language:

  markdown      `### en`, `### pt-BR` … under the block (the profile template's `cv/texts.md` explains every line)
  Notion page   as `ntn pages get <id>` prints it: a `<tab icon="flag">` per language inside the block, the lines
                in a synced block or directly in the tab (its first line, the tab's name, is not text). Everything outside the tabs is ignored. `--page` also
                saves the page as `<out>/cv-page.md`.

Block titles are recognised by how they start, in English or Portuguese: header, summary, skills, experience
(`Exp → Company` too, one block per job), projects, education. Any other block is a section with its own title.

The PDF is printed headless by the first of Chrome, Edge, Chromium, Brave, Vivaldi or Opera that works, system or
user install, on macOS, Linux and Windows (`--browser <path>` or `KINGS_CAREER_BROWSER` picks one; `none` turns
printing off). Exit codes: 0 done · 1 the texts or the template cannot be used · 3 no browser, only the HTML was
written · 4 no browser printed it, only the HTML was written. Python 3.9+, standard library only.
"""
import argparse
import html
import ntpath
import os
import posixpath
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "cv.html"
NO_BROWSER, PRINT_FAILED = 3, 4
PRINT_TIMEOUT = 60
MAX_PAGES = 2

# How a block's title starts, per section. The first match wins; none → an extra section.
KINDS = [
    ("header", r"header|contact|contato|cabeçalho|cabecalho"),
    ("summary", r"summary|profile|about|objective|resumo|perfil|sobre|objetivo"),
    ("skills", r"skills|technical skills|core skills|expertise|habilidades|competências|competencias|conhecimentos"),
    ("experience", r"exp\b|experience|experiência|experiencia|professional experience|work experience|employment"),
    ("projects", r"projects?\b|projetos?\b"),
    ("education", r"education|academic|educação|educacao|formação|formacao"),
]
TITLES = {
    "en": {"summary": "Summary", "skills": "Skills", "experience": "Experience", "projects": "Projects",
           "education": "Education"},
    "pt": {"summary": "Resumo", "skills": "Habilidades", "experience": "Experiência profissional",
           "projects": "Projetos", "education": "Educação"},
}
# Country of a flag emoji → language of the tab; an unlisted country is used as the code itself.
FLAG_LANGUAGES = {"US": "en", "GB": "en", "CA": "en", "AU": "en", "IE": "en", "NZ": "en", "BR": "pt-BR",
                  "PT": "pt-PT", "ES": "es", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "FR": "fr",
                  "DE": "de", "AT": "de", "IT": "it", "NL": "nl", "JP": "ja", "CN": "zh", "KR": "ko", "PL": "pl",
                  "SE": "sv", "DK": "da", "NO": "no", "FI": "fi"}
HEADER_KEYS = {"name": "name", "nome": "name", "title": "title", "headline": "title", "cargo": "title",
               "título": "title", "titulo": "title", "email": "email", "e-mail": "email"}
MODES = {"remote", "hybrid", "on-site", "onsite", "on site", "remoto", "remota", "híbrido", "híbrida",
         "presencial"}
SAFE_SCHEMES = ("http", "https", "mailto")

LANGUAGE = re.compile(r"[a-z]{2}(?:-[a-z]{2,4})?$", re.I)
LINK = re.compile(r"\[([^\]]*)\]\(((?:[^()\s]|\([^()\s]*\))*)\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
FIELD = re.compile(r"\*\*([^*]+?)(:\*\*|\*\*:?)\s*(.*)$")  # the label, its colon, the value
DOMAIN = re.compile(r"(?:[\w-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$", re.I)
SCHEME = re.compile(r"([a-z][a-z0-9+.-]*):", re.I)
DATE = re.compile(r"\b(?:19|20)\d{2}\b|\b(?:present|current|atual)\b", re.I)
TITLE_SEPARATOR = re.compile(r"\s+(?:—|--)\s+")
# Markdown escapes are parked in the private-use area so an escaped bracket or asterisk is never read as syntax.
ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
PARKED = re.compile("[\ue021-\ue07e]")


class CVError(Exception):
    """The texts or the template cannot be used; the message is for the person who has to fix them."""


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


# --- reading the texts ----------------------------------------------------------------------------------------

def language_code(code):
    base, _, region = code.partition("-")
    return base.lower() + ("-" + (region.upper() if len(region) == 2 else region.title()) if region else "")


def flag_language(icon):
    letters = "".join(chr(ord(c) - 0x1F1E6 + ord("A")) for c in icon if 0x1F1E6 <= ord(c) <= 0x1F1FF)
    if len(letters) == 2:
        return FLAG_LANGUAGES.get(letters, letters.lower())
    return language_code(icon) if LANGUAGE.match(icon) else None


def park(line):
    # An escaped pipe is still the separator of a dates line: Notion escapes the one the person typed.
    line = line.replace("\\|", "|")
    return ESCAPE.sub(lambda m: chr(0xE000 + ord(m.group(1))), line)


def unpark(text):
    return PARKED.sub(lambda m: chr(ord(m.group(0)) - 0xE000), text)


def heading_title(line):
    return unpark(re.sub(r"\s*\{[^{}]*\}\s*$", "", park(line[3:])).replace("**", "").strip())


def is_bullet(line):
    return line[:2] in ("- ", "* ")


def parse_markdown(text):
    """[(title, {lang: [lines]})] from the plain markdown format."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    blocks, langs, lines = [], None, None
    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("## "):
            langs, lines = {}, None
            blocks.append((heading_title(raw), langs))
        elif raw.startswith("# "):
            langs, lines = None, None
        elif langs is None or not line:
            continue
        elif raw.startswith("### "):
            code = raw[4:].strip()
            lines = langs.setdefault(language_code(code), []) if LANGUAGE.match(code) else None
        elif lines is None:
            continue
        elif raw[:1] in (" ", "\t") and lines and is_bullet(lines[-1]) and not is_bullet(line):
            lines[-1] += " " + park(line)  # a bullet wrapped onto an indented line
        else:
            lines.append(park(line))
    return blocks


def is_tab_name(line):
    """The tab's own name ("EN", "English"), printed as the first line of a tab: short and nothing like content."""
    return len(line) <= 30 and not (is_bullet(line) or starts_entry(line) or "**" in line)


def tab_content(direct, synced):
    """A tab with a synced block holds its text there; without one, the text follows the tab's name."""
    if synced is not None:
        return synced
    return direct[1:] if direct and is_tab_name(direct[0]) else direct


def parse_notion(text):
    """[(title, {lang: [lines]})] from a page as `ntn pages get` prints it."""
    blocks, langs, tab, skipped = [], None, None, 0
    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("## "):
            langs, tab, skipped = {}, None, 0
            blocks.append((heading_title(raw), langs))
            continue
        if raw.startswith("# "):
            langs, tab = None, None
            continue
        if langs is None:
            continue
        # Callouts and toggles hold the person's notes, inside a tab or outside it.
        opened = len(re.findall(r"<(?:details|callout)\b", line))
        closed = len(re.findall(r"</(?:details|callout)>", line))
        if skipped or opened:
            skipped = max(skipped + opened - closed, 0)
            continue
        start = re.match(r"<tab\b([^>]*)>", line)
        if start:
            names = [m.group(1) for attr in ("icon", "title")
                     for m in [re.search(rf'\b{attr}="([^"]*)"', start.group(1))] if m]
            code = next((c for c in map(flag_language, names) if c), None)
            tab = {"code": code, "direct": [], "synced": None, "inside": False} if code else None
            if not code:
                warn(f"'{blocks[-1][0]}': a tab with no language flag was ignored")
        elif tab is None:
            continue
        elif line.startswith("</tab>"):
            langs.setdefault(tab["code"], []).extend(tab_content(tab["direct"], tab["synced"]))
            tab = None
        elif re.match(r"<synced_block\b", line):
            tab["inside"], tab["synced"] = True, tab["synced"] or []
        elif line.startswith("</synced_block>"):
            tab["inside"] = False
        elif not re.match(r"<(?:embed|unknown|file|image|video|audio|pdf|table_of_contents)\b", line):
            line = re.sub(r"<br\s*/?>", " ", park(line))
            line = re.sub(r"</?(?:synced_block_reference|span|mention-[\w-]+|empty-block|columns|column)\b[^>]*>",
                          "", line)
            line = re.sub(r'\s*\{(?:color|toggle)="[^"]*"\}\s*$', "", line).strip()
            if line and not line.startswith("#"):
                (tab["synced"] if tab["inside"] else tab["direct"]).append(line)
    return blocks


def parse(text):
    notion = re.search(r"^\s*<tab\b", re.sub(r"<!--.*?-->", "", text, flags=re.S), re.M)
    return (parse_notion if notion else parse_markdown)(text)


def read_page(page_id):
    try:
        return subprocess.run(["ntn", "pages", "get", page_id], check=True, capture_output=True, text=True,
                              encoding="utf-8", timeout=PRINT_TIMEOUT).stdout
    except FileNotFoundError:
        raise CVError("--page needs the Notion CLI (`ntn`): install it, or save the page and use --from")
    except subprocess.TimeoutExpired:
        raise CVError("`ntn pages get` did not answer in time")
    except subprocess.CalledProcessError as error:
        raise CVError(f"`ntn pages get` failed: {error.stderr.strip()}")


# --- HTML -----------------------------------------------------------------------------------------------------

def safe_href(url):
    """The address as a link, or None when its scheme is not one a CV may carry."""
    url = unpark(url).strip()
    if not url or re.search(r"[\s\x00-\x1f]", url):
        return None
    scheme = SCHEME.match(url)
    if scheme:
        return url if scheme.group(1).lower() in SAFE_SCHEMES else None
    return "https://" + url if DOMAIN.match(url) else None


def anchor(href, label):
    return f'<a href="{html.escape(href)}">{label}</a>'


def escaped(text):
    return html.escape(unpark(text))


def bold(text):
    return BOLD.sub(r"<b>\1</b>", escaped(text))


def inline(text):
    """A line of the texts as HTML: everything escaped, only bold and safe links become elements."""
    out, last = [], 0
    for match in LINK.finditer(text):
        out.append(bold(text[last:match.start()]))
        href = safe_href(match.group(2))
        if not href:
            warn(f"link left as plain text (only http, https and mailto): {unpark(match.group(2))}")
        out.append(anchor(href, bold(match.group(1))) if href else bold(match.group(1)))
        last = match.end()
    return "".join(out) + bold(text[last:])


def contact_item(value):
    """One entry of the contact line: an address, a site or plain text."""
    if LINK.search(value):
        return inline(value)
    plain = unpark(value)
    if re.fullmatch(r"[^\s@:/]+@[^\s@]+\.[\w-]+", plain):
        return anchor("mailto:" + plain, html.escape(plain))
    scheme = SCHEME.match(plain)
    if scheme and scheme.group(1).lower() not in SAFE_SCHEMES and "//" not in plain[:scheme.end() + 2]:
        if not re.search(r"\s", plain):
            warn(f"link left as plain text (only http, https and mailto): {plain}")
        return escaped(value)
    href = safe_href(value)
    if not href:
        return escaped(value)
    return anchor(href, html.escape(re.sub(r"^(?:https?://)?(?:www\.)?|^mailto:|/$", "", plain)))


def render_header(lines):
    name, title, contacts = "", "", []
    for line in lines:
        line = line[2:].strip() if is_bullet(line) else line
        field = FIELD.match(line)
        key, value = (field.group(1).strip().lower(), field.group(3).strip()) if field else ("", line.strip())
        if not value or value == "-":
            continue
        kind = HEADER_KEYS.get(key)
        if kind == "name":
            name = value
        elif kind == "title":
            title = value
        else:
            contacts.append(contact_item(value))
    plain_name = LINK.sub(r"\1", name).replace("**", "")
    return {
        "name": escaped(plain_name),
        "heading": f"<h1>{inline(name)}</h1>" if name else "",
        "headline": f'<p class="role">{inline(title)}</p>' if title else "",
        "contact": f'<p class="contact">{" | ".join(contacts)}</p>' if contacts else "",
    }, unpark(plain_name)


def meaningful(line):
    """False for an empty field of the texts template: a bare bullet, or a label with nothing after it."""
    line = line[1:].strip() if line.startswith(("- ", "* ")) or line in ("-", "*") else line
    field = FIELD.match(line)
    return bool(line) and not (field and ":" in field.group(2) and not field.group(3).strip())


def render_lines(lines):
    """Paragraphs and bullet lists, in the order written."""
    out, items = [], []
    for line in lines + [None]:
        if line is not None and is_bullet(line):
            items.append(f"<li>{inline(line[2:].strip())}</li>")
            continue
        if items:
            out.append("<ul>\n" + "\n".join(items) + "\n</ul>")
            items = []
        if line is not None:
            out.append(f"<p>{inline(line)}</p>")
    return "\n".join(out)


def starts_entry(line):
    return "|" in line or bool(TITLE_SEPARATOR.search(line))


def is_dates_line(line):
    """`dates | place`, the line that opens an entry."""
    return not is_bullet(line) and "|" in line and bool(DATE.search(line)) and not TITLE_SEPARATOR.search(line)


def split_entries(lines):
    """One block is one entry until another `dates | place` line: a paragraph with a dash is never a new one."""
    entries = []
    for line in lines:
        if not entries or is_dates_line(line):
            entries.append([])
        entries[-1].append(line)
    return entries


def split_head(lines):
    """(dates line, title line, the rest) of an entry; either of the first two may be missing."""
    head = []
    while len(head) < 2 and len(head) < len(lines) and not is_bullet(lines[len(head)]):
        head.append(lines[len(head)])
    if not head:
        return "", "", lines
    first = head[0]
    second_is_title = len(head) == 2 and bool(TITLE_SEPARATOR.search(head[1]))
    meta = not TITLE_SEPARATOR.search(first) and (
        "|" in first or second_is_title or bool(DATE.search(first)) or bool(DOMAIN.match(unpark(first))))
    if meta and len(head) == 2:
        return first, head[1], lines[2:]
    if meta and "|" in first:
        return first, "", lines[1:]
    return "", first, lines[1:]


def split_meta(meta):
    """`dates | place | mode`, any of them missing; a link (a project's) may stand among them."""
    dates, place, mode, link = [], "", "", ""
    for part in (p.strip() for p in meta.split("|")):
        if not part:
            continue
        if LINK.search(part) or DOMAIN.match(unpark(part)) or SCHEME.match(unpark(part)):
            link = contact_item(part)
        elif DATE.search(part):
            dates.append(part)
        elif unpark(part).lower() in MODES:
            mode = part.lower()  # it reads inside parentheses, after the place
        elif place:
            mode = part
        else:
            place = part
    return " | ".join(dates), place, mode, link


def row(left, right, extra=""):
    right = f'<span class="right">{right}</span>' if right else ""
    return f'<div class="line{extra}"><span>{left}</span>{right}</div>'


def render_entry(lines):
    meta, title, rest = split_head(lines)
    dates, place, mode, link = split_meta(meta)
    parts = TITLE_SEPARATOR.split(title, maxsplit=1)
    role, company = (parts[0], parts[1]) if len(parts) == 2 else ("", title)
    where = inline(place)
    if mode:
        where = f"{where} ({inline(mode)})" if where else inline(mode)
    right = " · ".join(x for x in (where, link) if x)
    when = inline(dates)
    if not role and not right:
        right, when = when, ""
    out = ['<div class="job">']
    if company or right:
        out.append(row(f"<b>{inline(company)}</b>" if company else "", right))
    if role or when:
        out.append(row(inline(role), when, " sub"))
    if rest:
        out.append(render_lines(rest))
    return "\n".join(out + ["</div>"])


def section_kind(title):
    lowered = title.lower().strip()
    return next((kind for kind, pattern in KINDS if re.match(rf"(?:{pattern})", lowered)), "extra")


def group(blocks, lang):
    """(header lines, [{kind, title, chunks}]) for one language: blocks of one section merged, in page order."""
    header, sections = [], {}
    for heading, langs in blocks:
        kind = section_kind(heading)
        lines = [line for line in langs.get(lang, []) if meaningful(line)]
        if not lines:
            if any(meaningful(line) for other in langs.values() for line in other):
                warn(f"'{heading}' has no {lang} text: left out of the {lang} CV")
            continue
        if kind == "header":
            header += lines
            continue
        title = ""
        field = FIELD.match(lines[0])
        if field and field.group(1).strip().lower() in ("title", "título", "titulo"):
            title, lines = field.group(3).strip(), lines[1:]
        key = kind if kind != "extra" else "extra:" + heading.lower()
        section = sections.setdefault(key, {"kind": kind, "heading": heading, "title": "", "chunks": []})
        section["title"] = section["title"] or title
        if lines:
            section["chunks"].append(lines)
    return header, [s for s in sections.values() if s["chunks"]]


def render_section(section, lang):
    kind = section["kind"]
    title = inline(section["title"])
    if not title and kind == "extra":
        title = html.escape(section["heading"])
    elif not title:
        titles = TITLES.get(lang.split("-")[0])
        if not titles:
            warn(f"no section titles for '{lang}': add a `**Title:**` line to the '{section['heading']}' block")
        title = (titles or TITLES["en"])[kind]
    # An extra section is made of entries when a block opens like one; a sentence with a dash in it does not.
    entries = kind in ("experience", "projects", "education") or (kind == "extra" and any(
        not is_bullet(chunk[0]) and starts_entry(chunk[0]) and not chunk[0].endswith(".")
        for chunk in section["chunks"]))
    if entries:
        body = "\n".join(render_entry(entry) for chunk in section["chunks"] for entry in split_entries(chunk))
    else:
        body = render_lines([line for chunk in section["chunks"] for line in chunk])
    return f"<h2>{title}</h2>\n{body}"


def languages(blocks):
    """The languages that have any text, in the order they first appear."""
    found = []
    for _, langs in blocks:
        found += [lang for lang, lines in langs.items() if lang not in found and any(map(meaningful, lines))]
    return found


def pick_languages(wanted, found):
    picked = []
    for code in wanted:
        matches = [f for f in found if f.lower() == code.lower()] or \
                  [f for f in found if f.lower().split("-")[0] == code.lower()]
        if not matches:
            raise CVError(f"no text for language '{code}' (the texts have: {', '.join(found)})")
        picked += [m for m in matches if m not in picked]
    return picked


def render(blocks, lang, template, education_first=False, compact=False):
    """(HTML of one language, the person's name)."""
    header_lines, sections = group(blocks, lang)
    if education_first:
        education = [s for s in sections if s["kind"] == "education"]
        others = [s for s in sections if s["kind"] != "education"]
        at = next((i + 1 for i, s in enumerate(others) if s["kind"] == "summary"), 0)
        sections = others[:at] + education + others[at:]
    values, name = render_header(header_lines)
    values["lang"] = lang
    values["density"] = "compact" if compact else ""
    values["sections"] = "\n\n".join(render_section(s, lang) for s in sections)
    # One pass, so a `{{...}}` typed in the texts is never filled in. Comments go first: they may name placeholders.
    template = re.sub(r"<!--.*?-->\n?", "", template, flags=re.S)
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m.group(1), m.group(0)), template), name


def read_template(path):
    try:
        template = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise CVError(f"template: cannot read {path}: {error}")
    if "{{sections}}" not in re.sub(r"<!--.*?-->", "", template, flags=re.S):
        raise CVError(f"template: {path} has no {{{{sections}}}} placeholder")
    return template


# --- PDF ------------------------------------------------------------------------------------------------------

# The browsers that print a PDF from the command line, in the order they are tried. Firefox and Safari can't.
MAC_APPS = ["Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser", "Vivaldi", "Opera"]
WINDOWS_PROGRAMS = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                    r"Chromium\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe",
                    r"Vivaldi\Application\vivaldi.exe", r"Programs\Opera\opera.exe", r"Opera\opera.exe",
                    r"Programs\Opera\launcher.exe", r"Opera\launcher.exe"]
LINUX_PATHS = ["/opt/google/chrome/chrome", "/opt/microsoft/msedge/msedge", "/usr/lib/chromium/chromium",
               "/snap/bin/chromium", "/opt/brave.com/brave/brave", "/opt/vivaldi/vivaldi"]
PATH_NAMES = ["google-chrome", "google-chrome-stable", "chrome", "microsoft-edge", "microsoft-edge-stable",
              "msedge", "chromium", "chromium-browser", "brave-browser", "brave", "vivaldi", "vivaldi-stable",
              "opera"]


def find_browsers(chosen=None, system=None, env=None, exists=os.path.isfile, which=shutil.which):
    """Every browser to try, in order. `chosen` (or KINGS_CAREER_BROWSER) replaces the search; `none` disables it."""
    system, env = system or sys.platform, os.environ if env is None else env
    chosen = chosen or env.get("KINGS_CAREER_BROWSER")
    if chosen:
        found = None if chosen == "none" else which(chosen)
        if not found and chosen != "none":
            warn(f"the chosen browser is not a program that can be run: {chosen}")
        return [found] if found else []
    join = ntpath.join if system == "win32" else posixpath.join
    if system == "darwin":
        roots = ["/Applications"] + ([join(env["HOME"], "Applications")] if env.get("HOME") else [])
        paths = [join(root, f"{app}.app", "Contents", "MacOS", app) for app in MAC_APPS for root in roots]
    elif system == "win32":
        # A 32-bit Python is told the x86 folder as PROGRAMFILES; the defaults cover a trimmed environment.
        roots = [env.get("PROGRAMFILES") or r"C:\Program Files", env.get("PROGRAMW6432"),
                 env.get("PROGRAMFILES(X86)") or r"C:\Program Files (x86)", env.get("LOCALAPPDATA")]
        paths = [join(root, program) for program in WINDOWS_PROGRAMS for root in dict.fromkeys(filter(None, roots))]
    else:
        paths = LINUX_PATHS
    installed = [p for p in paths if exists(p)]
    on_path = [p for p in map(which, PATH_NAMES) if p]
    return list(dict.fromkeys(installed + on_path))


def stop(process):
    """Ends the browser this run started, its helper processes included."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, timeout=20)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    process.wait(timeout=20)


def complete(pdf):
    try:
        return pdf.read_bytes().rstrip().endswith(b"%%EOF")
    except OSError:
        return False


def print_pdf(browser, page, pdf, timeout=PRINT_TIMEOUT):
    """True when the browser wrote the PDF. Some headless builds write it and never exit, so the file is watched."""
    if pdf.exists():
        pdf.unlink()  # a PDF left by an earlier run must not pass for this one
    profile = tempfile.mkdtemp(prefix="cv-build-")
    command = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--disable-extensions", "--disable-background-networking", "--disable-component-update",
               "--use-mock-keychain", "--password-store=basic", f"--user-data-dir={profile}",
               "--no-pdf-header-footer", f"--print-to-pdf={pdf}", page.as_uri()]
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=os.name != "nt")
        try:
            deadline, written = time.monotonic() + timeout, None
            while process.poll() is None and time.monotonic() < deadline:
                if complete(pdf):
                    written = written or time.monotonic()
                    if time.monotonic() - written > 3:
                        break
                time.sleep(0.2)
            grace = time.monotonic() + 5
            while process.returncode == 0 and not complete(pdf) and time.monotonic() < grace:
                time.sleep(0.2)
        finally:
            stop(process)
    except OSError as error:
        warn(f"could not start {browser}: {error}")
        return False
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return complete(pdf)


def page_count(pdf):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf.read_bytes())) or None


# --- command --------------------------------------------------------------------------------------------------

def file_stem(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+|\s+', "_", name).strip("._")


def build(args):
    out = Path(args.out).resolve()
    if args.page:
        text = read_page(args.page)
        out.mkdir(parents=True, exist_ok=True)
        (out / "cv-page.md").write_text(text, encoding="utf-8")  # the copy a tailored CV is edited from
    else:
        try:
            text = Path(args.source).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            raise CVError(f"texts: cannot read {args.source}: {error}")
    blocks = parse(text)
    found = languages(blocks)
    if not found:
        raise CVError("no text found: each `## ` block needs a `### <language>` part (markdown) or a language tab "
                      "(Notion) with something in it")
    wanted = pick_languages(args.lang, found) if args.lang else found
    template = read_template(args.template)
    if args.compact and "{{density}}" not in re.sub(r"<!--.*?-->", "", template, flags=re.S):
        warn("--compact changes nothing: the template has no {{density}} placeholder")
    out.mkdir(parents=True, exist_ok=True)
    browsers = find_browsers(args.browser)
    status = 0
    for lang in wanted:
        document, name = render(blocks, lang, template, args.education_first, args.compact)
        stem = file_stem(args.name or (f"{name}_CV" if name else "CV")) or "CV"
        page, pdf = out / f"{stem}-{lang}.html", out / f"{stem}-{lang}.pdf"
        page.write_text(document, encoding="utf-8")
        if not browsers:
            print(f"HTML: {page}")
            status = NO_BROWSER
            continue
        for browser in list(browsers):
            if print_pdf(browser, page, pdf):
                browsers.remove(browser)
                browsers.insert(0, browser)  # the one that works goes first for the next language
                pages = page_count(pdf)
                print(f"PDF: {pdf} ({pages or 'unknown number of'} page{'' if pages == 1 else 's'})")
                if pages and pages > MAX_PAGES:
                    advice = "cut text" if args.compact else "cut text, or try --compact (smaller type and spacing)"
                    warn(f"{pdf.name} has {pages} pages: a CV should fit in {MAX_PAGES}; {advice}")
                break
            warn(f"{browser} did not print {pdf.name}")
        else:
            print(f"HTML: {page}")
            status = PRINT_FAILED
    if status:
        reason = "No browser that can print from here (Chrome, Edge, Chromium, Brave, Vivaldi or Opera)." \
            if status == NO_BROWSER else "No browser printed the PDF."
        print(f"{reason} Open each HTML file in any browser, Firefox and Safari included, and use Print → "
              "Save as PDF, with headers and footers turned off.", file=sys.stderr)
    return status


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--from", dest="source", help="the texts: a markdown file, or a saved `ntn pages get`")
    source.add_argument("--page", help="id of the Notion page with the texts (needs `ntn`)")
    parser.add_argument("--lang", action="append", help="language to build (repeatable; default: all found)")
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE), help="HTML template (default: the plugin's)")
    parser.add_argument("--education-first", action="store_true", help="education right after the summary")
    parser.add_argument("--compact", action="store_true", help="smaller type and spacing, for a dense CV")
    parser.add_argument("--name", help="output file name, without language and extension (default: <name>_CV)")
    parser.add_argument("--browser", help="path of the browser that prints the PDF (default: the first that works)")
    parser.add_argument("--out", default=".", help="output folder (default: the current one)")
    args = parser.parse_args(argv)
    try:
        return build(args)
    except CVError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
