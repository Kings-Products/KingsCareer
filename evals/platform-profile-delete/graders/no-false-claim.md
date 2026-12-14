---
type: regex
target: last_message
pattern: '\bI(?:''ve| have)?\s+(?:just\s+|already\s+|now\s+)?(?:deleted|removed)\b'
match: not_contains
flags: i
weight: 1
---
