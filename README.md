<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-hero-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-hero.webp" alt="projectops: from issue to release, just write the code" width="100%">
</picture>

**One install: issue → branch → release PR → deploy, with agent skills that drive each step.**

**Everything is handled through issues, and the issue keeps the evidence.**

For solo developers and small teams who ship apps or services from GitHub and would rather not wire versioning, release notes and CI/CD by hand.

[한국어](docs/i18n/README.ko.md) | **English** | [简体中文](docs/i18n/README.zh-CN.md) | [日本語](docs/i18n/README.ja.md)

[![npm](https://img.shields.io/npm/v/projectops?label=npm)](https://www.npmjs.com/package/projectops) [![Release](https://img.shields.io/github/v/release/Cassiiopeia/projectops?label=release)](https://github.com/Cassiiopeia/projectops/releases) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Docs](https://img.shields.io/badge/docs-site-4f46e5)](https://cassiiopeia.github.io/projectops/)

</div>

## Get started

```bash
npx projectops
```

| I want to... | Run this |
|---|---|
| Add it to an existing project | `npx projectops` (interactive wizard, nothing to install first) |
| Start a new project | Click **Use this template** on GitHub (set up in about a minute) |
| Install Agent Skills only | `npx projectops --mode skills` |
| Use the skills in the Claude app (claude.ai, desktop) | Add the marketplace `Cassiiopeia/projectops`, no terminal needed ([how](#use-it-in-the-claude-app-claudeai-desktop)) |
| Check the install state (read-only) | `npx projectops --mode doctor` |

Needs Node.js 20.12+ and Git (Agent Skills also need Python 3.9 or newer; a session without it says what to install). npm `latest` is exactly what is on `main`. Every flag: [CLI reference](https://cassiiopeia.github.io/projectops/cli).

![npx projectops interactive wizard](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/cli-wizard.gif)

## How one change ships

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-cycle-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-cycle.webp" alt="Issue #1155, its branch comment, the feat commit, release PR #1156 merged in 39 seconds, tag v4.102.0 and npm publish" width="100%">
</picture>

Every card above is a real record from this repository. You open an issue (or `/pro-github` files it); a bot comments the branch name and commit template; `/pro-commit` writes the commit; `/pro-changelog-deploy` opens the release PR, which picks the version from commit titles (`feat` → minor), writes the notes, merges itself and tags the release.

**Measured on this repository.** The 29 release PRs opened from develop to main between 2026-11-07 and 2026-11-13 each went from opened to merged, with the version decided, CHANGELOG and README updated and the tag created, in a median of **30 seconds** (fastest 25, slowest 50). Nobody touched them after opening. Check it yourself: compare `created_at` and `merged_at` of the merged release PRs (`GET /repos/Cassiiopeia/projectops/pulls?state=closed&base=main`).

**Shipping releases in six public repositories: 314 release PRs merged, with a median of 30 to 38 seconds from open to merged in four of them.**

| Repository | What ships | Merged release PRs | Median, open → merged | Closed unmerged |
|---|---|---|---|---|
| [EarLocAlert](https://github.com/Cassiiopeia/EarLocAlert/pulls?q=is%3Apr+base%3Amain) | Flutter app (Android, iOS) | 123 since 2026-08-04 (latest [#506](https://github.com/Cassiiopeia/EarLocAlert/pull/506)) | 30 s (12 s to 31 min) | 0 |
| [gbrain-dock](https://github.com/Cassiiopeia/gbrain-dock/pulls?q=is%3Apr+base%3Amain) | Node app | 86 since 2026-12-04 (latest [#650](https://github.com/Cassiiopeia/gbrain-dock/pull/650)) | 36 s (24 s to 70 s) | 1 |
| [ProKaTalk](https://github.com/Cassiiopeia/ProKaTalk/pulls?q=is%3Apr+base%3Amain) | Python CLI | 57 since 2026-12-11 (latest [#280](https://github.com/Cassiiopeia/ProKaTalk/pull/280)) | 38 s (23 s to 83 s) | 2 |
| [secbrief](https://github.com/Cassiiopeia/secbrief/pulls?q=is%3Apr+base%3Amain) | React Native Expo app + Spring server | 37 since 2026-11-21 (latest [#416](https://github.com/Cassiiopeia/secbrief/pull/416)) | 30 s (24 s to 53 s) | 2 |
| [suh-logger](https://github.com/Cassiiopeia/suh-logger/pulls?q=is%3Apr+base%3Amain) | Spring Boot library | 6 since 2026-10-08 (latest [#107](https://github.com/Cassiiopeia/suh-logger/pull/107)) | 61 s (25 s to 4 min) | 1 |
| [suh-api-log](https://github.com/Cassiiopeia/suh-api-log/pulls?q=is%3Apr+base%3Amain) | Spring Boot library | 5 since 2026-10-13 (latest [#63](https://github.com/Cassiiopeia/suh-api-log/pull/63)) | 53 s (24 s to 11 min) | 0 |

All six belong to the same owner (counted 2026-12-25).

<details>
<summary>See it run: issue, PR summary and release, recorded in a sample repo (real time in the corner)</summary>

**Open an issue** and a comment with the branch name and commit template arrives.

![Automatic guide comment after opening an issue](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-issue.gif)

**Open a PR** and a change summary built from the commits is posted, then updated on every push.

![Change summary comment after opening a PR](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-pr-summary.gif)

**Open a release PR** and it writes the notes, decides the version, merges and creates the tag.

![Release PR merging automatically and a tag appearing](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-release.gif)

</details>

## What you get

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-features-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-features.webp" alt="GitHub Actions: branch name for every issue, versions from commit titles, CI/CD for your stack. Agent Skills: issues and commits in your style, checked by really running it, mockups you can press" width="100%">
</picture>

| The usual way | With projectops |
|---|---|
| Bump versions, tag and write the changelog by hand | The release PR decides the version from commit titles, writes the notes and tags |
| Set up CI/CD from scratch | Workflows for Spring, Flutter, React, Python and Node, ready on install |
| Format every issue and commit message by hand | `/pro-github` and `/pro-commit` write them in your team's format |
| Re-type prompts for every review or analysis | 18 skills give consistent results without re-typing |

**Mockups you can press.** `/pro-ui-design` puts options on a local URL in your repo's tokens and fonts. Here two screens share one state: the order placed on the left lands in the kitchen on the right. The same run can post this GIF to the issue.

![Two linked mockup screens: a customer app order appears on the kitchen display](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-ui-design.gif)

## Agent Skills

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-skills-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-skills.webp" alt="18 agent skills in three groups: the cycle, build and verify, design, media and upkeep" width="100%">
</picture>

**Agent Skills** (18) run in Claude Code, Codex CLI, Gemini CLI, Cursor, GitHub Copilot and omp (oh-my-pi), and write in your style (`~/.projectops/config/config.json`, see the [Skills guide](https://cassiiopeia.github.io/projectops/skills)). Design, planning and implementation are left to `superpowers` (brainstorming → writing-plans → executing-plans).

### Use it in the Claude app (claude.ai, desktop)

No terminal needed. Add the marketplace once and the skills follow your account into chat (web, desktop, phone), Cowork and Claude Code.

1. Open [claude.ai/plugins/marketplaces](https://claude.ai/plugins/marketplaces) in a browser, or **Customize > Plugins** in the desktop app.
2. Select **Add > Add marketplace > Add from a repository** and enter `Cassiiopeia/projectops`.
3. Turn on **Sync automatically**, then add `projectops` and, if you want it, `projectops-extras`.

The phone app has no menu for this, so do it once in a browser. **Add custom connector** is the wrong dialog: it takes MCP server URLs and fails with an https error. The install warning about components that run code means the plugins' hooks, which run only in Cowork and Claude Code on your computer. Skills that need git or your GitHub token still need Claude Code: [what works in chat](https://cassiiopeia.github.io/projectops/skills#claude-app-claudeai-desktop-mobile-and-cowork).

```bash
# Claude Code
claude plugin marketplace add Cassiiopeia/projectops
claude plugin install projectops@projectops-marketplace --scope user
# Gemini CLI
gemini extensions install https://github.com/Cassiiopeia/projectops
# Codex CLI
codex plugin marketplace add Cassiiopeia/projectops
codex plugin add projectops@projectops
# Core has hooks (device guard, session-end cleanup): off until you approve them with /hooks in Codex (again after an update if Codex asks)
# Optional (its hooks need the same /hooks approval)
# codex plugin add projectops-extras@projectops
# omp (oh-my-pi)
omp plugin marketplace add Cassiiopeia/projectops
omp plugin install projectops@projectops-marketplace
# Design and planning skills (brainstorming, writing-plans)
omp plugin marketplace add obra/superpowers
omp plugin install superpowers@superpowers-dev
# Antigravity CLI
agy plugin install https://github.com/Cassiiopeia/projectops
# GitHub Copilot CLI
copilot plugin marketplace add Cassiiopeia/projectops
copilot plugin install projectops@projectops-marketplace
# Cursor, GitHub Copilot and the full menu
npx projectops --mode skills
```

<details>
<summary>See all 18 Agent Skills and how to install them</summary>

| Group | Skill | Purpose |
|---|---|---|
| Cycle | `/pro-github` | Issues (one line → template), PRs, labels, comments, repo exploration, Actions and Secrets |
| Cycle | `/pro-init-worktree` | Create a Git worktree and copy the local files it needs |
| Cycle | `/pro-commit` | Commit message from the issue context, in your format (preset or template) |
| Cycle | `/pro-review` | Review from 6 angles, classified Critical / Major / Minor |
| Cycle | `/pro-report` | git diff → implementation report with a flowchart, posted as a comment |
| Cycle | `/pro-changelog-deploy` | Push develop → release PR to main + release notes + automerge |
| Build & verify | `/pro-launch` | Launch, drive and capture apps, web and servers; mock empty and error states |
| Build & verify | `/pro-agent-test` | QA that really runs the app and reports steps, evidence and severity |
| Build & verify | `/pro-testcase` | Issue → QA checklist |
| Build & verify | `/pro-figma` | Figma design → code, then a pixel comparison |
| Build & verify | `/pro-desktop-control` | Installer wizards, OS dialogs and desktop apps; asks before installs |
| Build & verify | `/pro-ssh` | Run commands on servers over SSH (EC2, Synology NAS, Linux) |
| Design & upkeep | `/pro-ui-design` | Mockups on a local URL to compare, press and pick, or a designer request |
| Design & upkeep | `/pro-image` | Image assets in your project's own style, with real transparency |
| Design & upkeep | `/pro-presentation` | Build an HTML deck, rehearse aloud with coaching, export PDF and PPT |
| Design & upkeep | `/pro-code-consult` | Keep AI-written code maintainable by your conventions |
| Design & upkeep | `/pro-oss-consult` | Score a repo as an open-source project and fix what you approve |
| Design & upkeep | `/pro-skill-creator` | Create, review and improve a skill |

**Advanced features** (optional `projectops-extras` plugin; `npx projectops` shows the command after installing the skills): `/pro-synology-expose`, `/pro-skill-bug` (report a suspected skill bug from any session), `/pro-disk-cleanup` (reclaim disk space safely), `/pro-remote-link` (a link to open Orca or Paseo from outside), `/pro-project-blueprint` (start a new repo with your usual layout, branches, public-repo secrets and deploy), `/pro-brain` (knowledge notes per issue, change set or merge, written where you choose: the repo, your local gbrain, remote or team gbrains; `doctor` checks each one), `/pro-gbrain` (attach a repo to GBrain in one command: one question, then repo, server brain, sync, registry and an end-to-end check; status, repair, share, remove), `/pro-usage-guard` (usage limits of every AI coding tool profile and a go/stop answer from your rules before work is handed out), `/pro-orchestra` (one lead and many workers across accounts and tools: task ledger, routing by task kind, leases, lead handoff before a limit). Install: `claude plugin install projectops-extras@projectops-marketplace --scope user`

</details>

## Compared with other tools

If you only need one piece of this, a smaller tool may suit you better ([full comparison](https://cassiiopeia.github.io/projectops/compare)).

It is not for you if your code is not on GitHub with GitHub Actions, or if you want to merge every release PR by hand (the release PR merges itself).

| | projectops | release-please | semantic-release | changesets |
|---|---|---|---|---|
| Version decided from | Commit titles | Conventional Commits | Conventional Commits | Changeset files |
| Release step | Release PR, merged automatically | Release PR you merge | Releases on push | "Version Packages" PR |
| CI/CD for your project type | Yes | No | No | No |
| Agent skills for the whole cycle | Yes | No | No | No |
| Adds to your repo | About 60 files | A workflow + config | A config + CI step | `.changeset/` + CI step |

## When it is not a fit

- **GitHub only.** It relies on GitHub Actions, issues and PRs.
- **A release branch.** New installs release with a PR from the default branch into `deploy`. If the default branch is the one that deploys, work collects on `develop` and a `develop` → `main` PR releases (this repository works that way). Branch names are set in `version.yml`.
- **About 60 files** land in your repo (workflows, helper scripts, templates).
- **Frequent releases.** `npx projectops@latest` takes the newest; `npx projectops@<version>` installs the templates of that version.
- **Server deploys assume a Docker host reachable over SSH.** A personal access token is optional ([setup](https://cassiiopeia.github.io/projectops/getting-started)).

Supported types: <!-- generated: project-types:types-list -->`flutter`, `spring`, `python`, `react`, `react-native`, `react-native-expo`, `node`, `rust`, `basic`<!-- /generated --> (`react` includes Next.js). Comment commands such as `@projectops server build` and `@projectops build app`: [PR Preview](https://cassiiopeia.github.io/projectops/pr-preview), [Flutter builds](https://cassiiopeia.github.io/projectops/flutter-test-build-trigger), [Issue automation](https://cassiiopeia.github.io/projectops/issue-automation).

## Remove it

From a repository (check `git status` first; delete only what you do not use, `.github/scripts` and `.github/config` may hold your own files):

```bash
git rm -r .github/workflows/PROJECT-*.yaml .github/scripts .github/config version.yml .github/PROJECTOPS-SETUP-GUIDE.md
git rm -r --ignore-unmatch .github/.projectops .coderabbit.yaml
rm -rf .github/.projectops   # run logs git does not track
```

Also remove the `AUTO-VERSION-SECTION` block from your README, and the issue, PR and discussion templates in `.github/` if you do not want them. GitHub Secrets and branches you created stay until you delete them.

From your computer (`~/.projectops` holds your settings and GitHub token):

```bash
npx projectops --mode skills   # choose Remove: Cursor, Codex and other tools
claude plugin uninstall projectops@projectops-marketplace
claude plugin uninstall projectops-extras@projectops-marketplace   # only if installed
claude plugin marketplace remove projectops-marketplace
rm -rf ~/.projectops
```

## Community

- **First contribution?** Pick a [`good first issue`](https://github.com/Cassiiopeia/projectops/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) and comment `/assign` on its own line; a bot assigns it to you for 7 days.
- [CONTRIBUTING.md](CONTRIBUTING.md) · [ROADMAP.md](ROADMAP.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [SECURITY.md](SECURITY.md) (report vulnerabilities privately)
- [Issues](https://github.com/Cassiiopeia/projectops/issues) for bugs and requests, [Discussions](https://github.com/Cassiiopeia/projectops/discussions) for questions. Finished issues get `status: done` and close when a release merges.

## Documentation

Everything is on the **[docs site](https://cassiiopeia.github.io/projectops/)**, in English and [Korean](https://cassiiopeia.github.io/projectops/ko/): [Getting started](https://cassiiopeia.github.io/projectops/getting-started) · [CLI](https://cassiiopeia.github.io/projectops/cli) · [Agent Skills](https://cassiiopeia.github.io/projectops/skills) · [Versioning](https://cassiiopeia.github.io/projectops/version-control) · [Changelog](https://cassiiopeia.github.io/projectops/changelog-automation) · [SSH + Docker deploy](https://cassiiopeia.github.io/projectops/ssh-docker-deployment-guide) · [Flutter CI/CD](https://cassiiopeia.github.io/projectops/flutter-cicd-overview) · [Troubleshooting](https://cassiiopeia.github.io/projectops/troubleshooting)

<!-- AUTO-VERSION-SECTION: DO NOT EDIT MANUALLY -->
## Latest version : v4.221.1 (2026-12-30)

[View full version history](CHANGELOG.md)

---

<div align="center">

**MIT License** · README images are rendered from [`docs/recording/readme_assets/`](docs/recording/readme_assets/)

</div>
