// Interactive wizard (UI, 5 layers).
// Testable via io injection. A real run passes the src/ui/prompts.js functions as io.
// The new visual layers (banner/detectionLog/analysisCard/ideStatus/installKind/summary) and the low-level engine (engineIo) are
// "optional members" of io — if a stub omits one, only that layer is skipped and the run contract stays the same.
import { resolveOptions } from "../core/resolve-options.js";
import { detectStoreLocalesHint } from "../core/store-locales-hint.js";
import { join } from "node:path";
import { existsSync, readFileSync } from "node:fs";
import { PATHS } from "../core/paths.js";
import { remove, readEditedText } from "../core/fsutil.js";
import { acquireTemplate, readTemplateVersion } from "../core/assets.js";
import { SHARED_SCRIPTS_DIR_NAME } from "../core/ide/skills-copy.js";
import { detectTypes, detectVersion, detectDefaultBranch, releaseBaseBranch, detectRepoName, makeResolvers } from "../core/detect-fs.js";
import { parseExisting } from "../core/version-yml.js";
import { runBreakingCheck } from "../core/breaking-check.js";
import { runMigrations } from "../core/migrations/index.js";
import { detectOrphanWorkflows, applyOrphanCleanup } from "../core/orphan-workflows.js";
import { resolveProjectPaths, filterExcludedTypes } from "../core/paths-resolve.js";
import { askAllOptionalWorkflows, OPTION_AXES, applicableTargets } from "../core/options-ask.js";
import { createRunTrace, MIGRATION_DIR, writeLogsIgnore, yieldToSignals } from "../core/run-trace.js";
import { appendGuideEntry } from "../core/migration-guide.js";
import { promptEnvPlan } from "../ui/env-plan.js";
import { serverDeployEnabled } from "../core/workflow-groups.js";
import { hasDeployStyleChoice, DEFAULT_DEPLOY_STYLE } from "../core/deploy-style.js";
import { pickDeployWorkflows } from "../ui/deploy-workflow-pick.js";
import { listWorkflowConflicts } from "../core/copy/workflows.js";
import { extractEnvValues, typedKey } from "../core/wizard-env.js";
import { createContext, VALID_TYPES } from "../context.js";
import { runFull } from "./full.js";
import { runVersion } from "./version.js";
import { runWorkflows } from "./workflows.js";
import { hasInstalledAutomation, askedWorkflowFolders } from "../core/installed-automation.js";
import { findTriggerBranchChanges } from "../core/trigger-branches.js";
import { runIssues } from "./issues.js";
import { runSkills } from "./skills.js";
import * as prompts from "../ui/prompts.js";
import { t, getLang, withLang } from "../i18n/index.js";
import { resolveLabelStyle } from "../core/label-style.js";
import { resolveRepoLanguage, REPO_LANGUAGES } from "../core/repo-language.js";
import { printSummary } from "../ui/summary.js";
import { printCancelNotice } from "../ui/cancel-notice.js";
import { listUnappliedBranchValues } from "../core/branch-report.js";
import { layoutBranches, releaseLayoutLine, LAYOUT_A } from "../core/release-layout.js";
import { createReleaseBranch } from "../core/development-branch.js";
import { runStartCard } from "./start-card.js";
import { previewInstall } from "../core/start-defaults.js";
import { branchStatus } from "../core/git-branch.js";

const CANCEL = prompts.CANCEL;
const isCancel = (v) => v === CANCEL || typeof v === "symbol";

// Optional-workflow questions (deploy/publish/secret backup/...) > result in runInteractive variable names (one place for the io wiring)
async function askOptionalWorkflows({ tempDir, types, cwd, branch, io, realTty, current, forceAsk, scope, isExisting = false }) {
  const r = await askAllOptionalWorkflows({
    tempDir, types, targetRoot: cwd, defaultBranch: branch, current, isExisting,
    force: false, tty: realTty,
    ...(forceAsk ? { forceAsk, scope } : {}),
    io: {
      confirm: ({ message, initialValue }) => io.askYesNo(message, initialValue),
      select: io.engineIo?.select,
      multiselect: io.engineIo?.multiselect,
      text: io.engineIo?.text ?? (({ message }) => io.askText?.(message, "")),
    },
  });
  return {
    deployTarget: r.deploy, deployStyle: r.deployStyle, publishTargets: r.publish, includeSecretBackup: r.secretBackup,
    codeReviewCoderabbit: r.codeReviewCoderabbit,
    aiPrSummary: r.aiPrSummary, // Without this, the PR summary choice is dropped
    changelogProvider: r.changelogProvider, changelogBaseUrl: r.changelogBaseUrl,
    deployBranch: r.deployBranch, deployBranchReady: r.deployBranchReady, deployBranchCreated: r.deployBranchCreated,
    deployTriggerBranch: r.deployTriggerBranch, releaseBranch: r.releaseBranch, intent: r.intent,
  };
}

// Settings card (analysis card, else a note fallback for stub io)
function showSettingsCard(io, { cardModeLabel, noteTitle, ...settings }) {
  if (io.analysisCard) {
    const { changelogProvider, ...cardSettings } = settings;
    io.analysisCard({ ...cardSettings, modeLabel: cardModeLabel });
  } else {
    const { paths, ...noteSettings } = settings;
    io.note?.(summarize(noteSettings), noteTitle);
  }
}

// Update mode: one bulk confirmation for workflow conflicts (default Y: .bak backup then replace)
// When replacing, env values are extracted from the existing files so user-filled values survive
async function decideUpdateConflictsInBulk({ liteCtx, tempDir, cwd, io, trace }) {
  const conflicts = listWorkflowConflicts(liteCtx, tempDir, cwd);
  if (!conflicts.length) return { decisions: null, carriedEnvValues: null };
  io.note?.(conflicts.map((c) => `• ${c.filename}`).join("\n"), t("flow.conflictsTitle", { count: conflicts.length }));
  const yes = await io.askYesNo(t("flow.conflictsAsk", { count: conflicts.length }), true);
  trace.event("prompt", "conflict-bulk", yes ? "backup" : "skip", { count: conflicts.length, files: conflicts.map((c) => c.filename) });
  const decision = yes === true ? "backup" : "skip";
  const decisions = new Map();
  for (const { filename } of conflicts) decisions.set(filename, decision);
  if (decision !== "backup") return { decisions, carriedEnvValues: null };
  const carried = new Map();
  for (const { filename, type } of conflicts) {
    const p = join(cwd, PATHS.workflowsDir, filename);
    if (!existsSync(p)) continue;
    // Keyed by the file's own type so a Spring value never lands in a React file
    for (const [k, v] of extractEnvValues(readFileSync(p, "utf8"))) carried.set(typedKey(type, k), v);
  }
  return { decisions, carriedEnvValues: carried.size ? carried : null };
}

// Existing workflow conflicts: one 3-way choice per type (skip/backup/template), applied to that type's files. null = no conflicts
async function askConflictDecisionPerType({ ctx, tempDir, cwd, io }) {
  const conflicts = listWorkflowConflicts(ctx, tempDir, cwd);
  if (!conflicts.length) return null;
  const perType = new Map();
  const decisions = new Map();
  for (const { filename, type } of conflicts) {
    if (!perType.has(type)) {
      const sel = await io.engineIo.select({
        message: t("flow.conflictType", { type }),
        options: [
          { value: "skip", label: t("flow.opt.skip") },
          { value: "backup", label: t("flow.opt.backup") },
          { value: "template", label: t("flow.opt.template") },
        ],
      });
      perType.set(type, isCancel(sel) || sel == null ? "skip" : sel); // ESC = skip
    }
    decisions.set(filename, perType.get(type));
  }
  return decisions;
}

// Leftover workflows of types dropped by a type change: ask once > .bak neutralize (full/workflows only)
async function cleanUpOrphanWorkflows({ tempDir, cwd, types, io, trace, options }) {
  const report = { cleaned: [], pending: [] };
  const orphans = detectOrphanWorkflows({ tempDir, targetRoot: cwd, selectedTypes: types,
    // Also catch workflows that were turned off but remain and keep running
    options });
  if (orphans.length === 0) return report;
  io.note?.(
    orphans.map((o) => `• ${t("flow.orphanLine", { file: o.filename, type: o.type })}`).join("\n"),
    t("flow.orphanTitle", { count: orphans.length }),
  );
  const yes = await io.askYesNo(t("flow.orphanAsk", { count: orphans.length }), true);
  trace.event("prompt", "orphan-cleanup", yes ? "clean" : "keep", { count: orphans.length });
  if (yes !== true) {
    report.pending = orphans.map((o) => o.filename);
    return report;
  }
  const results = applyOrphanCleanup(cwd, orphans);
  const ok = results.filter((r) => r.action === "bak");
  const failed = results.filter((r) => r.action === "error");
  report.cleaned = ok.map((r) => r.filename);
  for (const r of ok) trace.event("orphan", "neutralized", r.filename);
  io.note?.(t("flow.orphanDone", { ok: ok.length, failed: failed.length ? t("flow.orphanFailed", { count: failed.length }) : "" }), t("flow.orphanDoneTitle"));
  return report;
}

// io default = real prompts. Tests inject a stub io.
// skills = injection point for runSkills (so tests do not touch real IDE CLIs). Default is the real runSkills.
export async function runInteractive(baseCtx, { cwd = process.cwd(), source = { type: "git" }, clock, io = prompts, skills = runSkills } = {}) {
  const tempDir = join(cwd, PATHS.tempDir);
  // Run trace — the terminal mirror is on only in the real CLI (io=prompts) (test stub io records events only).
  const trace = createRunTrace();
  // The record stays even when cut off with Ctrl+C — people often stop the interactive wizard midway.
  // Values used when recording in finally — kept outside because a cancel may come before the flow settles them.
  const record = {
    fromVersion: "", toVersion: "",
    // Timestamp in the record file names: one value for the announced paths and the files written
    now: clock?.now || "",
    // true only when ending without a record (normal finish of version/issues modes).
    // Cancels and exceptions are recorded regardless of mode — when cut off is exactly when "how far did it get" matters most.
    isSkipped: false,
    // True while the start card is open: stopping there leaves no file at all, the record included
    isOnStartCard: false,
  };
  const recordOptions = () => ({ targetRoot: cwd, fromVersion: record.fromVersion, toVersion: record.toVersion, now: record.now });
  const disarmSignals = trace.armSignals(() => ({
    ...recordOptions(),
    isRecordSkipped: record.isOnStartCard,
    onCancel: () => { remove(tempDir); printCancelNotice(trace.events, undefined, { hasRecord: !record.isOnStartCard }); },
  }));
  if (io === prompts) trace.mirrorStart();
  try {
    return await runWizardFlow({ baseCtx, cwd, source, clock, io, skills, tempDir, trace, record });
  } catch (err) {
    trace.event("run", "error", "interactive", {
      message: err?.message || String(err),
      stack: String(err?.stack || "").split("\n").slice(0, 3).join(" | "),
    });
    throw err;
  } finally {
    // Leave a record however it exits — including mid-run cancel, exceptions and Ctrl+C.
    // The finish screen output must be inside try so it is captured in the mirror before closing here.
    if (record.isSkipped) trace.mirrorStop();
    else trace.finalize(recordOptions());
    // A Ctrl+C that arrived during the last sync steps is handled here instead of being dropped by disarming
    await yieldToSignals();
    disarmSignals();
    remove(tempDir);
  }
}

// The wizard from template fetch to finish screen: start > mode > settings > confirm > questions > install > skills > record > summary
async function runWizardFlow({ baseCtx, cwd, source, clock, io, skills, tempDir, trace, record }) {
  // Fetch the template first — the banner shows the real template version
  // Interactive also installs/updates skills at the end > keep scripts/common
  trace.step("acquire-template", () => acquireTemplate({ tempDir, source, keep: [SHARED_SCRIPTS_DIR_NAME] }), { source: source?.type || "git" });
  const templateVersion = readTemplateVersion(tempDir);
  record.toVersion = templateVersion;

  // Layer 1 — start banner (settled mockup A). Stubs have no banner → intro fallback.
  if (io.banner) io.banner({ version: templateVersion, modeLabel: t("banner.interactive") });
  else io.intro?.(`projectops, ${t("banner.interactive")}`);

  // Existing version.yml — single source of truth for keeping version/version_code/paths/options
  const vyPath = join(cwd, "version.yml");
  const existing = existsSync(vyPath) ? parseExisting(readEditedText(vyPath)) : null;
  record.fromVersion = existing?.templateVersion || "";

  // Layer 4 — current IDE skills status · Layer 5 — new vs. update
  io.installKind?.({ currentTemplateVersion: existing?.templateVersion || "", templateVersion });

  // 1) Mode selection — for an already integrated repo, show the update item at the top
  const updateInfo = existing?.templateVersion ? { from: existing.templateVersion, to: templateVersion } : null;
  // Run boundary — for interactive, what the person chose is the key record.
  trace.event("run", "start", "interactive", { templateVersion, isUpdate: !!updateInfo });
  // A new install at a real terminal starts from the card: no mode question, the scope is one of its rows
  const isCardStart = !existing && process.stdin.isTTY === true && process.stdout.isTTY === true && typeof io.selectStart === "function";
  const picked = isCardStart ? "full" : await io.selectMode(updateInfo ? { update: updateInfo } : {});
  trace.event("prompt", "mode", String(picked ?? ""), { update: !!updateInfo });
  if (picked === CANCEL || picked == null) { trace.event("run", "cancelled", "mode-select", { reason: "user-cancel" }); io.cancelMessage?.(t("flow.cancelInstall")); return 0; }
  // Update mode: re-runs the saved integration scope (templateMode, full if missing),
  // and the isUpdateRun branches below minimize questions ("apply the saved settings as is" is the contract).
  const isUpdateRun = picked === "update";
  let mode = isUpdateRun ? (existing?.templateMode || "full") : picked;

  // Breaking changes gate (all modes; interactive asks for confirmation)
  let breakingReport = null; // Embeds the full action steps of entries in range into the guide
  const proceed = await trace.stepAsync("breaking-check", () => runBreakingCheck({
    cwd, tempDir, templateVersion, mode,
    askYesNo: (msg, def) => io.askYesNo(msg, def),
    onItems: (items) => { breakingReport = items; },
  }));
  if (!proceed) { trace.event("run", "cancelled", "breaking-gate", { reason: "user-declined" }); io.cancelMessage?.(t("flow.cancelBreaking")); return 0; }

  let card = null;
  if (isCardStart) {
    const settings = detectSettings({ cwd, existing, isUpdateRun, mode });
    record.isOnStartCard = true;
    card = await runStartCard({
      cwd, tempDir, settings, io, trace,
      edit: (what) => editSetting({ what, io, trace, settings, tempDir, cwd }),
      preview: (current) => previewSettings({ settings: current, cwd, tempDir, templateVersion, clock }),
    });
    if (card.action === "cancel") { record.isSkipped = true; io.cancelMessage?.(t("flow.cancelInstall")); return 0; }
    record.isOnStartCard = false;
    // Another scope continues with that mode's own questions
    if (card.action === "scope") { mode = card.mode; card = null; } else card.settings = settings;
  }

  // skills mode — install IDE skills (no template integration). Runs interactively.
  if (mode === "skills") {
    io.ideStatus?.();
    const code = await skills({ templateVersion, tempDir, interactive: true });
    if (!code) io.outro?.(t("flow.doneSkills"));
    return code || 0;
  }

  // issues mode runs right away without gathering info
  if (mode === "issues") return runIssuesMode({ baseCtx, mode, existing, io, tempDir, cwd });

  // full/version/workflows — detection, saved values, deploy/publish questions, confirm loop
  const settings = card?.settings ?? detectSettings({ cwd, existing, isUpdateRun, mode });
  if (!card) {
    await proposeLabelAndLanguageSwitches({ io, existing, settings });
    // Layer 2 — detection log
    io.detectionLog?.({ types: settings.types, version: settings.version, branch: settings.branch });
    if (settings.isShowingOptional) {
      applyOptionAnswers(settings, await askOptionalWorkflows({
        tempDir, types: settings.types, cwd, branch: settings.branch, io, realTty: settings.isRealTty, isExisting: !!existing,
        current: {
          deploy: existing?.options?.deploy ?? null, deployStyle: existing?.options?.deployStyle ?? null, publish: existing?.options?.publish ?? null, secretBackup: existing?.options?.secretBackup ?? null,
          codeReviewCoderabbit: existing?.options?.codeReviewCoderabbit ?? null,
          changelogProvider: existing?.options?.changelogProvider ?? null,
          changelogBaseUrl: existing?.options?.changelogBaseUrl ?? null,
          deployBranch: existing?.options?.deployBranch ?? null,
          deployTriggerBranch: existing?.options?.deployTriggerBranch ?? null,
          releaseBranch: existing?.options?.releaseBranch ?? null,
          intent: existing?.options?.intent ?? null,
        },
      }));
    }
    const isConfirmed = await confirmSettings({ io, trace, settings, mode, isUpdateRun, tempDir, cwd });
    if (!isConfirmed) return 0;
  }

  // Settle paths, env plan questions and update-mode conflict decisions
  // The types or target may have changed after the style was settled
  if (!hasDeployStyleChoice(settings.types, settings.deployTarget)) settings.deployStyle = "";
  else if (!settings.deployStyle && !existing) settings.deployStyle = DEFAULT_DEPLOY_STYLE;
  await settlePaths({ io, settings, mode, existing, cwd });
  // A detected version follows the folders just settled; a saved or typed one stays
  if (!settings.savedVersion && !settings.isVersionTyped) {
    settings.version = detectVersion(cwd, { types: settings.types, paths: settings.paths });
  }
  // Started with the detected values: placeholders take their defaults, nothing more is asked
  const isUsingDefaults = !!card && !card.isDeployChosen;
  const { envValues, envUseDefaults, updateDecisions } = await askInstallQuestions({ io, trace, settings, mode, isUpdateRun, isUsingDefaults, existing, tempDir, cwd });

  const { now, today } = clock || utcNow();
  record.now = now;
  const ctx = installContext({ mode, settings, templateVersion, envValues, envUseDefaults, now, today });
  await settleNewWorkflows({ ctx, settings, existing, cwd, io, mode });
  ctx.repositoryDefaultBranch = settings.repositoryDefaultBranch;
  if (ctx.isUpdate && !(await isBranchChangeAccepted({ ctx, tempDir, cwd, io, trace }))) {
    io.cancelMessage?.(t("run.branchChangeHint"));
    return 0;
  }

  // 3-way choice for existing workflow conflicts — one decision per type, cached and applied to its files
  // Update mode decided in bulk above (updateDecisions), so the 3-way choice is skipped.
  let hooks = updateDecisions ? { decisions: updateDecisions } : {};
  if (settings.isShowingOptional && io.engineIo?.select && !isUpdateRun) {
    const decisions = await askConflictDecisionPerType({ ctx, tempDir, cwd, io });
    if (decisions) hooks = { decisions };
  }

  // Legacy migration — only in modes that touch workflows. Interactive confirms the safe tier once.
  let migrationsResult = null; // For the guide record
  if (mode === "full" || mode === "workflows") {
    migrationsResult = await runMigrations({
      targetRoot: cwd,
      askYesNo: (msg, def) => io.askYesNo(msg, def),
    });
    ctx.requiredWorkflows = migrationsResult.replacements ?? [];
    for (const a of migrationsResult.applied ?? []) trace.event("legacy", a.action === "error" ? "error" : "neutralized", a.from ?? a.id ?? "", { to: a.to ?? "", id: a.id ?? "" });
    for (const e of migrationsResult.confirmPending ?? []) trace.event("legacy", "leftover-old-gen", e.file, { replacement: e.replacedBy ?? "", reason: e.reason ?? "" });
  }

  // Orphan type workflow cleanup — leftover workflows of types dropped from the selection by a type change
  const orphanReport = mode === "full" || mode === "workflows"
    ? await cleanUpOrphanWorkflows({ tempDir, cwd, types: settings.types, io, trace, options: { includeSecretBackup: settings.includeSecretBackup, aiPrSummary: settings.aiPrSummary !== false, projectsSync: settings.init.projectsSync, issueAssignment: settings.init.issueAssignment, deployTarget: settings.deployTarget } })
    : { cleaned: [], pending: [] }; // For the guide record

  // Last point where a Ctrl+C pressed during the questions stops the run before files are written
  await yieldToSignals();
  let result = null;
  if (mode === "full") result = trace.step("install-full", () => runFull(ctx, tempDir, cwd, { ...hooks, trace }));
  else if (mode === "version") result = trace.step("install-version", () => runVersion(ctx, tempDir, cwd, { ...hooks, trace }));
  else if (mode === "workflows") result = trace.step("install-workflows", () => runWorkflows(ctx, tempDir, cwd, { ...hooks, trace }));

  // Layout A: offer to create the deploy branch (it waits until the release workflow is on the default branch)
  const layout = layoutBranches({ defaultBranch: settings.branch, deployBranch: settings.deployBranch, deployTriggerBranch: settings.deployTriggerBranch });
  settings.layout = layout;
  if ((mode === "full" || mode === "workflows") && layout.layout === LAYOUT_A) {
    const status = branchStatus(cwd, layout.release);
    const isMissing = status.isRepo && status.remote === false;
    // The start card already said what happens to the deploy branch
    const wantsBranch = isMissing && !card ? await io.askYesNo(t("release.createPrompt", { branch: layout.release, base: settings.branch }), true) : true;
    settings.releaseBranchResult = createReleaseBranch({
      targetRoot: cwd, branch: layout.release, defaultBranch: settings.branch, isRequested: wantsBranch === true, isNonInteractive: false, trace,
    });
  }
  // Typed branch values not applied — listed in the finish summary with the reason
  const unappliedBranches = (mode === "full" || mode === "workflows") ? listUnappliedBranchValues({
    targetRoot: cwd, defaultBranch: settings.branch, deployBranch: settings.deployBranch,
    deployTriggerBranch: settings.releaseBranchResult ? "" : settings.deployTriggerBranch,
    workflowsResult: result?.workflows, isBranchRecorded: result?.isBranchRecorded !== false, trace,
  }) : [];

  await yieldToSignals();
  const skillsCode = await offerSkills({ io, skills, isUpdateRun, templateVersion, tempDir, targets: card?.skillTargets });

  await yieldToSignals();
  const { files, migrationGuidePath, isRecordWritten } = recordMigrationGuide({
    cwd, trace, mode, settings, existing, templateVersion, now, breakingReport, migrationsResult, orphanReport, result,
  });
  printFinishSummary({ io, trace, cwd, mode, settings, result, files, migrationGuidePath, migrationsResult, unappliedBranches });
  if (!skillsCode) io.outro?.(t("flow.done", { mode }));

  // Close in finally after printing the finish screen — closing here would drop the screen above from the record.
  trace.event("run", "end", mode || "", {
    workflowsCopied: result?.workflows?.copied ?? 0,
    workflowsSkipped: result?.workflows?.skipped ?? 0,
  });
  record.isSkipped = !isRecordWritten;
  return skillsCode || 0;
}

// issues mode: templates only, no questions
function runIssuesMode({ baseCtx, mode, existing, io, tempDir, cwd }) {
  // Existing repos keep the saved template language and label style. Starting from an empty baseCtx would make both null,
  // applying runIssues' default (en) and silently switching existing Korean repos without the key to English.
  const ctx = createContext({
    ...baseCtx, mode, force: true,
    language: resolveRepoLanguage({ flag: null, stored: existing?.options?.language, existing: !!existing }),
    labelStyle: resolveLabelStyle({ flag: null, stored: existing?.options?.labelStyle, existing: !!existing }),
  });
  const { keptTemplates, isHistoryUnavailable } = runIssues(ctx, tempDir, cwd);
  io.summary?.({ mode, types: [], version: "", counters: {}, keptTemplates, isHistoryUnavailable }, cwd);
  io.outro?.(t("flow.doneIssues"));
  return 0;
}

// An update refreshes what is installed: what was newly chosen comes in, other new workflows only on a yes
async function settleNewWorkflows({ ctx, settings, existing, cwd, io, mode }) {
  ctx.isUpdate = (mode === "full" || mode === "workflows") && hasInstalledAutomation(cwd);
  if (!ctx.isUpdate) return;
  const before = existing?.options ?? {};
  const turnedOn = (isOn, wasOn) => (isOn === true && wasOn !== true ? true : null);
  ctx.askedWorkflowFolders = askedWorkflowFolders({
    // Without a stored type list nothing counts as newly added
    types: settings.types, newTypes: existing?.types?.length ? settings.types.filter((type) => !existing.types.includes(type)) : [],
    // Without a stored value the shown default is not a choice the person made
    deployTarget: before.deploy && settings.deployTarget !== before.deploy ? settings.deployTarget : null,
    publishTargets: (settings.publishTargets ?? []).filter((target) => !(before.publish ?? []).includes(target)),
    includeSecretBackup: turnedOn(settings.includeSecretBackup, before.secretBackup),
    projectsSync: turnedOn(settings.init.projectsSync, before.projectsSync),
    issueAssignment: turnedOn(settings.init.issueAssignment, before.issueAssignment),
  });
  ctx.addNewWorkflows = await io.askYesNo(t("flow.askAddNewWorkflows"), false) === true;
}

// An update that would move a workflow to another branch is applied only on an explicit yes
async function isBranchChangeAccepted({ ctx, tempDir, cwd, io, trace }) {
  const changes = findTriggerBranchChanges({ context: ctx, tempDir, targetRoot: cwd });
  if (!changes.length) return true;
  io.note?.(changes.map((change) => `${change.file} (${change.event}): ${change.before} → ${change.after}`).join("\n"),
    t("run.branchChangeTitle", { count: changes.length }));
  const isAccepted = await io.askYesNo(t("flow.askBranchChange"), false) === true;
  trace.event("prompt", "branch-change", isAccepted ? "apply" : "stop", { count: changes.length });
  return isAccepted;
}

// Run context of the install from the settled settings
function installContext({ mode, settings, templateVersion, envValues, envUseDefaults, now, today }) {
  const ctx = createContext({
    mode, force: true, types: settings.types, version: settings.version, versionCode: settings.versionCode, branch: settings.branch, paths: settings.paths,
    deployTarget: settings.deployTarget, deployStyle: settings.deployStyle, publishTargets: settings.publishTargets, includeSecretBackup: settings.includeSecretBackup,
    aiPrSummary: settings.aiPrSummary, codeReviewCoderabbit: settings.codeReviewCoderabbit, changelogProvider: settings.changelogProvider,
    changelogBaseUrl: settings.changelogBaseUrl, deployBranch: settings.deployBranch, intent: settings.intent,
    semverAuto: settings.init.semverAuto, appRelease: settings.init.appRelease, labelStyle: settings.labelStyle, closeOnRelease: settings.init.closeOnRelease,
    projectsSync: settings.init.projectsSync, issueAssignment: settings.init.issueAssignment, language: settings.language,
    issueCommentLanguage: settings.init.issueCommentLanguage, excludedWorkflows: settings.init.excludedWorkflows,
    storeLocales: settings.init.storeLocales, storeLocalesIos: settings.init.storeLocalesIos, storeLocalesPlay: settings.init.storeLocalesPlay,
    deployTriggerBranch: settings.deployTriggerBranch, ciMinutesSaver: settings.init.ciMinutesSaver, releaseBranch: settings.releaseBranch,
    repoName: settings.repoName, templateVersion, resolvers: settings.resolvers, envValues, envUseDefaults, now, today,
    // Keeps version mode from downgrading an existing full record (full wins)
    recordMode: settings.init.recordMode,
  });
  ctx.templateVersion = templateVersion;
  return ctx;
}

// What a full install with these settings would write, worked out on a throwaway copy. Paths take their non-interactive values.
function previewSettings({ settings, cwd, tempDir, templateVersion, clock }) {
  const paths = new Map();
  for (const type of settings.types) if (type !== "basic") paths.set(type, settings.paths.get(type) ?? ".");
  const preview = { ...settings, paths, resolvers: makeResolvers(cwd, settings.repoName, paths, settings.types) };
  const { now, today } = clock || utcNow();
  const ctx = installContext({ mode: "full", settings: preview, templateVersion, envValues: new Map(), envUseDefaults: true, now, today });
  return previewInstall(cwd, (targetRoot) => {
    runFull(ctx, tempDir, targetRoot, {});
    writeLogsIgnore(targetRoot);
  });
}

// Settings the confirm loop may edit: detection first (version: existing version.yml first), option values from resolve-options.js
function detectSettings({ cwd, existing, isUpdateRun, mode }) {
  let types = detectTypes(cwd);
  // Update mode — saved types first (so re-detection does not shake the type set)
  if (isUpdateRun && existing?.types?.length) {
    const saved = existing.types.filter((type) => VALID_TYPES.includes(type));
    if (saved.length) types = saved;
  }
  // Initial option values come from resolve-options.js, same as non-interactive.
  // Modes that skip questions (version, etc.) record these values as is, so they must already include the type applicability cleanup.
  const repositoryDefaultBranch = detectDefaultBranch(cwd);
  const branch = releaseBaseBranch(existing, repositoryDefaultBranch);
  const { values: init, sources: initSources } = resolveOptions({ existing, types, cwd, defaultBranch: branch });
  const repoName = detectRepoName(cwd);
  const { droppedPublish } = initSources;
  if (droppedPublish.length) console.error(t("options.publish.dropped", { value: droppedPublish.join(", ") }));
  return {
    types,
    version: (existing?.version) || detectVersion(cwd, { types }),
    savedVersion: existing?.version || "",
    branch,
    repositoryDefaultBranch,
    repoName,
    versionCode: existing?.versionCode ?? 1, // Keep the existing build number
    init,                                    // Values not asked — the saved-value rule lives in resolve-options.js
    semverAutoNewlyOn: initSources.semverAutoNewlyOn,
    deployTarget: init.deployTarget,
    deployStyle: init.deployStyle,
    publishTargets: init.publishTargets,
    includeSecretBackup: init.includeSecretBackup,
    aiPrSummary: init.aiPrSummary,
    codeReviewCoderabbit: init.codeReviewCoderabbit,
    changelogProvider: init.changelogProvider,
    changelogBaseUrl: init.changelogBaseUrl,
    deployBranch: init.deployBranch,         // Not recorded when empty. Only a value picked in the question is kept
    deployBranchReady: null,                 // Whether the development branch was confirmed/created in this run
    deployBranchCreated: null,               // Whether the wizard created it (for the guide record)
    deployTriggerBranch: init.deployTriggerBranch, // Deploy branch when it is not the default branch ("" = the default branch)
    releaseBranch: init.releaseBranch,       // metadata.release_branch ("" = not recorded)
    isExisting: !!existing,                  // An existing install keeps its layout unless the user changes it
    intent: init.intent,                     // Project nature
    // Repo text language and label style: existing repos get the English switch offered only once (below).
    language: init.language,
    labelStyle: init.labelStyle,
    isShowingOptional: mode === "full" || mode === "workflows",
    isRealTty: process.stdout.isTTY === true,
    paths: new Map(),
    resolvers: null,                         // Set once the paths are settled
  };
}

// Existing repos with Korean labels get the English standard switch offered only once. If declined, Korean is saved so it is not asked again.
// from_name in the label definitions carries over the labels attached to issues, so issue history is kept.
async function proposeLabelAndLanguageSwitches({ io, existing, settings }) {
  const canPropose = existing && settings.isRealTty && settings.isShowingOptional && io.askYesNo;
  if (canPropose && !existing.options?.labelStyle) {
    const adopt = await io.askYesNo(t("labelStyle.propose"), false);
    settings.labelStyle = adopt ? "en" : "ko";
  }
  if (canPropose && !existing.options?.language) {
    const adopt = await io.askYesNo(t("language.propose"), false);
    settings.language = adopt ? "en" : "ko";
  }
}

// Answers of the deploy/publish/... questions > settings (also records the development branch outcome)
function applyOptionAnswers(settings, answers) {
  settings.deployTarget = answers.deployTarget;
  settings.deployStyle = answers.deployStyle;
  settings.publishTargets = answers.publishTargets;
  settings.includeSecretBackup = answers.includeSecretBackup;
  settings.codeReviewCoderabbit = answers.codeReviewCoderabbit;
  settings.aiPrSummary = answers.aiPrSummary;
  settings.changelogProvider = answers.changelogProvider;
  settings.changelogBaseUrl = answers.changelogBaseUrl;
  // Branch answers only when the layout question ran (releaseBranch set); otherwise the resolved values stay
  if (answers.releaseBranch != null) {
    settings.deployBranch = answers.deployBranch;
    settings.deployTriggerBranch = answers.deployTriggerBranch;
    settings.releaseBranch = answers.releaseBranch;
  }
  settings.intent = answers.intent;
  settings.deployBranchReady = answers.deployBranchReady ?? settings.deployBranchReady;
  settings.deployBranchCreated = answers.deployBranchCreated ?? settings.deployBranchCreated;
}

// Settings card for the current values (analysis card, else a note fallback for stub io)
function showCurrentSettingsCard({ io, settings, mode, cardModeLabel, noteTitle }) {
  showSettingsCard(io, {
    mode, cardModeLabel, noteTitle, types: settings.types, version: settings.version, branch: settings.branch,
    deployTarget: settings.deployTarget, deployStyle: settings.deployStyle, publishTargets: settings.publishTargets, includeSecretBackup: settings.includeSecretBackup,
    showOptional: settings.isShowingOptional, changelogProvider: settings.changelogProvider,
    codeReviewCoderabbit: settings.codeReviewCoderabbit, aiPrSummary: settings.aiPrSummary, language: settings.language, paths: settings.paths,
  });
}

// Confirm/edit loop — ESC means 'stay' (only an explicit 'no' exits). false when the person cancelled.
async function confirmSettings({ io, trace, settings, mode, isUpdateRun, tempDir, cwd }) {
  // Update mode — show the card but skip the confirm loop (changing settings belongs to the existing modes)
  if (isUpdateRun) {
    showCurrentSettingsCard({ io, settings, mode, cardModeLabel: t("flow.updateScope", { scope: modeLabel(mode) }), noteTitle: t("flow.title.update") });
    return true;
  }
  while (true) {
    // Layer 3 — project analysis overview card. Missing in stubs → note fallback.
    showCurrentSettingsCard({ io, settings, mode, cardModeLabel: modeLabel(mode), noteTitle: t("card.title") });
    const choice = await io.confirmProjectMenu();
    if (choice === "cancel") { trace.event("run", "cancelled", "confirm-loop", { reason: "user-cancel" }); io.cancelMessage?.(t("flow.cancelInstall")); return false; }
    if (isCancel(choice) || choice == null) continue; // ESC = stay (redraw the loop)
    if (choice === "continue") return true;
    await editSettings({ io, trace, settings, tempDir, cwd });
  }
}

// Edit menu loop: change type, version, branch or one option axis until done
async function editSettings({ io, trace, settings, tempDir, cwd }) {
  while (true) {
    // Hide deploy axis items that do not apply to the types (shown again from the next entry if types change)
    const what = await io.editMenu({ showOptional: settings.isShowingOptional, axes: applicableTargets(settings.types) });
    if (isCancel(what) || what === "done") return;
    await editSetting({ what, io, trace, settings, tempDir, cwd });
  }
}

// Change one setting: type, version, language, branch or one option axis
async function editSetting({ what, io, trace, settings, tempDir, cwd }) {
  if (what === "type") {
    const selectedTypes = await io.selectTypes(settings.types);
    trace.event("prompt", "types", (Array.isArray(selectedTypes) ? selectedTypes : []).join(",") || "", { before: settings.types });
    if (!isCancel(selectedTypes) && Array.isArray(selectedTypes) && selectedTypes.length) {
      // When the type set really changes, reset it for path re-resolution (sorted set comparison)
      const oldSorted = [...settings.types].sort().join(",");
      settings.types = selectedTypes.filter((x) => VALID_TYPES.includes(x));
      if ([...settings.types].sort().join(",") !== oldSorted) {
        settings.paths = new Map();
        // A saved or typed version stays; a detected one follows the new project set
        if (!settings.savedVersion && !settings.isVersionTyped) settings.version = detectVersion(cwd, { types: settings.types });
      }
    }
  } else if (what === "version") {
    const typedVersion = await io.askText(t("flow.askVersion"), settings.version);
    if (!isCancel(typedVersion) && typedVersion !== settings.version) {
      // semver format check
      if (/^\d+\.\d+\.\d+$/.test(typedVersion)) Object.assign(settings, { version: typedVersion, isVersionTyped: true });
      else io.note?.(t("flow.badVersion"), t("flow.badVersionTitle"));
    }
  } else if (what === "language") {
    const picked = await io.selectRepoLanguage?.(settings.language);
    if (!isCancel(picked) && REPO_LANGUAGES.includes(picked)) settings.language = picked;
  } else if (what === "branch") {
    const typedBranch = await io.askText(t("flow.askBranch"), settings.branch);
    if (!isCancel(typedBranch) && typedBranch) settings.branch = typedBranch;
  } else if (OPTION_AXES.includes(what)) {
    // Re-ask only the one chosen axis (scope). Other options keep their current values.
    applyOptionAnswers(settings, await askOptionalWorkflows({
      tempDir, types: settings.types, cwd, branch: settings.branch, io, realTty: settings.isRealTty, forceAsk: true, scope: [what],
      isExisting: settings.isExisting === true,
      current: {
        deploy: settings.deployTarget, deployStyle: settings.deployStyle || null, publish: settings.publishTargets, secretBackup: settings.includeSecretBackup,
        codeReviewCoderabbit: settings.codeReviewCoderabbit, aiPrSummary: settings.aiPrSummary, changelogProvider: settings.changelogProvider,
        changelogBaseUrl: settings.changelogBaseUrl, deployBranch: settings.deployBranch, deployTriggerBranch: settings.deployTriggerBranch,
        releaseBranch: settings.releaseBranch || null, intent: settings.intent,
      },
    }));
  }
}

// Settle paths (full/version only. saved values, candidate scan, questions); other modes keep the saved or root path per type
async function settlePaths({ io, settings, mode, existing, cwd }) {
  if (mode === "full" || mode === "version") {
    settings.paths = await resolveProjectPaths({
      root: cwd, types: settings.types, paths: settings.paths, existingPaths: existing?.paths ?? new Map(),
      force: false, tty: settings.isRealTty, io: io.engineIo ?? {},
    });
    // Type escape hatch — types excluded at the path step are dropped from version.yml, copy and env steps
    settings.types = filterExcludedTypes(settings.types, settings.paths);
  } else {
    for (const type of settings.types) if (type !== "basic" && !settings.paths.has(type)) settings.paths.set(type, existing?.paths.get(type) || ".");
  }
  settings.resolvers = makeResolvers(cwd, settings.repoName, settings.paths, settings.types);
}

// @wizard env plan questions (full/workflows only, not in update mode) and the update-mode bulk conflict decision
async function askInstallQuestions({ io, trace, settings, mode, isUpdateRun, isUsingDefaults, existing, tempDir, cwd }) {
  // Multi-language store with store_locales unset: notice only — judged on the state before copying
  settings.storeLocalesHint = detectStoreLocalesHint({ root: cwd, existing, paths: settings.paths, trace });
  let envValues = new Map(), envUseDefaults = true;
  // Skipped in update mode — new files get defaults; replaced files carry over existing values via carryover below.
  if (settings.isShowingOptional && !isUpdateRun && !isUsingDefaults) {
    // First install only: a saved exclusion list is the user's earlier answer
    if (!settings.init.excludedWorkflows?.length && serverDeployEnabled(settings.deployTarget)) {
      const excluded = await pickDeployWorkflows({ tempDir, types: settings.types, deployStyle: settings.deployStyle, targetRoot: cwd, io: io.engineIo ?? null, realTty: settings.isRealTty });
      if (excluded.length) settings.init.excludedWorkflows = excluded;
    }
    const plan = await promptEnvPlan({
      tempDir, types: settings.types, io: io.engineIo ?? null, force: false,
      resolvers: settings.resolvers, deployTarget: settings.deployTarget, deployStyle: settings.deployStyle, publishTargets: settings.publishTargets, targetRoot: cwd, repoName: settings.repoName,
      excludedWorkflows: settings.init.excludedWorkflows ?? [], paths: settings.paths,
    });
    envValues = plan.values;
    envUseDefaults = plan.useDefaults;
  }

  // Update mode conflict handling — one bulk confirmation (default Y: .bak backup then replace) instead of a 3-way choice per type.
  // When replacing, real env values are extracted from the existing install and carried over into the new file —
  // the key to keeping values the user filled in (FIREBASE_APP_ID, etc.) from being reset by default re-substitution.
  let updateDecisions = null;
  if (settings.isShowingOptional && isUpdateRun) {
    const bulk = await decideUpdateConflictsInBulk({
      liteCtx: {
        types: settings.types, paths: settings.paths, deployTarget: settings.deployTarget, deployStyle: settings.deployStyle, publishTargets: settings.publishTargets,
        repoName: settings.repoName, resolvers: settings.resolvers, branch: settings.branch, deployBranch: settings.deployBranch,
        deployTriggerBranch: settings.deployTriggerBranch, ciMinutesSaver: settings.init.ciMinutesSaver,
        // Optional groups on/off, so edited optional workflows are asked about like the core ones
        includeSecretBackup: settings.includeSecretBackup, aiPrSummary: settings.aiPrSummary,
        projectsSync: settings.init.projectsSync, issueAssignment: settings.init.issueAssignment,
      },
      tempDir, cwd, io, trace,
    });
    updateDecisions = bulk.decisions;
    if (bulk.carriedEnvValues) { envValues = bulk.carriedEnvValues; envUseDefaults = false; }
  }
  return { envValues, envUseDefaults, updateDecisions };
}

// IDE skills offer after integration (gate question first, default N)
// Start card: it already named the tools, so they are installed without asking (none when turned off)
// Update mode: update only already-installed IDE skills without asking (IDEs not installed are left alone)
async function offerSkills({ io, skills, isUpdateRun, templateVersion, tempDir, targets }) {
  if (targets) return targets.length ? await skills({ templateVersion, tempDir, interactive: false, targets }) : 0;
  if (isUpdateRun) return await skills({ templateVersion, tempDir, interactive: false, installedOnly: true });
  const wantSkills = await io.askYesNo(t("flow.askSkills"), false);
  if (wantSkills !== true) return 0;
  io.ideStatus?.();
  return await skills({ templateVersion, tempDir, interactive: true });
}

// Migration record — Layer 2/3 trace files + Layer 1 guide entry (full/workflows only)
// Paths are computed first and the actual write is delayed until after the finish screen — so the summary is captured in the terminal mirror
function recordMigrationGuide({ cwd, trace, mode, settings, existing, templateVersion, now, breakingReport, migrationsResult, orphanReport, result }) {
  const isRecordWritten = mode === "full" || mode === "workflows";
  const files = isRecordWritten
    ? trace.paths({ fromVersion: existing?.templateVersion || "", toVersion: templateVersion, now })
    : null;
  let migrationGuidePath = null;
  if (isRecordWritten) {
    migrationGuidePath = appendGuideEntry(cwd, {
      now, mode, types: settings.types, repoName: settings.repoName,
      templateFrom: existing?.templateVersion || "", templateTo: templateVersion,
      options: {
        deploy: settings.deployTarget, publish: settings.publishTargets, secretBackup: settings.includeSecretBackup, coderabbit: settings.codeReviewCoderabbit,
        changelogProvider: settings.changelogProvider, intent: settings.intent, semverAuto: settings.init.semverAuto, appRelease: settings.init.appRelease,
        labelStyle: settings.labelStyle, closeOnRelease: settings.init.closeOnRelease, projectsSync: settings.init.projectsSync, language: settings.language,
        excludedWorkflows: settings.init.excludedWorkflows, storeLocales: settings.init.storeLocales, storeLocalesIos: settings.init.storeLocalesIos,
        storeLocalesPlay: settings.init.storeLocalesPlay,
      },
      storeLocalesHint: settings.storeLocalesHint,                        // One checklist item
      branches: { defaultBranch: settings.branch, deployBranch: settings.deployBranch, ready: settings.deployBranchReady, created: settings.deployBranchCreated },
      breaking: breakingReport, migrations: migrationsResult, orphans: orphanReport,
      events: trace.events, counters: { skipped: result?.workflows?.skipped ?? 0 },
      traceFile: files?.traceFile ?? "", logFile: files?.logFile ?? "",
    }).guidePath;
  }
  return { files, migrationGuidePath, isRecordWritten };
}

// Finish summary on screen, plus an English copy in the run log when the screen is in another language
function printFinishSummary({ io, trace, cwd, mode, settings, result, files, migrationGuidePath, migrationsResult, unappliedBranches }) {
  const summaryCtx = {
    mode, types: settings.types, version: settings.version, deployBranch: settings.deployBranch, deployBranchReady: settings.deployBranchReady, migrationGuidePath,
    layout: settings.layout?.layout, releaseLine: settings.layout ? releaseLayoutLine(settings.layout) : "",
    releaseBranch: settings.layout?.release, releaseBranchResult: settings.releaseBranchResult ?? null,
    counters: { workflows: result?.workflows?.copied ?? 0, workflowFiles: result?.workflows?.copiedFiles ?? [], utilModules: 0 },
    skippedConflicts: result?.workflows?.skippedConflicts ?? [],   // Merge notice
    keptTemplates: result?.keptTemplates ?? [],                     // Changed templates left as they were
    isHistoryUnavailable: result?.isHistoryUnavailable,
    scriptCalls: result?.scriptCalls,                               // Workflow calls the installed scripts cannot answer
    legacyLeftover: migrationsResult?.confirmPending ?? [],         // Notice for old and new generations running together
    notInstalled: result?.workflows?.notInstalled ?? [],            // Notice for workflows not installed
    branchSynced: result?.workflows?.branchSynced ?? [],            // Kept files applied (branch-only diff)
    unappliedBranches, defaultBranch: settings.branch,              // Typed branch values not applied
    semverAutoNewlyOn: settings.semverAutoNewlyOn,
    storeLocalesHint: settings.storeLocalesHint,                    // Multi-language store notice
    verification: result?.verification,                             // Install verification result
    aiPrSummary: settings.aiPrSummary, codeReviewCoderabbit: settings.codeReviewCoderabbit, // Mention only what was picked
    logDir: files ? MIGRATION_DIR : null,                           // Record location notice
    logFile: files?.logFile ?? null,
    traceFile: files?.traceFile ?? null,
  };
  io.summary?.(summaryCtx, cwd);
  // The run log is English only: when the screen is in another language, add an English copy of this screen.
  if (getLang() !== "en") {
    const buf = [];
    withLang("en", () => printSummary(summaryCtx, cwd, (x) => buf.push(x)));
    trace.appendText(buf.join(""));
  }
}

function summarize({ mode, types, version, branch, deployTarget, deployStyle, publishTargets, includeSecretBackup, showOptional, changelogProvider, codeReviewCoderabbit, aiPrSummary, language }) {
  const lines = [
    `${t("sum.mode")}: ${modeLabel(mode)}`,
    `${t("sum.types")}: ${types.join(", ")}${types.length > 1 ? t("sum.multi") : ""}`,
    `${t("card.version")}: ${version}`,
    `${t("edit.branch")}: ${branch}`,
  ];
  if (showOptional) {
    lines.push(`${t("sum.deploy")}: ${deployTarget || "docker-ssh"}${deployStyle ? ` (${deployStyle})` : ""}`);
    lines.push(`${t("sum.publish")}: ${(publishTargets ?? []).join(",") || t("card.none")}`);
    lines.push(`${t("sum.secret")}: ${includeSecretBackup ? t("card.included") : t("card.excluded")}`);
    lines.push(`${t("sum.changelog")}: ${changelogProvider || "commit"}`);
    lines.push(`${t("sum.coderabbit")}: ${codeReviewCoderabbit ? t("sum.on") : t("sum.off")}`);
    lines.push(`${t("sum.prSummary")}: ${aiPrSummary === false ? t("sum.off") : t("sum.on")}`);
  }
  if (language) lines.push(`${t("sum.language")}: ${t(`language.name.${language}`)}`);
  return lines.join("\n");
}

function modeLabel(m) {
  return m === "update" ? t("mode.update.short") : (t(`mode.${m}`) === `mode.${m}` ? m : t(`mode.${m}`));
}

function utcNow(date = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  const d = `${date.getUTCFullYear()}-${p(date.getUTCMonth() + 1)}-${p(date.getUTCDate())}`;
  const t = `${p(date.getUTCHours())}:${p(date.getUTCMinutes())}:${p(date.getUTCSeconds())}`;
  return { now: `${d} ${t}`, today: d };
}
