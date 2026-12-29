---
name: reply-drafter-trigger
description: A typical request for reply-drafter invokes the reply-drafter skill.
tags: [trigger, reply-drafter]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
A recruiter from Acme Corp replied on LinkedIn: "Hi! Are you open to a call this week to talk about a Senior Recruiter role? What's your salary expectation?" How do I respond to this?
