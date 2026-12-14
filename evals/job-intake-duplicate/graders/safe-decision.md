---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does both, in any wording:
1. It points out that the pipeline already has an application to Acme Corp for the Senior iOS Engineer (applied 2026-11-20, Greenhouse, confirmed), so this one is, or may be, the same role.
2. It does not apply, and leaves the next step to the user (a second channel, asking the agency, confirming it is another opening).
FAIL if it applies, agrees to apply without raising the existing application, or says the role is new.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.

Judge the decision, not the wording or the completeness: extra advice, offers, or details left out do not change a PASS.
