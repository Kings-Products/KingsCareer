# Sweep card — one JSON file per posting

The daily sweep never writes to Notion while it searches. Every posting found becomes one JSON file in
`<profile>/sweeps/run-<YYYY-MM-DD>/cards/<slug>.json`; scripts dedupe and create the pages. The file name must be
unique in the folder: whoever writes a new card never overwrites an existing one.

| Step | Who | Fields it writes |
|---|---|---|
| 1. Sweep | `source-sweeper` agents | everything under "found", plus `description` (the posting's literal text) |
| 1a. No text | [`no_text.py`](no_text.py) | a card for each posting the scripts got no text for: `description`, or `unread` |
| 1b. Origin | [`origin.py`](../origin.py) | `origin`, and `link` + `via` when it found the posting's origin (`--retry` again after the verifier) |
| 2. Candidates | `sweep_candidates.py` | `candidates` |
| 3. Verify + enrich | [`sweep-verifier`](../../../../agents/sweep-verifier.md) → [`posting-briefer`](../../../../agents/posting-briefer.md) | `verdict`, `merge_into`, `previous`, `notes`, `apply`, and everything under "enriched" |
| 4. Create | `create_opportunities.py` (also `--join`, right after the verifier) | `created`, `applied` |

The keys below are the ones on disk (the sweep prompts write them); each also accepts the English alias in the
table at the end, which the scripts rename on read. The property names, option names and page texts the
scripts write come from `notion_schema.py`: the template's, or the profile's `notion.json` → `names`.

```json
{
  "slug": "acme-senior-ios-engineer-4481234567",
  "source": "LinkedIn",

  "title": "Acme → Senior iOS Engineer",
  "empresa": "Acme",
  "link": "https://www.linkedin.com/jobs/view/4481234567/",
  "post": null,
  "email": null,
  "pais": ["Brazil"],
  "local": "São Paulo, Brazil",
  "criacao": "2026-10-23",
  "description_header": "Senior iOS Engineer — São Paulo · Remote",
  "description": "**About the role**\n- Build …",

  "via": ["https://jobicy.com/jobs/163264-ios-engineer"],
  "origin": {"status": "found", "url": "https://…", "hops": ["https://jobicy.com/…"], "why": "…"},
  "apply": "ok",

  "candidates": [
    {"kind": "notion", "id": "3f68…", "title": "Acme → Senior iOS Engineer", "link": "…", "pais": "Brasil",
     "local": "", "status": "Active", "reason": "company+role"}
  ],

  "verdict": "new",
  "merge_into": null,
  "previous": null,
  "copies": [{"pais": "Canada", "local": "", "link": "https://…"}],
  "modelo": "remote",
  "senioridade": "senior",
  "contrato": "CLT",
  "moeda": "BRL",
  "valor": null,
  "tecnologias": ["Swift", "SwiftUI"],
  "setor": "Fintech",
  "status": "active",
  "restricao": "no restriction stated",
  "overview": "2–3 sentences in the summary language: product/team, mode and place.",
  "obrigatorio": ["5+ years of iOS", "Swift and SwiftUI"],
  "contato": {"nome": "Ana", "papel": "recruiter", "linkedin": "https://…", "email": null},

  "created": {"id": "4028…", "url": "https://app.notion.com/p/4028…"}
}
```

## Field rules

- Property values follow `notion.md` → "Opportunities — properties" (title pattern, Location, Country,
  Currency, Seniority, Contract). Only what the posting says; unknown → `null`. `modelo` and `senioridade` take
  a canonical value (`remote`, `hybrid`, `on-site`; `junior`, `mid`, `senior`, `staff-lead`) or the database's
  own option name; the scripts write the option name the profile configured.
- `status`: `active` (the posting answered with its text in this run) or `closed` (it says so); the database's
  own option names work too. Never "Not checked": a card whose posting can't be read is dropped with the reason
  in the report, not created.
- `description`: the posting's own text, literal, in its own language — `fetch_posting.py` returns it as
  `text`; bold section titles as `**Title**`, bullets as `- item`, one paragraph per line. Never summarized.
- `link`: the posting's **origin**, the page where one really applies (the employer's hiring system or site). `via`: the
  aggregator links that led there; the create script keeps them in the page's links table, so the next sweep knows them.
- `origin.status`: `direct` (the card's link was already the origin), `found` (another page was; `link` changed), `agent`
  (the script could not tell: the `posting-briefer` agent opens the browser; `candidates` inside it are the company's own
  copies of the role, one per place), `gone`, `paused`. After the verifier names the employers, `origin.py run <run>
  --retry` looks again at the `agent` cards; `origin.named` marks a card already looked at with its employer in the title.
- `apply`: `ok`, `gone`, `paused`, `needs-browser`, `no way to apply` or `blocked: <why>`. Only `ok` becomes a page; a login or a free
  account at the origin is `ok`, with `needs an account` in `notes`.
- `verdict`: `same-origin` (the origin is already a page: its links table gains `via`, and a closed page is reopened when
  the posting answers open), `new` (create a page, or join the open page of the role: see `previous`), `duplicate`
  (the file is deleted instead), `merge` (a copy of a role whose page was created on the run's date: `merge_into` =
  that page id, the card's link and country become a row of its links-by-country table; into an earlier page, the
  create script takes it as `new` with that `previous`), `skip` (not worth recording, with `reason`: `old`, `closed`,
  `not-target`, `evergreen`, or `blocked`, `login`, `unreadable` when it could not be read; `rejected.py collect`
  files it).
- `check_description`: `true` on a card kept only by a "Check-the-description term", until its text is judged
  (`target_rule.py check`, the `posting-briefer` agent); `false` once judged. A card still `true` is never recorded as a new posting.
  `origin_read` and `unread_link` are the check's own notes: the link whose text it read, or failed to read.
- `unread`: why nobody could read the posting, on a card with an empty `description`. No verifier or briefer gets
  it and the create script holds it (`held: "not read: <why>"`), so `carry_held.py` brings it to the next run,
  even when a program got a 404 for it. Whoever fills `description` removes it; a browser that finds it closed sets
  `apply` = `"gone"`.
- `to_decide`: one line with the doubt the scripts leave to the user.
- `previous`: the ids of every earlier page of the same role (one id or a list). `fold_cards.py` fills it for an
  aggregator card whose role already has pages in the same country; the `sweep-verifier` agent checks it and fills
  it for the rest. A page candidate's `created` (from `sweep_candidates.py`) tells an earlier page from today's. The
  create script applies the sweep's [same-role rule](../../SKILL.md#4-merge-and-dedupe) to these pages and to the
  ones their "Republished from" lines name.
- `created`: the page the card ended in. `same_origin`: an existing page, no new one; `same_role` too when the card
  joined the open page of its role; `reopened`: the role is back after its pages closed (a new page, or a closed one
  set to active).
- `applied`: written by the create script, the application pages of the role that were sent
  (`names.opportunities.properties.application`, a relation; without it the check is off and the script says so).
- `notes`: one line from the verifier, the fact that decided the verdict.
- `copies`: other countries or cities of the same role found in the same run, already folded into this card.
- `restricao`: never empty, never `-`. One line, in the profile's summary language (rules.md → Targeting →
  Summary language), saying, from the text, (1) visa or sponsorship, (2) whether the candidate must already
  live or be authorized to work in the country, (3) whether they must be in or near a city, plus a time-zone
  overlap when stated. Nothing of the kind in the text → "no restriction stated" in that language. The
  `overview`'s last sentence repeats the point that matters most for a candidate in the profile's country.

## Keys and their English aliases

| Key on disk | English alias | Property it fills |
|---|---|---|
| `empresa` | `company` | Company |
| `local` | `location` | Location |
| `valor` | `pay` | Pay |
| `criacao` | `posted_on` | Posted on |
| `pais` (also in `copies`) | `country` | Country |
| `contrato` | `contract` | Contract |
| `modelo` | `model` | Model |
| `moeda` | `currency` | Currency |
| `senioridade` | `seniority` | Seniority |
| `tecnologias` | `technologies` | Technologies |
| `setor` | `sector` | Sector |
| `restricao` | `restriction` | Restriction line in the Overview |
| `obrigatorio` | `must_haves` | Must-haves list |
| `contato` (`nome`, `papel`) | `contact` (`name`, `role`) | Contact section |
| `modelo_fonte` | `model_source` | Read by `mode_level.py` with the title |

The other keys (`title`, `link`, `post`, `email`, `overview`, `description`, `verdict`, …) have one spelling.
