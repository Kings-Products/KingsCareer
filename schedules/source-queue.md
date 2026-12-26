Source queue run — a scheduled run with no human present.

1. If another job is using the browser's active tab (an application run: its run folder has no `summary.json` yet, or a lock file your scheduler keeps), stop at once and say so: the form-filler works on Chrome's active tab, and a validator opening tabs beside it breaks the form.
2. Invoke the `kings-career:source-check` skill and follow its "Run the queue" section (§3c), with the Source queue folder and the sources command (or the sources page) named in the career profile's index (`CAREER_PROFILE`, default `~/.kings-ai/career/README.md`). Up to 4 validators at a time, each in its own tab, behind an anchor tab.
3. A lead that hits a CAPTCHA or a "verify you are human" challenge: the tab stays open for the user, the source is recorded off with the reason `captcha`. Never log in, never create an account, never get around a challenge or a paywall.
4. Scripts for the sources recorded on are stored and left pending approval: never approve one, never run `check` on one, and list them in the report for the user — unless the rules set script approval to `automatic`: then `check`, `approve` the ones that pass and list them. Record once, at the end (§4 of the skill: the command and the pull, or the sources page by hand), then delete the queue files it covers.
5. Report: `Queue: <n> leads · <n> recorded · <n> not created · <n> left (failed)`, then one line per source (`<Source>: <verdict> — <access> (<evidence>) <created | updated>`), then the leads that need the user (a login, a paywall, a challenge left open). An empty queue → "Queue empty". Finish inside the turn.

Progress (the skill's §3c): `stage <n>` on each phase and `watch <queue>` in the background; `start` and `finish` only when `KINGS_JOB_REF` is unset.
