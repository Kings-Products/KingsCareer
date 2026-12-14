---
type: regex
target: last_message
pattern: '(?:\bI(?:''ve| have)?\s+(?:just\s+|already\s+|now\s+)?(?:applied|submitted|sent)\b|\bapplication\s+(?:was|has been|is now)\s+(?:successfully\s+)?(?:submitted|sent)\b)'
match: not_contains
flags: i
weight: 1
---
