#!/usr/bin/env python3
"""Builds the CV, one HTML and one PDF per language, from the file or page that holds the candidate's approved texts.

  cv_build.py (--from <texts.md> | --page <notion page id>) [--lang <code>]... [--template <file.html>]
              [--education-first] [--compact] [--name <output name>] [--browser <path>] [--out <dir>]

The format is fixed (the profile template's `cv/texts.md` explains every line); what does not fit it stops the build
or is reported, never dropped in silence:

  blocks        one `## ` block per CV section, in the order of the CV, each with its text per language
  markdown      `### en`, `### pt-BR` … under the block
  Notion page   as `ntn pages get <id>` prints it: a tab per language inside the block, the lines in a synced block
                or directly in the tab. Tabs name their language or carry its flag. `--page` also saves the page as
                `<out>/cv-page.md`, backing up a copy whose text was edited.
  titles        header, summary, skills, experience, projects, education, in English or Portuguese (`Exp → Company`,
                one block per job); any other block is a section with its own title
  entries       `dates | place | mode`, `Role — Company`, paragraphs, bullets

The PDF is printed headless by the first of Chrome, Edge, Chromium, Brave, Vivaldi or Opera that works, system or
user install, on macOS, Linux and Windows (`--browser <path>` or `KINGS_CAREER_BROWSER` picks one; `none` turns
printing off). Exit codes: 0 done · 1 the texts or the template cannot be used · 3 no browser, only the HTML was
written · 4 no browser printed it, only the HTML was written · 5 text was left out of the CV (listed).
Python 3.9+, standard library only.
"""
import argparse
import contextlib
import html
import io
import ntpath
import os
import posixpath
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "cv.html"
NO_BROWSER, PRINT_FAILED, LOST_TEXT = 3, 4, 5
# Seconds: the whole run stays under 100, whatever the browsers do.
TOTAL_TIMEOUT, PRINT_TIMEOUT, PAGE_TIMEOUT = 90, 30, 30
MAX_PAGES = 2

# The whole title of a block, per section (`<title> → anything` too). Any other title is a section of its own.
KINDS = {
    "header": ["header", "contact", "contacts", "contact details", "cabeçalho", "contato", "contatos"],
    "summary": ["summary", "professional summary", "profile", "professional profile", "about", "about me",
                "objective", "career objective", "resumo", "resumo profissional", "perfil", "perfil profissional",
                "sobre", "sobre mim", "objetivo", "objetivo profissional"],
    "skills": ["skills", "technical skills", "core skills", "key skills", "expertise", "habilidades",
               "habilidades técnicas", "competências", "conhecimentos"],
    "experience": ["exp", "experience", "professional experience", "work experience", "work history", "employment",
                   "employment history", "experiência", "experiências", "experiência profissional",
                   "experiências profissionais", "histórico profissional", "histórico de trabalho"],
    "projects": ["project", "projects", "personal projects", "projeto", "projetos", "projetos pessoais"],
    "education": ["education", "academic", "academic background", "educação", "formação", "formação acadêmica",
                  "escolaridade"],
}
TITLES = {
    "en": {"summary": "Summary", "skills": "Skills", "experience": "Experience", "projects": "Projects",
           "education": "Education"},
    "pt": {"summary": "Resumo", "skills": "Habilidades", "experience": "Experiência profissional",
           "projects": "Projetos", "education": "Educação"},
}
# What a tab or a `### ` heading may call a language.
LANGUAGE_NAMES = {
    "en": ["en", "eng", "english", "inglês", "us", "uk"],
    "pt": ["pt", "pt-br", "pt-pt", "ptbr", "por", "br", "portuguese", "português"],
    "es": ["es", "esp", "spa", "spanish", "español", "espanhol"],
    "fr": ["fr", "fra", "french", "français", "francês"],
    "de": ["de", "deu", "ger", "german", "deutsch", "alemão"],
    "it": ["it", "ita", "italian", "italiano"],
}
# Country of a flag emoji → language; an unlisted country is reported and used as the code itself.
FLAG_LANGUAGES = {
    **dict.fromkeys(["US", "GB", "CA", "AU", "IE", "NZ", "IN", "ZA", "SG"], "en"), "BR": "pt-BR",
    **dict.fromkeys(["PT", "AO", "MZ"], "pt-PT"), **dict.fromkeys(["ES", "MX", "AR", "CO", "CL", "PE", "UY", "VE"], "es"),
    **dict.fromkeys(["DE", "AT", "CH"], "de"), **dict.fromkeys(["CN", "TW", "HK"], "zh"),
    **dict.fromkeys(["SA", "AE", "EG"], "ar"), "FR": "fr", "IT": "it", "NL": "nl", "BE": "nl", "JP": "ja",
    "KR": "ko", "PL": "pl", "SE": "sv", "DK": "da", "NO": "no", "FI": "fi", "GR": "el", "TR": "tr", "RU": "ru",
    "UA": "uk", "IL": "he", "CZ": "cs", "RO": "ro", "HU": "hu",
}
HEADER_KEYS = {"name": "name", "nome": "name", "title": "title", "headline": "title", "cargo": "title",
               "titulo": "title"}
# Header labels that go without saying; any other label is printed before its value.
BARE_LABELS = {"city", "location", "cidade", "local", "localização", "address", "endereço", "phone", "telefone",
               "celular", "mobile", "whatsapp", "email", "e-mail", "linkedin", "github", "gitlab", "website", "site",
               "portfolio", "portfólio", "blog", "link", "behance", "dribbble"}
MODES = {"remote", "hybrid", "on-site", "onsite", "on site", "remoto", "remota", "híbrido", "híbrida",
         "presencial"}
SAFE_SCHEMES = ("http", "https", "mailto")

LANGUAGE = re.compile(r"[a-z]{2}(?:-[a-z]{2,4})?$", re.I)
LINK = re.compile(r"\[([^\]]*)\]\(((?:[^()\s]|\([^()\s]*\))*)\)")
MARKS = [(re.compile(r"\*\*(?=\S)(\*?.+?\*?)(?<=\S)\*\*(?!\*)"), r"<b>\1</b>"),
         (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), r"<b>\1</b>"),
         (re.compile(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])"), r"<i>\1</i>"),
         (re.compile(r"`([^`]*)`"), r"\1"), (re.compile(r"~~(.+?)~~"), r"\1")]
FIELD = re.compile(r"\*\*([^*]+?)(:\*\*|\*\*:?)\s*(.*)$")  # the label, its colon, the value
DOMAIN = re.compile(r"(?:[\w-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$", re.I)
SCHEME = re.compile(r"([a-z][a-z0-9+.-]*):", re.I)
# A tag as Notion or HTML writes one (lowercase): `List<String>` is not one.
TAG = re.compile(r"</?[a-z][a-z0-9_-]*(?=[\s/>])[^<>]*>|<!--")
TITLE_SEPARATOR = re.compile(r"\s+(?:—|--)\s+")
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# What stands between a start and an end: a dash, or a word (`2020 to date`).
RANGE_MARK = re.compile(r"\s*(–|—|--)\s*|\s+(-|to|a|até|bis|until|till|hasta|au|à)\s+|(?<=\d)(-)(?=[^\W\d_])", re.I)
NUMBER = re.compile(r"\d+(?:º|ª|[a-z]{1,2})?$", re.I)
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*$")
# Markdown escapes are parked in the private-use area so an escaped bracket or asterisk is never read as syntax.
ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
PARKED = re.compile("[\ue021-\ue07e]")


class CVError(Exception):
    """The texts or the template cannot be used; the message is for the person who has to fix them."""


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


# --- reading the texts ----------------------------------------------------------------------------------------

class Line(str):
    """A line of the texts and how far it was indented."""

    def __new__(cls, text, depth=0):
        line = super().__new__(cls, text)
        line.depth = depth
        return line


def language_code(code):
    base, _, region = code.partition("-")
    return base.lower() + ("-" + (region.upper() if len(region) == 2 else region.title()) if region else "")


def unaccented(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def named_language(name):
    """The language a tab name or `### ` heading calls, or None: `English`, `PT`, `Português (Brasil)`."""
    word = re.sub(r"\(.*?\)|[^\w\s-]", "", unaccented(name)).strip().lower()
    return next((code for code, names in LANGUAGE_NAMES.items() if word in map(unaccented, names)), None)


def flag_language(icon):
    """(language of the flag, whether the country is a listed one)."""
    letters = "".join(chr(ord(c) - 0x1F1E6 + ord("A")) for c in icon if 0x1F1E6 <= ord(c) <= 0x1F1FF)
    if len(letters) == 2:
        return FLAG_LANGUAGES.get(letters, letters.lower()), letters in FLAG_LANGUAGES
    return (language_code(icon), True) if LANGUAGE.match(icon) else (None, False)


def tab_language(names, icon, heading):
    """The language the tab's title names, otherwise its flag's; a flag of the same language adds the region."""
    named = next(filter(None, map(named_language, names)), None)
    flagged, listed = flag_language(icon)
    if named:
        return flagged if flagged and flagged.split("-")[0] == named else named
    if flagged and not listed:
        warn(f"'{heading}': the flag of a tab is not a known language, used as '{flagged}'")
    return flagged


def park(line):
    # An escaped pipe is still the separator of a dates line: Notion escapes the one the person typed.
    line = line.replace("\\|", "|")
    return ESCAPE.sub(lambda m: chr(0xE000 + ord(m.group(1))), line)


def unpark(text):
    return PARKED.sub(lambda m: chr(ord(m.group(0)) - 0xE000), text)


def heading_title(line):
    return unpark(re.sub(r"\s*\{[^{}]*\}\s*$", "", park(line[3:])).replace("**", "").strip())


def is_bullet(line):
    return line.startswith("- ") or line == "-"


def is_sentence(line):
    return len(line) > 150 or (line.endswith(".") and len(line.split()) >= 6)


def is_title_line(line):
    return not is_bullet(line) and bool(TITLE_SEPARATOR.search(line)) and not is_sentence(line)


def date_words(text):
    """The words of a text made of numbers and words, or None when something else is in it."""
    tokens = [t for t in re.split(r"[\s,./-]+", text) if t]
    if "--" in text or not all(NUMBER.match(t) or WORD.match(t) for t in tokens):
        return None
    return [t for t in tokens if WORD.match(t)]


def is_date(text):
    """A year and at most a month beside it, whatever the language: `15 de março de 2019`, `Since March 2020`."""
    words = date_words(text)
    if words is None or not YEAR.search(text):
        return False
    words = [w for w in words if w.lower() not in ("de", "del")]
    # Two words read as a date only when they look like `Since March`, not `best ward` or `Promoted in`.
    return len(words) < 2 or (len(words) == 2 and min(map(len, words)) > 2 and any(w[0].isupper() for w in words))


def date_shape(part):
    """"date", "range" or "" for one `|` part of a line. The shape counts, not the words of a language."""
    text = re.sub(r"\s*\([^)]{0,30}\)$", "", unpark(part).strip(" *_"))
    if len(text) > 60 or not YEAR.search(text):
        return ""
    if is_date(text):
        return "range" if len(YEAR.findall(text)) > 1 else "date"
    mark = RANGE_MARK.search(text)
    if not mark:
        return ""
    start, end = text[:mark.start()], text[mark.end():]
    if is_date(start):
        # The end may have no year: `heute`, `até o momento`.
        open_end = date_words(end) is not None and 0 < len(end.split()) <= 3 and not YEAR.search(end)
        return "range" if open_end or is_date(end) else ""
    # `Jan – Mar 2020`. Not with the title separator (`Agency — 2020`), and one word at most before the dash.
    words = date_words(start)
    short = bool(start) and words is not None and len(words) < 2
    return "range" if short and next(filter(None, mark.groups())) in ("–", "-") and is_date(end) else ""


def is_dates_line(line):
    """`dates | place | mode`, or the dates alone."""
    return not is_bullet(line) and any(map(date_shape, line.split("|")))


def unread_dates(line):
    """Perhaps meant as dates, in a shape that is not read: a piped line with a year, or one with two years."""
    if is_bullet(line) or is_sentence(line) or TITLE_SEPARATOR.search(line) or is_dates_line(line):
        return False
    years = len(YEAR.findall(line))
    return bool(years) and ("|" in line or (years > 1 and len(line) <= 60))


def unwrap(line):
    """A title or dates line without the bold or the link around all of it."""
    while True:
        match = re.fullmatch(r"(\*\*|__)((?:(?!\1).)+)\1", line)
        link = None if match else LINK.fullmatch(line)
        inner = match.group(2).strip() if match else link.group(1).strip() if link else ""
        if not inner or not (TITLE_SEPARATOR.search(inner) or is_dates_line(inner)):
            return line
        if link:
            warn(f"the link around '{unpark(inner)}' was dropped: the line is a title or dates line")
        line = inner


def clean_line(text, heading, depth=0):
    """A line ready to be read, or None for a rule (`---`). Tables and tags stop the build: they are never printed."""
    line = re.sub(r"[\x00-\x1f]", " ", text).strip()
    if re.fullmatch(r"(?:-\s*){3,}|(?:\*\s*){3,}|_{3,}", line):
        return None
    line = re.sub(r"^(?:[*+•]\s+|•)", "- ", line)
    if TAG.search(line) or re.fullmatch(r"\|.*\|", line):
        table = re.match(r"\||<(?:table|tr|td)\b", line)
        what, hint = ("a table", "write it as bullets") if table else ("a tag", "write `\\<` for a literal `<`")
        raise CVError(f"'{heading}': {what} is not part of the format ({hint}): {unpark(line)}")
    bullet = "- " if line.startswith("- ") else ""
    body = line[len(bullet):].strip()
    return Line(bullet + unwrap(body) if not bullet else line, depth) if line else None


class Dropped:
    """The text a block holds where the format does not read it, reported once per block and reason."""

    def __init__(self):
        self.groups = {}

    def add(self, heading, why, line, langs=None):
        """`langs` is the block's text by language, None for a line that belongs to no block."""
        group = self.groups.setdefault((heading, why, id(langs)), [0, unpark(line), langs])
        group[0] += 1

    def report(self, lost=None, whole_blocks=False):
        """Warns, and adds to `lost` what has to fail the build: every line, or only those of blocks left empty."""
        for (heading, why, _), (count, first, langs) in self.groups.items():
            message = f"'{heading}': {count} line{'' if count == 1 else 's'} left out of the CV, {why}"
            warn(message)
            if lost is not None and not (whole_blocks and langs and any(map(written, langs.values()))):
                lost.append(f"{message}; the first: {first}")


def parse_markdown(text, lost=None):
    """[(title, {lang: [lines]})] from the plain markdown format."""
    blocks, langs, lines, dropped = [], None, None, Dropped()
    heading, why, started = "", "", False
    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("## "):
            heading, langs, lines, started = heading_title(raw), {}, None, True
            why = "before any `### <language>` line"
            blocks.append((heading, langs))
        elif raw.startswith("# "):
            heading, langs, lines = heading_title(" " + raw), None, None
            why = "under a `# ` heading, not a `## ` block"
        elif not line:
            continue
        elif raw.startswith("### "):
            name = raw[4:].strip()
            code = language_code(name) if LANGUAGE.match(name) else named_language(name)
            if not started:
                message = f"'### {name}' comes before the first `## ` block: that text is not on the CV"
                warn(message)
                if lost is not None:
                    lost.append(message)
            elif langs is None:
                dropped.add(heading, why, line)
            elif not code:
                lines, why = None, f"under '### {name}', which is not a language"
                dropped.add(heading, why, line)
            elif code in langs:
                raise CVError(f"'{heading}': two `### {name}` parts for the same language")
            else:
                lines = langs.setdefault(code, [])
        elif not started:
            continue  # the file's own introduction
        elif lines is None:
            dropped.add(heading, why, line)
        elif raw.startswith("####"):
            raise CVError(f"'{heading}': headings deeper than `###` are not part of the format: {line}")
        else:
            cleaned = clean_line(park(line), heading, len(raw) - len(raw.lstrip()))
            if cleaned is None:
                continue
            wrapped = raw[:1] in (" ", "\t") and lines and is_bullet(lines[-1]) and not (
                is_bullet(cleaned) or is_dates_line(cleaned)
                or (TITLE_SEPARATOR.search(cleaned) and not cleaned.endswith(".")))
            if wrapped and cleaned.depth > lines[-1].depth:
                lines[-1] = Line(lines[-1] + " " + cleaned, lines[-1].depth)  # a bullet wrapped onto the next line
            else:
                lines.append(cleaned)
    dropped.report(lost)
    return blocks


def is_structure(line):
    """A line of a Notion page that holds no text of its own."""
    return not line or bool(re.fullmatch(r"(?:</?(?:tabs|columns|column|synced_block|synced_block_reference)\b[^>]*>"
                                         r"|<empty-block/?>|</tab>|---)", line)) or \
        bool(re.match(r"<(?:embed|unknown|file|image|video|audio|pdf|table_of_contents)\b", line))


def close_tab(tab, heading, langs, dropped):
    """Adds the tab's text to its language: the synced block's when there is one, else what follows its name."""
    direct = tab["direct"]
    if direct and named_language(direct[0][0]):
        direct = direct[1:]
    if tab["synced"] is not None:
        for text, _ in direct:
            dropped.add(heading, "written in a tab beside its synced block", text, langs)
        direct = tab["synced"]
    if tab["code"] in langs:
        raise CVError(f"'{heading}': two tabs for the language '{tab['code']}'")
    langs[tab["code"]] = [c for c in (clean_line(text, heading, depth) for text, depth in direct) if c is not None]


def parse_notion(text, lost=None):
    """[(title, {lang: [lines]})] from a page as `ntn pages get` prints it."""
    blocks, langs, tab, skipped, dropped = [], None, None, 0, Dropped()
    heading, started = "", False
    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("## "):
            heading, langs, tab, skipped, started = heading_title(raw), {}, None, 0, True
            blocks.append((heading, langs))
            continue
        if raw.startswith("# "):
            heading, langs, tab = heading_title(" " + raw), None, None
            continue
        if not started:
            continue
        # Callouts and toggles hold the person's notes; inside a tab they are reported, outside it they are not text.
        opened = len(re.findall(r"<(?:details|callout)\b", line))
        closed = len(re.findall(r"</(?:details|callout)>", line))
        if skipped or opened:
            skipped = max(skipped + opened - closed, 0)
            if tab is not None and not opened and not closed and not re.match(r"</?summary", line):
                dropped.add(heading, "in a toggle or callout inside a tab", line, langs)
            continue
        start = re.match(r"<tab\b([^>]*)>", line)
        if start and langs is not None:
            attributes = dict(re.findall(r'\b(icon|title)="([^"]*)"', start.group(1)))
            tab = {"attributes": attributes, "code": None, "direct": [], "synced": None, "inside": False}
        elif tab is None:
            if not is_structure(line):
                dropped.add(heading, "outside a language tab", line, langs)
        elif line.startswith("</tab>"):
            names = [tab["attributes"].get("title", "")] + [text for text, _ in tab["direct"][:1]]
            tab["code"] = tab_language(names, tab["attributes"].get("icon", ""), heading)
            if tab["code"]:
                close_tab(tab, heading, langs, dropped)
            else:
                for text, _ in tab["direct"] + (tab["synced"] or []):
                    dropped.add(heading, "in a tab that names no language and has no flag", text, langs)
            tab = None
        elif re.match(r"<synced_block\b", line):
            tab["inside"], tab["synced"] = True, tab["synced"] or []
        elif line.startswith("</synced_block>"):
            tab["inside"] = False
        elif not is_structure(line):
            line = re.sub(r"<br\s*/?>", " ", park(line))
            # A self-closing mention carries its text in an attribute: it stays, and is refused as a tag.
            line = re.sub(r"</?(?:span|synced_block_reference)\b[^>]*>|<empty-block/>"
                          r"|</mention-[\w-]+>|<mention-[\w-]+\b[^>]*(?<!/)>", "", line)
            line = re.sub(r'\s*\{(?:color|toggle)="[^"]*"\}\s*$', "", line).strip()
            if line.startswith("#"):
                dropped.add(heading, "a heading inside a tab", line, langs)
            elif line:
                (tab["synced"] if tab["inside"] else tab["direct"]).append((line, len(raw) - len(raw.lstrip())))
    dropped.report(lost, whole_blocks=True)
    return blocks


def parse(text, lost=None):
    """The blocks of the texts; `lost` collects what was left out and must fail the build."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    notion = re.search(r"^\s*<tab\b", text, re.M)
    return (parse_notion if notion else parse_markdown)(text, lost)


def read_page(page_id):
    try:
        return subprocess.run([shutil.which("ntn") or "ntn", "pages", "get", page_id], check=True,
                              capture_output=True, text=True, encoding="utf-8", timeout=PAGE_TIMEOUT).stdout
    except FileNotFoundError:
        raise CVError("--page needs the Notion CLI (`ntn`): install it, or save the page and use --from")
    except subprocess.TimeoutExpired:
        raise CVError("`ntn pages get` did not answer in time")
    except subprocess.CalledProcessError as error:
        raise CVError(f"`ntn pages get` failed: {error.stderr.strip()}")


def save_page(out, text):
    """Writes `<out>/cv-page.md`, the copy a tailored CV starts from, keeping one whose text differs."""
    def content(page):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                return parse(page)
            except CVError:
                return page  # unreadable: compare it as it is

    path = out / "cv-page.md"
    if path.exists() and content(path.read_text(encoding="utf-8")) != content(text):
        backup, number = out / "cv-page.bak.md", 1
        while backup.exists():
            number += 1
            backup = out / f"cv-page.bak{number}.md"
        path.replace(backup)
        warn(f"the text of {path.name} differed from the page: kept as {backup}")
    path.write_text(text, encoding="utf-8")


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


def restore(text):
    """The escaped characters of already escaped HTML, escaped themselves."""
    return PARKED.sub(lambda m: html.escape(chr(ord(m.group(0)) - 0xE000)), text)


def marked(text):
    """Escaped HTML with its bold and italic; code and strikethrough marks are removed."""
    text = html.escape(text)
    for pattern, replacement in MARKS:
        text = pattern.sub(replacement, text)
    return restore(text)


def inline(text):
    """A line of the texts as HTML: everything escaped, only bold, italic and safe links become elements."""
    links = []

    def hold(match):
        href = safe_href(match.group(2))
        if not href:
            warn(f"link left as plain text (only http, https and mailto): {unpark(match.group(2))}")
        links.append(anchor(href, marked(match.group(1))) if href else marked(match.group(1)))
        return f"\x00{len(links) - 1}\x00"

    return re.sub("\x00(\\d+)\x00", lambda m: links[int(m.group(1))], marked(LINK.sub(hold, text)))


def shown_address(address):
    return re.sub(r"^(?:https?://)?(?:www\.)?|^mailto:|/$", "", address)


def is_address(value):
    plain = unpark(value)
    return bool(LINK.search(value) or DOMAIN.match(plain) or "@" in plain
                or re.match(r"(?:https?|mailto):", plain, re.I))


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
        return inline(value)
    href = safe_href(value)
    if not href:
        return inline(value)
    return anchor(href, html.escape(shown_address(plain)))


def header_field(line):
    """(label as written, value) of a header line; the label is empty when there is none."""
    line = line[2:].strip() if is_bullet(line) else line
    field = FIELD.match(line)
    return (field.group(1).strip(), field.group(3).strip()) if field else ("", line)


def plain_text(text):
    """A value without its markup."""
    text = LINK.sub(r"\1", text)
    for pattern, _ in MARKS:
        text = pattern.sub(r"\1", text)
    return unpark(text)


def render_header(lines):
    name, title, contacts = "", "", []
    for line in lines:
        label, value = header_field(line)
        kind = HEADER_KEYS.get(unaccented(label.lower()))
        if kind == "name":
            name = value
        elif kind == "title":
            title = value
        elif label and label.lower() not in BARE_LABELS and not is_address(value):
            contacts.append(f"{inline(label)}: {inline(value)}")
        else:
            contacts.append(contact_item(value))
    return {
        "name": html.escape(plain_text(name)),
        "heading": f"<h1>{inline(name)}</h1>" if name else "",
        "headline": f'<p class="role">{inline(title)}</p>' if title else "",
        "contact": f'<p class="contact">{" | ".join(contacts)}</p>' if contacts else "",
    }, plain_text(name)


def meaningful(line):
    """False for an empty field of the texts template: a bare bullet, or a label with nothing after it."""
    text = line[1:].strip() if is_bullet(line) else line
    field = FIELD.match(text)
    return text not in ("", "-") and not (field and ":" in field.group(2) and field.group(3).strip() in ("", "-"))


def written(lines):
    """The lines with something to say: an empty label stays only when bullets of its own follow it."""
    kept = []
    for line in reversed(lines):
        below = kept[-1] if kept else None
        heads = below is not None and is_bullet(below) and (not is_bullet(line) or below.depth > line.depth)
        if meaningful(line) or (heads and line.strip("- ")):
            kept.append(line)
    return kept[::-1]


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


def is_links_line(line):
    return all(LINK.fullmatch(part.strip()) or DOMAIN.match(unpark(part.strip())) for part in line.split("|"))


def starts_entries(chunk, index):
    """In a section of its own title, a dates line that is more than a name with a year, like `BLS 2024`."""
    line = chunk[index]
    near = chunk[max(index - 1, 0):index] + chunk[index + 1:index + 2]
    return is_dates_line(line) and ("|" in line or date_shape(line) == "range"
                                    or any(is_title_line(n) and not is_dates_line(n) for n in near))


def split_entries(lines, heading, kind):
    """[{meta, title, body}]: an entry is a dates line and a title, in either order, then paragraphs and bullets."""
    def entry():
        return {"meta": "", "title": "", "body": [], "title_first": False}

    entries = [entry()]
    for index, line in enumerate(lines):
        current = entries[-1]
        following = lines[index + 1] if index + 1 < len(lines) else ""
        head = not current["body"] and not current["title"]
        titles_dates = current["title"] and not current["meta"] and not current["body"]
        if is_bullet(line):
            current["body"].append(line)
        elif (kind == "projects" and not titles_dates and "|" not in line and date_shape(line) == "date"
              and date_words(unpark(line).strip(" *_")) and not is_title_line(following)):
            if current["title"] or current["body"]:  # `Hackathon 2021` is a project's name, not its date
                current = entry()
                entries.append(current)
            current["title"], current["title_first"] = line, not current["meta"]
        elif is_dates_line(line):
            if current["meta"] or current["body"]:
                current = entry()
                entries.append(current)
            current["meta"] = line
            parts = line.split("|")
            named = next((p for p in parts if TITLE_SEPARATOR.search(p) and not date_shape(p)), None)
            if named and not current["title"] and not is_title_line(following):
                parts.remove(named)  # `Role — Company | dates` on one line
                current["meta"], current["title"], current["title_first"] = "|".join(parts), named.strip(), True
        elif current["title_first"] and current["body"] and is_title_line(line) and is_dates_line(following):
            entries.append(dict(entry(), title=line, title_first=True))
        elif head and not current["meta"] and is_links_line(line):
            current["meta"] = line
        elif head and (not is_sentence(line) or (current["meta"] and TITLE_SEPARATOR.search(line))):
            current["title"], current["title_first"] = line, not current["meta"]
        else:
            if is_title_line(line) and any(map(is_bullet, current["body"])):
                warn(f"'{heading}': a `Role — Company` line after bullets is printed as text; an entry starts with "
                     f"its dates line: {unpark(line)}")
            elif unread_dates(line):
                warn(f"'{heading}': not read as a dates line, printed as text (write `Mar 2020 – 2022 | Place`): "
                     f"{unpark(line)}")
            current["body"].append(line)
    for found in entries:
        if not found["meta"] and unread_dates(found["title"]):
            warn(f"'{heading}': not read as a dates line, printed as a title (write `Mar 2020 – 2022 | Place`): "
                 f"{unpark(found['title'])}")
        if is_dates_line(found["meta"]) and not found["title"]:
            warn(f"'{heading}': an entry has dates and no `Role — Company` line: {unpark(found['meta'])}")
    return entries


def split_meta(meta):
    """`dates | place | mode`, any of them missing; links may stand among them, and nothing else is dropped."""
    dates, place, mode, links, others = [], "", "", [], []
    for part in (p.strip() for p in meta.split("|")):
        if not part:
            continue
        if date_shape(part):
            dates.append(re.sub(r"\s*--\s*", " – ", part))  # `--` is how a keyboard types the dash
        elif LINK.search(part) or DOMAIN.match(unpark(part)) or SCHEME.match(unpark(part)):
            links.append(contact_item(part))
        elif unpark(part).lower() in MODES and not mode:
            mode = part.lower()  # it reads inside parentheses, after the place
        elif not place:
            place = part
        else:
            others.append(part)
    return " | ".join(dates), place, mode, [inline(o) for o in others] + links


def row(left, right, extra=""):
    right = f'<span class="right">{right}</span>' if right else ""
    return f'<div class="line{extra}"><span>{left}</span>{right}</div>'


def render_entry(entry):
    dates, place, mode, rest = split_meta(entry["meta"])
    parts = TITLE_SEPARATOR.split(entry["title"], maxsplit=1)
    role, company = (parts[0], parts[1]) if len(parts) == 2 else ("", entry["title"])
    where = inline(place)
    if mode:
        where = f"{where} ({inline(mode)})" if where else inline(mode)
    right = " · ".join(x for x in [where] + rest if x)
    when = inline(dates)
    if not role and not right:
        right, when = when, ""
    out = ['<div class="job">']
    if company or right:
        out.append(row(f"<b>{inline(company)}</b>" if company else "", right))
    if role or when:
        out.append(row(inline(role), when, " sub"))
    if entry["body"]:
        out.append(render_lines(entry["body"]))
    return "\n".join(out + ["</div>"])


def section_kind(title):
    head = unaccented(re.split(r"\s*(?:→|->|=>)\s*", title.lower())[0].strip(" :"))
    return next((kind for kind, titles in KINDS.items() if head in map(unaccented, titles)), "extra")


def is_title_field(line):
    field = FIELD.match(line)
    return bool(field) and unaccented(field.group(1).strip().lower()) in ("title", "titulo")


def has_text(lines):
    """A `**Title:**` line alone does not make a block, or a language, have text."""
    return any(not is_title_field(line) for line in written(lines))


def group(blocks, lang):
    """(header lines, [{kind, title, chunks}]) for one language: blocks of one section merged, in page order."""
    header, sections = [], {}
    for heading, langs in blocks:
        kind = section_kind(heading)
        lines = written(langs.get(lang, []))
        if not (lines if kind == "header" else has_text(lines)) and any(map(has_text, langs.values())):
            warn(f"'{heading}' has no {lang} text: left out of the {lang} CV")
        if not lines:
            continue
        if kind == "header":
            header += lines
            continue
        title = ""
        if is_title_field(lines[0]):
            title, lines = FIELD.match(lines[0]).group(3).strip(), lines[1:]
        key = kind if kind != "extra" else "extra:" + heading.lower()
        section = sections.setdefault(key, {"kind": kind, "heading": heading, "title": "", "chunks": []})
        section["title"] = section["title"] or title
        if lines:
            section["chunks"].append((heading, lines))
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
    # An extra section is made of entries only when one of its blocks opens with a real dates line.
    entries = kind in ("experience", "projects", "education") or (kind == "extra" and any(
        starts_entries(chunk, i) for _, chunk in section["chunks"] for i in range(min(len(chunk), 2))))
    if entries:
        body = "\n".join(render_entry(entry) for heading, chunk in section["chunks"]
                         for entry in split_entries(chunk, heading, kind))
    else:
        body = render_lines([line for _, chunk in section["chunks"] for line in chunk])
    return f"<h2>{title}</h2>\n{body}"


def languages(blocks):
    """The languages that have any text, in the order they first appear."""
    found = []
    for _, langs in blocks:
        found += [lang for lang, lines in langs.items() if lang not in found and has_text(lines)]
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
    if Path(path).resolve() != DEFAULT_TEMPLATE.resolve():
        # The HTML is written elsewhere: the template's own files are still looked for next to it.
        base = f'<base href="{html.escape(Path(path).resolve().parent.as_uri())}/">'
        template = re.sub(r"<!--.*?-->\n?", "", template, flags=re.S)  # one may name the tag looked for
        # A page may leave out <head>, and even <html>: the base then goes where the head would start.
        for tag in ("<head", "<html", "<!doctype"):
            place = re.search(tag + r"\b[^>]*>", template, re.I)
            if place:
                template = template[:place.end()] + base + template[place.end():]
                break
    return template


def missing_lines(blocks, lang, document):
    """The lines of the texts whose words are not in the document: the last guard against a silent loss."""
    def normal(text):
        return " ".join(text.replace("--", " – ").split()).lower()

    body = re.sub(r"(?is)<(head|style|script)\b.*?</\1\b[^>]*>", " ", document)
    body = re.sub(r"<[^>]+>", " ", re.sub(r"(?i)</?(?:b|i|a)\b[^>]*>", "", body))
    shown, missing = normal(html.unescape(body)), []
    for heading, langs in blocks:
        header, lines = section_kind(heading) == "header", written(langs.get(lang, []))
        for line in lines if header or has_text(lines) else []:
            if header:
                value = header_field(line)[1]
                value = shown_address(plain_text(value)) if is_address(value) else plain_text(value)
            elif is_title_field(line):
                value = plain_text(FIELD.match(line).group(3))
            else:
                value = plain_text(line[2:] if is_bullet(line) else line)
            parts = re.split(r"\s*\|\s*|\s+(?:—|--)\s+", value)
            if any(part and normal(part) not in shown for part in parts):
                missing.append(f"'{heading}': {unpark(line)}")
    return missing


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
    """True when the browser wrote the PDF. Some headless builds write it and never exit, so the file is watched.

    It prints beside the target and takes its place only when whole: a failed print keeps the PDF there was."""
    part = pdf.with_name(f".{pdf.stem}.{os.getpid()}.part.pdf")
    profile = tempfile.mkdtemp(prefix="cv-build-")
    command = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--disable-extensions", "--disable-background-networking", "--disable-component-update",
               "--use-mock-keychain", "--password-store=basic", f"--user-data-dir={profile}",
               "--no-pdf-header-footer", f"--print-to-pdf={part}", page.as_uri()]
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=os.name != "nt")
        try:
            deadline, written = time.monotonic() + timeout, None
            while process.poll() is None and time.monotonic() < deadline:
                if complete(part):
                    written = written or time.monotonic()
                    if time.monotonic() - written > 3:
                        break
                time.sleep(0.2)
            grace = time.monotonic() + 5
            while process.returncode == 0 and not complete(part) and time.monotonic() < grace:
                time.sleep(0.2)
        finally:
            stop(process)
        if complete(part):
            os.replace(part, pdf)
            return True
        return False
    except OSError as error:
        warn(f"{browser}: {error}")
        return False
    finally:
        shutil.rmtree(profile, ignore_errors=True)
        with contextlib.suppress(OSError):
            part.unlink()


def page_count(pdf):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf.read_bytes())) or None


# --- command --------------------------------------------------------------------------------------------------

def file_stem(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+|\s+', "_", name).strip("._")


def build(args):
    deadline = time.monotonic() + TOTAL_TIMEOUT
    out = Path(args.out).resolve()
    if args.page:
        text = read_page(args.page)
        out.mkdir(parents=True, exist_ok=True)
        save_page(out, text)
    else:
        try:
            text = Path(args.source).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            raise CVError(f"texts: cannot read {args.source}: {error}")
    lost = []
    blocks = parse(text, lost)
    found = languages(blocks)
    if not found:
        raise CVError("no text found: each `## ` block needs a `### <language>` part (markdown) or a language tab "
                      "(Notion) with something in it")
    wanted = pick_languages(args.lang, found) if args.lang else found
    template = read_template(args.template)
    if args.compact and "{{density}}" not in re.sub(r"<!--.*?-->", "", template, flags=re.S):
        warn("--compact changes nothing: the template has no {{density}} placeholder")
    documents, missing = [], []
    for lang in wanted:  # all of them before the first file: a text that cannot be used writes nothing
        document, name = render(blocks, lang, template, args.education_first, args.compact)
        if not name:
            raise CVError(f"no name for '{lang}': add `- **Name:** …` to the Header block")
        documents.append((lang, document, file_stem(args.name or f"{name}_CV") or "CV"))
        missing += [f"{lang}: {line}" for line in missing_lines(blocks, lang, document)]
    out.mkdir(parents=True, exist_ok=True)
    browsers = find_browsers(args.browser)
    status, outdated = 0, []
    for lang, document, stem in documents:
        page, pdf = out / f"{stem}-{lang}.html", out / f"{stem}-{lang}.pdf"
        page.write_text(document, encoding="utf-8")
        printed = False
        for browser in list(browsers):
            left = deadline - time.monotonic()
            if left < 5:
                warn("out of time: no more browsers are tried")
                break
            if print_pdf(browser, page, pdf, min(PRINT_TIMEOUT, left)):
                printed = True
                browsers.remove(browser)
                browsers.insert(0, browser)  # the one that works goes first for the next language
                pages = page_count(pdf)
                print(f"PDF: {pdf} ({pages or 'unknown number of'} page{'' if pages == 1 else 's'})")
                if pages and pages > MAX_PAGES:
                    advice = "cut text" if args.compact else "cut text, or try --compact (smaller type and spacing)"
                    warn(f"{pdf.name} has {pages} pages: a CV should fit in {MAX_PAGES}; {advice}")
                break
            warn(f"{browser} did not print {pdf.name}")
        if not printed:
            print(f"HTML: {page}")
            status = PRINT_FAILED if browsers else NO_BROWSER
            if pdf.exists():
                outdated.append(pdf)
    if status:
        reason = "No browser that can print from here (Chrome, Edge, Chromium, Brave, Vivaldi or Opera)." \
            if status == NO_BROWSER else "No browser printed the PDF."
        print(f"{reason} Open each HTML file in any browser, Firefox and Safari included, and use Print → "
              "Save as PDF, with headers and footers turned off.", file=sys.stderr)
    for pdf in outdated:
        warn(f"{pdf} is from an earlier run and may not match these texts: do not send it")
    if lost or missing:
        print("error: these lines of the texts are not in the CV:\n" + "\n".join("  " + m for m in lost + missing),
              file=sys.stderr)
        return LOST_TEXT
    return status


def utf8_output():
    """A Windows console or pipe defaults to a code page that cannot write `→`, `—` or most names."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


@contextlib.contextmanager
def stopping_on_signals():
    """A killed run still goes through the `finally` that stops its browser (which has its own process group)."""
    def leave(number, _frame):
        sys.exit(128 + number)

    previous = {}
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                previous[getattr(signal, name)] = signal.signal(getattr(signal, name), leave)
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def main(argv=None):
    utf8_output()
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
        with stopping_on_signals():
            return build(args)
    except (CVError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
