# Dice

`dice.com/job-detail/…`. An account is required.

- **Not signed in:** "Apply Now" redirects to `/dashboard/login` (e-mail or Google). The agent never logs
  in: the role ends `blocked: login`.
- **Signed in:** the button reads "Easy Apply" and opens a four-step wizard at `/job-applications/<id>/wizard`:
  the CV and the cover letter (two `input[type=file]`), Work Authorization, the posting's questions, a
  review step.
- City: the autocomplete finds only US cities; free text followed by Tab is accepted.
- The questions' radio buttons respond to a click by coordinate.
- Success: `/wizard/success`.
