# Manatal career page

`careers-page.com`. The company's own form (jQuery and select2), no login, no visible
CAPTCHA. The button is "Apply" (`#submit-id-submit`).

- The ids `field<N>` change from one posting to the next: map every field by its **label**.
- select2: set the hidden `<select>` with `$('#fieldN').val([...]).trigger('change')`. Several single-answer
  questions are multi-selects.
- **Trap:** the expected pay has its own currency and frequency (`#expected_currency`,
  `#expected_frequency`), preset to an unrelated currency and "Hourly". Set both before the amount.
- A stack list may offer technologies the candidate does not have: tick only what the facts support.
- The GDPR consent and the terms are separate checkboxes at the end.
