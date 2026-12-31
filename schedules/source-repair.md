Script repair run — a scheduled run with no human present, after a job sweep.

1. Invoke the `kings-career:source-check` skill and follow its "Repair the scripts" section (§4c), with the Scripted sources, Script health and Repair queue named in the career profile's index (`CAREER_PROFILE`, default `~/.kings-ai/career/README.md`). An empty queue → say so and finish. Open the queue with `open repair --scheduled`; the run ends when `close repair` says `"closed": true`.
2. Don't use the user's browser: diagnose with `curl` and, when it is installed, headless Playwright. What only the user's browser could settle counts as "not settled" and waits for the next attempt.
3. Unless the rules set script approval to `automatic` (then `check`, store and `approve` each one that passes, and list them): never approve a script and never run `check`: store each new script and leave it pending approval (the skill's §4b), and list those scripts for the user. Never solve a CAPTCHA or a challenge, log in, accept terms or install anything.
4. End with the summary line and one line per source: what had changed, what was done, and what needs the user.

Progress (the skill's §4c): `stage <n>` on each phase and `watch <run folder>` in the background; `start` and `finish` only when `KINGS_JOB_REF` is unset.
