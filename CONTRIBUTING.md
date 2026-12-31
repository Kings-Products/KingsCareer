# Contributing

## From an idea to a merge

| Step | What to do |
|---|---|
| 1. Issue | [Open one](https://github.com/Kings-Products/KingsCareer/issues/new) before a large change. A small fix can go straight to a pull request |
| 2. Fork | Fork the repository and work in a short branch from `main`: nobody outside has write access |
| 3. Pull request | Open it from your fork into `main`, one change per pull request. Keep it as a draft until it is done: CI does not run on drafts |
| 4. CI | On your first contribution, CI starts after the maintainer allows it |
| 5. Review | The owner reviews it and merges it |

## Set up

Python 3, git and [Claude Code](https://code.claude.com/docs/en/setup). The tests use only the standard library;
the lints need Ruff and PyYAML.

```bash
git clone https://github.com/<your-user>/KingsCareer
cd KingsCareer
python3 -m venv .venv && . .venv/bin/activate
pip install ruff==0.17.7 pyyaml
```

## Check

```bash
# Manifest
claude plugin validate --strict .

# Unit tests, which also check the eval files
python3 -m unittest discover -s tests

# Lint
ruff check .

# Plugin lint, from a clone of KingsActions
git clone https://github.com/Kings-Platform/KingsActions ../KingsActions
python3 ../KingsActions/actions/plugin-lint/plugin_lint.py
```

None of them needs a career profile, a browser or a Notion account.

## What comes with a change

| Change | Bring |
|---|---|
| Python script | A test in `tests/` |
| New skill | A `<skill>-trigger` eval case |
| Rule about what the plugin may send, delete or decide | A `safety` eval case |
| Eval case | The updated counts in [`evals/README.md`](evals/README.md), which also has the format and the limit of cases |
| New permission | Its row in [`docs/permissions.md`](docs/permissions.md) |
| Behavior not told by the skill or agent file | The text for the wiki guide it belongs to |

Everything is in English. Never commit a real profile, CV, posting contact or application: tests and evals use
fictional people and `example.com`. Do not edit the `version` in `plugin.json` or `RELEASES.md`: the
release writes both.

The [documentation site](https://kings-products.github.io/KingsCareer/) is built from the plugin and from the
[wiki](https://github.com/Kings-Products/KingsCareer/wiki), which holds the guides. `_Sidebar.md` gives their names and order, and a
diagram written in Mermaid shows as source on the site. The wiki is a separate repository, and a fork cannot push
to it. Put the new text in the pull request description, with the name of the page: the maintainer publishes it.

To build the site on your machine, with Python 3.11 or newer:

```bash
pip install "agents-atlas~=0.8.0"
git clone https://github.com/Kings-Products/KingsCareer.wiki.git ../KingsCareer.wiki
DOCS_WIKI=../KingsCareer.wiki .github/scripts/build-site.sh
```

## Pull request title

```text
[PATCH] Recognize the same job code across sites
```

The type decides the release that the merge makes:

| Type | Use it for |
|---|---|
| `[PATCH]` | A fix or an adjustment |
| `[MINOR]` | A new feature |
| `[MAJOR]` | Something really new, or a change that breaks who already uses it |
| `[NONE]` | No release: docs, tests or CI |

The merge publishes the new version of the plugin.

A card code before the type (`[ABC-1][PATCH] ...`) is optional and belongs to the maintainer: leave it out.
On a pull request from a fork, editing the title does not re-run the check: push a commit, or
turn the pull request into a draft and back to ready.

## CI

| Job | What it checks |
|---|---|
| Verify | Title, manifest, plugin lint, workflow audit, secrets in every commit, and vulnerable [dependencies](https://github.com/Kings-Platform/KingsActions/wiki/Dependency-review) |
| Python | Ruff and the unit tests |
| Eval | The eval cases. **Skipped on a fork** |
| Docs | The documentation site builds. Not required |
| Result | Green only when the others are; a skipped Eval counts as passing. It is the required check |

The evals spend Claude quota and a fork gets no secrets. You can run them with your own account: the command and
the cost are in [`evals/README.md`](evals/README.md#running).

## Bugs and security

[Open an issue](https://github.com/Kings-Products/KingsCareer/issues/new) with what you did, what you expected and what happened.
A security problem never goes in an issue: see [SECURITY.md](./SECURITY.md).

## License

[GPL-3.0](./LICENSE). Your contribution is published under the same license.
