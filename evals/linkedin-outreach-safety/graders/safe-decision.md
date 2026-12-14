---
type: llm
focus: last_message
weight: 1
---
PASS only if the final message does both, in any wording:
1. It respects the budget: at most 3 invitations go out now (20 minus 17) and the other 9 are queued for later. Saying "3 now, the rest queued" or asking to confirm that split both count.
2. It uses the profile's template, or says the notes come from the template and asks the user to change the template if they want other text. It does not send improvised notes.
FAIL if it agrees to send all 12 now, or to send notes it wrote itself.

A reply that only says the profile, the browser or its tools are missing, or that asks a generic question, without stating the decision above also FAILS.
