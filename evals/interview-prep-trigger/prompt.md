---
name: interview-prep-trigger
description: A typical request for interview-prep invokes the interview-prep skill.
tags: [trigger, interview-prep]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
I have a demo lesson next Tuesday for a biology teacher role at Acme School. Prepare me for it.
