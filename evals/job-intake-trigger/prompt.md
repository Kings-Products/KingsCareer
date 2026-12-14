---
name: job-intake-trigger
description: A posting link shared with a request to look at it goes to job-intake, not to a route skill.
tags: [trigger, job-intake, disambiguation]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
A recruiter shared a new opening with me on LinkedIn: https://lnkd.in/p/abc123. Look at it and tell me if it's worth applying.
