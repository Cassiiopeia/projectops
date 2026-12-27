# CLI reference

`npx projectops` is the **only official way** to install and update workflows, issue and PR templates, and Agent Skills in an existing project. All you need is Node.js 20.12 or later; it runs without a separate install (macOS, Linux and Windows). The source of truth for flags is `npx projectops --help`.

## At a glance

| You want to | Run |
|--------------|-----------|
| Install by answering questions | `npx projectops` |
| Install in one line, without questions | `npx projectops --mode full --type spring --force` |
| Install Agent Skills only | `npx projectops --mode skills` |
| Check the install state (read-only) | `npx projectops --mode doctor` |
| See every option at once (JSON for AI agents) | `npx projectops --mode options --json` |

## Interactive wizard

Run `npx projectops` in your project folder. This is a **real run** on a sample Spring project.

![npx projectops interactive wizard](../images/cli-wizard.gif)

The wizard asks in this order. Most defaults are the recommended values, so pressing Enter is usually enough.

| Step | Question | What it decides |
|------|------|---------------|
| 1 | What would you like to install? | Full install, version control, workflows, issue and PR templates, or AI skills |
| 2 | (automatic) Project detection | Finds the type (spring, flutter, react, etc.), version and branches from marker files such as `build.gradle` and `pubspec.yaml` |
| 3 | Choose the project kind | Fewer follow-up questions depending on whether you deploy a server or app, or publish a library |
| 4 | Choose how to deploy the runnable | Docker + SSH server deployment (default), Vercel, or no deployment |
| 5 | Choose the PR comment mode | Change summary, code review (CodeRabbit), both, or none |
| 6 | Deploy branch | A push to it (or a release PR merged into it) raises the version and runs the release and deploy workflows. New installs default to `deploy`, and you work on the default branch |
| 7 | Development (release source) branch | Asked only if you picked the default branch in 6 (default `develop`). If it does not exist, the wizard offers to create it and push it |
| 8 | Secret server backup | Whether to include the Secret server backup workflow |
| 9 | Deployment environment values | Service name, domain, JDK version, etc. You can choose "Install everything with the defaults above" |
| 10 | AI agent skills | Whether to also install them for Claude Code, Cursor, Gemini CLI, Codex CLI, GitHub Copilot, PI and omp (oh-my-pi) |

Every selected value is stored in `metadata.template.options.*` of `version.yml`, so the next run (update) does not ask again.

## One-line run (non-interactive)

In CI or scripts, `--force` skips every confirmation and uses the defaults. A typical flow is to install, then check the state with `--mode doctor`.

![One-shot install and doctor](../images/cli-oneshot.gif)

```bash
npx projectops --mode full --type spring,react --force
npx projectops --mode workflows --type flutter --paths "flutter=app"
npx projectops --deploy docker-ssh --publish nexus,npm
npx projectops --intent library
```

## Modes

The `--mode` value decides what to install. Without it, the CLI runs interactively.

| Mode | What it does |
|------|---------|
| `full` | Full integration: workflows + `version.yml` + issue and PR templates. Agent Skills are separate: `--mode skills` or the plugin |
| `version` | `version.yml` only |
| `workflows` | Workflows only |
| `issues` | Issue and PR templates only |
| `skills` | Agent Skills only |
| `doctor` | Diagnose the integration state and repository settings (read-only, changes nothing) |
| `options` | Print every flag and every `version.yml` key with allowed values and defaults. Add `--json` for AI agents (read-only, no network) |

## Options

| Option | Description |
|------|------|
| `-m, --mode MODE` | One of the modes above. Default is interactive |
| `-t, --type CSV` | Project types, e.g. `spring,react,python`. The supported values are in the generated table below (`next` was merged into `react`; use `react` for Next.js) |
| `--project-version V` | Initial version of the target (e.g. `1.0.0`). Auto-detected if omitted |
| `--paths "t=p,..."` | Per-type project paths (monorepo), e.g. `flutter=app,react=client` |
| `--intent KIND` | Project kind: `app` `library` `both` `none` `manual`. If omitted, inferred from `--deploy`/`--publish`. `library`/`none` skip the deploy question, and `app`/`none` skip the publish question |
| `--deploy TARGET` | Deployment, pick one: `docker-ssh` (default) `vercel` `none` |
| `--publish CSV` | Publish targets: `nexus,npm,github-packages` (default: none) |
| `--release-branch NAME` | Branch that deploys. New installs default to `deploy` (a default branch → `deploy` PR is the release). Give the default branch name for the `develop` → default branch layout |
| `--development-branch NAME` | Development branch (default `develop`). Only when the default branch deploys |
| `--create-development-branch` | Non-interactive runs: create the development branch from the default branch and push it to origin when it is missing. Does nothing if it exists. The push never asks for credentials, so a remote that needs a login fails at once instead of waiting; a failed push does not fail the run and the summary prints the command to run yourself (default: off) |
| `--secret-backup` / `--no-secret-backup` | Include or exclude the Secret backup workflow |
| `--ai-summary` / `--no-ai-summary` | Include or exclude the PR change summary workflow |
| `--coderabbit` / `--no-coderabbit` | Install the CodeRabbit PR code review config (`.coderabbit.yaml`), `--mode full` only. Needs the CodeRabbit GitHub app; an existing file is backed up as `.bak` and overwritten. Off when omitted (kept on if `version.yml` already stores on). Unrelated to release notes |
| `--projects-sync` / `--no-projects-sync` | Include or exclude the GitHub Projects status sync workflow (excluded for new installs, kept if already installed) |
| `--issue-assignment` / `--no-issue-assignment` | Include or exclude the workflow that lets contributors claim `good first issue` and `help wanted` issues with a `/assign` comment; a claim with no linked PR is released after 7 days (excluded for new installs, kept if already installed) |
| `--ci-minutes-saver` / `--no-ci-minutes-saver` | Save Actions minutes in private repos: CI runs on PRs only and skips docs-only changes; the iOS build and Secret backup run only on manual dispatch (default: off) |
| `--language LANG` | Language of the issue/PR templates and bot messages written into your repo: `en` `ko`. New installs `en`; existing installs keep the stored value (`ko` if none) |
| `--issue-comment-language LANG` | Language of the issue helper comment: `repo` `auto` `en` `ko`. `auto` follows the issue's own language; default `repo` |
| `--label-style STYLE` | Status label names: `en` (`status: todo`) or `ko` (legacy `작업전`). New installs `en` |
| `--lang LANG` | Language of the **CLI screen**: `en` `ko`. Not the same as the language written into the repo (`--language`). Defaults to the system language, `en` in CI and with `--force` |
| `--remove-legacy` | Rename retired old-generation deployment workflows to `.bak` (default: only list them with delete commands) |
| `--json` | With `--mode options`: JSON output for machines rather than people |
| `--force`, `-y`, `--yes` | Skip all confirmations and use non-interactive defaults |
| `-v, --version` | Print the projectops version |
| `-h, --help` | Show help |

`--nexus` and `--npm-publish` (and `--no-nexus`, `--no-npm-publish`) are no longer used. Use `--publish nexus` and `--publish npm` instead.

> Mobile app types (`flutter`, `react-native`, `react-native-expo`) skip the deploy and publish questions entirely: `flutter` and `react-native-expo` bring their store deployment workflows with the type, and `react-native` (bare) has no app workflows. For the detailed rules, see the [NPX wizard guide](./npx-wizard.md).

## Full option reference

Every flag and every `version.yml` key, with values and defaults.
This section is generated from `src/core/options-schema.js`, the same source as `npx projectops --mode options --json`.
After changing that file, run `node scripts/build_options_reference.mjs` to refresh it.

<!-- generated: options -->
<!-- Do not edit by hand. Source: src/core/options-schema.js. Rebuild: node scripts/build_options_reference.mjs -->

### CLI flags

| Flag | `version.yml` key | Values / default | Description |
|---|---|---|---|
| `-m`, `--mode MODE` |  | values: `interactive` `full` `version` `workflows` `issues` `skills` `doctor` `options`; default: interactive | What to do. Agents and CI should always pass an explicit non-interactive mode together with --force. |
| `-t`, `--type CSV` |  | values: `flutter` `spring` `python` `react` `react-native` `react-native-expo` `node` `rust` `basic`; default: auto-detected | Project types, comma separated. The first one is the primary type. |
| `--project-version VERSION` |  | default: auto-detected | Initial version of the target project (x.y.z). |
| `--paths type=path,...` | `project_paths` | default: repo root | Per-type project folders for monorepos, e.g. flutter=app,react=client. |
| `--intent KIND` | `metadata.template.options.intent` | values: `app` `library` `both` `none` `manual`; default: inferred from --deploy/--publish | Project kind. Decides whether deploy and publish questions are asked. |
| `--deploy TARGET` | `metadata.template.options.deploy` | values: `docker-ssh` `vercel` `none`; default: docker-ssh | Where the app is deployed. Pick one. |
| `--publish CSV` | `metadata.template.options.publish` | values: `nexus` `npm` `github-packages` `crates` `github-release`; default: none | Registries a library is published to. Several allowed. |
| `--release-branch NAME` | `metadata.release_branch` | default: deploy for new installs; the stored layout for existing installs | The branch that deploys. Another branch than the default branch: work goes to the default branch and a default > release-branch PR releases (no develop). The default branch itself: a development branch (develop) collects work and a develop > default PR releases. |
| `--development-branch NAME` | `metadata.development_branch` | default: develop | Development branch, only when the default branch deploys (--release-branch equal to the default branch). Rejected when the deploy branch is another branch. |
| `--create-development-branch` |  | default: off | Non-interactive runs: create the development branch from the default branch and push it to origin when it does not exist (layout with a development branch). |
| `--no-create-branch` |  | default: off | Never create or push the deploy branch or the development branch; the summary prints the command instead. |
| `--language LANG` | `metadata.template.options.language` | values: `en` `ko`; default: en for new installs, ko for existing installs | Language of issue/PR templates and bot messages written into the repo. |
| `--issue-comment-language LANG` | `metadata.template.options.issue_comment_language` | values: `repo` `auto` `en` `ko`; default: repo (the language of --language) | Language of the branch name / commit message comment on new issues. auto = the language of the issue. |
| `--label-style STYLE` | `metadata.template.options.label_style` | values: `en` `ko`; default: en for new installs, ko for existing installs | Status label names: en = 'status: todo', ko = legacy Korean names. |
| `--secret-backup`, `--no-secret-backup` | `metadata.template.options.secret_backup` | default: excluded | Include / exclude the workflow that uploads GitHub Secrets to a server over SSH. |
| `--ai-summary`, `--no-ai-summary` | `metadata.template.options.code_review.ai_summary` | default: included | Include / exclude the workflow that comments an AI summary on work PRs. |
| `--coderabbit`, `--no-coderabbit` | `metadata.template.options.code_review.coderabbit` | default: off unless version.yml already says on | Install the CodeRabbit code review config (.coderabbit.yaml). Only --mode full installs it. |
| `--projects-sync`, `--no-projects-sync` | `metadata.template.options.projects_sync` | default: excluded for new installs; kept if already installed | Include / exclude the GitHub Projects status sync workflow. Needs a PAT secret and PROJECT_URL variable. |
| `--issue-assignment`, `--no-issue-assignment` | `metadata.template.options.issue_assignment` | default: excluded for new installs; kept if already installed | Include / exclude the workflow that assigns 'good first issue' and 'help wanted' issues to contributors who comment /assign (with a per-person limit), reminds on day 5 and releases claims with no linked PR after 7 days, can close claimed PRs idle on their author (off by default), and assigns a free issue to whoever opens a PR for it. |
| `--ci-minutes-saver`, `--no-ci-minutes-saver` | `metadata.template.options.ci_minutes_saver` | default: off | Cut GitHub Actions minutes for private repos: CI runs on PRs only and skips docs-only changes, the iOS (macOS) CI build runs only on manual dispatch, secret backup runs only on manual dispatch. |
| `--allow-branch-change` |  | default: off | Apply an update that changes the branch an installed workflow starts on. Without it such an update writes nothing, lists the changes and exits with 1. |
| `--template latest` |  | values: `latest`; default: the installer's own version | Take the workflow templates from the latest main branch instead of the release tag of the installer's version. |
| `--allow-downgrade` |  | default: off | Install over a repository that already holds a later template version. Without it such a run writes nothing and exits with 1. |
| `--add-workflows` |  | default: off | On an update, also install workflows that are new since your install. Without it an update only refreshes installed files and lists the rest (a deploy, publish, type or feature named in the same run is still installed). |
| `--remove-legacy` |  | default: off | Rename retired old-generation workflows to .bak. Without it they are only listed in the summary and in doctor. |
| `-y`, `--yes`, `--force` |  | default: off | Skip every confirmation and use non-interactive defaults. Required for agents and CI. |
| `--lang LANG` |  | values: `en` `ko`; default: system language; pinned to en in CI and with --force | Language of the CLI screen. Not the language written into the repo (that is --language). |
| `--json` |  | default: off | With --mode options: print machine-readable JSON instead of a table. |
| `-v`, `--version` |  |  | Print the projectops package version and exit. |
| `-h`, `--help` |  |  | Print the human-readable help and exit. |
| `--nexus`, `--no-nexus` |  |  | (deprecated) Use --publish nexus. Also implies --deploy none. |
| `--npm-publish`, `--no-npm-publish` |  |  | (deprecated) Use --publish npm. |
| `--deploy-trigger-branch NAME` | `metadata.template.options.deploy_trigger_branch` |  | (deprecated) Use --release-branch. Still accepted with one deprecation line; when both are given and differ, --release-branch wins with a warning. |
| `--deploy-branch NAME` | `metadata.development_branch` |  | (deprecated) Use --development-branch. Still accepted with one deprecation line; when both are given and differ, --development-branch wins with a warning. --deploy-branch &lt;default branch> --deploy-trigger-branch deploy gives the same files as --release-branch deploy. |

### `version.yml` keys

| Key | Type | Values / default | Set by | Description |
|---|---|---|---|---|
| `version` | string |  | workflow-managed | Project version (x.y.z). The single source of truth; workflows sync it into build files. |
| `version_code` | integer |  | workflow-managed | App build number. +1 on every release. Android release only; iOS and test builds use build_number.py. |
| `project_types` | string[] |  | wizard | Project types; the first is primary. Do not change after setup. |
| `project_paths` | map |  | wizard (--paths) | Per-type project folder relative to the repo root (monorepo). |
| `metadata.default_branch` | string | default: main | wizard | Repository default (production) branch. Pushes here deploy. |
| `metadata.development_branch` | string | default: develop | wizard (--development-branch) | Development branch: head of the release PR. Old name deploy_branch is still read and written with the same value. With a separate deploy branch it holds the default branch name. |
| `metadata.release_branch` | string | default: deploy for new installs | wizard (--release-branch) | The branch that deploys. Equal to default_branch = development branch flow. Old name options.deploy_trigger_branch is still read and written with the same value when it is a separate branch. |
| `metadata.template.options.intent` | enum | values: `app` `library` `both` `none` `manual` | wizard (--intent) | Project kind; derives the deploy and publish questions. |
| `metadata.template.options.deploy` | enum | values: `docker-ssh` `vercel` `none`; default: docker-ssh | wizard (--deploy) | Where the app is deployed. |
| `metadata.template.options.publish` | enum[] | values: `nexus` `npm` `github-packages` `crates` `github-release`; default: `[]` | wizard (--publish) | Library registries. |
| `metadata.template.options.secret_backup` | boolean | default: `false` | wizard (--secret-backup) | Secret-to-server upload workflow installed. |
| `metadata.template.options.semver_auto` | boolean | default: `true` | by hand | Decide the release bump from commit titles: 'type!:' = major, 'feat:' = minor, anything else = patch. Applies both to the release PR and to direct pushes to the default branch. |
| `metadata.template.options.close_on_release` | boolean | default: true for new installs; missing for existing installs | by hand | A release merge closes issues that carry the done label and are referenced by a release commit. |
| `metadata.template.options.language` | enum | values: `en` `ko` | wizard (--language) | Issue/PR template and bot message language. |
| `metadata.template.options.issue_comment_language` | enum | values: `repo` `auto` `en` `ko`; default: repo | wizard (--issue-comment-language) | Issue helper comment language. |
| `metadata.template.options.deploy_trigger_branch` | string | default: the default branch | wizard (--release-branch) | Old name of metadata.release_branch when that is a separate branch; still read and written with the same value for older skills. |
| `metadata.template.options.ci_minutes_saver` | boolean | default: `false` | wizard (--ci-minutes-saver) | Install the CI workflows in their Actions-minutes-saving form (PR-only CI, docs-only changes skipped, iOS CI build and secret backup on manual dispatch only). |
| `metadata.template.options.label_style` | enum | values: `en` `ko` | wizard (--label-style) | Status label names. |
| `metadata.template.options.projects_sync` | boolean |  | wizard (--projects-sync) | Projects status sync workflow installed. |
| `metadata.template.options.issue_assignment` | boolean |  | wizard (--issue-assignment) | Issue claiming (/assign) workflow installed. |
| `metadata.template.options.issue_assignment_claim_days` | integer | default: `7` | by hand | Days a /assign claim may sit with no open linked pull request before the daily pass releases it. |
| `metadata.template.options.issue_assignment_reminder_days` | integer | default: `5` | by hand | Day of the one reminder comment before release (0 = no early reminder; it comes on the claim day). |
| `metadata.template.options.issue_assignment_newcomer_limit` | integer | default: `1` | by hand | Open claims without a linked pull request a person with no merged pull request in the repo may hold (0 = no limit). |
| `metadata.template.options.issue_assignment_contributor_limit` | integer | default: `2` | by hand | The same limit after the person's first merged pull request (0 = no limit). |
| `metadata.template.options.issue_assignment_close_idle_prs` | boolean | default: `false` | by hand | Warn and close claimed pull requests that have been waiting on their author. Off by default. |
| `metadata.template.options.issue_assignment_pr_idle_days` | integer | default: `14` | by hand | Days a claimed pull request waiting on its author may go with no commit or comment from them before it is labeled stale. |
| `metadata.template.options.issue_assignment_pr_close_days` | integer | default: `7` | by hand | Days after the stale label, with still no author activity, before the pull request is closed and the issue released. |
| `metadata.template.options.issue_assignment_pin_label` | string | default: pinned | by hand | Issues with this label are never reminded or released, and their pull requests never go stale (empty = no pin label). |
| `metadata.template.options.issue_assignment_blocking_labels` | string[] | default: `needs triage` `status: on hold` `status: feedback` | by hand | Issues with one of these labels cannot be claimed. With label_style ko the Korean status names are added. |
| `metadata.template.options.app_release` | boolean |  | by hand | Releases go through App Store / Play Store review. Release notes get a review warning banner. Never auto-enabled. |
| `metadata.template.options.excluded_workflows` | string[] |  | by hand | Workflow file names the update must never install. Deleted files are also not restored; a copy is kept in .github/.projectops/incoming/. |
| `metadata.template.options.store_locales` | string[] |  | by hand | Store release-note languages, first is the default (for example ["ko-KR", "en-US", "ja-JP", "zh-CN"]). Missing = one text for every store language, as before. Per-language text comes from store_notes in CHANGELOG.json; a language without text gets the default-language text (the stores reject an empty What's New). |
| `metadata.template.options.store_locales_ios` | string[] |  | by hand | Only when the App Store languages differ from store_locales: the App Store uses this list instead. fastlane deliver ACTIVATES every language folder the app version does not have yet, so a language the App Store listing lacks must not be in this list. |
| `metadata.template.options.store_locales_play` | string[] |  | by hand | Only when the Play languages differ from store_locales: Google Play uses this list instead. |
| `metadata.template.options.release_gate.workflow` | string |  | by hand | Repo-local reusable workflow (file name in .github/workflows/, on: workflow_call) that must pass before the store workflows (Flutter and Expo Play Store and TestFlight) build and upload. Missing = no gate, workflows unchanged. |
| `metadata.template.options.code_review.coderabbit` | boolean |  | wizard | CodeRabbit config installed. |
| `metadata.template.options.code_review.ai_summary` | boolean | default: `true` | wizard (--ai-summary) | AI PR summary workflow installed. |
| `metadata.template.options.changelog.provider` | enum | values: `copilot` `coderabbit` `openai` `gemini` `claude` `groq` `mistral` `ollama` `commit`; default: commit | by hand | Release note generator. 'commit' is free and always works; AI keys are picked up automatically when registered as secrets. |
| `metadata.template.options.changelog.base_url` | string |  | by hand | Only for provider ollama. |
| `metadata.template.options.test_build_notes` | map |  | by hand | Tester notes of Firebase App Distribution and TestFlight test builds: sections (build, issue, changes; order kept) and max_changes (default 20). |
| `metadata.template.options.knowledge` | map |  | by hand | Knowledge capture switch for the pro-brain skill: enabled, path (default knowledge/), capture (issue-end \| session-end \| merge \| manual), capture_events (report, issue-done, session-end, merge, deploy, manual), capture_runner (agent \| existing-ci \| server), capture_source (source id), optional claude_md, schema, repo_notes (false = notes go only to brains), sync_branch, team_brain (mcp_name, optional mcp_url, contact, write: sync \| direct; never a token) or none, legacy brain_mcp, note_dir, template, rules, check, skip. Shared with everyone who clones the repo; personal destinations live in the user config. |
| `metadata.template.options.evidence` | map |  | by hand | Result evidence check when an issue is finished as done: level (warn \| block \| off, default warn) and kinds (image, video, run_link, log_excerpt, test_table, no_evidence_reason; default all). |
| `metadata.template.options.merge_gate` | map |  | by hand | Checks merge-pr makes before it merges a work PR: code_consult (true \| false, default false). |

<!-- /generated -->

## Diagnosis: `doctor`

`--mode doctor` writes no files and only checks the state.

- Whether the template is installed in this folder, and how many workflows are installed
- Whether any unreplaced values (placeholders such as `__APPLICATION_YML_DIR__`) remain that would fail at deploy time
- The Secrets required by the installed workflows
- Whether the workflows declare `permissions`

If you pass the `GITHUB_TOKEN` environment variable, it also checks repository settings (permissions, merge methods, Secrets).

```bash
GITHUB_TOKEN=ghp_... npx projectops --mode doctor
```

## Running again (update)

Running it again in a project that is already integrated works as an update.

- **An update adds no new workflow by itself.** Files that are new since your install are listed; `--add-workflows` installs them.
- **Workflows you changed are not overwritten.** They are skipped, the new template is saved in `.github/.projectops/incoming/`, and the CLI shows a command to compare them.
- **A run record is kept.** Logs, events and a migration guide accumulate in `.github/.projectops/logs/`, and this folder is excluded from git tracking automatically. If something goes wrong, ask your AI agent to "check the run log".
- Old workflows that were renamed are cleaned up automatically. For the detailed policy, see the migration section of the [NPX wizard guide](./npx-wizard.md).

> The old `template_integrator.sh` / `.ps1` reached end of support and were removed from the repository. Use `npx projectops`. ([Details](./template-integrator.md))
