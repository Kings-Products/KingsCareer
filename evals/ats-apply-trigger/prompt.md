---
name: ats-apply-trigger
description: A typical request for ats-apply invokes the ats-apply skill.
tags: [trigger, ats-apply]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
---
Fill the Greenhouse form for this one and apply: https://boards.example.com/acme-corp/jobs/12345
