#!/usr/bin/env python3
"""Second script pass on aggregator cards, after fold_cards.py: what a script can still decide before agents.

Usage: refine_cards.py <run dir> [--dry-run]      (only cards with "aggregator": true)

  1. Role: the title must be iOS development — iOS/Swift plus a development word (developer, engineer,
     architect, lead, programmer, desenvolvedor…). QA/testing, IT support/MDM of Apple devices, management,
     sales and other-stack-only titles move to <run>/cards-not-ios/.
  2. Company names: "Apple", "Apple Inc." and "Apple, Inc." are one employer; cards are folded again by the
     cleaned company + the role without place words (as fold_cards.py does).
  3. Same text: one description re-posted under other titles or company names (staffing reposts) is one
     posting; the copies join the first card's `copies`.
  4. Job farms: an employer with many cards whose titles carry a salary ("$1,600 a month") or that posts the
     same template everywhere moves to <run>/cards-suspect/, listed in suspect.tsv for the user to look at.
Moved cards are never deleted. Prints the count of each step.
"""
import collections, glob, hashlib, json, os, re, shutil, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fold_cards import place_free  # noqa: E402

DEV = re.compile(r"develop|engineer|engenheir|desenvolv|programm|programador|architect|arquitet|\blead\b|"
                 r"\bdev\b|\bsde\b|\bswe\b|software|tech lead|consultant|specialist|especialista|analista|expert|"
                 r"mobile|d[ée]velopp|desarroll|sviluppat|entwickl|ontwikkel|utveckl|programist|proqram|"
                 r"desenvolvimento|프로그래머|개발|開発|エンジニア|程序|工程师|technical staff|intern|est[áa]gi|"
                 r"\bstage\b|trainee|apprenti", re.I)
# SWIFT in capitals with no app word is the banking network (SWIFT messaging), not the language.
BANK_SWIFT = re.compile(r"\bSWIFT\b")
APP_WORD = re.compile(r"\bios\b|iphone|mobile|app\b|apps\b|xcode|swiftui|apple", re.I)
APPLE_STACK = re.compile(r"\bios\b|\bswift(?:ui)?\b|\biphone\b|\bxcode\b|objective[- ]?c", re.I)
NOT_DEV = re.compile(r"\bqa\b|\btest|\bsdet\b|quality|support|technician|t[ée]cnico|help ?desk|service desk|"
                     r"administrator|\badmin\b|\bmdm\b|intune|jamf|endpoint|desktop|sales|vendas|recruit|"
                     r"manager|director|head of|gerente|marketing|designer|product owner|scrum", re.I)
OTHER_STACK = re.compile(r"android|flutter|react native|kotlin|xamarin|ionic|\.net maui", re.I)
SALARY = re.compile(r"[$€£][\d.,]+\s*(?:k\s*)?(?:a|per|/)\s*(?:month|year|hour|mês|ano)", re.I)
SUFFIX = re.compile(r"\b(?:inc|llc|ltd|limited|corp|corporation|co|gmbh|ag|sa|s a|plc|bv|pvt|private|"
                    r"group|grupo|holdings?|the)\b")


def fold(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def company(card):
    name = re.sub(r"[^a-z0-9 ]+", " ", fold(card.get("empresa")))
    return re.sub(r"\s+", " ", SUFFIX.sub(" ", name)).strip()


def role(card):
    return card["title"].split("→", 1)[-1]


def is_ios_dev(card):
    r = role(card)
    if not APPLE_STACK.search(r) or NOT_DEV.search(r):
        return False
    if BANK_SWIFT.search(r) and not APP_WORD.search(r):
        return False
    # A bare title ("Senior iOS", "iOS (Remote)") is a development role on a job board.
    bare = len(re.findall(r"\w+", re.sub(r"\(.*?\)", "", r))) <= 3
    if not DEV.search(r) and not bare:
        return False
    # "Android & iOS" is fine; "Flutter developer (iOS/Android)" is not native iOS.
    return not (OTHER_STACK.search(r) and re.search(r"flutter|react native|xamarin|ionic", r, re.I))


def text_key(card):
    words = re.findall(r"[a-z0-9]+", fold(card.get("description")))
    return hashlib.sha1(" ".join(words[:400]).encode()).hexdigest() if len(words) >= 60 else None


def move(run, path, folder, dry):
    if not dry:
        os.makedirs(os.path.join(run, folder), exist_ok=True)
        shutil.move(path, os.path.join(run, folder, os.path.basename(path)))


def absorb(card, other):
    places = {((c.get("pais") or None), c.get("local")) for c in card.get("copies") or []}
    for item in [{"pais": (other.get("pais") or [None])[0], "local": other.get("local"), "link": other["link"]}] + \
            list(other.get("copies") or []):
        if (item.get("pais"), item.get("local")) not in places:
            card.setdefault("copies", []).append(item)
            places.add((item.get("pais"), item.get("local")))


def main():
    run, dry = sys.argv[1], "--dry-run" in sys.argv
    cards = [(p, json.load(open(p, encoding="utf-8"))) for p in sorted(glob.glob(os.path.join(run, "cards", "*.json")))]
    cards = [(p, c) for p, c in cards if c.get("aggregator")]
    counts = collections.Counter(cards=len(cards))

    kept = []
    for path, card in cards:
        if is_ios_dev(card):
            kept.append((path, card))
        else:
            counts["not-ios"] += 1
            move(run, path, "cards-not-ios", dry)

    for name, key in (("same-company", lambda c: (company(c), fold(place_free(c)))), ("same-text", text_key)):
        groups, order = collections.defaultdict(list), []
        for item in kept:
            k = key(item[1])
            if k is None:
                order.append([item])
                continue
            if k not in groups:
                order.append(groups[k])
            groups[k].append(item)
        kept = []
        for group in order:
            (path, card), rest = group[0], group[1:]
            for other_path, other in rest:
                absorb(card, other)
                counts[name] += 1
                move(run, other_path, "cards-folded", dry)
            kept.append((path, card))

    by_company = collections.defaultdict(list)
    for item in kept:
        by_company[company(item[1])].append(item)
    suspect = []
    for name, items in by_company.items():
        salary = sum(bool(SALARY.search(role(c))) for _, c in items)
        if salary and (salary >= 2 or len(items) >= 5):
            suspect.append((name, len(items), salary))
            for path, _ in items:
                counts["suspect"] += 1
                move(run, path, "cards-suspect", dry)
    kept = [(p, c) for p, c in kept if company(c) not in {s[0] for s in suspect}]

    if not dry:
        for path, card in kept:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(card, f, ensure_ascii=False, indent=1)
        with open(os.path.join(run, "suspect.tsv"), "w", encoding="utf-8") as f:
            f.writelines(f"{n}\t{k} cards\t{s} with a salary in the title\n" for n, k, s in sorted(suspect, key=lambda s: -s[1]))
    counts["left"] = len(kept)
    print(json.dumps(counts))


if __name__ == "__main__":
    # Optional: a start/end line in the KingsScript daily log when it is installed; nothing otherwise.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../lib"))
    import kings_log
    with kings_log.run(" ".join([os.path.basename(__file__)] + [a for a in sys.argv[1:2] if not a.startswith(("/", "~"))])):
        main()
