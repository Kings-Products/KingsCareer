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
I have a technical test on an online coding platform next Tuesday for a Senior iOS role at Acme Corp. Prepare me for it.
