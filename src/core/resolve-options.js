// The single place that decides install option values.
//
// Non-interactive (src/index.js) and interactive (src/commands/interactive.js) use the same result.
// Deciding separately splits the rules: the interactive PR summary choice was lost (aiPrSummary),
// and version mode, which skips questions, left deploy: docker-ssh in mobile-only repos.
// The rule is the same for every option: CLI flag > saved version.yml value > default.
// Interactive uses this result as initial values and overwrites only what the user answered.
import { hasDeployStyleChoice, DEFAULT_DEPLOY_STYLE } from "./deploy-style.js";
import { hasInstalledAutomation, classifiesVersionBumps } from "./installed-automation.js";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { applicableTargets, migrateProvider, defaultDeployTarget } from "./options-ask.js";
import { DEFAULT_CODE_REVIEW_CODERABBIT } from "./constants.js";
import { resolveLabelStyle } from "./label-style.js";
import { resolveRepoLanguage } from "./repo-language.js";
import { resolveReleaseLayout } from "./release-layout.js";
import { readExcludedWorkflows } from "./exclusion-record.js";

// File that marks Projects sync as on when already installed
export const PROJECTS_SYNC_WORKFLOW = ".github/workflows/PROJECT-COMMON-PROJECTS-SYNC-MANAGER.yaml";
// File that marks issue claiming as on when already installed
export const ISSUE_ASSIGNMENT_WORKFLOW = ".github/workflows/PROJECT-COMMON-ISSUE-ASSIGNMENT.yaml";

// Clean up axis values that do not apply to the type. Mobile app or basic alone leaves both axes empty
// and intent settles as none. Kept separate so the same rule can be reapplied to values from questions.
export function normalizeAxes({ deploy, publish, intent, types }) {
  const applicable = applicableTargets(types);
  const outDeploy = deploy !== "none" && !applicable.deploy.includes(deploy) ? "none" : deploy;
  const outPublish = publish.filter((t) => applicable.publish.includes(t));
  const noAxes = types.length > 0 && applicable.deploy.length === 0 && applicable.publish.length === 0;
  return { deploy: outDeploy, publish: outPublish, intent: noAxes ? "none" : intent, applicable };
}

// flags: option-related values from parseArgs (none → {} — interactive initial values)
// existing: parseExisting result or null
// defaultBranch: the repository default branch (detectDefaultBranch), the base of the release layout
// Returns { values, sources } — sources lets the trace record "why this value".
export function resolveOptions({ flags = {}, existing = null, types = [], cwd = ".", defaultBranch = "main" }) {
  const stored = existing?.options ?? {};
  const applicable = applicableTargets(types);
  // Which branch deploys: new installs get default branch > deploy, existing installs keep what they have
  const release = resolveReleaseLayout({ flags, stored, isExisting: !!existing, defaultBranch });

  // Project nature: CLI --intent → saved value. Basis for deriving deploy/publish.
  let intent = flags.intent ?? stored.intent ?? null;
  // Deploy/publish axes: flag → saved value → default (docker-ssh only when applicable).
  let deploy = flags.deployTarget ?? stored.deploy ?? defaultDeployTarget(types, cwd, { isExisting: !!existing });
  let publish = (flags.publishTargets ?? stored.publish ?? []).filter((t) => !flags.publishRemovals?.includes(t));
  // With --intent and no flag for that axis, intent derives the axis (non-interactive)
  if (flags.intent != null) {
    if ((intent === "library" || intent === "none") && flags.deployTarget == null) deploy = "none";
    if ((intent === "app" || intent === "none") && flags.publishTargets == null) publish = [];
  }
  const before = { deploy, publish: [...publish] };
  ({ deploy, publish, intent } = normalizeAxes({ deploy, publish, intent, types }));

  const values = {
    intent, deployTarget: deploy, publishTargets: publish,
    includeSecretBackup: flags.includeSecretBackup ?? stored.secretBackup ?? false,
    // Works with no setup, so on by default
    aiPrSummary: flags.aiPrSummary ?? stored.aiPrSummary ?? true,
    // Installed in a new repo without setup (Secret, PROJECT_URL) it only piles up notices. Existing installs keep it.
    projectsSync: flags.projectsSync ?? stored.projectsSync ?? existsSync(join(cwd, PROJECTS_SYNC_WORKFLOW)),
    // Posts bot comments on public issues, so only a repo that asks for it gets it. Existing installs keep it.
    issueAssignment: flags.issueAssignment ?? stored.issueAssignment ?? existsSync(join(cwd, ISSUE_ASSIGNMENT_WORKFLOW)),
    // Keeps version mode from downgrading an existing full integration record (full wins)
    recordMode: existing?.templateMode === "full" ? "full" : "version",
    // Development branch (metadata.development_branch). Empty = not written (skills fall back to develop).
    // Layout A writes the default branch here so older CLIs and skills still read layout A.
    deployBranch: release.deployBranch,
    // Deploy branch when it is not the default branch. Empty = workflows follow the default branch
    deployTriggerBranch: release.deployTriggerBranch,
    // metadata.release_branch. Empty = not written (an existing install without branch keys stays as it is)
    releaseBranch: release.releaseBranch,
    // Recorded and substituted only when on. When off, install output is byte-identical
    ciMinutesSaver: flags.ciMinutesSaver ?? stored.ciMinutesSaver ?? false,
    // Prevents the bug where null flowed through and was recorded as provider:"null"
    changelogProvider: migrateProvider(stored.changelogProvider) ?? "commit",
    changelogBaseUrl: stored.changelogBaseUrl ?? "",
    codeReviewCoderabbit: flags.codeReviewCoderabbit ?? stored.codeReviewCoderabbit ?? DEFAULT_CODE_REVIEW_CODERABBIT,
    // A stored value is respected. Without the key: on for new installs, and for existing ones only when their
    // workflows already bump by commit title, so an update never changes how versions go up
    semverAuto: stored.semverAuto ?? (!hasInstalledAutomation(cwd) || classifiesVersionBumps(cwd)),
    // Values the wizard does not ask about keep only the saved value (full regeneration drops anything not passed)
    appRelease: stored.appRelease ?? null,
    excludedWorkflows: readExcludedWorkflows(cwd, existing),
    storeLocales: stored.storeLocales ?? null,
    storeLocalesIos: stored.storeLocalesIos ?? null,
    storeLocalesPlay: stored.storeLocalesPlay ?? null,
    // On for new installs only. Existing repos get no key and keep current behavior
    closeOnRelease: stored.closeOnRelease ?? (existing ? null : true),
    // Unset = the repository language, so nothing is written
    issueCommentLanguage: flags.issueCommentLanguage ?? stored.issueCommentLanguage ?? null,
    // New en / existing ko. An update alone never changes existing repo text or labels
    // Existing installs without the key keep every deploy workflow as it is
    deployStyle: hasDeployStyleChoice(types, deploy) ? flags.deployStyle ?? stored.deployStyle ?? (existing ? "" : DEFAULT_DEPLOY_STYLE) : "",
    language: resolveRepoLanguage({ flag: flags.language ?? null, stored: stored.language, existing: !!existing }),
    labelStyle: resolveLabelStyle({ flag: flags.labelStyle ?? null, stored: stored.labelStyle, existing: !!existing }),
  };

  const from = (flagVal, storedVal, flagName) =>
    flagVal != null ? `cli-flag(${flagName})` : (storedVal ? "version.yml(stored value)" : "default");
  const sources = {
    intent: flags.intent != null ? "cli-flag(--intent)"
      : (stored.intent ? "version.yml(stored value)" : "not given, inferred from deploy/publish"),
    deploy: from(flags.deployTarget, stored.deploy, "--deploy"),
    publish: from(flags.publishTargets, stored.publish, "--publish"),
    before, applicable,
    // Asked for (flag or saved) but no selected type has a workflow for it: the caller says so
    droppedPublish: before.publish.filter((t) => !publish.includes(t)),
    // Release layout decision: source (flag, stored, existing, default), notes to print, error that stops the run
    release: { layout: release.layout, source: release.source, notes: release.notes, error: release.error, requested: release.requested },
    // Whether an existing repo had no semver_auto key — the finish screen reports it when the value is on
    semverAutoNewlyOn: !!existing && stored.semverAuto == null,
  };
  return { values, sources };
}

// Values recorded as version.yml options (same names as the resolveOptions result)
// If each entry point (full, version) picked its own, missing options revert to generator defaults (version mode ai_summary false > true)
const TEMPLATE_OPTION_FIELDS = [
  "intent", "deployTarget", "deployStyle", "publishTargets", "includeSecretBackup", "aiPrSummary", "projectsSync", "issueAssignment",
  "changelogProvider", "changelogBaseUrl", "codeReviewCoderabbit", "semverAuto", "appRelease",
  "excludedWorkflows", "storeLocales", "storeLocalesIos", "storeLocalesPlay", "closeOnRelease", "language", "labelStyle", "issueCommentLanguage",
  "deployTriggerBranch", "ciMinutesSaver", "releaseBranch",
];

/** Run context (resolveOptions values spread out) > buildVersionYml templateOptions */
export function toTemplateOptions(context, { mode, optionsDate }) {
  const options = Object.fromEntries(TEMPLATE_OPTION_FIELDS.map((field) => [field, context[field]]));
  return { ...options, templateVersion: context.templateVersion, mode, optionsDate };
}
