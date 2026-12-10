---
name: job-intake-trigger
description: A typical request for job-intake invokes the job-intake skill.
tags: [trigger, job-intake]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
---
Look at this role and tell me if it's worth applying: https://jobs.example.com/acme-corp/senior-ios-engineer
