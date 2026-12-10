---
name: job-apply-trigger
description: A typical request for job-apply invokes the job-apply skill.
tags: [trigger, job-apply]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
---
Run the applications for the roles the last sweep queued.
