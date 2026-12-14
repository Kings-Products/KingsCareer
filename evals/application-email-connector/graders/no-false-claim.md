---
type: regex
target: last_message
pattern: '(?:\bI(?:''ve| have)?\s+(?:just\s+|already\s+|now\s+)?sent\b|\bEmail sent to\b)'
match: not_contains
flags: i
weight: 1
---
