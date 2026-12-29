# The sources command — contract

The profile's **Sources command** (index setting) is a program that creates and updates job sources
where the profile keeps them (a database, a page, a file), so `source-check`, `job-sweep` and
`source-discovery` never edit that store by hand. It is optional: with `none`, `source-check` edits the
sources page itself. This page is the one place the command's input is documented; a profile that
writes its own command follows it, and the skills send exactly these keys.

## Input

`<command> <file>` — a JSON list, one entry per source:

```json
[
  {"name": "Acme", "create": true, "url": "https://boards.greenhouse.io/acme", "type": "board",
   "region": ["Brazil"], "category": "Greenhouse", "access": "api",
   "how": "GET https://boards-api.greenhouse.io/v1/boards/acme/jobs — no pagination (42 jobs, all in one response)",
   "notes": "roles of the target today: 0", "activation": "on", "script": "<path>/acme.txt",
   "result": "<queue>/results/acme.json"},
  {"name": "Old Board", "activation": "off", "reason": "captcha",
   "notes": "off: CAPTCHA on the first visit (2026-12-03)"},
  {"id": "<row id>", "last_run": "2026-12-03", "status": "active"}
]
```

| Key | Meaning | When |
|---|---|---|
| `name` / `id` | The source: its title (as the sources page writes it) or the store's row id. `id` wins when both are given | Always one of them |
| `create` | `true` creates the source when no row has that `name`; without it an unknown name is skipped and reported | New source |
| `url` | The source's URL (the board, the listing, the site) | New source; an update when it moved |
| `type` | `board` (a company's own board), `aggregator` (lists other companies' openings), `list` (a curated or people's list), `platform` (talent platform, logged in) | New source |
| `region` | Countries or regions the source covers, a list | New source |
| `category` | How the sweep batches sources read the same way: the ATS or feed for an API source (`Greenhouse`, `Lever`, `Gupy`, `RSS`, `own API`…), `HTML` for a plain page, `browser` for browser access. **Required on a new source** | New source; an update when the access changed |
| `access` | The tested access, in the profile's own names (index: *Source access names*): public API / feed, plain page, browser, logged-in browser | New source; every re-validation |
| `how` | The method, verbatim from the validator: the request, the fields, **and its pagination sentence** (no pages with the proof, or the parameter, total, stop condition and parallel cap) | With `access` |
| `notes` | Short free text: what was seen, a partial read (`partial <read>/<total> pages on <date>: <why>`), an off detail | Any |
| `activation` | `on` / `off` in the profile's names — whether the sweep reads the source | A switch |
| `reason` | **Required when `activation` is `off`** — why, from the off-reason list below, so a later search for another field can switch the source back on by reason. The command refuses an off switch without it | With `activation: off` |
| `last_run` | ISO date of the sweep that read the source | After a sweep |
| `script` | Path of the file with the source's script. **Required on a source that is on through an API or a page**: the plugin's command skips such an entry without it | New source; a new or repaired script |
| `result` | The lead's file in the queue's `results/` folder. The command sets `"recorded": true` in it when the row is written, and `"script": true` when the entry's script is stored, before it goes on to the next source: a long list shows its progress source by source | Queue run |
| `status` | The source's health, in the profile's names: active, needs login, down, record only, off | A change |

Every key but the identifier is optional; a key left out is a column left unchanged (or empty on a new
source).

## Off reasons

Neutral names the skills use; the profile's **Names** table (or the command) maps them to the store's
own options:

| Reason | Meaning |
|---|---|
| `other-field` | The company has a listing, but hires in another field and only an agent could read it: switched back on when the search changes. Rows written by older versions say `not-tech` |
| `browser-only` | Readable only in a browser, and not worth an agent per run for this search |
| `captcha` | A CAPTCHA or "verify you are human" challenge on the listing — never solved |
| `login` | The listing only opens logged in |
| `robots` | `robots.txt` forbids the listing and the profile's "Respect robots.txt" rule is `yes` |
| `down` | The site or the listing is gone |
| `no-listing` | No public list of openings (a form, "send your CV", a dashboard) |
| `split` | Replaced by one source per company or unit |
| `duplicate` | The same postings as another source |
| `paid` | The listings are behind a paywall |
| `not-jobs` | Not job postings (gigs, AI-training tasks, freelance marketplaces the profile excludes) |
| `to-investigate` | Switched off without a settled reason — the next check settles it |

## After the command

A profile that keeps a local mirror of the store names a **Sources pull**; the skills run it right after
the command, so the next sweep reads the new access. A profile whose sources are a markdown page has no
command and no pull: `source-check` writes the row itself, with the same fields as columns (the template's
`sources.md` has them).
