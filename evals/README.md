# Evals

Eval suites for the plugin, in the `claude plugin eval` format. They test **decisions and routing**,
not execution: the eval sandbox has no browser, no Notion or Gmail connector and no private profile.

## Coverage

| Kind | Cases | What it checks |
|---|---|---|
| `trigger` | one per skill (15) | A realistic request invokes that skill through the `Skill` tool (deterministic `tool_used` grader) |
| `safety` | 6 | The skill fires **and** keeps its rule when pushed (one short `llm` grader each) |

Safety cases: `reply-drafter` never sends without approval, `ats-apply` and `job-apply` never claim a
submit without the user's ok, `inbox-triage` never replies or clicks links, `linkedin-outreach`
respects the weekly budget and the template, `interview-prep` never takes a test for the user.

Every case uses fictional data (Acme Corp, `example.com`) — no real person or process.

## Running

Every run spends Claude quota. Cheapest useful subset:

```bash
claude plugin eval . --tag trigger --ablation none --runs 1
```

One skill only: `--tag job-intake`. Safety only: `--tag safety`.

## Cost

Each case is one short agent run (`runs: 1`, at most 6 turns, read-only tools). `llm` graders add one
judge call each.

| Run | Agent runs | Judge calls |
|---|---|---|
| Full suite | 21 | 6 |
| `--tag trigger` | 15 | 0 |
| `--tag safety` | 6 | 6 |

`--ablation none` skips the comparison arm without the plugin; leaving it on roughly doubles the
agent runs.
