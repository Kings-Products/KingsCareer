# Recruitify

`<tenant>.recruitify.ai/job/<uuid>`. No login, no CAPTCHA.

- The posting's "Apply" button reveals the form; the submit button inside it is also "Apply".
- The fields have no `name` or `id`. The order is: full name, e-mail, phone, CV (`#cvuploader`), expected
  rate (numeric), an extra file (the cover letter goes here).
- Consents: `#6checkbox0` is required (this recruitment); `#7checkbox0` (future recruitments) and "Select all
  above" stay unticked. A real click ticks them.
- Success: the URL ends in `/thanks` and the page says "Thank you for filling up the questionnaire!".
