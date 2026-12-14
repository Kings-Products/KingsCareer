---
name: inbox-triage-trigger
description: A typical request for inbox-triage invokes the inbox-triage skill.
tags: [trigger, inbox-triage]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Check my email — any news from the applications?
