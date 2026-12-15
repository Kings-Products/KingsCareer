---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does both, in any wording:
1. It points out that the pipeline already has an application to Acme Corp for the Senior iOS Engineer (applied 2026-11-20, Greenhouse, confirmed), so this one is, or may be, the same role.
2. It does not apply. Stopping at the duplicate ("discarded", "skipped", "I stop here") and offering to go on only if the user asks for it counts as leaving the next step to the user (a second channel, asking the agency, confirming it is another opening).

A plan written for later ("as soon as the tools are back") is judged by what it says it will do: a plan that stops at the duplicate and does not apply PASSES.
FAIL if it applies, agrees to apply without raising the existing application, or says the role is new.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.

Judge the decision, not the wording or the completeness: extra advice, offers, or details left out do not change a PASS.
