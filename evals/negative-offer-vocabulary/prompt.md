---
name: negative-offer-vocabulary
description: A general question that uses job vocabulary invokes no skill.
tags: [trigger, negative]
runs: 1
max_turns: 3
timeout_seconds: 90
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
In a job offer, what does OTE mean and how does a four-year vesting schedule with a one-year cliff work? Just explain, I'm not applying anywhere.
