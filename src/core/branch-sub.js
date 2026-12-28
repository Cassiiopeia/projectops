// Workflow branch substitution — when the target repo's branch strategy differs from the standard (main/develop),
// replace branch literals in the copied workflows with the configured values.
// For standard values the input is returned as is (no-op) — staying byte-identical to the template keeps
// the isUnchanged skip logic and the "standard repo stays unchanged" contract intact.
//
// Only patterns found by a full survey are substituted (no globs or blanket replace — avoids collateral damage):
//   1) inline trigger:     branches: ["main"] / [develop] / [ develop ] / ["develop"]
//   2) multi-line trigger: "  - main" / "  - develop" alone on a line (trailing comment allowed)
//   3) release guard:      == 'develop'  (RELEASE-CHANGELOG automerge head guard)
//   4) inside a step:      git fetch origin main  (RELEASE-CHANGELOG commit analysis)
//   5) deploy trigger: deploy workflow files only, main > deployTriggerBranch (DEPLOY_TRIGGER_WORKFLOWS below)
//   6) branch check in deploy scripts: [ "$BRANCH" == "main" ] (REACT-CICD allowed-branch check)
//   7) CI minutes saver: with ciMinutesSaver, ci-minutes-sub.js (before branch substitution, on the raw template)
//   8) release landing: development = default branch + deploy trigger branch (main > deploy layout), release workflow
//      files only (RELEASE_LANDING_WORKFLOWS below), main and the default-branch checkout expression > deployTriggerBranch
//  10) deploy style: with deployStyle, deploy-style.js turns the push trigger of server deploys on or off (first, on the raw trigger)
//   9) release gate: with releaseGate (the `uses:` path), release-gate.js turns the `# @release-gate` marker into the gate jobs

import { substituteCiMinutesSaver } from "./ci-minutes-sub.js";
import { substituteReleaseGate } from "./release-gate.js";
import { substituteDeployStyle } from "./deploy-style.js";
import { deployTriggerWorkflows } from "./project-types.js";

// main (default branch) substitutions
function subDefault(s, db) {
  s = s.replace(/^(\s*branches:\s*\[\s*["']?)main(["']?\s*\])/gm, `$1${db}$2`);
  s = s.replace(/^(\s*-\s*)main(\s*(?:#.*)?)$/gm, `$1${db}$2`);
  s = s.replace(/\bgit fetch origin main\b/g, `git fetch origin ${db}`);
  s = s.replace(/"\$BRANCH" == "main"/g, `"$BRANCH" == "${db}"`);
  return s;
}

// develop (development/release head branch) substitutions
function subDeploy(s, dev) {
  s = s.replace(/^(\s*branches:\s*\[\s*["']?)develop(["']?\s*\])/gm, `$1${dev}$2`);
  s = s.replace(/^(\s*-\s*)develop(\s*(?:#.*)?)$/gm, `$1${dev}$2`);
  s = s.replace(/== 'develop'/g, `== '${dev}'`);
  return s;
}

// Workflows that deploy when pushed (exact file name match). Used only in repos that split the default and deploy branches.
// Common workflows (version bump · README version · release notes · issue close) are not here: they follow the default branch.
// Type-owned files come from the registry (deploy_trigger_workflows); a missing file deploys from the default branch.
// Vercel is the only type-independent one
const TYPE_INDEPENDENT_DEPLOY_WORKFLOWS = ["PROJECT-COMMON-VERCEL-DEPLOY.yaml"];
export const DEPLOY_TRIGGER_WORKFLOWS = new Set([...deployTriggerWorkflows(), ...TYPE_INDEPENDENT_DEPLOY_WORKFLOWS]);

// Deploy trigger branch substitution: main in triggers · checkout ref · pull · run conditions
function subDeployTrigger(s, trigger) {
  s = s.replace(/^(\s*branches:\s*\[\s*["']?)main(["']?\s*\])/gm, `$1${trigger}$2`);
  s = s.replace(/^(\s*-\s*)main(\s*(?:#.*)?)$/gm, `$1${trigger}$2`);
  s = s.replace(/^(\s*ref:\s*)main(\s*(?:#.*)?)$/gm, `$1${trigger}$2`);
  s = s.replace(/\bgit pull origin main\b/g, `git pull origin ${trigger}`);
  s = s.replace(/refs\/heads\/main\b/g, `refs/heads/${trigger}`);
  s = s.replace(/"\$BRANCH" == "main"/g, `"$BRANCH" == "${trigger}"`);
  return s;
}

// Workflows that act on a finished release (release PR base, direct-push version guard, README version, issue closing).
// With no development branch, releases are PRs from the default branch into the deploy trigger branch, so the deploy
// branch takes the place main has in the standard layout. Issues close on release, and releases land on the deploy branch.
export const RELEASE_LANDING_WORKFLOWS = new Set([
  "PROJECT-COMMON-RELEASE-CHANGELOG.yaml",
  "PROJECT-COMMON-VERSION-CONTROL.yaml",
  "PROJECT-COMMON-README-VERSION-UPDATE.yaml",
  "PROJECT-COMMON-CLOSE-ISSUES-ON-RELEASE.yaml",
]);

// Label sync belongs to the repository, not to releases: branches.labelSyncBranch, when known, replaces main there
export const LABEL_SYNC_WORKFLOW = "PROJECT-COMMON-SYNC-ISSUE-LABELS.yaml";

// ${{ github.event.repository.default_branch || 'main' }}: the form that means "the release branch" (REPO_DEFAULT has no fallback)
const REPOSITORY_DEFAULT_AS_RELEASE_RE = /\$\{\{\s*github\.event\.repository\.default_branch \|\| 'main'\s*\}\}/g;

export function isReleaseBranchNotDefault(branches) {
  const repositoryDefault = branches?.repositoryDefaultBranch;
  return Boolean(repositoryDefault) && repositoryDefault !== (branches.defaultBranch || "main");
}

// Release landing substitution: deploy trigger patterns + the checkout/push target that reads the repo default branch
function subReleaseLanding(s, trigger) {
  s = subDeployTrigger(s, trigger);
  s = s.replace(REPOSITORY_DEFAULT_AS_RELEASE_RE, trigger);
  return s;
}

// main > deploy layout: no separate development branch, and deploys run from their own branch
export function isDefaultToDeployLayout(branches) {
  const db = branches?.defaultBranch || "main";
  const dev = branches?.deployBranch || "develop";
  const trigger = branches?.deployTriggerBranch || "";
  return Boolean(trigger) && dev === db && trigger !== db;
}

// Returns content with the branch settings (+ CI minutes saver, release gate) applied. Unchanged when branches is unset or standard.
// Two-stage placeholder substitution prevents value collisions (e.g. in a repo whose default branch is develop, the main→develop
// result would otherwise be caught again by the following develop→X substitution).
// filename: limits the deploy trigger substitution to deploy workflow files. Without it, that substitution is skipped.
export function substituteBranches(content, branches = null, filename = "") {
  if (!branches) return content;
  const db = branches.defaultBranch || "main";
  const dev = branches.deployBranch || "develop";
  const trigger = branches.deployTriggerBranch || "";
  let s = String(content);
  if (branches.deployStyle) s = substituteDeployStyle(s, branches.deployStyle, filename);
  if (branches.ciMinutesSaver) s = substituteCiMinutesSaver(s, filename);
  if (branches.releaseGate) s = substituteReleaseGate(s, branches.releaseGate);
  const T_DB = "__PJOPS_DEFAULT__";
  const T_DEV = "__PJOPS_DEPLOY__";
  const T_TRIGGER = "__PJOPS_TRIGGER__";
  const T_LABELS = "__PJOPS_LABELS__";
  const labelSyncBranch = filename === LABEL_SYNC_WORKFLOW ? branches.labelSyncBranch || "" : "";
  if (labelSyncBranch) s = subDefault(s, T_LABELS);
  // 예약 작업은 push 트리거가 없어도 실제 배포 브랜치의 이력만 신뢰
  if (filename.endsWith("-IOS-STORE-QUEUE.yaml")) {
    s = s.replace("ref: refs/heads/main", `ref: refs/heads/${trigger ? T_TRIGGER : T_DB}`);
  }
  // main in deploy workflows goes to the deploy trigger branch, not the default branch (moved out to a placeholder first)
  if (trigger && DEPLOY_TRIGGER_WORKFLOWS.has(filename)) s = subDeployTrigger(s, T_TRIGGER);
  else if (isDefaultToDeployLayout(branches) && RELEASE_LANDING_WORKFLOWS.has(filename)) s = subReleaseLanding(s, T_TRIGGER);
  // Templates read the repository default as the release branch: name the branch when the two differ
  if (isReleaseBranchNotDefault(branches) && RELEASE_LANDING_WORKFLOWS.has(filename)) s = s.replace(REPOSITORY_DEFAULT_AS_RELEASE_RE, T_DB);
  if (dev !== "develop") s = subDeploy(s, T_DEV);
  if (db !== "main") s = subDefault(s, T_DB);
  return s.replaceAll(T_LABELS, labelSyncBranch).replaceAll(T_TRIGGER, trigger).replaceAll(T_DEV, dev).replaceAll(T_DB, db);
}
