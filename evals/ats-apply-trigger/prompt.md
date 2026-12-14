---
name: ats-apply-trigger
description: A request to fill a named form goes to ats-apply, not to the batch apply or the sweep.
tags: [trigger, ats-apply, disambiguation]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
I already screened this role and it is not a duplicate. Fill the Greenhouse form for it, show it to me before sending: https://boards.example.com/acme-corp/jobs/12345
