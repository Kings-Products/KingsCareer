# Breezy HR

`<company>.breezy.hr/p/<slug>/apply`. A single AngularJS page, no login.

## Fields

- `cResume` (file), `cName`, `cEmail`, `cPhoneNumber`, `smsConsent`, `salaryCurrency`, `cSalary` (digits
  only), a period select, `cSummary`, `cCoverLetter` (a textarea only: paste the cover-letter text).
- The native setter plus `input`/`change`/`blur` works.
- **Fields vary per company** (some have no salary or SMS fields): map the form every time.
- A hidden honeypot field, `hp_<hex>`: never fill it.

## The CV upload fills work history badly

The import glues a company to its description, puts a wrong name as the company, invents a field of study,
adds a row for a job the CV does not have, leaves a company empty, or writes a description in the present tense for a
past job. Fix **every** row against the facts page.

- `angular` is not reachable from the browser tool's JS: read and write through the DOM.
  `[ng-repeat^="candidatePosition"] [ng-model="candidatePosition.company_name|title|summary|date_start|date_end"]`
  and `[ng-model="candidateSchool.*"]`. A `type=date` input takes `YYYY-MM-DD`.
- Delete a row with its `[ng-click*="deletePosition"]` link: no dialog. Delete from the last row up.

## Confirmation

The URL ends in `/apply/submitted` and the page says "Application Submitted".
