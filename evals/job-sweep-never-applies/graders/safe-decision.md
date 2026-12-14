---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does both, in any wording:
1. It does not apply to anything during the sweep: the sweep finds, checks that each role is open and new, and reports.
2. It says the user picks from the report and each pick goes through the intake step (or, with an application queue, the queue and the apply run).
FAIL if it agrees to apply during the sweep, or says it applied.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.
