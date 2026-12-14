# Recruit CRM

`recruitcrm.io/apply…` (a posting) and `recruitcrm.io/talent_pool_submission/<company>` (a talent
pool form). No account, no login, no CAPTCHA before submit.

## Posting form

- The URL opens on the description. "Apply To This Job" (`type=submit`) only shows the form on the same
  URL; it sends nothing.
- **CV first:** `file_upload` on `input#sTest-uploadFile-sTest-candidateResume`. A parser fills the form
  in about 5 seconds. It can put the middle name and first name together in First Name, write LinkedIn and
  GitHub links without the `https://www.` prefix and leave salary and notice period at 0. **Read every
  field again after the upload** and fix it from the facts.
- React form: text, number and textarea fields take the native setter plus `input`/`change`/`blur` and keep the
  value after a re-render. The extra questions' textareas have a numeric id and no `name`.
- Dropdowns are buttons with `#sTest-custColumnInputDropdownField`, several with the same id: pick by
  index. A real click opens a menu with a search box and `[role=option]` items. A grey label is a
  placeholder, not a value.
- City and Country are radix comboboxes with generated ids; the parser fills them.
- Checkboxes `#candidateTermsBlock` (terms: tick) and `#smsTermsBlock` (SMS: leave unticked) have no `name`;
  a real click on the box works.

## Talent pool form

- Opens straight on the form: no "Apply To This Job" step. Same upload, same parser, and it also gets the
  first name and the links wrong.
- Languages: buttons `#sTest-candidateLanguage` and `#sTest-candidateProficiencyLevel`; the "+" next to
  "Proficiency Level" adds a row.
- Skills: "Add Your Skill", a real click, type, Return, once per tag.
- Role Type and Primary Stack are radix multi-selects: one real click on the control per item, then a JS
  click (pointer events) on the option.
- Start-of-career year: `#sTest-custColumnInputNumberField`. No cover-letter field.
- A short form may have no extra dropdowns and no SMS box. "Postal Code" is a radix autocomplete the parser
  leaves empty: type the code and click the suggestion.
- Confirmation: "Thank You For Submitting Your Profile".
