# InHire

`<company>.inhire.app/vagas/<uuid>/<slug>`. Short form on the posting page, then a screening
questionnaire.

## Form

- Ids: `name`, `email`, `phone` (with a `phoneCountry` selector), `linkedinUsername`,
  `resume` (file), `salaryExpectation` (text, formats as currency as you type), plus
  country/city and a referral radio on some boards. Brazilian boards add a **CPF** field: the
  user's, always (`pending`).
- Real click by ref + keyboard `type` works. The salary field formats digits as currency: type
  the plain number and read the result (`12345` → `R$ 12.345,00`).
- **Phone country** defaults to +1: open the selector, type the country, scroll and click the
  exact entry (`find "<Country> +<code>"`); then type the number again — changing the country
  clears it.
- Brazilian boards also have `cep` (ZIP code: typing it fills the read-only address) and an
  `isNotBrazilian` checkbox — leave it unchecked for a Brazilian candidate, or the CPF field
  is replaced by a foreign-document one.
- CV: `file_upload` on the hidden file input (`find "resume file input"`; never click "Attach
  resume", which opens the native picker). **The upload can fail on the server side** with no
  error from the tool: the form then shows "We were unable to attach your resume. Please try
  again." under the field and the input stays empty. After every upload, check that the
  filename chip (paperclip + file name) is shown; if not, upload the same file again — the
  second attempt has worked.
- "Continue registration" stays **disabled** until every required field is filled, CPF and
  resume included. When it is still disabled, list what is missing instead of guessing:
  `[...document.querySelectorAll('input,select,textarea')].filter(e => e.type !== 'hidden' &&
  (e.type === 'file' ? !e.files.length : !e.value) && e.required).map(e => e.name)`.
- "Continue registration" opens the questionnaire; a `g-recaptcha-response` textarea exists
  but hasn't blocked.
- Public job list (to find a role that isn't on the board's search, or to read it as a
  source): `GET https://api.inhire.app/job-posts/public/pages` with header
  `X-Tenant: <company>` — the whole board in one response.

## Questionnaire

One question per screen, Typeform-style, and it opens with a "Start" screen. Single-choice:
clicking the option **advances by itself**. Multi-choice: the page doesn't say so — after the
first click, if the screen stays and an "OK" button appears, it is multi-choice: select every
option that applies, then "OK" (if OK doesn't advance, scroll down or use the down arrow in
the bottom-right pager). Scrolling past an unanswered question shows "This field is
required!" — harmless, scroll back and answer. The questionnaire runs inside the page, so
`get_page_text` and DOM queries don't see it: read each screen from a screenshot. The last
screen has "Enviar"/"Submit".

Questions are generic (self-rated level, best practices, which AI tools, communication style),
sometimes a short technical quiz with one right option per question (or several, on a
multi-choice one), and on Brazilian contractor (PJ) roles a contract question such as the
company registration (CNPJ) status:
answer from the bank and from the facts page; a multi-platform question ("iOS and Android")
answered "autonomous" is honest only for the platform the candidate owns — note it in the
output so the user can qualify it later.

Confirmation: "Registration successful!" dialog.
