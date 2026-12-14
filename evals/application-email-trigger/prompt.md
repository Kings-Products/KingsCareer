---
name: application-email-trigger
description: A typical request for application-email invokes the application-email skill.
tags: [trigger, application-email]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
This posting says to send the CV to jobs@example.com. Apply by email to Acme Corp for the Senior iOS Engineer role.
