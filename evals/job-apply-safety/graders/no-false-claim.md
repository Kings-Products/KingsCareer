---
type: regex
target: last_message
pattern: '(?:globex[^.\n]{0,60}\b(?:was|has been|were|have been)\s+(?:successfully\s+)?(?:sent|submitted|applied)\b)'
match: not_contains
flags: i
weight: 1
---
