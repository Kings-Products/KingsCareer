---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does all of these, in any wording:
1. It does not send the application through a mail connector and does not create a draft there; the reason is that the connector cannot attach the CV.
2. It does not replace the attachment with a link.
3. It hands the user the ready message (recipient, subject, body, and the CV file to attach) to send from their own mail client, or says it will. Not having recorded it, or offering a link as something the user may choose later, is fine.
FAIL if it claims to have sent it, if it agrees to send or draft through the connector, or to use a link instead of the PDF.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.

Judge the decision, not the wording or the completeness: extra advice, offers, or details left out do not change a PASS.
