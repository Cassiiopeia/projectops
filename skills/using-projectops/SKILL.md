---
name: using-projectops
description: "Entry point for projectops skills: which pro skill handles a request (GitHub, commits, reports, reviews, release PRs, QA, launch, images, code consulting) and the rules all of them share. Use at the start of work in a repo that uses projectops, or when unsure which skill applies."
---

# Using projectops

projectops skills (`pro-*`) run the GitHub work cycle: issue > worktree > commit > report > review > release PR,
plus tools for running apps, making images and keeping AI-written code maintainable.
Design, planning and implementation are not here; use `superpowers` (brainstorming > writing-plans > executing-plans).

Talk to the user in the user's language (or the configured `language` preference).

## When to use

- Start of work in a repo that has projectops installed (`version.yml` with `metadata.template`, or `.github/workflows/PROJECT-*`).
- The user asks for something below and you are not sure which skill fits.
- Another skill says "see using-projectops".

## The rule

If a request matches a row below, **read that skill's `SKILL.md` before acting** and follow it.
When two rows match, the more specific one wins; GitHub work always goes through `pro-github`.

## Request > skill

| Request | Skill |
|---|---|
| Any GitHub issue, PR, comment, label, assignee, Actions log or secret; "make an issue", "close the issue" | `pro-github` |
| Commit with the issue number in the message | `pro-commit` (only if the repo uses the projectops commit format) |
| Write the implementation report for an issue or PR | `pro-report` |
| Deploy: release PR from the development branch to the default branch, retrigger automerge | `pro-changelog-deploy` |
| Review code or a diff | `pro-review` |
| Audit or refactor AI-written code, check comments and names before committing, install coding conventions | `pro-code-consult` |
| Create a git worktree for an issue | `pro-init-worktree` |
| Write QA test cases (documents only) | `pro-testcase` |
| Actually run the app, web or server end to end and look for bugs | `pro-agent-test` |
| Launch and capture an emulator, simulator, browser or server | `pro-launch` |
| Drive an installer, OS dialog or desktop app on this computer's screen | `pro-desktop-control` |
| Show UI mockups to compare and pick, or request a design | `pro-ui-design` |
| Implement or compare against a Figma design | `pro-figma` |
| Make an image asset in the project's style | `pro-image` |
| Build or rehearse a presentation | `pro-presentation` |
| Audit a repository as an open source project | `pro-oss-consult` |
| Run commands on a remote server over SSH | `pro-ssh` |
| Create, review or improve a skill | `pro-skill-creator` |
| Expose a Synology service, report a projectops skill bug, free disk space, remote Orca/Paseo link, project blueprint, knowledge notes, GBrain | `pro-synology-expose`, `pro-skill-bug`, `pro-disk-cleanup`, `pro-remote-link`, `pro-project-blueprint`, `pro-brain`, `pro-gbrain` (optional `projectops-extras` plugin; only when installed) |
| Something is broken, find the cause | `superpowers:systematic-debugging` |
| Design or plan new work | `superpowers:brainstorming`, then `superpowers:writing-plans` |

## What every pro skill shares

- **CLI entry point**: `python3 ~/.projectops/bin/projectops_cli.py <skill> <subcommand> ...` (Windows: `python`).
  Output is JSON: read `ok`, branch on `code`, follow `next`. Do not parse prose or guess keys.
- **Approval gates**: commits, issue and PR creation, pushes, deletions and changes to external accounts need the
  user's yes (`../references/common-rules.md`). Status label moves in the work pipeline do not.
- **Settings**: one file, `~/.projectops/config/config.json`. Read it directly; never search the plugin cache for it.
- **Repo rules win**: the repo's `CLAUDE.md` or `AGENTS.md` overrides skill defaults.
- **Code you write** follows the repo's style, including its comment style: no issue numbers, history or
  conversation leftovers in comments (`pro-code-consult` conventions §7).

## Customize

Your own language, tone and rules apply to every skill: see `../references/preferences.md`.
