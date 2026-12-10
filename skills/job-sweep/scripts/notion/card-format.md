# Sweep card — one JSON file per posting

The daily sweep never writes to Notion while it searches. Every posting found becomes one JSON file in
`<profile>/sweeps/run-<YYYY-MM-DD>/cards/<slug>.json`; scripts dedupe and create the pages.

| Step | Who | Fields it writes |
|---|---|---|
| 1. Sweep | `source-sweeper` agents | everything under "found", plus `description` (the posting's literal text) |
| 2. Candidates | `sweep_candidates.py` | `candidates` |
| 3. Verify + enrich | verifier agent → `opportunity-analyst` (card mode) | `verdict`, `merge_into`, `previous`, and everything under "enriched" |
| 4. Create | `create_opportunities.py` | `created` |

```json
{
  "slug": "acme-senior-ios-engineer-4481234567",
  "source": "LinkedIn",

  "title": "Acme → Senior iOS Engineer",
  "empresa": "Acme",
  "link": "https://www.linkedin.com/jobs/view/4481234567/",
  "post": null,
  "email": null,
  "pais": ["Brasil"],
  "local": "São Paulo, Brasil",
  "criacao": "2026-10-23",
  "description_header": "Senior iOS Engineer — São Paulo · Remote",
  "description": "**About the role**\n- Build …",

  "candidates": [
    {"kind": "notion", "id": "3f68…", "title": "Acme → Senior iOS Engineer", "link": "…", "pais": "Brasil",
     "local": "", "status": "Ative", "reason": "company+role"}
  ],

  "verdict": "new",
  "merge_into": null,
  "previous": null,
  "copies": [{"pais": "Canadá", "local": "", "link": "https://…"}],
  "modelo": "Remoto",
  "senioridade": "Senior",
  "contrato": "CLT",
  "moeda": "BRL",
  "valor": null,
  "tecnologias": ["Swift", "SwiftUI"],
  "setor": "Fintech",
  "status": "Ative",
  "restricao": "sem restrição declarada",
  "overview": "2–3 sentences in Portuguese: product/team, mode and place.",
  "obrigatorio": ["5+ anos de iOS", "Swift e SwiftUI"],
  "contato": {"nome": "Ana", "papel": "recrutadora", "linkedin": "https://…", "email": null},

  "created": {"id": "4028…", "url": "https://app.notion.com/p/4028…"}
}
```

## Field rules

- Property values follow `notion.md` → "Oportunidades — properties" (title pattern, Local, País, Moeda,
  Senioridade, Contrato). Only what the posting says; unknown → `null`.
- `status`: `Ative` (the posting answered with its text in this run) or `Closed` (it says so). Never
  "Not checked": a card whose posting can't be read is dropped with the reason in the report, not created.
- `description`: the posting's own text, literal, in its own language — `fetch_posting.py` returns it as
  `text`; bold section titles as `**Title**`, bullets as `- item`, one paragraph per line. Never summarized.
- `verdict`: `new` (create a page), `duplicate` (the file is deleted instead), `merge` (a copy of a role
  whose page was created on the run's date: `merge_into` = that page id, the card's link and country become
  a row of its "Links por país" table), `skip` (not iOS, too old — the file is deleted). Roles are grouped
  by day: the same role whose page is from an earlier date — open, closed or expired — is `new`, with
  `previous`; a `merge` into an earlier page is turned into that by the create script.
- `previous`: the id (or a list of ids) of an earlier page of the same role; the new page opens with
  "Republicação de: <mention of that page>". `fold_cards.py` fills it for an aggregator card whose role
  already has a page in the same country; the verifier fills it for the rest. A page candidate's `created`
  (from `sweep_candidates.py`) tells the two cases apart.
- `copies`: other countries or cities of the same role found in the same run, already folded into this card.
- `restricao`: never empty, never `-`. One line in Portuguese saying, from the text, (1) visa or sponsorship
  ("não patrocina visto", "oferece visto/relocation"), (2) whether the candidate must already live or be
  authorized to work in the country ("precisa morar/ter autorização no Reino Unido"), (3) whether they must be
  in or near a city ("presencial em Lisboa", "híbrido, a até 1h de São Paulo"), plus a time-zone overlap when
  stated. Nothing of the kind in the text → `sem restrição declarada`. The `overview`'s last sentence repeats
  the point that matters most for a candidate living in Brazil.
