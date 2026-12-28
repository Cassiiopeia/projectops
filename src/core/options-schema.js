// projectops option source of truth (AI agents, people and docs all read the same table).
//
// Why: option descriptions were spread over 6 docs (NPX-WIZARD, VERSION-CONTROL, ISSUE-AUTOMATION ...), so an
// agent had to dig through docs to learn "does this option exist, what is its default". Now one call answers it:
//   npx projectops --mode options --json
//
// The table is hand-written, but test/options-schema.test.js checks it against the real code.
//   - every CLI flag in args.js must be in flags
//   - every key parseTemplateOptions reads must be in versionYml
// Adding a flag or option without listing it here fails the test.
//
// Descriptions are English — this is a machine-read table and must not change with the screen language (i18n).

import { DEPLOY_STYLES } from "./deploy-style.js";
import { DEPLOY_TARGETS, PUBLISH_TARGETS, INTENT_VALUES, LABEL_STYLES, CHANGELOG_PROVIDERS, ISSUE_COMMENT_LANGUAGES } from "./constants.js";
import { REPO_LANGUAGES } from "./repo-language.js";
import { VALID_TYPES } from "../context.js";
import { SUPPORTED_LANGS } from "../i18n/index.js";

export const SCHEMA_VERSION = 1;

export const MODES = [
  { name: "interactive", description: "Default. Asks questions in the terminal. Do not use from an agent or CI." },
  { name: "full", description: "Install everything: version.yml, workflows, scripts, templates, setup guide." },
  { name: "version", description: "Only version.yml, README version section and version scripts." },
  { name: "workflows", description: "Only GitHub Actions workflows (+ scripts, config, util). Existing version.yml is kept." },
  { name: "issues", description: "Only issue and discussion templates." },
  { name: "skills", description: "Install or update agent skills for supported IDEs." },
  { name: "doctor", description: "Read-only diagnosis of the install and repository settings. Safe to run any time." },
  { name: "options", description: "Print this option table (add --json for machine-readable output). Read-only, no network." },
];

// Project types must match VALID_TYPES in context.js (checked by the test).
export const FLAGS = [
  { flag: "--mode", alias: "-m", value: "MODE", values: MODES.map((m) => m.name), default: "interactive",
    description: "What to do. Agents and CI should always pass an explicit non-interactive mode together with --force." },
  { flag: "--type", alias: "-t", value: "CSV", default: "auto-detected",
    description: "Project types, comma separated. The first one is the primary type.",
    values: [...VALID_TYPES] },
  { flag: "--project-version", value: "VERSION", default: "auto-detected",
    description: "Initial version of the target project (x.y.z)." },
  { flag: "--paths", value: "type=path,...", default: "repo root",
    description: "Per-type project folders for monorepos, e.g. flutter=app,react=client.", versionYml: "project_paths" },
  { flag: "--intent", value: "KIND", values: [...INTENT_VALUES], default: "inferred from --deploy/--publish",
    description: "Project kind. Decides whether deploy and publish questions are asked.", versionYml: "metadata.template.options.intent" },
  { flag: "--deploy", value: "TARGET", values: [...DEPLOY_TARGETS], default: "docker-ssh",
    description: "Where the app is deployed. Pick one.", versionYml: "metadata.template.options.deploy" },
  { flag: "--deploy-style", value: "STYLE", values: [...DEPLOY_STYLES], default: "simple for new installs; existing installs keep their workflows as they are",
    description: "How the docker-ssh deploy swaps containers. Only the chosen deploy runs on push.", versionYml: "metadata.template.options.deploy_style" },
  { flag: "--publish", value: "CSV", values: [...PUBLISH_TARGETS], default: "none",
    description: "Registries a library is published to. Several allowed.", versionYml: "metadata.template.options.publish" },
  { flag: "--release-branch", value: "NAME", default: "deploy for new installs; the stored layout for existing installs",
    description: "The branch that deploys. Another branch than the default branch: work goes to the default branch and a default > release-branch PR releases (no develop). The default branch itself: a development branch (develop) collects work and a develop > default PR releases.",
    versionYml: "metadata.release_branch" },
  { flag: "--development-branch", value: "NAME", default: "develop",
    description: "Development branch, only when the default branch deploys (--release-branch equal to the default branch). Rejected when the deploy branch is another branch.", versionYml: "metadata.development_branch" },
  { flag: "--create-development-branch", default: "off",
    description: "Non-interactive runs: create the development branch from the default branch and push it to origin when it does not exist (layout with a development branch)." },
  { flag: "--no-create-branch", default: "off",
    description: "Never create or push the deploy branch or the development branch; the summary prints the command instead." },
  { flag: "--language", value: "LANG", values: [...REPO_LANGUAGES], default: "en for new installs, ko for existing installs",
    description: "Language of issue/PR templates and bot messages written into the repo.", versionYml: "metadata.template.options.language" },
  { flag: "--issue-comment-language", value: "LANG", values: [...ISSUE_COMMENT_LANGUAGES], default: "repo (the language of --language)",
    description: "Language of the branch name / commit message comment on new issues. auto = the language of the issue.", versionYml: "metadata.template.options.issue_comment_language" },
  { flag: "--label-style", value: "STYLE", values: [...LABEL_STYLES], default: "en for new installs, ko for existing installs",
    description: "Status label names: en = 'status: todo', ko = legacy Korean names.", versionYml: "metadata.template.options.label_style" },
  { flag: "--secret-backup", negation: "--no-secret-backup",
    description: "Include / exclude the workflow that uploads GitHub Secrets to a server over SSH.", default: "excluded",
    versionYml: "metadata.template.options.secret_backup" },
  { flag: "--ai-summary", negation: "--no-ai-summary",
    description: "Include / exclude the workflow that comments an AI summary on work PRs.", default: "included",
    versionYml: "metadata.template.options.code_review.ai_summary" },
  { flag: "--coderabbit", negation: "--no-coderabbit",
    description: "Install the CodeRabbit code review config (.coderabbit.yaml). Only --mode full installs it.",
    default: "off unless version.yml already says on", versionYml: "metadata.template.options.code_review.coderabbit" },
  { flag: "--projects-sync", negation: "--no-projects-sync",
    description: "Include / exclude the GitHub Projects status sync workflow. Needs a PAT secret and PROJECT_URL variable.",
    default: "excluded for new installs; kept if already installed", versionYml: "metadata.template.options.projects_sync" },
  { flag: "--issue-assignment", negation: "--no-issue-assignment",
    description: "Include / exclude the workflow that assigns 'good first issue' and 'help wanted' issues to contributors who comment /assign (with a per-person limit), reminds on day 5 and releases claims with no linked PR after 7 days, can close claimed PRs idle on their author (off by default), and assigns a free issue to whoever opens a PR for it.",
    default: "excluded for new installs; kept if already installed", versionYml: "metadata.template.options.issue_assignment" },
  { flag: "--ci-minutes-saver", negation: "--no-ci-minutes-saver",
    description: "Cut GitHub Actions minutes for private repos: CI runs on PRs only and skips docs-only changes, the iOS (macOS) CI build runs only on manual dispatch, secret backup runs only on manual dispatch.",
    default: "off", versionYml: "metadata.template.options.ci_minutes_saver" },
  { flag: "--allow-branch-change",
    description: "Apply an update that changes the branch an installed workflow starts on. Without it such an update writes nothing, lists the changes and exits with 1.", default: "off" },
  { flag: "--template", value: "latest", values: ["latest"], default: "the installer's own version",
    description: "Take the workflow templates from the latest main branch instead of the release tag of the installer's version." },
  { flag: "--allow-downgrade",
    description: "Install over a repository that already holds a later template version. Without it such a run writes nothing and exits with 1.", default: "off" },
  { flag: "--add-workflows",
    description: "On an update, also install workflows that are new since your install. Without it an update only refreshes installed files and lists the rest (a deploy, publish, type or feature named in the same run is still installed).", default: "off" },
  { flag: "--remove-legacy",
    description: "Rename retired old-generation workflows to .bak. Without it they are only listed in the summary and in doctor.", default: "off" },
  { flag: "--force", alias: "-y", aliases: ["-y", "--yes"], description: "Skip every confirmation and use non-interactive defaults. Required for agents and CI.", default: "off" },
  { flag: "--lang", value: "LANG", values: [...SUPPORTED_LANGS], default: "system language; pinned to en in CI and with --force",
    description: "Language of the CLI screen. Not the language written into the repo (that is --language)." },
  { flag: "--json", description: "With --mode options: print machine-readable JSON instead of a table.", default: "off" },
  { flag: "--version", alias: "-v", description: "Print the projectops package version and exit." },
  { flag: "--help", alias: "-h", description: "Print the human-readable help and exit." },
  // Scheduled for removal — do not use in new setups
  { flag: "--nexus", negation: "--no-nexus", deprecated: "Use --publish nexus. Also implies --deploy none." },
  { flag: "--npm-publish", negation: "--no-npm-publish", deprecated: "Use --publish npm." },
  { flag: "--deploy-trigger-branch", value: "NAME", versionYml: "metadata.template.options.deploy_trigger_branch",
    deprecated: "Use --release-branch. Still accepted with one deprecation line; when both are given and differ, --release-branch wins with a warning." },
  { flag: "--deploy-branch", value: "NAME", versionYml: "metadata.development_branch",
    deprecated: "Use --development-branch. Still accepted with one deprecation line; when both are given and differ, --development-branch wins with a warning. --deploy-branch <default branch> --deploy-trigger-branch deploy gives the same files as --release-branch deploy." },
];

// version.yml keys. path is the location in the file; parserKey is the name parseTemplateOptions returns.
export const VERSION_YML = [
  { path: "version", type: "string", description: "Project version (x.y.z). The single source of truth; workflows sync it into build files.", edit: "workflow-managed" },
  { path: "version_code", type: "integer", description: "App build number. +1 on every release. Android release only; iOS and test builds use build_number.py.", edit: "workflow-managed" },
  { path: "project_types", type: "string[]", description: "Project types; the first is primary. Do not change after setup.", edit: "wizard" },
  { path: "project_paths", type: "map", description: "Per-type project folder relative to the repo root (monorepo).", edit: "wizard (--paths)" },
  { path: "metadata.default_branch", type: "string", default: "main", description: "Repository default (production) branch. Pushes here deploy.", edit: "wizard" },
  { path: "metadata.development_branch", parserKey: "deployBranch", type: "string", default: "develop",
    description: "Development branch: head of the release PR. Old name deploy_branch is still read and written with the same value. With a separate deploy branch it holds the default branch name.", edit: "wizard (--development-branch)" },
  { path: "metadata.release_branch", parserKey: "releaseBranch", type: "string", default: "deploy for new installs",
    description: "The branch that deploys. Equal to default_branch = development branch flow. Old name options.deploy_trigger_branch is still read and written with the same value when it is a separate branch.", edit: "wizard (--release-branch)" },
  { path: "metadata.template.options.intent", parserKey: "intent", type: "enum", values: [...INTENT_VALUES],
    description: "Project kind; derives the deploy and publish questions.", edit: "wizard (--intent)" },
  { path: "metadata.template.options.deploy", parserKey: "deploy", type: "enum", values: [...DEPLOY_TARGETS], default: "docker-ssh",
    description: "Where the app is deployed.", edit: "wizard (--deploy)" },
  { path: "metadata.template.options.deploy_style", parserKey: "deployStyle", type: "enum", values: [...DEPLOY_STYLES],
    description: "Server deploy style; only its workflow runs on push.", edit: "wizard (--deploy-style)" },
  { path: "metadata.template.options.publish", parserKey: "publish", type: "enum[]", values: [...PUBLISH_TARGETS], default: [],
    description: "Library registries.", edit: "wizard (--publish)" },
  { path: "metadata.template.options.secret_backup", parserKey: "secretBackup", type: "boolean", default: false,
    description: "Secret-to-server upload workflow installed.", edit: "wizard (--secret-backup)" },
  { path: "metadata.template.options.semver_auto", parserKey: "semverAuto", type: "boolean",
    default: true,
    description: "Decide the release bump from commit titles: 'type!:' = major, 'feat:' = minor, anything else = patch. Applies both to the release PR and to direct pushes to the default branch.",
    edit: "by hand" },
  { path: "metadata.template.options.close_on_release", parserKey: "closeOnRelease", type: "boolean", default: "true for new installs; missing for existing installs",
    description: "A release merge closes issues that carry the done label and are referenced by a release commit.", edit: "by hand" },
  { path: "metadata.template.options.language", parserKey: "language", type: "enum", values: [...REPO_LANGUAGES], description: "Issue/PR template and bot message language.", edit: "wizard (--language)" },
  { path: "metadata.template.options.issue_comment_language", parserKey: "issueCommentLanguage", type: "enum", values: [...ISSUE_COMMENT_LANGUAGES], default: "repo",
    description: "Issue helper comment language.", edit: "wizard (--issue-comment-language)" },
  { path: "metadata.template.options.deploy_trigger_branch", parserKey: "deployTriggerBranch", type: "string", default: "the default branch",
    description: "Old name of metadata.release_branch when that is a separate branch; still read and written with the same value for older skills.", edit: "wizard (--release-branch)" },
  { path: "metadata.template.options.ci_minutes_saver", parserKey: "ciMinutesSaver", type: "boolean", default: false,
    description: "Install the CI workflows in their Actions-minutes-saving form (PR-only CI, docs-only changes skipped, iOS CI build and secret backup on manual dispatch only).", edit: "wizard (--ci-minutes-saver)" },
  { path: "metadata.template.options.label_style", parserKey: "labelStyle", type: "enum", values: [...LABEL_STYLES], description: "Status label names.", edit: "wizard (--label-style)" },
  { path: "metadata.template.options.projects_sync", parserKey: "projectsSync", type: "boolean", description: "Projects status sync workflow installed.", edit: "wizard (--projects-sync)" },
  { path: "metadata.template.options.issue_assignment", parserKey: "issueAssignment", type: "boolean", description: "Issue claiming (/assign) workflow installed.", edit: "wizard (--issue-assignment)" },
  // Read by .github/scripts/issue_assignment.cjs at run time, not by the wizard: kept verbatim on updates like issue_helper
  { path: "metadata.template.options.issue_assignment_claim_days", type: "integer", default: 7,
    description: "Days a /assign claim may sit with no open linked pull request before the daily pass releases it.", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_reminder_days", type: "integer", default: 5,
    description: "Day of the one reminder comment before release (0 = no early reminder; it comes on the claim day).", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_newcomer_limit", type: "integer", default: 1,
    description: "Open claims without a linked pull request a person with no merged pull request in the repo may hold (0 = no limit).", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_contributor_limit", type: "integer", default: 2,
    description: "The same limit after the person's first merged pull request (0 = no limit).", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_close_idle_prs", type: "boolean", default: false,
    description: "Warn and close claimed pull requests that have been waiting on their author. Off by default.", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_pr_idle_days", type: "integer", default: 14,
    description: "Days a claimed pull request waiting on its author may go with no commit or comment from them before it is labeled stale.", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_pr_close_days", type: "integer", default: 7,
    description: "Days after the stale label, with still no author activity, before the pull request is closed and the issue released.", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_pin_label", type: "string", default: "pinned",
    description: "Issues with this label are never reminded or released, and their pull requests never go stale (empty = no pin label).", edit: "by hand" },
  { path: "metadata.template.options.issue_assignment_blocking_labels", type: "string[]", default: ["needs triage", "status: on hold", "status: feedback"],
    description: "Issues with one of these labels cannot be claimed. With label_style ko the Korean status names are added.", edit: "by hand" },
  { path: "metadata.template.options.app_release", parserKey: "appRelease", type: "boolean",
    description: "Releases go through App Store / Play Store review. Release notes get a review warning banner. Never auto-enabled.", edit: "by hand" },
  { path: "metadata.template.options.excluded_workflows", parserKey: "excludedWorkflows", type: "string[]",
    description: "Workflow file names the update must never install. Deleted files are also not restored; a copy is kept in .github/.projectops/incoming/.",
    edit: "by hand" },
  { path: "metadata.template.options.store_locales", parserKey: "storeLocales", type: "string[]",
    description: "Store release-note languages, first is the default (for example [\"ko-KR\", \"en-US\", \"ja-JP\", \"zh-CN\"]). Missing = one text for every store language, as before. Per-language text comes from store_notes in CHANGELOG.json; a language without text gets the default-language text (the stores reject an empty What's New).",
    edit: "by hand" },
  { path: "metadata.template.options.store_locales_ios", parserKey: "storeLocalesIos", type: "string[]",
    description: "Only when the App Store languages differ from store_locales: the App Store uses this list instead. fastlane deliver ACTIVATES every language folder the app version does not have yet, so a language the App Store listing lacks must not be in this list.",
    edit: "by hand" },
  { path: "metadata.template.options.store_locales_play", parserKey: "storeLocalesPlay", type: "string[]",
    description: "Only when the Play languages differ from store_locales: Google Play uses this list instead.",
    edit: "by hand" },
  // Read by the workflow copy, which writes the gate into the store workflows; the block is kept verbatim on updates
  { path: "metadata.template.options.release_gate.workflow", parserKey: "releaseGateWorkflow", type: "string",
    description: "Repo-local reusable workflow (file name in .github/workflows/, on: workflow_call) that must pass before the store workflows (Flutter and Expo Play Store and TestFlight) build and upload. Missing = no gate, workflows unchanged.",
    edit: "by hand" },
  { path: "metadata.template.options.code_review.coderabbit", parserKey: "codeReviewCoderabbit", type: "boolean", description: "CodeRabbit config installed.", edit: "wizard" },
  { path: "metadata.template.options.code_review.ai_summary", parserKey: "aiPrSummary", type: "boolean", default: true, description: "AI PR summary workflow installed.", edit: "wizard (--ai-summary)" },
  { path: "metadata.template.options.changelog.provider", parserKey: "changelogProvider", type: "enum",
    values: [...CHANGELOG_PROVIDERS], default: "commit",
    description: "Release note generator. 'commit' is free and always works; AI keys are picked up automatically when registered as secrets.", edit: "by hand" },
  { path: "metadata.template.options.changelog.base_url", parserKey: "changelogBaseUrl", type: "string", description: "Only for provider ollama.", edit: "by hand" },
  // Read by .github/scripts/test_build_notes.py, not by the wizard: kept verbatim on updates like issue_helper
  { path: "metadata.template.options.test_build_notes", type: "map",
    description: "Tester notes of Firebase App Distribution and TestFlight test builds: sections (build, issue, changes; order kept) and max_changes (default 20).",
    edit: "by hand" },
  // Read by the extras skill pro-brain, not by the wizard: kept verbatim on updates like issue_helper
  { path: "metadata.template.options.knowledge", type: "map",
    description: "Knowledge capture switch for the pro-brain skill: enabled, path (default knowledge/), capture (issue-end | session-end | merge | manual), capture_events (report, issue-done, session-end, merge, deploy, manual), capture_runner (agent | existing-ci | server), capture_source (source id), optional claude_md, schema, repo_notes (false = notes go only to brains), sync_branch, team_brain (mcp_name, optional mcp_url, contact, write: sync | direct; never a token) or none, legacy brain_mcp, note_dir, template, rules, check, skip. Shared with everyone who clones the repo; personal destinations live in the user config.",
    edit: "by hand" },
  // Read by the pro-github and pro-report skills (scripts/common/evidence.py), not by the wizard: kept verbatim on updates like issue_helper
  { path: "metadata.template.options.evidence", type: "map",
    description: "Result evidence check when an issue is finished as done: level (warn | block | off, default warn) and kinds (image, video, run_link, log_excerpt, test_table, no_evidence_reason; default all).",
    edit: "by hand" },
  // Read by the pro-github skill (merge-pr), not by the wizard: kept verbatim on updates like issue_helper
  { path: "metadata.template.options.merge_gate", type: "map",
    description: "Checks merge-pr makes before it merges a work PR: code_consult (true | false, default false).",
    edit: "by hand" },
];

// ── Detailed notes so an agent can read and decide on its own ───────────────────────────────────────────────
// A short description alone does not say "when to use it · what exactly changes in the repo · what happens if omitted".
// Written per entry so an AI agent calling this CLI without a person does not guess.
//   when    : when you must set this value yourself / when leaving it is fine
//   effect  : what actually changes in the repo (which files appear or disappear, which workflows run)
//   omitted : how the value is decided when not given
//   example : a command you can run as is
//   caution : what is hard to undo or easy to miss
// test/options-schema.test.js checks that every (non-deprecated) flag and option has when and effect — add new entries here too.
export const FLAG_DETAILS = {
  "--mode": {
    when: "Always pass it explicitly from an agent or CI. Without it the CLI opens interactive questions.",
    effect: "Chooses which parts are installed. full = everything; workflows = only .github/workflows (+ scripts, config, util); version = only version.yml + README version section; issues = only issue/PR templates; skills = IDE agent skills; doctor and options never write anything.",
    omitted: "interactive: asks questions in the terminal and fails without a TTY.",
    example: "npx projectops --mode full --force",
    caution: "Any mode other than interactive decides every option from flags, version.yml and defaults — it does not ask. Without a TTY, --force is also required.",
  },
  "--type": {
    when: "Pass it when auto-detection is wrong or the repo has several stacks (a monorepo).",
    effect: "Selects which project-types/<type>/ workflows are installed and which build file version_manager keeps in sync (pubspec.yaml, package.json, build.gradle, pyproject.toml, Cargo.toml ...).",
    omitted: "Detected from marker files in the repo root (pubspec.yaml → flutter, build.gradle → spring, Cargo.toml → rust, package.json → node/react ...). Nothing detected → basic (version.yml only).",
    example: "npx projectops --mode full --force --type spring,react",
    caution: "The first type is the primary one. Do not change types after setup.",
  },
  "--project-version": {
    when: "Only for a repo that has no version.yml yet and where the detected version is wrong.",
    effect: "Sets the starting version written into version.yml.",
    omitted: "Read from the build file (pubspec.yaml, package.json ...); an existing version.yml value is always kept.",
    example: "npx projectops --mode full --force --project-version 1.0.0",
  },
  "--paths": {
    when: "Monorepos where a stack lives in a subfolder (app/, client/ ...).",
    effect: "Writes project_paths into version.yml; version_manager then syncs the version file inside that folder and workflow path filters point at it.",
    omitted: "Every type is assumed to be at the repo root.",
    example: 'npx projectops --mode full --force --type flutter,react --paths "flutter=app,react=client"',
    caution: "Each folder must exist inside the repo. Absolute paths and '..' are rejected.",
  },
  "--intent": {
    when: "Rarely needed. It only matters for interactive questions and for deriving --deploy / --publish.",
    effect: "app → deploy asked, publish skipped; library → publish asked, deploy forced to none; both → both asked; none → neither; manual → both asked one by one. Stored as options.intent.",
    omitted: "Inferred from --deploy and --publish (or from the stored version.yml values).",
    example: "npx projectops --mode full --force --intent library --publish npm",
  },
  "--deploy": {
    when: "Set it when the app is deployed by this repo. Library repos use --publish instead.",
    effect: "docker-ssh installs the SSH + Docker server deploy workflows (the one deploy of --deploy-style, plus PR-PREVIEW for spring/python; for rust the default only with a Dockerfile). vercel installs the Vercel deploy workflow. none installs no deploy workflow. Mobile types (flutter, react-native-expo) ignore it — their store deploy workflows are part of the type. react-native (bare) has no workflows yet.",
    omitted: "docker-ssh for server stacks, none for mobile apps and library repos.",
    example: "npx projectops --mode full --force --type spring --deploy vercel",
    caution: "docker-ssh workflows need server secrets (SERVER_HOST, SERVER_USER, SERVER_PASSWORD or SSH_KEY, DOCKERHUB_*). Until they are registered the workflows fail — the completion summary lists the missing secrets.",
  },
  "--deploy-style": {
    when: "Set it when the server must stay up during a deploy (nginx or traefik), or to go back to the single container (simple).",
    effect: "simple replaces one container and the service stops meanwhile. nginx (spring only) and traefik (spring, react, python) start the new version beside the old one and then switch. Installs that deploy with its push trigger on and turns the others off. A type without the style uses its single container deploy. Stored as options.deploy_style.",
    omitted: "simple for new installs; an existing install without the key keeps every deploy workflow as it is.",
    example: "npx projectops --mode full --force --type spring,react --deploy-style traefik",
    caution: "traefik needs a running Traefik container on the server and a reverse proxy pointing at it. A deploy workflow you edited is kept as it is; the run warns when it would deploy as well.",
  },
  "--publish": {
    when: "Set it when the repo is a library published to a package registry.",
    effect: "nexus installs NEXUS-CI and NEXUS-PUBLISH (spring); npm installs NODE-NPM-PUBLISH (needs NPM_TOKEN); github-packages installs GITHUB-PACKAGES-PUBLISH (spring); crates installs RUST-CRATES-PUBLISH (rust, needs CARGO_REGISTRY_TOKEN); github-release installs RUST-BINARY-RELEASE (rust). Several values are allowed.",
    omitted: "No publish workflow.",
    example: "npx projectops --mode workflows --force --type node --publish npm",
  },
  "--release-branch": {
    when: "Only to deploy from another branch than deploy, or to keep the develop flow (pass the default branch name).",
    effect: "Writes metadata.release_branch. Another branch than the default branch (layout A): the release PR runs on PRs into it from the default branch, and the version bump safety net, README version, issue closing and every deploy or publish workflow run on pushes to it; the README version and the bump are also carried back to the default branch; development_branch is written as the default branch and deploy_trigger_branch as this branch for older skills. The default branch itself (layout B): the develop > default layout, files identical to installs before this option. Full and workflows runs create the deploy branch from origin/<default> and push it once the release workflow is on the default branch on origin (else the summary prints the command); --no-create-branch turns that off.",
    omitted: "New installs: deploy (layout A), or layout B when the default branch is itself named deploy. Existing installs keep their stored layout; an install with no branch keys stays develop > default.",
    example: "npx projectops --mode workflows --force --release-branch deploy",
    caution: "Switching an existing develop > main repo to layout A: merge develop into the default branch, create deploy from it, and retarget open PRs. Nothing is deleted automatically.",
  },
  "--development-branch": {
    when: "Only with the develop flow (--release-branch equal to the default branch) and a development branch not named develop.",
    effect: "Writes metadata.development_branch (and the old deploy_branch with the same value) and rewrites develop in the installed workflows (release PR head, CI triggers, PR summary base).",
    omitted: "develop.",
    example: "npx projectops --mode full --force --release-branch main --development-branch dev",
    caution: "Rejected when the deploy branch is another branch than the default branch: that layout has no development branch.",
  },
  "--no-create-branch": {
    when: "Agents and CI that must not push branches to origin.",
    effect: "The deploy branch (layout A) and the development branch (layout B) are not created; the summary prints the command to run.",
    omitted: "Layout A creates the deploy branch once the release workflow is on the default branch on origin; layout B creates the development branch when the layout was chosen in this run (or with --create-development-branch).",
    example: "npx projectops --mode full --force --no-create-branch",
  },
  "--deploy-trigger-branch": {
    when: "Deprecated: use --release-branch.",
    effect: "Same as --release-branch.",
    omitted: "See --release-branch.",
  },
  "--deploy-branch": {
    when: "Deprecated: use --development-branch.",
    effect: "Same as --development-branch, except that together with --deploy-trigger-branch it may still give the develop > main > deploy three-branch layout.",
    omitted: "See --development-branch.",
    caution: "Despite the name this is the development branch (head of the release PR), not the branch that deploys.",
  },
  "--create-development-branch": {
    when: "Agents and CI integrating a repo that has no development branch yet. Interactive runs ask instead.",
    effect: "After the install, checks the development branch (--development-branch, default develop). Exists locally or on origin: nothing is done. Missing: creates it from the repository default branch (no checkout) and pushes it with git push -u origin <branch>. The result (created, skipped or failed) is printed in the completion summary and recorded in .github/.projectops/logs/ and the migration guide checklist.",
    omitted: "The branch is never created or pushed; the completion summary lists it as a manual step with the command to run.",
    example: "npx projectops --mode full --force --create-development-branch",
    caution: "It pushes to the remote and never asks for credentials (terminal, askpass and ssh password prompts are turned off for that push), so a remote that needs a login fails at once instead of waiting. A failed push (credentials, network, no origin) does not fail the run: the exit code stays 0 and the summary prints the command to run yourself.",
  },
  "--issue-comment-language": {
    when: "Set auto when issues arrive in more than one language, for example English contributors in a Korean repo.",
    effect: "Writes metadata.template.options.issue_comment_language; the issue helper writes its comment in that language. auto = Korean for a Korean title, English otherwise. The branch heading is translated too and the old Korean block stays hidden for the build workflows.",
    omitted: "Stored value, else repo: the comment follows --language, with the Korean branch heading as before.",
    example: "npx projectops --mode version --force --issue-comment-language auto",
    caution: "Use --mode version or full; --mode workflows keeps the existing version.yml and ignores it.",
  },
  "--language": {
    when: "Set it only to change the language of an existing repo or to start a new repo in Korean.",
    effect: "Chooses the language of the issue/PR templates and bot comments written into the repo, and of the comments inside version.yml.",
    omitted: "New installs: en. Existing installs keep the stored value (ko if none was stored).",
    example: "npx projectops --mode full --force --language ko",
    caution: "This is not the language of the CLI screen — that is --lang.",
  },
  "--label-style": {
    when: "Only when the repo already uses one label naming and you must keep it.",
    effect: "Writes the label definitions (.github/config/issue-labels.yml) and the label names used inside the installed workflows in that style: en = 'status: todo', 'status: done'; ko = the legacy Korean names (작업전, 작업완료). Workflows and skills accept both. Labels are created in GitHub by running the PROJECT-COMMON-SYNC-ISSUE-LABELS workflow once.",
    omitted: "New installs: en. Existing installs keep ko unless a value is stored.",
    example: "npx projectops --mode full --force --label-style ko",
  },
  "--secret-backup": {
    when: "Only if you want GitHub Secrets copied to your own server over SSH.",
    effect: "Installs PROJECT-COMMON-SECRET-FILE-UPLOAD, which runs on pushes to the development branch and needs SERVER_HOST, SERVER_USER and SERVER_PASSWORD.",
    omitted: "Not installed.",
    example: "npx projectops --mode workflows --force --secret-backup",
  },
  "--ai-summary": {
    when: "Leave the default unless you want no automatic PR comment.",
    effect: "Installs PROJECT-COMMON-AI-PR-SUMMARY, which comments a change summary on work PRs into the development branch. It works with no extra setup; registering an AI key (GEMINI_API_KEY, GROQ_API_KEY, ...) makes the wording better.",
    omitted: "Installed (or kept as stored).",
    example: "npx projectops --mode workflows --force --no-ai-summary",
  },
  "--coderabbit": {
    when: "Pass --coderabbit only if the team uses CodeRabbit for pull request code review.",
    effect: "Copies .coderabbit.yaml to the repo root. Only --mode full installs it. If the file already exists it is overwritten and the old one is saved as .coderabbit.yaml.bak. This is the PR review bot only; release notes are generated separately (PR body → AI key → commit analysis) and do not need it.",
    omitted: "Off, unless version.yml already stores code_review.coderabbit: true (a stored choice is kept). The wizard asks interactively; non-interactive runs never turn it on by themselves.",
    example: "npx projectops --mode full --force --coderabbit",
    caution: "CodeRabbit needs its GitHub app installed and granted access to the repo (https://coderabbit.ai). Without the app the file does nothing and no review comments appear.",
  },
  "--projects-sync": {
    when: "Only if the repo uses a GitHub Projects board whose Status column should follow issue labels.",
    effect: "Installs PROJECT-COMMON-PROJECTS-SYNC-MANAGER. It needs the secret _GITHUB_PAT_TOKEN and the repository variable PROJECT_URL; without them it fails on every label change.",
    omitted: "Not installed for new installs; kept if it is already installed.",
    example: "npx projectops --mode workflows --force --projects-sync",
  },
  "--issue-assignment": {
    when: "Open-source repos where outside contributors pick up issues labeled 'good first issue' or 'help wanted'.",
    effect: "Installs PROJECT-COMMON-ISSUE-ASSIGNMENT and .github/scripts/issue_assignment.cjs. A '/assign' comment on such an issue assigns the commenter (the owner and bots are never assigned) unless the issue carries a blocking label, the person is over their limit of open claims without a linked pull request (1 before their first merged pull request, 2 after; owner, collaborators and members exempt) or it was released from them twice; '/unassign' gives it back. Once a day a claim gets one reminder on day 5 and is released with a comment on day 7, never sooner than 2 days after that reminder, if no open pull request is linked; issues labeled pinned, and claims of the owner, collaborators and members, are left alone. Only with issue_assignment_close_idle_prs: true, a claimed pull request waiting on its author (draft, changes requested, failing checks) with no commit or comment from them for 14 days is labeled stale and closed 7 days after that notice, releasing the issue; one waiting on review never goes stale. A claimed pull request closed without merge releases the issue at the next daily pass. A pull request that links a free issue its author did not claim assigns it to them; if the issue is taken, they are over their limit or they were unassigned from it before, the pull request is labeled 'needs issue assignment' (never closed for it) and gets the issue once it is free. Owner, collaborators, members and bots are left alone. The numbers and labels are the optional issue_assignment_* keys. Needs no secret: it runs with GITHUB_TOKEN (issues and pull-requests: write, contents read; the daily pass also reads checks and statuses). Pull requests are read by the daily pass (no pull request event triggers it), so no pull request code is ever checked out.",
    omitted: "Not installed for new installs; kept if it is already installed.",
    example: "npx projectops --mode workflows --force --issue-assignment",
    caution: "The bot comments on public issues in English. The two labels must exist; create them first if the repo has none.",
  },
  "--ci-minutes-saver": {
    when: "Private repos that pay for GitHub Actions minutes.",
    effect: "Writes metadata.template.options.ci_minutes_saver: true and installs these workflows changed: FLUTTER-CI, PYTHON-CI and SPRING-NEXUS-CI drop the push trigger (PR only) and skip PRs that change only docs (**/*.md, docs/**, LICENSE); FLUTTER-CI also turns the iOS (macOS runner) build off unless run manually with enable_ios; REACT-CI (push only) skips docs-only pushes; SECRET-FILE-UPLOAD runs only on manual dispatch. Later updates keep the setting. --no-ci-minutes-saver removes it.",
    omitted: "Off: the workflows are installed unchanged.",
    example: "npx projectops --mode workflows --force --ci-minutes-saver",
    caution: "Direct pushes to the development branch no longer run CI. If a CI check is a required status check, a docs-only PR waits for it forever; mark it not required or drop the paths-ignore line. An already installed SECRET-FILE-UPLOAD is never rewritten by updates (it holds the repo's server folder), so on an existing repo remove its push trigger by hand.",
  },
  "--remove-legacy": {
    when: "After an update printed 'retired workflows are still installed' (or doctor listed them) and the new workflow is working.",
    effect: "Renames retired old-generation workflows (for example PROJECT-SPRING-SYNOLOGY-*, PROJECT-COMMON-RELEASE-PUBLISH) to *.yaml.bak so they stop running. Delete the .bak to restore.",
    omitted: "Retired workflows are left in place and only listed in the completion summary and in doctor. Plain renames that have an identical replacement are neutralised automatically; deploy pipelines are never touched without this flag.",
    example: "npx projectops --mode workflows --force --remove-legacy",
    caution: "Old deploy workflows may be the repo's only live deployment. Check that the replacement works first.",
  },
  "--force": {
    when: "Always, from an agent or CI.",
    effect: "Skips every confirmation (including the breaking-changes warning) and uses defaults for anything not given as a flag. Files you modified are NOT overwritten: they are kept and a copy of the new template is saved in .github/.projectops/incoming/ for you to diff.",
    omitted: "Confirmation prompts appear when a TTY is attached; without a TTY the command stops with an error asking for --force.",
    example: "npx projectops --mode workflows --force",
    caution: "Idempotent: running it again changes nothing that is already current.",
  },
  "--lang": {
    when: "Rarely. Only to force the language of the terminal output.",
    effect: "Changes the language of CLI messages (not of files written into the repo).",
    omitted: "System language; en in CI and whenever --force is given.",
    example: "npx projectops --mode doctor --lang ko",
  },
  "--template": { when: "Only when you want templates newer than the installer you run.", effect: "latest takes the templates of the main branch, the behavior before 4.218.0.", omitted: "Templates of the installer's own version.", example: "npx projectops@latest --template latest" },
  "--allow-downgrade": { when: "You deliberately go back to an older version.", effect: "Lets an older installer write over a later install.", omitted: "The run stops and writes nothing.", example: "npx projectops@4.218.0 --allow-downgrade" },
  "--json": {
    when: "With --mode options, whenever a program or agent reads the output.",
    effect: "Prints the full option table as JSON instead of text. No files are written.",
    omitted: "Human-readable text.",
    example: "npx projectops --mode options --json",
  },
  "--version": { when: "To learn which projectops release is running.", effect: "Prints the package version and exits. Writes nothing.", omitted: "-", example: "npx projectops --version" },
  "--help": { when: "To read the short human help.", effect: "Prints the help text and exits. Writes nothing. For agents, --mode options --json is more complete.", omitted: "-", example: "npx projectops --help" },
};

export const KEY_DETAILS = {
  "version": { when: "Read it to know the current version. Edit by hand only when asked to change the version.", effect: "version_manager syncs this value into pubspec.yaml / package.json / build.gradle / pyproject.toml / Cargo.toml ...", omitted: "Created from the build file at install." },
  "version_code": { when: "Do not edit.", effect: "Build number. +1 on every release; used by Android release builds (iOS and test builds use build_number.py).", omitted: "1" },
  "project_types": { when: "Set by the wizard. Do not change after setup.", effect: "Decides which type workflows run and which build files are synced. The first entry is primary.", omitted: "Detected at install." },
  "project_paths": { when: "Monorepos only.", effect: "Maps a type to its subfolder so version sync and workflow path filters look there.", omitted: "Every type at the repo root." },
  "metadata.default_branch": { when: "Do not edit unless the repository default branch was renamed.", effect: "The branch whose pushes deploy and publish. Workflows trigger on it.", omitted: "main" },
  "metadata.development_branch": { when: "Only if the development branch is not develop (layout with a development branch).", effect: "Head of the release PR; workflows rewrite their develop references to this name.", omitted: "develop", caution: "Old name deploy_branch is read when this key is missing. The wizard writes both with the same value; keep them equal if you edit by hand." },
  "metadata.template.options.intent": { when: "Leave as is.", effect: "Remembers the project kind so a re-run does not ask the deploy questions again.", omitted: "Inferred from deploy and publish." },
  "metadata.template.options.deploy": { when: "Edit via --deploy, not by hand.", effect: "Which deploy workflow family is installed on the next update (docker-ssh, vercel, none).", omitted: "docker-ssh for server stacks." },
  "metadata.template.options.deploy_style": { when: "Edit via --deploy-style, not by hand.", effect: "Which server deploy runs on push (simple, nginx, traefik).", omitted: "Every deploy workflow stays as it is." },
  "metadata.template.options.publish": { when: "Edit via --publish.", effect: "Which registry publish workflows are installed on the next update.", omitted: "[]" },
  "metadata.template.options.secret_backup": { when: "Edit via --secret-backup.", effect: "Whether the secret backup workflow is installed.", omitted: "false" },
  "metadata.template.options.semver_auto": { when: "Set false only if you want every release to be a patch bump.", effect: "true: the release PR and direct pushes to the default branch pick the bump from commit titles ('type!:' major, 'feat:' minor, otherwise patch). false: always patch.", omitted: "true (also for existing installs when the key is missing).", caution: "A repo that switches from patch-only to true can jump a minor version on its next release; the update summary warns about it." },
  "metadata.template.options.close_on_release": { when: "Set false to keep finished issues open after a release.", effect: "A release merge closes issues that carry the done label and are referenced by a release commit.", omitted: "true for new installs; off (key missing) for existing installs." },
  "metadata.template.options.issue_comment_language": { when: "Edit via --issue-comment-language.", effect: "Language of the comment the issue helper adds to new and retitled issues.", omitted: "repo: follows options.language." },
  "metadata.template.options.language": { when: "Edit via --language.", effect: "Language of issue/PR templates, bot comments and version.yml comments.", omitted: "en for new installs, ko for existing ones." },
  "metadata.template.options.deploy_trigger_branch": { when: "Do not edit; use --release-branch.", effect: "Old name of metadata.release_branch when that is a separate branch: the installed deploy and release workflows trigger on it instead of the default branch.", omitted: "The default branch." },
  "metadata.release_branch": { when: "Edit via --release-branch.", effect: "Decides the release layout: another branch than default_branch = default branch > deploy branch (no develop); equal to default_branch = develop > default branch. Every release and deploy workflow follows it.", omitted: "Existing installs without it keep develop > default (or what deploy_trigger_branch says).", caution: "A hand edit takes effect on the next npx projectops run, which rewrites the workflows." },
  "metadata.template.options.ci_minutes_saver": { when: "Edit via --ci-minutes-saver / --no-ci-minutes-saver.", effect: "Installs the CI workflows in their Actions-minutes-saving form (see --ci-minutes-saver).", omitted: "false: workflows unchanged." },
  "metadata.template.options.label_style": { when: "Edit via --label-style.", effect: "Status label names (en 'status: todo' or legacy ko).", omitted: "en for new installs, ko for existing ones." },
  "metadata.template.options.projects_sync": { when: "Edit via --projects-sync.", effect: "Whether the Projects status sync workflow is installed.", omitted: "false for new installs; kept if installed." },
  "metadata.template.options.issue_assignment": { when: "Edit via --issue-assignment / --no-issue-assignment.", effect: "Whether the issue claiming (/assign) workflow is installed.", omitted: "false for new installs; kept if installed." },
  "metadata.template.options.issue_assignment_claim_days": { when: "Set it only to give contributors more or less time to open a pull request (a draft counts).", effect: "The welcome comment names the release time (UTC) this many days after the claim, and the daily pass releases a claim this old with no open linked pull request, with a comment, once the reminder has had its grace time.", omitted: "7" },
  "metadata.template.options.issue_assignment_reminder_days": { when: "Set it to move the reminder, or 0 to drop the early one.", effect: "The daily pass posts one reminder comment, with the release time, on this day of a claim that has no open linked pull request yet. A release always follows a reminder, at least claim_days minus reminder_days later (2 days when reminder_days is 0 or not below claim_days; the reminder then comes on the claim day).", omitted: "5" },
  "metadata.template.options.issue_assignment_newcomer_limit": { when: "Set it to let first-time contributors hold more claims at once, or 0 for no limit.", effect: "A /assign from someone with no merged pull request in the repo is refused, with a list of their claims, when they already hold this many open claims without a linked pull request. Owner, collaborators and organization members are exempt.", omitted: "1" },
  "metadata.template.options.issue_assignment_contributor_limit": { when: "Set it to change the limit for people who already had a pull request merged, or 0 for no limit.", effect: "Same check as issue_assignment_newcomer_limit for someone with at least one merged pull request in the repo.", omitted: "2" },
  "metadata.template.options.issue_assignment_close_idle_prs": { when: "Set it to true only when the bot may comment on and close contributors' pull requests.", effect: "The daily pass handles idle claimed pull requests with the pr_idle_days and pr_close_days keys. While false it never labels, comments on or closes a pull request for being idle.", omitted: "false" },
  "metadata.template.options.issue_assignment_pr_idle_days": { when: "Set it to give contributors more or less time to answer review, fix failing checks or finish a draft.", effect: "The daily pass labels a claimed pull request stale, with a comment naming the closing time, when it waits on its author (draft, changes requested and review not asked again, failing checks) and has had no commit or comment from them for this many days. A pull request waiting on review never goes stale.", omitted: "14" },
  "metadata.template.options.issue_assignment_pr_close_days": { when: "Set it to change how long a stale pull request stays open.", effect: "A stale pull request with still no commit or comment from its author this many days after the bot's stale notice, and with the same head commit, is closed with a comment, and the issue it claimed is released. Author activity removes the label and restarts the clock.", omitted: "7" },
  "metadata.template.options.issue_assignment_pin_label": { when: "Set it when the repo already uses another label for claims that may stay open long on purpose.", effect: "Issues carrying this label are skipped by the daily pass: no reminder, no release, and the pull request that claims one never goes stale.", omitted: "pinned" },
  "metadata.template.options.issue_assignment_blocking_labels": { when: "Set it when the repo marks issues that are not ready with other labels.", effect: "A /assign or free-form claim on an issue carrying one of these labels gets a not-ready reply and no assignment. With label_style ko, the Korean names of status: on hold and status: feedback are added.", omitted: "needs triage, status: on hold, status: feedback", example: 'issue_assignment_blocking_labels: ["needs triage", "needs discussion"]' },
  "metadata.template.options.app_release": { when: "Set true by hand for repos whose releases go through App Store / Play Store review.", effect: "The deploy skill (pro-changelog-deploy) treats releases as going through store review: release notes get a review warning banner and are checked more strictly, and the release PR always waits for manual approval instead of automerging.", omitted: "Not set. Never enabled automatically.", caution: "Do not set it on repos that do not ship to a store." },
  "metadata.template.options.excluded_workflows": { when: "Add a file name to stop the update from ever installing that template workflow.", effect: "Listed files are skipped on install and update. Files you deleted yourself are also not restored; a copy of the template is kept in .github/.projectops/incoming/.", omitted: "[]", example: 'excluded_workflows: ["PROJECT-COMMON-TEMPLATE-UTIL-VERSION-SYNC.yml"]' },
  "metadata.template.options.store_locales": { when: "Set it when the store listing has several languages and release notes must not be one Korean text copied into all of them. Likely needed when the repo already has DELIVER_LOCALES with 2+ languages in a workflow or Fastfile, 2+ android/fastlane/metadata/android/<lang> folders, or 2+ release-notes/<lang> folders; an update (npx projectops) then prints a notice on the completion screen and a checklist item in the migration guide, without writing this key.", effect: "Turns on per-language store release notes (Play Console 'Release notes', App Store 'What's New'). The first entry is the default language. Each other language uses the text in store_notes[<language>] of that version in CHANGELOG.json; a language without text gets the default-language text, because the stores reject an empty What's New.", omitted: "Off: the same text is used for every store language, as before (also when DELIVER_LOCALES lists several languages: they all get that one text).", example: 'store_locales: ["ko-KR", "en-US", "ja-JP", "zh-CN"]' },
  "metadata.template.options.store_locales_ios": { when: "Set it only when the App Store listing has a different set of languages than Google Play.", effect: "The App Store uses this list instead of store_locales (same rules: first entry is the default language, a language without text gets the default-language text). Needed because fastlane deliver ACTIVATES every language folder the app version does not have, so a language the App Store listing lacks would be added to the app.", omitted: "The App Store uses store_locales.", example: 'store_locales_ios: ["ko-KR", "en-US"]' },
  "metadata.template.options.store_locales_play": { when: "Set it only when Google Play has a different set of languages than the App Store.", effect: "Google Play uses this list instead of store_locales (same rules).", omitted: "Google Play uses store_locales.", example: 'store_locales_play: ["ko-KR", "en-US", "ja-JP"]' },
  "metadata.template.options.release_gate.workflow": { when: "Set it when every store release must first pass a check of this repo (an end-to-end test, a smoke test on an emulator) and the check must survive template updates.", effect: "The next full or workflows run writes two jobs into PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD, PROJECT-FLUTTER-IOS-TESTFLIGHT, PROJECT-REACT-NATIVE-EXPO-ANDROID-PLAYSTORE-CICD and PROJECT-REACT-NATIVE-EXPO-IOS-TESTFLIGHT (its release builds; its test builds stay ungated): release-gate calls the named workflow with secrets: inherit, and the first build job waits for it, so a failed gate stops the build and the upload. The gate runs on every run of those workflows, manual runs included; do not make it skip itself on workflow_dispatch, because an automatic release merged with the default token also arrives as workflow_dispatch. Emergency bypass: set the repository variable RELEASE_GATE_BYPASS_REASON; the gate is skipped and the reason is written to the run summary. Updates keep the key and warn when the file is missing, has no workflow_call trigger, or a store workflow you edited does not call it.", omitted: "No gate: the store workflows are installed exactly as before.", caution: "A missing file is still called on purpose: GitHub then refuses to start the store workflows instead of releasing ungated. The gate gets at most the permissions of the store workflow that calls it; inside it github.workflow is the caller's name, so a concurrency group built from it would wait on its own caller. Firebase App Distribution, self-hosted APK and test-build workflows are not gated.", example: 'release_gate: { workflow: "PROJECT-RELEASE-GATE.yaml" }' },
  "metadata.template.options.code_review.coderabbit": { when: "Edit via --coderabbit / --no-coderabbit.", effect: "Whether .coderabbit.yaml is installed by --mode full. PR review bot only; unrelated to release notes.", omitted: "false" },
  "metadata.template.options.code_review.ai_summary": { when: "Edit via --ai-summary.", effect: "Whether the AI PR summary workflow is installed.", omitted: "true" },
  "metadata.template.options.changelog.provider": { when: "Leave the default. Set only to force one generator.", effect: "Release notes: the PR body is used as is when it already has notes; otherwise a registered AI key (GEMINI_API_KEY, GROQ_API_KEY, MISTRAL_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY) is used; otherwise the commit analysis, which always works and costs nothing. 'copilot' consumes Copilot premium requests, so it is only used when set here.", omitted: "commit (an AI key is still picked up automatically)." },
  "metadata.template.options.test_build_notes": { when: "Set it only to drop a section or change how many commits testers see.", effect: "Every test build (Flutter Android test APK to Firebase, Flutter iOS test TestFlight, Expo Android test APK to Firebase) writes the same notes in the repo language: build (title with build number and version, branch, short commit and date), issue (number, title, link; only when the branch has an issue) and changes (branch commits since the development branch, or since the default branch when building the development branch; the CHANGELOG entry on the default branch). Cut by whole lines to the platform limit.", omitted: "sections [build, issue, changes], max_changes 20.", example: 'test_build_notes: { sections: [build, changes], max_changes: 10 }' },
  "metadata.template.options.knowledge": { when: "Set it when the team keeps a knowledge folder that a brain (team or personal) syncs, and wants a durable note per issue.", effect: "With enabled: true, the pro-brain skill (projectops-extras) writes notes with decisions, reasons and cautions into path, committed with the work: per issue after pro-report (capture issue-end, the default), per change set at the end of a session or after a feature commit (session-end), per merge into the default branch (merge), or only when asked (manual). Its onboarding sets capture, claude_md (file holding the agent rule block, or declined) and, when the team runs a shared brain server, team_brain (non-secret name, URL and token contact; a personal GBrain is detected per machine and never written here). The wizard never writes or changes this block; updates copy it back verbatim.", omitted: "Off: pro-brain stops with one line, pro-report does not point to it.", example: 'knowledge: { enabled: true, path: "knowledge/", capture: "issue-end" }' },
  "metadata.template.options.merge_gate": { when: "Set it when the team requires a code-consult record in every code PR.", effect: "With code_consult: true, pro-github merge-pr refuses (code code_consult_missing) a PR with no code-consult record in its text or a comment (a line naming code-consult with its outcome, English or Korean, e.g. 'code-consult: found N, fixed N, left N'). Release and sync PRs (head is the default or development branch) and PRs that change documents or pictures only are not asked. merge-pr --reason merges anyway and posts the reason on the PR. The web merge button and workflows are not affected. The wizard never writes this block; updates copy it back verbatim.", omitted: "off.", example: 'merge_gate: { code_consult: true }' },
  "metadata.template.options.evidence": { when: "Set it only to make the evidence check stricter (block), lighter (off) or narrower (kinds).", effect: "pro-github finish-issue --outcome done looks for result evidence in the issue comments (the issue body does not count): an image, a recording link, a workflow run link, a log excerpt, a test result table, or an explicit 'Evidence: none — <reason>' line. warn adds a warning and still closes; block refuses to close with code evidence_missing and changes nothing; off skips the check. With a Done when section, a line without its proof refuses at warn and block (code lines_missing) and a line marked Deferred keeps the issue open. kinds limits which evidence counts. An issue that looks like a UI change (label, title tag, UI file path or a screenshot/gif line in Done when) and has no picture, GIF or recording in its comments only gets a visual_evidence_recommended warning at warn or block; it is never refused for that. pro-github evidence-gaps lists closed done issues without evidence using the same kinds. The wizard never writes this block; updates copy it back verbatim.", omitted: "warn with every kind.", example: 'evidence: { level: block, kinds: [image, run_link, test_table] }' },
  "metadata.template.options.changelog.base_url": { when: "Only with provider ollama.", effect: "Base URL of the Ollama server (OpenAI-compatible, ending in /v1).", omitted: "" },
};

// Common tasks → commands to run as is. Keeps agents from combining options wrong.
export const RECIPES = [
  { goal: "Install everything in a new repo (stack auto-detected)", command: "npx projectops --mode full --force", note: "Add --type spring,react for several stacks." },
  { goal: "Update an existing install to the newest templates", command: "npx projectops --mode full --force", note: "Files you modified are kept; read .github/.projectops/incoming/ and the completion summary for what was skipped." },
  { goal: "Refresh only the workflows, scripts and config", command: "npx projectops --mode workflows --force", note: "version.yml is not regenerated; only its deploy block and branch keys are updated." },
  { goal: "See the state of an install and the repository settings (read-only)", command: "npx projectops --mode doctor", note: "Add GITHUB_TOKEN=... to also check repository settings." },
  { goal: "Read every option with values, defaults and effects", command: "npx projectops --mode options --json" },
  { goal: "Install the CodeRabbit PR review config", command: "npx projectops --mode full --force --coderabbit", note: "Needs the CodeRabbit GitHub app; overwrites an existing .coderabbit.yaml (backup saved as .bak)." },
  { goal: "Never install a template workflow again", command: "Add its file name to metadata.template.options.excluded_workflows in version.yml", note: "Delete the installed file too; the update will not bring it back." },
  { goal: "Stop retired workflows from running next to their replacements", command: "npx projectops --mode workflows --force --remove-legacy", note: "Run only after the new workflow is working." },
  { goal: "Keep every release a patch bump", command: "Set metadata.template.options.semver_auto: false in version.yml" },
  { goal: "Install everything with the develop flow (the default branch deploys) and create develop in one run", command: "npx projectops --mode full --force --release-branch <default branch>", note: "New installs default to default branch > deploy instead. Pushes develop to origin unless --no-create-branch. Does nothing if it already exists." },
  { goal: "Move an existing develop > main install to main > deploy (no develop)", command: "npx projectops --mode workflows --force --release-branch deploy", note: "Then merge develop into the default branch, create deploy from it and retarget open PRs. Nothing is deleted automatically." },
  { goal: "Install a library publish workflow", command: "npx projectops --mode workflows --force --type node --publish npm", note: "Needs the NPM_TOKEN secret." },
];

// Rules for an agent using this CLI without a person
export const AGENT_RULES = [
  "Always pass an explicit --mode and --force. Without --force and without a TTY the command stops; with --mode interactive it needs a human.",
  "Read before you write: run --mode doctor (state) and --mode options --json (this table). Both are read-only and need no network.",
  "Only flags you pass, the stored version.yml values and the defaults decide anything — nothing is asked. Check the 'omitted' text of a flag before relying on its default.",
  "Your edits are safe: a workflow you changed is kept as is, and a copy of the new template goes to .github/.projectops/incoming/. Compare with: diff -u .github/workflows/<file> .github/.projectops/incoming/<file>.",
  "After a run read the completion summary on stderr: it lists kept files, retired workflows still installed, workflows not installed, placeholders that still need a value (__NAME__) and secrets that must be registered.",
  "Every run is recorded in .github/.projectops/logs/ (.log for people, .jsonl for programs). Read the newest .log to see why something was decided. Never edit those files.",
  "Exit code 0 means the run completed (doctor also returns 0 when it finds things to look at). 1 means invalid arguments or a failed run; the message says which.",
  "Never delete .github/.projectops/baseline.json: it is how the next update tells your edits from template changes.",
];

export const OUTPUT_FILES = [
  { path: "version.yml", written_by: "full, version", note: "Regenerated on every full/version run from the stored values plus flags. Options and top-level keys the wizard does not generate itself (for example options.issue_helper) are kept verbatim, comments included; legacy keys (nexus, npm_publish, synology, project_type) are converted to their new form and not kept; a malformed block is dropped rather than copied. workflows mode does not touch version.yml." },
  { path: ".github/workflows/PROJECT-*.yaml", written_by: "full, workflows", note: "Installed per type and options. A file you modified is kept." },
  { path: ".github/scripts/, .github/config/, .github/util/", written_by: "full, workflows", note: "Helper scripts used by the workflows." },
  { path: ".github/ISSUE_TEMPLATE/, PULL_REQUEST_TEMPLATE.md", written_by: "full, issues", note: "Language follows options.language." },
  { path: ".coderabbit.yaml", written_by: "full (only with --coderabbit)", note: "Overwritten with a .bak backup if present." },
  { path: ".github/.projectops/AGENT-GUIDE.md", written_by: "full, version, workflows", note: "Short guide for AI agents working in the repo. Regenerated on every update." },
  { path: ".github/.projectops/baseline.json", written_by: "full, workflows", note: "Hashes of what was installed. Tracked by git; do not delete." },
  { path: ".github/.projectops/incoming/", written_by: "full, workflows", note: "New template copies of files that were kept or not installed. Not tracked by git." },
  { path: ".github/.projectops/logs/", written_by: "full, workflows", note: "Run log and event trace. Not tracked by git." },
];

export function buildSchema(packageVersion = "") {
  return {
    tool: "projectops",
    packageVersion,
    schemaVersion: SCHEMA_VERSION,
    usage: "npx projectops --mode <mode> [--type csv] [--force] ...   (agents: always pass --force and an explicit --mode)",
    modes: MODES,
    flags: FLAGS.map((f) => ({ ...f, ...(FLAG_DETAILS[f.flag] || {}) })),
    versionYml: VERSION_YML.map((k) => ({ ...k, ...(KEY_DETAILS[k.path] || {}) })),
    agentRules: AGENT_RULES,
    recipes: RECIPES,
    outputFiles: OUTPUT_FILES,
    related: {
      diagnose: "npx projectops --mode doctor",
      optionsJson: "npx projectops --mode options --json",
      docs: "https://cassiiopeia.github.io/projectops/",
    },
  };
}

// Human-readable table — printed when not JSON.
export function renderText(schema) {
  const lines = [`projectops ${schema.packageVersion} — options (schema v${schema.schemaVersion})`, "", schema.usage, "", "MODES"];
  for (const m of schema.modes) lines.push(`  ${m.name.padEnd(12)} ${m.description}`);
  const detail = (o) => {
    for (const [label, key] of [["when", "when"], ["effect", "effect"], ["if omitted", "omitted"], ["caution", "caution"], ["example", "example"]]) {
      if (o[key]) lines.push(`      ${label}: ${o[key]}`);
    }
  };
  lines.push("", "RULES FOR AGENTS");
  schema.agentRules.forEach((r, i) => lines.push(`  ${i + 1}. ${r}`));
  lines.push("", "RECIPES");
  for (const r of schema.recipes) lines.push(`  ${r.goal}`, `      ${r.command}`, ...(r.note ? [`      (${r.note})`] : []));
  lines.push("", "FLAGS");
  for (const f of schema.flags) {
    const name = [...(f.aliases ?? [f.alias]), f.flag + (f.value ? ` ${f.value}` : ""), f.negation].filter(Boolean).join(", ");
    const desc = f.deprecated ? `(deprecated) ${f.deprecated}` : f.description;
    const extra = [f.values ? `values: ${f.values.join("|")}` : "", f.default !== undefined ? `default: ${f.default}` : ""].filter(Boolean).join("; ");
    lines.push(`  ${name}`, `      ${desc}${extra ? `  [${extra}]` : ""}`);
    detail(f);
  }
  lines.push("", "VERSION.YML KEYS");
  for (const k of schema.versionYml) {
    const extra = [k.type, k.values ? k.values.join("|") : "", k.default !== undefined ? `default: ${JSON.stringify(k.default)}` : ""].filter(Boolean).join("; ");
    lines.push(`  ${k.path}  [${extra}]`, `      ${k.description}`);
    detail(k);
  }
  lines.push("", "FILES WRITTEN");
  for (const o of schema.outputFiles) lines.push(`  ${o.path}  (${o.written_by})`, `      ${o.note}`);
  return lines.join("\n");
}
