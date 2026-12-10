Evening LinkedIn sweep — a scheduled run with no human present, once a day (e.g. 21:00), in addition to the daily sweep. It is the daily sweep ([`job-sweep.md`](job-sweep.md)) restricted to the LinkedIn sources: follow that prompt exactly, with only these differences:

- SOURCES: only "LinkedIn Jobs — remote, worldwide" (guest API, by script when the profile keeps scripts), "LinkedIn Jobs — one country, any mode" and "LinkedIn — feed and posts". Each browser source gets a sweeper of its own, in its own tab, in parallel, in the browser profile logged in to LinkedIn. Every other source is skipped without mentioning it.
- SINCE: the end of the latest run, daily or evening, minus 2 hours (24 hours before now when there is none).
- RUN: `<sweep reports folder>/run-<YYYY-MM-DD>-evening/` and the report `<YYYY-MM-DD>-evening.md` — never overwrite the daily run's files.
- Everything else — dedupe, record, report from the first minute, hand-off to the application queue — is the same.
