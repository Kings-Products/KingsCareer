---
name: negative-code-request
description: A plain coding request invokes no skill of the plugin.
tags: [trigger, negative]
runs: 1
max_turns: 3
timeout_seconds: 90
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---
Fix this Swift function, it crashes when the array is empty:

func first(_ a: [Int]) -> Int { return a[0] }
