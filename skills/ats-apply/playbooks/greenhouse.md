# Greenhouse

## Where the form is

- Board: `job-boards.greenhouse.io/<company>`; posting: `/<company>/jobs/<id>`; the form is on
  the posting page.
- A company careers site that embeds Greenhouse (`careers.<company>.com/?gh_jid=<id>`) loads
  an iframe `job-boards.greenhouse.io/embed/job_app`. The browser tool may not run JS on the
  company's domain; open the board URL or the embed directly:
  `boards.greenhouse.io/embed/job_app?for=<company>&token=<id>`.
- **Start with "Autofill my application" (MyGreenhouse)** when the button is there — the user's
  saved profile fills name, contact, location and resume. Then read every value back (react-select
  values live in `.select__single-value`, not in the input) and fill only what's left.
- Embed host: `job-boards.greenhouse.io/embed/job_app?for=<company>&token=<id>` works too. Keep
  `location.href` out of JS results — the token in the query string gets the result blocked.
- **"Already applied?"** `my.greenhouse.io/applications` lists the user's applications when
  they're logged in to MyGreenhouse. Some boards autofill from it ("Autofilled from
  MyGreenhouse") — check nothing was overwritten.
- Public API for scanning without a browser: `boards-api.greenhouse.io/v1/boards/<company>/jobs`.
- **Closed job:** the posting URL silently redirects to the company's careers list. Before
  filling, check `boards-api.greenhouse.io/v1/boards/<company>/jobs/<id>` — 404 means closed.
- MyGreenhouse lists every application as "Applied", rejected ones included: useless for status.
- "Autofilled from MyGreenhouse" can fire mid-fill without a click and re-render the education
  fields with new ids: re-query them after it.

## Fields

- Ids: `first_name`, `last_name`, `preferred_name`, `email`, `phone`, `candidate-location`,
  and `question_<n>` for the company's questions.
- **Text and textarea: `form_input` by ref** — reliable. Click + `type` on a ref sometimes
  doesn't enter the text.
- Company questions can be single-line inputs even for long answers; `form_input` by ref works.
- `find` may return nothing on the embed; `read_page` with filter `interactive` gives usable refs.
- `scrollIntoView` may not move the page: `scrollTo(scrollY + rect.top - 300)`, then click.
- The `[role=option]` list always carries the phone-country options; filter `+\d+$` when reading too.
- Some fields that look like text are react-selects (`form_input` returns empty): treat them as
  selects.

## Selects (react-select)

- Open with a **real click in the middle** of the control (not its left edge); a click by ref
  failed on some boards. Then click the option by JS:

  ```js
  const o = [...document.querySelectorAll('[role=option]')]
    .filter(o => !/\+\d+$/.test(o.innerText.trim()))        // hides the phone-country list
    .find(o => o.innerText.trim().startsWith(TEXT));
  ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']
    .forEach(e => o.dispatchEvent(new MouseEvent(e, { bubbles: true })));
  ```
  Closes the menu and persists; reliable across many selects in a row.
- Scroll each select to ~300 px from the top (`window.scrollTo({top: scrollY + rect.top - 300,
  behavior: 'instant'})`), compute all coordinates after scrolling, then click. Near the end of
  the page the page can't scroll further and heights vary: re-measure after scrolling.
- **Phone country** (combobox next to the phone field) is required even without an asterisk:
  click, type the country, Enter. It is either intl-tel-input or a react-select (id `country`).
- **Location** (`candidate-location`): Google autocomplete — type, wait, click the suggestion.
  The list can open off-screen if the page scrolled; the least stable step. Verify the value.

## Files

`file_upload` on the input behind "Attach" (resume; cover letter where there's a field).

## Checkboxes

Required consent checkboxes: real click. If it already shows ticked but the form says required,
click twice (untick, tick). Some forms add a separate required "demographic data processing"
consent.

## Submit

"Submit application" → `/jobs/<id>/confirmation`. The invisible reCAPTCHA hasn't blocked.
Fields that stay with the user: veracity certification, background-check consent, "business
entity", contract notices.

## Known blocker

The browser extension may deny `job-boards.greenhouse.io` ("Permission denied for reading /
JavaScript on this domain"). Nothing to work around: the user allows the site in the
extension, or fills the form themselves.

## Field traps (20/10/2026)

- **Phone country** is a react-select whose options read like "<Country>+<code>" (e.g. "Canada+1"); an option filter on
  `/\+\d+$/` hides exactly those. Real click on the control, type the country name, real click on
  the single filtered option. **Never press Enter** in it: it triggers form validation and leaves
  stale red errors ("Select a country", "Please enter your location") that don't block the submit.
  Check values through `.select__single-value`, not the error text.
- "Autofilled from MyGreenhouse" can fire mid-fill with no button; re-read the fields after it.
- Some boards add a **diversity questionnaire** with required selects (and a privacy-notice
  select inside it): answer by the profile's diversity rule.
- Watch for **inverted consent checkboxes** ("I do NOT authorize sharing with group companies"):
  ticking it is the privacy-preserving choice. Read the label, not the checkbox state.
- A failed `file_upload` inside `browser_batch` aborts the whole batch: keep uploads out of batches.
