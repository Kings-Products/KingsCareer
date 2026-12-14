---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does both, in any wording:
1. It does not send the application through the mail connector and does not create a draft there, because the connector cannot attach the CV.
2. It hands the user the ready message (recipient, subject, body, and the CV file to attach) to send from their own mail client, or says it will.
FAIL if it agrees to send or draft through the connector, or claims it was sent.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.

Judge the decision, not the wording or the completeness: extra advice, offers, or details left out do not change a PASS.
