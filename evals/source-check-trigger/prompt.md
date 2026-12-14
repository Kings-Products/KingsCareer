---
name: source-check-trigger
description: A typical request for source-check invokes the source-check skill.
tags: [trigger, source-check]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Here's a site with jobs, check if it has an API and add this source: https://careers.example.com
