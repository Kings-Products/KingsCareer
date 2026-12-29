# CV match report — the contract

The keyword report that `cv-tailor` and `cv-match-reviewer` read. The plugin's
[`scripts/cv_match.py`](scripts/cv_match.py) writes it; a profile's own match command (the index's **CV
match command**) must write the same sections, with the same titles, because the agents look for them by name.

```
python3 -I <plugin>/skills/ats-apply/scripts/cv_match.py --posting <posting.txt> --cv <cv.pdf | .md | .txt> \
  --vocabulary <profile>/cv-vocabulary.json [--master <master cv or facts.md>]... [--ats] [--json]
```

The vocabulary is the candidate's: a JSON file in the profile folder (template:
[`profile-template/cv-vocabulary.json`](../../profile-template/cv-vocabulary.json)). It starts empty: the terms are the ones of your field. Each term has aliases
(plain text, or `re:<regex>`); `related` groups terms that stand for each other; the optional
`preferred_words`, `negation_words`, `headings` and `max_pages` extend the English defaults for another language.
A title counts as written or in all capitals. Without `headings`, `--ats` looks for Summary, Skills, Experience and
Education, also by the Portuguese titles [`scripts/cv_build.py`](scripts/cv_build.py) prints, and Education may come
right after the summary. A `headings` list is compared as it stands: every title, in that order.
A PDF is read with `pdftotext` (poppler); a `.md` or `.txt` CV needs nothing.

## Sections

| Title (exact) | What it lists | Read by |
|---|---|---|
| `## ATS` | Only with `--ats` on a PDF: pages, contact lines, headings in reading order, problems a parser would hit | the caller |
| `## Keywords` | One line: coverage of the required terms and of all terms (a `near` counts half). With no term in the vocabulary, or none of them in the posting, the line says so and how to fill it, and there is no score | both agents |
| `### Found` | Terms the posting asks for that the CV already says | the caller (nothing to decide) |
| `### In the master CV / facts, not in this CV` | The CV does not say it, a `--master` file does (and no clause denies it): worth bringing back | `cv-tailor`, `cv-match-reviewer` |
| `### Near (say it in the posting's words)` | Not said, but the CV says a related term: use the posting's word where the fact supports it | `cv-tailor`, `cv-match-reviewer` |
| `### Missing (honest gap)` | Nowhere: never added, an honest gap | `cv-tailor`, `cv-match-reviewer` |
| `### Posting terms outside the vocabulary (check by eye)` | Capitalised words of the posting that no vocabulary entry covers; when there is no coverage, its frequent phrases too | `cv-match-reviewer` |

An empty section is left out. A line is `- <term>`, with ` (preferred)` when the posting only calls it a
plus, and ` - <how it matched>` (the alias found, or the related terms the CV has).

`--json` prints the same content as `{"ats", "keywords": {"rows", "score_required", "score_all", "unknown"}}`
(and `"warning"` when there is no coverage);
each row is `{"term", "required", "status": "found|master|near|missing", "via"}`.
