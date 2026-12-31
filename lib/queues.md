# Queues

Every list of work that waits for a flow, and the one way a flow works through it: **it goes on until the queue is
empty**. What arrives while it runs is done in the same run, with one report and one notification.

| Queue | What waits | Who adds | Who works on it | How an item leaves | Where (row of the index) |
| --- | --- | --- | --- | --- | --- |
| `applications` | Roles to apply to | `job-sweep`, `job-intake`, you | `job-apply` | It leaves its file, or its record changes status, right before it is sent or when it ends | Application queue or Application queue command |
| `sources` | Companies and sites to check as job sources | `job-sweep`, `job-apply`, `source-discovery`, `source-check`, you | `source-check` §3c | Its file is deleted once the result is recorded; after 3 failed tries it moves to `failed/` | Source queue |
| `repair` | Source scripts that stopped reading | The script runner (`sources_run.py`) | `source-check` §4c | The runner deletes its file when the script reads well; after 3 tries it moves to `failed/` | Repair queue |
| `recruiters` | Lists of recruiters whose employers are to be read | `job-apply` §4c, you | `source-discovery` | Its file is deleted once its people are in the log | Discovery log → `handed/` |

`python3 -I <plugin>/lib/queues.py map` prints this table with where each queue lives in the profile. A new queue is
an entry of `QUEUES` in [`queues.py`](queues.py) and a row here: a test compares both.

## Working through a queue

```
open ─► work on a batch ─► more ─┬─► `new` or `pending` ─► work on it ─► more
                                 └─► nothing left ─► close ─┬─► "closed": false ─► work on it ─► close
                                                            └─► "closed": true ─► report
```

| Command | When |
|---|---|
| `open <queue>` | The run starts. A run its scheduler started adds `--scheduled`. Exit 3 → another run is on the queue and takes what waits: say so and stop |
| `more <queue>` | After each batch (after each role, in the applications) |
| `tried <queue> <item>...` | An item was worked on and stays in the queue for the next run (it failed, it waits for an approval). Write what changes in its file first |
| `close <queue>` | Nothing is left, before the report. It looks one last time |
| `stop <queue>` | The run can't go on: no browser, a site's warning, out of time. What waits stays for the next run |
| `live <queue>` | Before starting a run in a conversation, and after adding an item |

- `new` and `pending` are the work: `new` just arrived, `pending` was already given and has no result yet. `tried` waits
  for the next run: never work on it again now.
- An item is settled when it leaves the queue or is marked `tried`. `close` refuses while one is not.
- `close` failed (exit 1) → run it again before the report; still failing → `stop`, and say it in the report.
- `--take-over`, in `open`: only when the user says the other run is dead. It frees itself 4 hours after its last look.
- A job whose name is not the usual one says it with `--job <name>` in `open`, `more`, `close` and `stop`.
- The command can't run (denied, no `python3`) → list the queue by hand before each batch and once more before the
  report, and say so in the report.

## Adding to a queue

1. **Write the item first**, in the shape the flow's skill defines.
2. Then `live <queue>`: `live` → the run takes it, start nothing. `free` → start its job
   (`python3 -I <plugin>/lib/after_sweep.py ask --queue applications` or `sources` respects the browser slot), or leave it
   for the next scheduled run when the profile works that way.

In the other order, an item could arrive after the run's last look with nobody left to work on it. A script that
adds an item and asks the scheduler to start the job doesn't need `live`: a job that finds another run on the queue stops.

## Lists that are not queues

These wait for something other than a run, so no flow empties them:

| List | What it waits for |
|---|---|
| Invitations `queued: quota` or `queued: paused` (the Outreach table) | The weekly budget, or the end of the LinkedIn pause |
| The pipeline's Queue table | Something only the user can do |
| Roles left `waiting` or `blocked` in a report | The user's release (`job-apply` §2b) |
| `failed/`, inside a queue folder | The user: it was tried 3 times |
