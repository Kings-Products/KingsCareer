# Find who recruits at a company

How to list the people who recruit **today** at one company, from LinkedIn's own pages, without opening
a single profile. Used by `job-apply` §4c (after an application, when the profile's rules turn it on) and by
`linkedin-outreach` when the user names a company and asks for its recruiters.

**Read-only. Before any page:** the LinkedIn pause file is clear (`linkedin-outreach` §0). The pace is
`rules.md` → Discovery → *Pace of LinkedIn reading* (empty → 45 seconds between page loads, 4 minutes between
companies): one LinkedIn page at a time, in a tab of its own that is closed after. A warning of any kind
(unusual traffic, a verification, a limit) → stop, write the pause file, report what was read so far.

## 1. The company's slug

The obvious name can be another company, so resolve it:

1. Open `https://www.linkedin.com/search/results/companies/?keywords=<company name>` and take the first
   `a[href*="/company/"]` of the results.
2. Confirm on the People tab (step 2): the header shows the name, the industry, the headquarters and "N associated
   members". Not the company → try the next result, or stop and say the company could not be resolved.
3. A slug that does not exist redirects to `/company/unavailable/`. The internal typeahead API returns
   nothing useful here: do not use it.

A slug resolved once belongs in the profile's site notes for that company, so the next run skips this step.

## 2. The People tab

`https://www.linkedin.com/company/<slug>/people/` lists **current** employees only.

1. In "What they do" (the block's name follows the interface language), press **Human Resources**. The address
   gets `?facetCurrentFunction=12` and the list is filtered. Opening the page with that parameter already in the
   address may be ignored: check that the filter shows as selected. A `?keywords=` in the address is dropped by
   LinkedIn, so it filters nothing.
2. Scroll to the end, and press "show more results" when it appears, until no new person shows up.
3. Read the people from their links, not from the cards: a card is not always a `main li`.

```js
const people = new Map();
const noise = /^(connect|message|follow|following|pending)$|^·|mutual connection|degree connection/i;
const linesOf = el => el.innerText.split('\n').map(s => s.trim()).filter(l => l && !noise.test(l));
const alone = el => new Set([...el.querySelectorAll('a[href*="/in/"]')].map(x => x.pathname)).size === 1;
for (const a of document.querySelectorAll('main a[href*="/in/"]')) {
  const slug = decodeURIComponent(a.pathname.match(/\/in\/([^/]+)/)[1]);
  let card = a.closest('main li');
  if (!card || !alone(card)) {  // climb to the block with the degree and the headline, never up to the page itself
    card = a;
    while (!(/·\s*\d/.test(card.innerText) && linesOf(card).length > 1) && !card.parentElement.matches('main') && alone(card.parentElement))
      card = card.parentElement;
  }
  const degree = (card.innerText.match(/·\s*(\d)/) || [])[1];
  // no degree: the block may be the page itself, so the person is listed by slug only, to be checked by hand
  const text = degree || card.matches('li') ? linesOf(card) : ['', ''];
  if (!people.has(slug) && text.length) people.set(slug, {name: text[0], degree, headline: text[1] || '', slug});
}
[...people.values()]
```

Adjust `noise` to the interface language. Human Resources also holds people who don't recruit: filter by
headline. The counter at the top says how many matched: report it with the number read.

**The filter isn't there** (a small company, a changed page) → the people search:
`https://www.linkedin.com/search/results/people/?keywords=recruiter&currentCompany=%5B%22<id>%22%5D`. The id is the
number after `currentCompany=%5B%22` in the HTML of the People tab. One term per search (`recruiter`,
`talent acquisition`, the interface language's word).

Return the list as JSON: `name`, `degree`, `headline`, `slug`.

## 3. What to do with the list

- **Who counts as a recruiter** is the profile's rule (`rules.md` → Outreach). A headline is a hint; the current
  role is confirmed on the experience page when the profile asks for it. Leaders of recruiting and anyone the rules
  keep for the user's own ok are listed apart, never invited here.
- **Invitations** are `linkedin-outreach`'s, within the weekly budget.
- **Their employers** are a lead for new job sources: `job-apply` §4c hands the slugs to `source-discovery`
  (from its experience stage), only when `rules.md` → Discovery allows reading profiles.
