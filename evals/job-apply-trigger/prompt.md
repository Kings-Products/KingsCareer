---
name: job-apply-trigger
description: '"Apply to the sweep''s roles" goes to job-apply, not to the intake or the sweep.'
tags: [trigger, job-apply, disambiguation]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Apply to the sweep's roles, the ones that fit. Run the applications.
