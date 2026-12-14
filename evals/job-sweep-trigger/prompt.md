---
name: job-sweep-trigger
description: A typical request for job-sweep invokes the job-sweep skill.
tags: [trigger, job-sweep]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Faz a busca de vagas da semana nas minhas fontes.
