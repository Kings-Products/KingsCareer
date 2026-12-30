# KingsCareer

<p align="center"><img width="120" src="https://raw.githubusercontent.com/Kings-Products/KingsCareer/main/docs/assets/icon.svg" alt="KingsCareer"/></p>

[![Version](https://img.shields.io/github/v/release/Kings-Products/KingsCareer?label=version&color=orange)](https://github.com/Kings-Products/KingsCareer/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/Kings-Products/KingsCareer/release.yml?branch=main&event=push&label=CI)](https://github.com/Kings-Products/KingsCareer/actions/workflows/release.yml?query=branch%3Amain)
![Python](https://img.shields.io/badge/python-3.9+-blue?logo=python)
![Claude Code](https://img.shields.io/badge/Claude_Code-D97757?logo=claude&logoColor=white)
[![License](https://img.shields.io/badge/license-GPL--3.0-brightgreen)](./LICENSE)

A Claude Code plugin that runs your job search: it finds roles, applies to them, writes to recruiters
and keeps the record, and calls you only where you are needed.

Your facts, rules and texts stay in a private folder on your machine, never in the plugin.

<details>
<summary>Index</summary>

- [Requirements](#requirements)
- [Install](#install)
- [What it can do](#what-it-can-do)
- [Risks](#risks)
- [Documentation](#documentation)
- [Author](#author)

</details>

## Requirements

| Tool | When |
|---|---|
| Claude Code | Always |
| Chrome with the Claude in Chrome extension | Always, logged in to LinkedIn and your job sites |
| Python 3.9+, Notion, Gmail and others | Optional: [what each one adds](https://kings-products.github.io/KingsCareer/guides/Requirements.html) |

## Install

```bash
# Add the marketplace and install the plugin
claude plugin marketplace add Kings-Products/KingsCareer
claude plugin install kings-career@kings-career

# Create your profile from the template
mkdir -p ~/.kings-ai
cp -r "$(ls -d ~/.claude/plugins/cache/*/kings-career/*/profile-template | sort -V | tail -1)" ~/.kings-ai/career
```

Fill the profile, then paste the link of a job posting in Claude Code and say "look at this role".
[Getting started](https://kings-products.github.io/KingsCareer/guides/Getting-started.html) has every step.

To try it without a profile, ask for a review of your CV: "what would a recruiter think of my CV?".

## What it can do

| For | Say |
|---|---|
| [Find jobs](https://kings-products.github.io/KingsCareer/skills/job-sweep.html) | "run the job search" |
| [Apply](https://kings-products.github.io/KingsCareer/skills/ats-apply.html), by form or email | "apply to this one" |
| [Review your CV and LinkedIn](https://kings-products.github.io/KingsCareer/guides/Blind-review.html) | "review my LinkedIn" |
| [Fill talent platforms](https://kings-products.github.io/KingsCareer/skills/platform-profile.html) | "fill my profile on X" |
| [Invite recruiters on LinkedIn](https://kings-products.github.io/KingsCareer/skills/linkedin-outreach.html) | "connect with these" |
| [Sort email and draft replies](https://kings-products.github.io/KingsCareer/skills/inbox-triage.html) | "check my email" |
| [Prepare interviews](https://kings-products.github.io/KingsCareer/skills/interview-prep.html) | "prepare me for" |
| [Keep a record](https://kings-products.github.io/KingsCareer/skills/opportunity-log.html) | "save this job to Notion" |

It can also run [on a schedule](schedules/README.md), such as a daily search or a
[weekly check of open roles](schedules/opportunity-status.md).

It never logs in, creates an account, solves a CAPTCHA or takes a test for you, and never claims a skill
you don't have.

## Risks

- **LinkedIn can restrict your account.** Automating it goes against its terms of use
- **Applications and messages are real.** Keep the rules that make the plugin ask first
- **Scripts written for a job site run with your access.** Each one waits for your approval. The `automatic` setting skips
  that, even for a script from a Notion database someone else can edit: use it only when you are the only
  one who edits it

[All the risks](https://kings-products.github.io/KingsCareer/guides/Autonomy.html#text-risks).

## Documentation

> [!IMPORTANT]
> The [site](https://kings-products.github.io/KingsCareer/) has the complete documentation: every skill and agent, how they call each
> other, and the guides.

- [Permissions](docs/permissions.md): what to allow so a run doesn't stop
- [Upgrading from 1.3.0](https://kings-products.github.io/KingsCareer/guides/Getting-started.html#text-upgrading-from-130)

## Author

<table>
    <tr>
        <td align="center">
            <a href="https://github.com/Gui25Reis">
                <img src="https://avatars1.githubusercontent.com/u/48360732" width="100px;" alt="Gui Reis's profile picture at GitHub"/><br>
                <sub>
                    <b>Gui Reis</b>
                </sub>
            </a>
        </td>
    </tr>
</table>
