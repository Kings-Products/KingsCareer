#!/usr/bin/env python3
"""Keyword match of a CV against a job posting, with no model: the same CV and posting always give the same report.

  cv_match.py --posting <file.txt> --cv <cv.pdf | cv.md | cv.txt> --vocabulary <cv-vocabulary.json>
              [--master <file>]... [--ats] [--json]

Matching is case-insensitive; an alias that is also an ordinary word ("go", "rest") should be a regex that turns
that off for it: `re:(?-i:\bGo\b)`.

The vocabulary is the candidate's own list of terms (the profile's `cv-vocabulary.json`, template in
`profile-template/`); the script ships none, and the template's `terms` is empty (its `example` key is never read).
When the vocabulary has no term, or the posting names none of them, there is no coverage: the report and stderr say
to fill the vocabulary, and the posting's frequent phrases are listed with the other unknown terms. Every term of it that the posting mentions is sorted into:

  found    the CV says it, in the posting's words or an alias
  master   the CV does not, but a master file (the master CV, facts.md) does: worth bringing back
  near     nowhere in those words, but the CV says a related term: say it in the posting's words
  missing  nowhere: an honest gap

A term is "preferred" when every line of the posting that names it says advantage / nice to have / plus. A term the
posting rules out ("no storyboards") is not asked for. Capitalised words of the posting that no entry covers are listed
for a human look. With `--ats` and a PDF, it also reports how a parser reads the file (needs `pdftotext` and `pdfinfo`
from poppler; a .md or .txt CV needs neither).

The report's section names are a contract: see `match-report.md` in the ats-apply skill.
Python 3.9+, standard library only.
"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter

# The report's section titles, exactly as agents/cv-tailor.md and agents/cv-match-reviewer.md read them.
SECTIONS = {
    "ats": "ATS",
    "keywords": "Keywords",
    "found": "Found",
    "master": "In the master CV / facts, not in this CV",
    "near": "Near (say it in the posting's words)",
    "missing": "Missing (honest gap)",
    "unknown": "Posting terms outside the vocabulary (check by eye)",
}

PREFERRED_WORDS = ["advantage", "nice[- ]to[- ]have", "(?:is|a|as a|be a) plus", "bonus", "desirable", "preferred"]
NEGATION_WORDS = ["no", "not", "never", "without"]
HEADINGS = ["Summary", "Skills", "Experience", "Education"]
# The other titles each default heading is accepted as, the ones `cv_build.py` prints in Portuguese included.
HEADING_ALIASES = {"Summary": ["Resumo"], "Skills": ["Habilidades"],
                   "Experience": ["Professional experience", "Work experience", "Experiência profissional",
                                  "Experiência"],
                   "Education": ["Educação", "Formação", "Formação acadêmica"]}
# Words the posting capitalises that are plain English, not tools: kept out of the "unknown terms" list.
COMMON = set("""a an and the of for to in on with or as by at from our you your we will is are be this that
our role team experience knowledge strong solid good working commercial level ability understanding
including such other who what how it its all any new key main core etc""".split())
# Words that end a phrase when the posting's frequent ones are listed: the connectors and job-ad filler.
FILLER = COMMON | set("""have has had can must should may need needs required requirements require preferred plus nice
year years work works join looking seeking candidate candidates position job company environment skills skill
responsibilities duties provide providing perform performing ensure ensuring support help excellent ideal if their
they them these those not no but than then when while where which more most well also per within across about into
using use based able do does being been was were each some
o os um uma de da do das dos e em no na nos nas com para por que se ao aos ou seu sua como mais são ser
el la los las un una y en con del al su es son""".split())
PHRASES = 20
CONTACT = {"email": r"[\w.+-]+@[\w-]+\.[\w.]+", "phone": r"\+?\d[\d\s().-]{8,}\d",
           "linkedin": r"linkedin\.com/in/[\w-]+"}


class VocabularyError(SystemExit):
    """A vocabulary file that cannot be used, worded for the person who has to fix it."""


def load_vocabulary(path):
    """The vocabulary file as a dict, checked: `terms` maps a term to a list of aliases."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as error:
        raise VocabularyError(f"vocabulary: cannot read {path}: {error}")
    except ValueError as error:
        raise VocabularyError(f"vocabulary: {path} is not valid JSON: {error}")
    terms = data.get("terms") if isinstance(data, dict) else None
    if not isinstance(terms, dict):
        raise VocabularyError(f"vocabulary: {path} needs a \"terms\" object (term -> list of aliases)")
    for term, aliases in terms.items():
        if not isinstance(aliases, list) or not aliases or not all(isinstance(a, str) and a for a in aliases):
            raise VocabularyError(f"vocabulary: term '{term}' needs a list of alias strings")
        for alias in aliases:
            try:
                term_regex([alias])
            except re.error as error:
                raise VocabularyError(f"vocabulary: term '{term}', alias '{alias}' is not a valid regular expression: {error}")
    for group in data.get("related", []):
        unknown = [t for t in group if t not in terms]
        if unknown:
            raise VocabularyError(f"vocabulary: \"related\" names '{unknown[0]}', which is not in \"terms\"")
    return data


def alias_pattern(alias):
    """An alias is plain text (escaped, a space matches any run of white space) or `re:<regex>`."""
    if alias.startswith("re:"):
        return alias[3:]
    return r"\s+".join(re.escape(part) for part in alias.split())


def term_regex(aliases):
    # Not followed by ++ or #, so the term `C` never matches inside "C++" or "C#" (a single + is fine: "Swift+UIKit").
    return re.compile(r"(?<![\w-])(?:" + "|".join(alias_pattern(a) for a in aliases) + r")(?:s|es)?(?![\w#]|\+\+)", re.I)


def compile_vocab(terms):
    return {term: term_regex(aliases) for term, aliases in terms.items()}


def words_regex(words):
    return "|".join(w if re.search(r"[\\\[(]", w) else re.escape(w) for w in words)


def plain(text):
    """Text of a Markdown export without tags, URLs and table noise."""
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    return re.sub(r"[ \t]+", " ", text)


def read_text(path):
    if path.lower().endswith(".pdf"):
        return subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"], capture_output=True, text=True,
                              check=True).stdout
    with open(path, encoding="utf-8") as f:
        return plain(f.read())


def pages(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else None


def ats(path, text, headings, max_pages):
    """What a parser gets from the PDF: problems that would cost the application silently."""
    report = {"pages": pages(path), "chars": len(text), "problems": []}
    for name, pattern in CONTACT.items():
        found = re.search(pattern, text[:600])
        report[name] = found.group(0) if found else None
        if not found:
            report["problems"].append(f"{name} not found in the first lines")
    default = headings is None
    headings = HEADINGS if default else headings
    positions = {}
    for heading in headings:
        titles = [heading] + (HEADING_ALIASES.get(heading, []) if default else [])
        # As written, or all capitals (a PDF carries a CSS uppercase title so): a wrapped line that only says
        # "experience" is not a heading.
        either = "|".join(map(re.escape, titles + [t.upper() for t in titles]))
        found = re.search(rf"^\s*(?:{either})\s*$", text, re.M)
        if found:
            positions[heading] = found.start()
    report["headings"] = [h for h in headings if h in positions]
    missing = [h for h in headings if h not in positions]
    if missing:
        report["problems"].append("headings not found as their own line: " + ", ".join(missing))
    order = sorted(positions, key=positions.get)
    accepted = [report["headings"]]
    if default and "Education" in positions:
        # Someone starting out puts education before the skills.
        early = [h for h in report["headings"] if h != "Education"]
        early.insert(1 if "Summary" in early else 0, "Education")
        accepted.append(early)
    if order not in accepted:
        report["problems"].append("headings come out of order")
    report["headings"] = order
    broken = len(re.findall(r"[�]|\(cid:\d+\)", text))
    if broken:
        report["problems"].append(f"{broken} unreadable glyphs (font without a text map)")
    if re.search("[ﬁﬂﬀﬃﬄ]", text):
        report["problems"].append("ligature glyphs (fi/fl): a search for those words can fail")
    if len(re.findall(r"\b\w\b \b\w\b \b\w\b", text)) > 5:
        report["problems"].append("letter-spaced words (a parser reads them as single letters)")
    if report["pages"] and report["pages"] > max_pages:
        report["problems"].append(f"{report['pages']} pages (the profile allows {max_pages})")
    return report


def posting_terms(posting, vocab, preferred, ruled_out):
    """Each known term of the posting, marked preferred when every line that names it is a nice-to-have."""
    terms = {}
    # One clause per requirement: postings come as paragraphs, bullet lists or a JSON list on one line.
    for line in re.split(r"\n|\",\s*\"|(?<=[.;])\s+(?=[A-Z])", posting):
        for term, pattern in vocab.items():
            hits = list(pattern.finditer(line))
            if hits and not any(ruled_out.search(line[:m.start()]) for m in hits):
                terms[term] = terms.get(term, False) or not preferred.search(line)
    return terms


def unknown_terms(posting, vocab):
    """Capitalised or tool-looking words of the posting that no vocabulary entry covers."""
    covered = [m.span() for p in vocab.values() for m in p.finditer(posting)]
    seen = []
    for m in re.finditer(r"\b(?:[A-Z][\w+#.-]*[A-Z0-9][\w+#.-]*|[A-Z][a-z]+[A-Z]\w*)\b", posting):
        word = m.group(0)
        if word.lower() in COMMON or word in seen or any(a <= m.start() < b for a, b in covered):
            continue
        seen.append(word)
    return seen


def frequent_phrases(posting, vocab):
    """The posting's two-word phrases, and the single words it repeats, most frequent first."""
    text = posting.lower()
    for pattern in vocab.values():
        text = pattern.sub("|", text)
    pairs, words = Counter(), Counter()
    for clause in re.split(r"[^\w\s/'+#-]+|\n", text):
        run = []
        for word in clause.split() + [""]:
            word = word.strip("'-/")
            if len(word) > 1 and word not in FILLER and not word.isdigit():
                run.append(word)
                continue
            pairs.update(f"{a} {b}" for a, b in zip(run, run[1:]))
            words.update(run)
            run = []
    repeated = Counter({w: n for w, n in words.items() if n > 1 and not any(w in p.split() for p in pairs)})
    return [phrase for phrase, _ in (pairs + repeated).most_common(PHRASES)]


def in_master(pattern, master, negation):
    """The first mention of the term in a clause that does not deny it ("never used X", "X not confirmed")."""
    for clause in re.split(r"[\n;.|]", master):
        found = pattern.search(clause)
        if found and not negation.search(clause):
            return found.group(0)
    return None


def keywords(posting, cv, master, vocabulary):
    vocab = compile_vocab(vocabulary["terms"])
    preferred = re.compile(words_regex(PREFERRED_WORDS + vocabulary.get("preferred_words", [])), re.I)
    negations = NEGATION_WORDS + vocabulary.get("negation_words", [])
    ruled_out = re.compile(r"(?:\b(?:" + "|".join(map(re.escape, negations)) + r")\s+(?:\w+\s+){0,1}$)", re.I)
    negation = re.compile(r"\b(?:" + "|".join(map(re.escape, negations)) + r")\b", re.I)
    related = [set(g) for g in vocabulary.get("related", [])]
    terms = posting_terms(posting, vocab, preferred, ruled_out)
    rows = []
    for term, required in terms.items():
        if vocab[term].search(cv):
            kind, via = "found", vocab[term].search(cv).group(0)
        else:
            siblings = sorted(s for group in related if term in group for s in group if s != term and vocab[s].search(cv))
            hit = in_master(vocab[term], master, negation) if master else None
            if hit:
                kind, via = "master", hit
            elif siblings:
                kind, via = "near", ", ".join(siblings)
            else:
                kind, via = "missing", ""
        rows.append({"term": term, "required": required, "status": kind, "via": via})
    weight = {"found": 1, "near": 0.5, "master": 0, "missing": 0}

    def score(rs):
        return round(100 * sum(weight[r["status"]] for r in rs) / len(rs)) if rs else None

    result = {"rows": rows, "score_required": score([r for r in rows if r["required"]]), "score_all": score(rows),
              "unknown": unknown_terms(posting, vocab)}
    if not rows:
        why = "none of your vocabulary's terms is in this posting" if vocab else "your vocabulary has no terms"
        result["warning"] = (f"No coverage: {why}. Fill your vocabulary: add to \"terms\" in cv-vocabulary.json the words "
                             "of your field that this posting asks for, each with its aliases "
                             "(\"Wound care\": [\"wound care\", \"wound dressing\"]).")
        listed = {t.lower() for t in result["unknown"]}
        result["unknown"] += [p for p in frequent_phrases(posting, vocab) if p not in listed]
    return result


def markdown(report):
    out = []
    a = report.get("ats")
    if a:
        out.append("## " + SECTIONS["ats"])
        out.append(f"- Pages: {a['pages']} · characters read: {a['chars']}")
        out.append(f"- Contact: email {a['email'] or '-'} · phone {a['phone'] or '-'} · LinkedIn {a['linkedin'] or '-'}")
        out.append(f"- Headings, in reading order: {', '.join(a['headings']) or '-'}")
        out += [f"- **Problem:** {p}" for p in a["problems"]] or ["- No problem found"]
    k = report["keywords"]
    out += ([""] if out else []) + ["## " + SECTIONS["keywords"],
        f"- **{k['warning']}**" if "warning" in k else
        f"- Coverage of required terms: **{k['score_required']}%** · all terms: {k['score_all']}% (near counts half)"]
    for status in ("found", "master", "near", "missing"):
        rows = [r for r in k["rows"] if r["status"] == status]
        if rows:
            out.append("\n### " + SECTIONS[status])
            out += [f"- {r['term']}{'' if r['required'] else ' (preferred)'}" + (f" - {r['via']}" if r["via"] else "")
                    for r in rows]
    if k["unknown"]:
        out += ["", "### " + SECTIONS["unknown"], "- " + ", ".join(k["unknown"])]
    return "\n".join(out)


def build(posting_path, cv_path, vocabulary, master_paths=(), with_ats=False):
    with open(posting_path, encoding="utf-8") as f:
        posting = f.read()
    cv = read_text(cv_path)
    master = "\n".join(read_text(p) for p in master_paths)
    report = {"ats": None, "keywords": keywords(posting, cv, master, vocabulary)}
    if with_ats and cv_path.lower().endswith(".pdf"):
        report["ats"] = ats(cv_path, cv, vocabulary.get("headings") or None, int(vocabulary.get("max_pages", 2)))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--posting", required=True, help="the posting's text file")
    parser.add_argument("--cv", required=True, help="the CV to check: the PDF sent, or its .md / .txt")
    parser.add_argument("--vocabulary", required=True, help="the profile's cv-vocabulary.json")
    parser.add_argument("--master", action="append", default=[], help="master CV / facts.md (repeatable)")
    parser.add_argument("--ats", action="store_true", help="also check how a parser reads the PDF")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = build(args.posting, args.cv, load_vocabulary(args.vocabulary), args.master, args.ats)
    if "warning" in report["keywords"]:
        print(f"cv_match: {report['keywords']['warning']} File: {args.vocabulary}", file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
