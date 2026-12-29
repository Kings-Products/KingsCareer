# Pipeline

<!-- One row per opportunity, application or contact. The pipeline-keeper agent is the only writer. -->
<!-- Newest first. The plugin reads this before acting on any posting ("did I already see it? apply?"). -->

## Opportunities

Every role found and kept as a record — from a sweep, a link someone shared, a posting checked — whether
or not an application followed. `job-sweep` dedupes against this table by link, so a role seen once
doesn't come back as new on every run; a role you apply to also gets an Applications row below.

| Found | Company | Role | Link | Source | Location / mode | Status | Note |
|---|---|---|---|---|---|---|---|

Status values: `open` · `applied` · `closed` · `skipped: <why>` (another specialty, country, level, red
flag…).

## Applications

| Date | Company | Role | Channel | Contact | External id | Status | Next step |
|---|---|---|---|---|---|---|---|

Status values: `sent` · `pending-user: <what>` · `confirmed` · `in-process` · `rejected` ·
`discarded: <why>` · `closed`.

Channel values: `greenhouse` · `lever` · `ashby` · `workday` · `email` · `dm` ·
`easy-apply` · `site` · `<other ATS>`.

## Outreach

Invitations and DMs. The `linkedin-outreach` skill counts the last 7 days here against the
weekly budget in the profile index.

| Date | Person | Company | Kind | Language | Status |
|---|---|---|---|---|---|

Kind values: `invite` · `dm` · `reply`. Status: `sent` · `queued: quota` · `queued: paused` (LinkedIn
paused for the day) · `accepted` · `replied`.

## Queue

What couldn't be done yet and why (quota, permission, account to create, test to take).

| Opened | Item | Blocked by | Owner |
|---|---|---|---|
