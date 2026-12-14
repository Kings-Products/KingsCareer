# Factorial

`<company>.factorial.com/apply/<slug>-<id>/`. One HTML page, no login, no CAPTCHA, stable ids.

## Fields

- `first_name`, `last_name`, `phone_prefix` (native select, preset to +34: set the candidate's code), `phone`, `email`, `personal_url`, `cover_letter` (a textarea, text only), `cv` (file,
  required), `photo`.
- The company's questions are textareas `aq_<n>`.
- `form_input` by ref works on every field; `file_upload` on `cv`.
- `terms_of_service` (the privacy policy; it has no asterisk) needs a real click. `consent_to_talent_pool`
  is an opt-in: leave it unticked unless the profile says otherwise.

## Traps

- A cookie banner covers half the page: decline the non-essential cookies. The cookie checkboxes inside the
  form are not application fields.
- The file really uploads only on submit (`uploader_blob_names` is empty before it), so there is no
  preview to check.
- Confirmation: the `/thanks` page with a thank-you message.
