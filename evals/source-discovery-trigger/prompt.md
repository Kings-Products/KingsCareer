---
name: source-discovery-trigger
description: A typical request for source-discovery invokes the source-discovery skill.
tags: [trigger, source-discovery]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Descobrir novas fontes: look at the companies my recruiters worked at.
