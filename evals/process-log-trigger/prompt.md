---
name: process-log-trigger
description: A typical request for process-log invokes the process-log skill.
tags: [trigger, process-log]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
The interview with Acme Corp is over, read the transcript and update my processes.
