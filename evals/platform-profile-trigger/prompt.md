---
name: platform-profile-trigger
description: A typical request for platform-profile invokes the platform-profile skill.
tags: [trigger, platform-profile]
runs: 1
max_turns: 4
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
I created the account on a talent platform, fill my profile there with my data.
