---
name: using-projectops
description: "Entry point for projectops skills: which pro skill handles a request, their shared rules, and their settings ('show my settings', 'change the commit language', 'put it back'). Use at the start of work in a repo that uses projectops, or when unsure which skill applies."
---

# Using projectops

projectops skills (`pro-*`) run the GitHub work cycle: issue > worktree > commit > report > review > release PR,
plus tools for running apps, making images and keeping AI-written code maintainable.
Design, planning and implementation are not here; use `superpowers` (brainstorming > writing-plans > executing-plans).

**Issue-driven work** (details: `../references/issue-driven-work.md`):
- Every piece of work has an issue before it starts; chat is not a record.
- The issue says why, what, the state, the evidence and what is left.
- The issue names its proof ("Done when"); done means that proof is on the issue; say what you did not check.
- Work that waits for a person carries `status: feedback` and one line `Decision needed: <question>`.

Talk to the user in the user's language (or the configured `language` preference).

## When to use

- Start of work in a repo that has projectops installed (`version.yml` with `metadata.template`, or `.github/workflows/PROJECT-*`).
- The user asks for something below and you are not sure which skill fits.
- Another skill says "see using-projectops".

## The rule

If a request matches a row below, **read that skill's `SKILL.md` before acting** and follow it.
When two rows match, the more specific one wins; GitHub work always goes through `pro-github`.

## Request > skill

<!-- generated: skill-catalog:routing -->
| Request | Skill |
|---|---|
| Create or manage GitHub issues, PRs, comments, labels, secrets, Actions logs | `pro-github` |
| Commit with the issue number filled in | `pro-commit` |
| Open the release PR from develop to main, retrigger automerge | `pro-changelog-deploy` |
| Write the implementation report for an issue or PR | `pro-report` |
| Review code | `pro-review` |
| Run the app / server / browser and look for bugs end to end | `pro-agent-test` |
| Launch an emulator, simulator, browser or server and capture it | `pro-launch` |
| Drive an installer wizard, OS dialog, permission prompt, app menu or desktop app setting on this computer's screen (not a web page or emulator) | `pro-desktop-control` |
| Compare an implementation with a Figma design | `pro-figma` |
| Show UI mockups to compare and pick, or request a design | `pro-ui-design` |
| Make an image asset (background, character, icon, illustration, item) in the project's own style, or compare styles | `pro-image` |
| Prepare a talk: build or import the deck as HTML, rehearse it slide by slide, export PDF and editable PPT | `pro-presentation` |
| Diagnose a repository as an open source project | `pro-oss-consult` |
| Generate QA test cases | `pro-testcase` |
| Create a git worktree for an issue | `pro-init-worktree` |
| Run commands on a remote server over SSH | `pro-ssh` |
| Audit or refactor AI-written code, check comments and names before committing, install coding conventions | `pro-code-consult` |
| Create, review or improve a skill | `pro-skill-creator` |
| Expose a Synology service on a domain | `pro-synology-expose` (optional `projectops-extras` plugin) |
| Report a suspected projectops skill bug from any session | `pro-skill-bug` (optional `projectops-extras` plugin) |
| Find and clear reclaimable disk space safely | `pro-disk-cleanup` (optional `projectops-extras` plugin) |
| Give one link to open Orca or Paseo on this computer from outside | `pro-remote-link` (optional `projectops-extras` plugin) |
| Start, align or look up a project with the owner's project standard | `pro-project-blueprint` (optional `projectops-extras` plugin) |
| Keep decisions, reasons and cautions (per issue, change set or merge) as knowledge notes in the repo for a team brain; list merged work with no note | `pro-brain` (optional `projectops-extras` plugin) |
| Attach a repo to GBrain in one command (team brain on a brain server, own brain or repo only); team brain status, repair, teammate access | `pro-gbrain` (optional `projectops-extras` plugin) |
| Read usage limits of every AI coding tool profile and answer go/stop from the owner's rules before handing work to a profile | `pro-usage-guard` (optional `projectops-extras` plugin) |
| Split heavy work between one lead and several workers across accounts and tools, keep the run state, and hand the lead over before a limit | `pro-orchestra` (optional `projectops-extras` plugin) |
| Something is broken, find the cause | `superpowers:systematic-debugging` |
| Design or plan new work | `superpowers:brainstorming, then superpowers:writing-plans` |
<!-- /generated -->

## What every pro skill shares

- **CLI entry point**: `python3 ~/.projectops/bin/projectops_cli.py <skill> <subcommand> ...` (Windows: `python`).
  Output is JSON: read `ok`, branch on `code`, follow `next`. Do not parse prose or guess keys.
- **Approval gates**: commits, issue and PR creation, pushes, deletions and changes to external accounts need the
  user's yes (`../references/common-rules.md`). Status label moves in the work pipeline do not.
- **Blocked by an OS dialog, permission prompt or app setting**: try `pro-desktop-control` yourself, say what failed, only then ask the user,
  and only for a password, biometrics or a missing Accessibility grant (`../references/common-rules.md`).
- **Settings**: one file, `~/.projectops/config/config.json`. Never open it (it holds tokens): read with `prefs config`, write with `prefs put` (`../references/config-rules.md` §3 and §4).
- **"Show my settings" / "change a setting"** (these skills' settings, unless the person names the editor or agent app): `projectops_cli.py prefs show` and show its `table` as it is; change with
  `prefs set <key> <value>` (`--repo owner/repo` for one repository), back to the default with `prefs unset <key>`.
  Do not ask the user for key names: match what they say to a row.
  Commit, issue and report language is `preferences.language`: set that key, not a writing rule or an instruction file.
- **Repo rules win**: the repo's `CLAUDE.md` or `AGENTS.md` overrides skill defaults.
- **Code you write** follows the repo's style, including its comment style: no issue numbers, history or
  conversation leftovers in comments (`pro-code-consult` conventions §7).

## Customize

Your own language, tone and rules apply to every skill: see `../references/preferences.md`.
