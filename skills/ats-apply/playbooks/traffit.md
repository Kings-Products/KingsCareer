# Traffit

`<company>.traffit.com/public/form/a/<hash>`. A simple jQuery form in the company's language; free-text
answers in English were accepted. No cookie banner, no CAPTCHA.

## Fields

- Ids are `dynamic_form_properties_<section>_<id>`; consents are `dynamic_form_provisions_<n>`.
- Text and textarea: native setter plus `input`/`change`/`blur`.
- Selects are **Selectize**. A fixed list (availability, for example) takes `el.selectize.setValue(<id>)`.
  Country and city search remotely: a real click, type a few letters, click the result. The country list
  preloads only a few countries, so the candidate's may need typing.
- A rate field is **digits only**: any text turns into garbage ("100 … (B2B)" became "1002"). Type just the number.
- CV: a hidden input; `file_upload` by ref, and the file name appears in the field.
- Consents are hidden checkboxes: a real click on the visible box. The one without an asterisk is the opt-in
  for future processes: leave it unticked, and **never** use "select all", which ticks it too.

## Confirmation

A redirect to `/public/form/thankyou/<n>`: only a check mark, no text.
