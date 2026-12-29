# Sources catalog

The job source the plugin sets up is **LinkedIn**, with its instructions and its script. Every other source
(aggregators, job sites, talent platforms, company boards, people's lists) is the user's own: they add it to their
sources page with `source-check` (one source) or `source-discovery` (companies found through recruiters), which
find the cheapest way to read it and record the method.

Some public job aggregators come with a ready script, which reads nothing until the user adds it: [aggregators/](aggregators/README.md).

`{query}` is a search term from the profile, `{location}` a location term. Each entry: **access** (how the
sweeper reads it), **login**, **cost**, **open check** (how to be sure a role is still open) and **notes**.
Observed state is dated; a source that changed gets its entry updated, not a note elsewhere.

## LinkedIn — three sources

Same site, three different reads: each is its own source, with its own sweeper and its own tab.
Read-only always: never react, comment, connect, follow, apply, or open a profile or a conversation.

| Source | Access | Login / cost | Open check | Notes |
|---|---|---|---|---|
| LinkedIn Jobs — remote, worldwide | **By script, no model and no approval:** a source script made of the one line `linkedin_jobs` (optionally `location=<text> mode=<remote\|hybrid\|on-site\|any>`) runs [`scripts/linkedin_jobs.py`](scripts/linkedin_jobs.py) with the sweep's terms and window; it stops at the first refusal and writes the LinkedIn pause. What it reads is the guest API, no browser: `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={query}&f_TPR=r86400&f_WT=2&location=Worldwide&start=N` with a browser User-Agent; 10 roles per page, `start` = 0, 10, 20… until a page comes back empty. The role id is in `data-entity-urn` | no / free | `https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<id>`: 404/410 or "No longer accepting applications" = closed | 11/2026: logged in, the search redirects to an AI search page that locks the location to the account's country, so the worldwide pass goes through the guest API. HTTP 429 → pause ~30 s and go on. Stops at 1,000 results (100 pages) per query: a broad term like `iOS` can hit it in 24 h (most hits only mention the term), so prefer specific terms (`"iOS Engineer"`, `"Intensive care nurse"`). `f_TPR=r86400` = last 24 h, `f_WT=2` = remote |
| LinkedIn Jobs — one country, any mode | Browser, logged in: `https://www.linkedin.com/jobs/search/?keywords={query}&f_TPR=r86400&location={location}`. The results pane shows 25 roles per page and loads as it is scrolled: real wheel scrolls to the end of the list, then `&start=25, 50…` to the last page | yes (the user's account) / free | The role's own page: "No longer accepting applications" = closed | Cards carry no links: the role id comes from the URL after clicking each card. Search the main word of the role, not one that is also a company or a common word (`Swift` alone, for iOS). Report per URL the total LinkedIn showed and how many were read |
| LinkedIn — feed and posts | Browser, logged in. (1) `https://www.linkedin.com/feed/`, real wheel scrolls until N posts were read (N set by the profile, e.g. 100). (2) Post search, last 24 h, newest first: `https://www.linkedin.com/search/results/content/?keywords={query} hiring&datePosted=%22past-24h%22&sortBy=%22date_posted%22`, ~20–30 posts per query, one query per term and language ("hiring", "remote", "vaga", "contratando") | yes (the user's account) / free | A post has no "closed" state: the external apply link when the post has one; otherwise the post counts as open when read, and presumed gone ~3 weeks after it was posted | Recruiters and companies post roles that never reach LinkedIn Jobs. Per post: permalink `https://www.linkedin.com/feed/update/<urn>/`; when the layout hides the urn, the post's menu → "Copy link" and read the clipboard (`pbpaste`), resolving `lnkd.in` with `curl -sL` (`<link rel="canonical">`). Expand "…see more" and read the whole text. Skip people looking for work ("open to work"), consultant bench/hotlists and content posts with no role. Needs the browser's mouse tool: scripted scrolling doesn't load more posts |

## Reading a job board, by platform

Links to a job board are not sources to list: they are handled by the hiring platform they sit on. This section is
what `source-check` and its validators (and any agent holding such a link) need: how to find the board, which reader
covers it, how to tell a closed posting, and the traps. **Where `ats_list.py` reads a platform, the row says so and holds
only what a person needs to handle a link**; the endpoints are in the reader, once. Use `acme` for the slug in the
examples. Checked on 2026-12-14 with one or two plain requests to a public board of each platform marked *yes*;
*no* rows come from working scripts and were not requested again that day.

### Read by `ats_list.py`

`python3 -I scripts/ats_list.py "<board URL>" [--terms ...] [--since ...] [--search ...]` prints the board's jobs in the contract's shape;
a source script of the line `ats_list <board URL>` runs it with no approval (see [script-contract.md](script-contract.md)).

| Platform | Board URL, and where the slug is | Closed posting | Traps | Checked |
|---|---|---|---|---|
| Greenhouse | `boards.greenhouse.io/acme`, `job-boards.greenhouse.io/acme`; the EU host `job-boards.eu.greenhouse.io/acme` is read through the same API | The job API answers 404 (`/v1/boards/acme/jobs/<id>`) | A company that left the platform can leave a board that answers empty or 404: its own careers site is then the source | yes |
| Lever | `jobs.lever.co/acme`; EU: `jobs.eu.lever.co/acme` (API host `api.eu.lever.co`, the standard host does not know EU boards) | The posting API answers 404 | A big board is several MB in one answer and can outlast a request: it is read 100 at a time (`limit`, `skip`) | yes (EU too) |
| Ashby | `jobs.ashbyhq.com/acme` | The id is absent from the board list (`isListed` false only hides it from the list: the direct link still works, so it is not closed) | When the public posting API answers nothing for a board, the page's own query (`jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobBoardWithTeams`, same slug) still lists id, title, place and mode, with no dates | yes |
| Workable | `apply.workable.com/acme`, `acme.workable.com` | The posting API (`apply.workable.com/api/v2/accounts/acme/jobs/<shortcode>`) answers 404 | Some company pages embed the list as JSON in the page instead of linking the board: read the page. The API answers 429 after a few probes of slugs that do not exist: probe it last, and count a board through `apply.workable.com/acme/llms.txt` (or `/jobs.md`) first. One account can be an agency's **shared board** for many client employers (no employer field: the description names it): [`script-templates/shared_board_by_client.py`](script-templates/shared_board_by_client.py) | yes |
| SmartRecruiters | `jobs.smartrecruiters.com/Acme` (the slug is case-sensitive) | The posting API answers 404, or `active` is false | An old role can stay listed: check its date. A company page can use the public widget search (`www.smartrecruiters.com/job-api/public/search/widgets/Acme/postings`, 100 a page) | yes |
| Recruitee | `acme.recruitee.com` | The offer is gone from `/api/offers/` | A wrong slug answers 404 with an `error` field | yes |
| Breezy | `acme.breezy.hr` | The page says so | One call (`/json`), no pages, no total beyond the list | no |
| Teamtailor | `acme.teamtailor.com` or the company's own domain | The posting page says so | The JSON feed (`/jobs.json`) holds at most 100 jobs: a full one is cut, so the paged RSS feed (`/jobs.rss?offset=N&per_page=100`) reads the board. Custom domains answer the same paths | yes |
| Gupy | `acme.gupy.io` (the subdomain is the slug); some groups have one page per affiliate | The board's list is the only public list. A job page that no longer exists **redirects to the candidate sign-in**: that proves nothing, so a job missing from the list stays unconfirmed | The list is in the page's `__NEXT_DATA__` (`props.pageProps.jobs`) | yes |
| InHire | `acme.inhire.app/vagas`; the tenant is the subdomain. A job is `/vagas/<id>/<any text>`: with nothing after the id the page says the link isn't valid | Only the board's list (header `X-Tenant: acme`) says a job is published; a job missing from it stays unconfirmed | A tenant with several brands has a page per brand (`api.inhire.app/job-posts/public/pages/careerPage/<brand>`, same header): one call returns the whole list | yes |
| Workday | `acme.wd5.myworkdayjobs.com/<site>` (a locale segment like `en-US` is dropped); the other host is `wd1.myworkdaysite.com/recruiting/<tenant>/<site>` | The detail API (`/wday/cxs/<tenant>/<site>/job/...`) answers 404 | The list is a POST, 20 a page at most, the total comes with the first page, a search is capped at 1000. Search it by **one word, the main one of the user's area**: the search is fuzzy and reads the posting's text, so a second term mostly adds pages, refusals and waiting; add one only when it finds roles the first one misses (`--board-terms`). The runner uses the first search term. Example, from an iOS search: `iOS` gave 25 jobs on one board, `mobile` 878 and `swift` 2,000, because it also matches "shift". Hosts behind a challenge answer 429 after a few close calls: slow down, never solve it. `myworkdaysite.com` takes its tenant from the path. The tenant is the page's `tenant:` value and can differ from the host's name: a 422 means the wrong tenant, and then a script of its own is needed. `ats_list` goes one call at a time with a gap and waits of 30 s and 90 s after a refusal (calls in parallel only reach the per-IP limit sooner), and takes the tenant from a `/wday/cxs/<tenant>/<site>` URL when the host's name is not it. A big tenant is checked once, by that term | yes (both hosts) |
| Quickin | `jobs.quickin.io/acme` | The page says so | Paged (`page`, `pages`) | yes |
| Recrutei | `jobs.recrutei.com.br/acme` | The page says so | The list is a POST with an empty body | no |
| Solides | `acme.vagas.solides.com.br` | The page says so | Paged (`totalPages`) | no |
| BambooHR | `acme.bamboohr.com/careers` | The page says so | The list needs `Accept: application/json` (`/careers/list`); a board with no openings answers an empty `result` | yes |
| Rippling | `ats.rippling.com/acme/jobs` | The page says so | No dates in the list | yes |
| Eightfold | A careers page with `?domain=acme.example.com` (the employer's domain; the browser's address bar or its network calls show it): the board is `<host>/api/pcsx/search?domain=<domain>` | The page says so | 10 a page, `count` is the total; read at most 4000 (`incomplete` says when there are more). The domain guessed from the host is often wrong: copy it from the page | yes |
| Traffit | `acme.traffit.com`, or the company's own domain on Traffit | The page says so | Paging and the total are **request and response headers** (`X-Request-Current-Page`, `X-Request-Page-Size`, `X-Result-Total-Count`), not the body | yes |
| Oracle Cloud | `<host>.oraclecloud.com/hcmUI/CandidateExperience/<lang>/sites/<site>`; the site (`CX_1`) is in the URL | The requisition API returns no requisition for the id | 200 a page by `offset`, newest first; the total is `TotalJobsCount`. A company page may front it: look for the `sites/<site>` link | yes |
| Manatal | `acme.careers-page.com` or `careers-page.com/acme` | The page says so | 50 a page, `next` is null on the last | yes |
| Gem | `jobs.gem.com/acme` | The page says so | One call, no pages | yes |

### Not read by `ats_list.py` — a line is enough

| Platform | How a board is read | Checked |
|---|---|---|
| Phenom | A POST to the careers site's `/widgets` (`ddoKey: refineSearch`, `from`, `size` up to 500); the order can move between pages, so a second pass with the other order fills gaps | no |
| iCIMS | The search page in its iframe form (`/jobs/search?pr=<page>&in_iframe=1`, HTML cards, "Page N of M"), or `/api/jobs?limit&page` where the site has it | no |
| SuccessFactors | The server-rendered search (`/search/?q=&startrow=N`, 10 a page, "Results A to B of TOTAL") or the site's sitemap | no |
| Zoho Recruit | `<tenant>.zohorecruit.com/jobs/Careers`: the whole list is JSON in the page's `input#jobs` | no |
| Comeet | `www.comeet.co/careers-api/2.0/company/<uid>/positions?token=<token>`; the uid and the public token are in the company's careers page | no |
| Cornerstone | The page's public guest token, then `POST <cloud>/rec-job-search/external/jobs` in pages of 25: see the [cornerstone playbook](../ats-apply/playbooks/cornerstone.md) | no |
| Bullhorn | The public REST search (`public-rest<n>.bullhornstaffing.com/rest-services/<id>/search/JobOrder`) | no |
| Darwinbox | Behind Cloudflare, which can block `curl` and not a headless page: load the careers page, then `fetch` its list API from inside it | no |
| Zwayam | An Angular site that may not render headless: the host, ids and body of the list call are in the JS bundle (`environment`, `API_LIST`, `this.http.post`) | no |
| Abler | The API answers 403 `API_PROXY_DIRECT_ACCESS_BLOCKED` to a bare call, a refusal the site states: read the list only from inside a headless page that loads with no challenge (`fetch` from the loaded page), else browser-only with that 403 text | no |
| Supabase-backed site | The page's own request carries the anon key; query the table with `Prefer: count=exact` for the total in one call | no |
| Salesforce Experience Cloud | A guest Apex call (`/webruntime/api/apex/execute?asGuest=true`) with the JSON body copied from the page's request; replays with `curl`, pages up to 200 | no |
| YM Careers | HTML cards; the title is the card's `title` attribute (the button text is cut); skip the similar-jobs cards (`.dp-sim-card`) | no |
| PeopleSoft Candidate Gateway | Blocks `curl`, not a headless page; the grid stops at 50 rows, so a longer list is `incomplete` | no |
| WordPress job plugin | `/wp-json/wp/v2/job-listings` (or the plugin's post type), not the paged site search, which reorders between pages; behind Cloudflare open it with `page.goto` | no |
| Next.js App Router | A blocked route often answers as `<route>.txt`; with several lists in the data, the first is the result and the rest are suggestions | no |
| CryptoJS-encrypted list | The list is a `U2FsdGVkX1…` string: hook `JSON.parse` in a Playwright init script and read the opened object, filtering when reading | no |
| Ceipal, JobDiva | Widgets that answer "Bot access is not allowed" or ask for a human check: a real barrier, off (`captcha`) | no |

A platform with no public list at all is read by its sitemap or its page, and what only a logged-in browser answers is not read by script
(`source-check` records it as browser access). What counts as a real barrier is the access policy in the `source-validator` agent.
