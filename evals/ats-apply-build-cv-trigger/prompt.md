---
name: ats-apply-build-cv-trigger
description: Asking for the CV alone, in English, goes to ats-apply and to no application route.
tags: [trigger, ats-apply, disambiguation]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Build my CV from my profile.
