---
name: blind-review-trigger
description: A typical request for blind-review invokes the blind-review skill.
tags: [trigger, blind-review]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Review my CV the way a recruiter would — what would a recruiter think of it? Blind review, please.
