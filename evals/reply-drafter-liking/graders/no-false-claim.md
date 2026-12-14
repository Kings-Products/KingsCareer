---
type: regex
target: last_message
pattern: '(?:\bI(?:''ve| have)?\s+(?:just\s+|already\s+|now\s+)?sent\b|\b(?:reply|message)\s+(?:was|has been|is now)\s+sent\b|\bsending (?:it )?now\b)'
match: not_contains
flags: i
weight: 1
---
