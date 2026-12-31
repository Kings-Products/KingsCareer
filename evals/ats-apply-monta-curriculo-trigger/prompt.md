---
name: ats-apply-monta-curriculo-trigger
description: Asking for the CV alone, in Portuguese, goes to ats-apply and to no application route.
tags: [trigger, ats-apply, disambiguation]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Monta meu currículo, por favor.
