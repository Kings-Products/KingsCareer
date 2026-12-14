# Find who recruits at a company

How to list the people who recruit **today** at one company, from LinkedIn's own pages, without opening
a single profile. Used by `job-apply` §4c (after an application, when the profile's rules turn it on) and by
`linkedin-outreach` when the user names a company and asks for its recruiters.

**Read-only. Before any page:** the LinkedIn pause file is clear (`linkedin-outreach` §0). 9 to 12 seconds
between page loads, one LinkedIn page at a time, in a tab of its own that is closed after. A warning of any kind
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

`https://www.linkedin.com/company/<slug>/people/?keywords=<terms>` lists **current** employees only (the
`company=` filter of the general people search also mixes in former employers, so it does not answer "who works
there today"). An optional `&facetGeoRegion=<id>` narrows by region; copy the id from LinkedIn's own filter URL.

- `keywords` accepts `OR`: `recruiter OR talent OR sourcer`, in the interface languages that matter. It matches
  **anywhere in the profile**, so filter the result by headline yourself.
- Each result is a `main li` that holds an `a[href*="/in/"]`; the degree shows as "· 2nd". Twelve load at a time:
  press the page's "show more results" button (its label follows the interface language) until no new card appears.
- The counter at the top says how many matched: report it with the number read.

```js
[...document.querySelectorAll('main li')].filter(li => li.querySelector('a[href*="/in/"]')).map(li => {
  const slug = li.querySelector('a[href*="/in/"]').pathname.match(/\/in\/([^/]+)/)[1];
  const lines = li.innerText.split('\n').map(s => s.trim()).filter(Boolean);
  const degree = (li.innerText.match(/·\s*(\d)/) || [])[1];
  const headline = lines.filter(l => !/connect|message|follow|^·|^\d+ (?:mutual|connection)/i.test(l))[1] || '';
  return {name: lines[0], degree, headline, slug};
})
```

Adjust the filter words to the interface language. Return the list as JSON: `name`, `degree`, `headline`, `slug`.

## 3. What to do with the list

- **Who counts as a recruiter** is the profile's rule (`rules.md` → Outreach). A headline is a hint; the current
  role is confirmed on the experience page when the profile asks for it. Leaders of recruiting and anyone the rules
  keep for the user's own ok are listed apart, never invited here.
- **Invitations** are `linkedin-outreach`'s, within the weekly budget.
- **Their employers** are a lead for new job sources: `job-apply` §4c hands the slugs to `source-discovery`
  (from its experience stage), only when `rules.md` → Discovery allows reading profiles.
