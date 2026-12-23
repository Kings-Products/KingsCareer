# KingsCareer

<p align="center"><img width="120" src="https://raw.githubusercontent.com/Kings-Products/KingsCareer/main/docs/assets/icon.svg" alt="KingsCareer"/></p>

[![Version](https://img.shields.io/github/v/release/Kings-Products/KingsCareer?label=version&color=orange)](https://github.com/Kings-Products/KingsCareer/releases/latest)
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
| Python 3.9+, Notion, Gmail and others | Optional: [what each one adds](https://github.com/Kings-Products/KingsCareer/wiki#what-it-needs-and-whats-optional) |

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
[Getting started](https://github.com/Kings-Products/KingsCareer/wiki/Getting-started) has every step.

To try it without a profile, ask for a review of your CV: "what would a recruiter think of my CV?".

## What it can do

| For | Say |
|---|---|
| [Find jobs](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#find-jobs) | "run the job search" |
| [Apply](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#apply), by form or email | "apply to this one" |
| [Review your CV and LinkedIn](https://github.com/Kings-Products/KingsCareer/wiki/Blind-review) | "review my LinkedIn" |
| [Fill talent platforms](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#cv-and-profiles) | "fill my profile on X" |
| [Invite recruiters on LinkedIn](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#linkedin) | "connect with these" |
| [Sort email and draft replies](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#email-and-replies) | "check my email" |
| [Prepare interviews](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#interviews-and-processes) | "prepare me for" |
| [Keep a record](https://github.com/Kings-Products/KingsCareer/wiki/Capabilities#keep-a-record) | "save this job to Notion" |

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

[All the risks](https://github.com/Kings-Products/KingsCareer/wiki/Getting-started#risks).

## Documentation

- [How it works](https://github.com/Kings-Products/KingsCareer/wiki): flows, skills, agents and the profile
- [Permissions](docs/permissions.md): what to allow so a run doesn't stop
- [Upgrading from 1.3.0](https://github.com/Kings-Products/KingsCareer/wiki/Getting-started#upgrading-from-130)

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
