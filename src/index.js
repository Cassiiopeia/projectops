// projectops CLI entry pipeline (args > detect > per-mode integration > summary).
// Detect → download → route by mode → run integration → clean up. Non-interactive (--force) first.
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { readFileSync, existsSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { parseArgs, parsePathsCsv, validatePathsMap, CliError } from "./cli/args.js";
import { helpText } from "./cli/help.js";
import { resolveLang, setLang, t } from "./i18n/index.js";
import { reportFatal } from "./cli/errors.js";
import { createContext } from "./context.js";
import { PATHS } from "./core/paths.js";
import { remove, readEditedText } from "./core/fsutil.js";
import { acquireTemplate, readTemplateVersion, takeNewerReleaseMessage, isInstallerPublishedLatest } from "./core/assets.js";
import { installerVersion } from "./core/template-ref.js";
import { compareVersions } from "./core/breaking.js";
import { SHARED_SCRIPTS_DIR_NAME } from "./core/ide/skills-copy.js";
import { detectTypes, detectVersion, detectDefaultBranch, releaseBaseBranch, detectRepoName, makeResolvers } from "./core/detect-fs.js";
import { parseExisting } from "./core/version-yml.js";
import { runBreakingCheck } from "./core/breaking-check.js";
import { runMigrations } from "./core/migrations/index.js";
import { detectOrphanWorkflows } from "./core/orphan-workflows.js";
import { createRunTrace, MIGRATION_DIR, yieldToSignals } from "./core/run-trace.js";
import { appendGuideEntry } from "./core/migration-guide.js";
import { resolveProjectPaths, markerForType } from "./core/paths-resolve.js";
import { resolveOptions } from "./core/resolve-options.js";
import { hasInstalledAutomation, askedWorkflowFolders } from "./core/installed-automation.js";
import { createTemplateHistory } from "./core/template-history.js";
import { findTriggerBranchChanges } from "./core/trigger-branches.js";
import { detectStoreLocalesHint } from "./core/store-locales-hint.js";
import { runDevelopmentBranchStep, createReleaseBranch } from "./core/development-branch.js";
import { layoutBranches, releaseLayoutLine, LAYOUT_A, LAYOUT_B } from "./core/release-layout.js";
import { listUnappliedBranchValues } from "./core/branch-report.js";
import { printBannerCompact } from "./ui/banner.js";
import { printSummary } from "./ui/summary.js";
import { printCancelNotice } from "./ui/cancel-notice.js";
import { runFull } from "./commands/full.js";
import { runVersion } from "./commands/version.js";
import { runWorkflows } from "./commands/workflows.js";
import { runIssues } from "./commands/issues.js";
import { runInteractive } from "./commands/interactive.js";
import { runSkills } from "./commands/skills.js";

// Read the projectops package version (for -v/--version output). src/../package.json.
function readPkgVersion() {
  try {
    const here = dirname(fileURLToPath(import.meta.url));
    const pkg = JSON.parse(readFileSync(join(here, "..", "package.json"), "utf8"));
    return pkg.version || "unknown";
  } catch {
    return "unknown";
  }
}

// Deterministic UTC timestamp (injectable — for tests/goldens)
function utcNow(date = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  const d = `${date.getUTCFullYear()}-${p(date.getUTCMonth() + 1)}-${p(date.getUTCDate())}`;
  const t = `${p(date.getUTCHours())}:${p(date.getUTCMinutes())}:${p(date.getUTCSeconds())}`;
  return { now: `${d} ${t}`, today: d };
}

// run(argv, opts) → exitCode. opts: { cwd, source?, clock? }
//   source: for acquireTemplate (default git clone). Tests inject {type:'local', path}.
//   clock: inject {now, today} (default current UTC).
export async function run(argv, options = {}) {
  try {
    return await runCore(argv, options);
  } catch (err) {
    // Environment problems like network, git or permissions are reported as a one-line cause + action instead of a stack trace.
    // The run trace was already closed in runCore's finally.
    reportFatal(err);
    return 1;
  } finally {
    const newerRelease = takeNewerReleaseMessage();
    if (newerRelease) console.error(newerRelease);
  }
}

// The repository already holds a later template than the one this run would fetch: true = stop, nothing is written
function isDowngradeRefused(opts, cwd, source) {
  if (opts.allowDowngrade || opts.mode === "skills") return false;
  const versionFile = join(cwd, PATHS.versionFile);
  const installed = existsSync(versionFile) ? parseExisting(readEditedText(versionFile))?.templateVersion : "";
  const version = installerVersion();
  // An installer at or above the installed version never brings an older template
  if (!installed || !version || compareVersions(installed, version) <= 0) return false;
  // An older installer: what decides is the template it would fetch (--template latest and a missing tag take main).
  // Read outside the repository, so a refused run leaves no trace in it
  const scratch = mkdtempSync(join(tmpdir(), "projectops-template-"));
  try {
    const tempDir = join(scratch, "template");
    acquireTemplate({ tempDir, source });
    const incoming = readTemplateVersion(tempDir);
    if (compareVersions(installed, incoming) <= 0) return false;
    console.error(t(isInstallerPublishedLatest() ? "downgrade.stoppedAtLatest" : "downgrade.stopped", { installed, version: incoming }));
    return true;
  } finally {
    remove(scratch);
  }
}

function peekLangAndForce(argv) {
  let flag = null;
  let force = false;
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--lang" && i + 1 < argv.length) flag = argv[++i];
    else if (a.startsWith("--lang=")) flag = a.slice("--lang=".length);
    else if (a === "--force" || a === "-y" || a === "--yes") force = true;
  }
  return { flag, force };
}

async function runCore(argv, { cwd = process.cwd(), source = { type: "git" }, clock } = {}) {
  const pre = peekLangAndForce(argv);
  const preLang = resolveLang({ flag: pre.flag, pinEnglish: pre.force || !process.stdout.isTTY });
  setLang(preLang.lang, preLang.source);
  let opts;
  try {
    opts = parseArgs(argv);
  } catch (e) {
    if (e instanceof CliError) { console.error(e.message); return 1; }
    throw e;
  }
  // Language: --lang > PROJECTOPS_LANG > system. Non-interactive runs are pinned to English
  // so logs do not depend on the runner's locale.
  const langInfo = resolveLang({ flag: opts.lang, pinEnglish: opts.force || !process.stdout.isTTY });
  setLang(langInfo.lang, langInfo.source);
  const readOnlyExitCode = await runReadOnlyMode(opts, cwd);
  if (readOnlyExitCode !== null) return readOnlyExitCode;
  if (source.type === "git" && opts.isLatestTemplateWanted) source = { ...source, isLatestWanted: true };
  if (isDowngradeRefused(opts, cwd, source)) return 1;

  if (opts.mode === "skills") return await runSkillsMode({ cwd, source, opts });
  // Interactive mode — run with no args or --mode interactive
  if (opts.mode === "interactive") {
    if (!process.stdout.isTTY) {
      console.error(t("cli.nonTty"));
      return 1;
    }
    return await runInteractive({}, { cwd, source, clock });
  }
  // Explicit mode without --force (the non-interactive CLI needs --force)
  if (!opts.force && !process.stdout.isTTY) {
    console.error(t("cli.needForce"));
    return 1;
  }

  return await runNonInteractive(opts, { cwd, source, clock });
}

// Read-only modes (version, help, options, doctor): print and return the exit code, null for any other mode
async function runReadOnlyMode(opts, cwd) {
  if (opts.showVersion) { console.log(readPkgVersion()); return 0; }
  if (opts.help) { console.log(helpText()); return 0; }
  // options mode — prints the option source of truth. AI agents read it in one go without digging through docs. Read-only, no network.
  if (opts.mode === "options") {
    const { buildSchema, renderText } = await import("./core/options-schema.js");
    const schema = buildSchema(readPkgVersion());
    console.log(opts.json ? JSON.stringify(schema, null, 2) : renderText(schema));
    return 0;
  }

  // doctor mode — read-only diagnosis. Does not download the template, so it works without a network.
  if (opts.mode === "doctor") {
    const { runDoctor } = await import("./commands/doctor.js");
    await runDoctor({ cwd });
    return 0;   // A diagnosis is not a failure — ends with 0 even when there are items to look at
  }

  return null;
}

// skills mode: install/update/remove IDE skills (no template integration)
async function runSkillsMode({ cwd, source, opts }) {
  // skills mode — install/update/remove IDE skills (no template integration).
  // Needs the skills/ source for the Cursor copy, so it runs after fetching the template.
  const tempDir = join(cwd, PATHS.tempDir);
  const interactive = !opts.force && process.stdout.isTTY;
  // Ctrl+C at a prompt exits the process directly (no trace armed in this mode): still drop the template copy
  const removeTempDirOnExit = () => remove(tempDir);
  process.once("exit", removeTempDirOnExit);
  try {
    // skills mode: skill CLIs import scripts/common > keep it out of the exclusions
    acquireTemplate({ tempDir, source, keep: [SHARED_SCRIPTS_DIR_NAME] });
    const templateVersion = readTemplateVersion(tempDir);
    return await runSkills({ templateVersion, tempDir, interactive });
  } finally {
    process.removeListener("exit", removeTempDirOnExit);
    remove(tempDir);
  }
}


// Non-interactive install (--force): detect > resolve options > fetch template > checks > install by mode > record > summary
async function runNonInteractive(opts, { cwd, source, clock }) {
  // Run trace — recording must start at the detect/decide steps so "why it was decided this way" is kept.
  const trace = createRunTrace();
  const recordArtifacts = opts.mode === "full" || opts.mode === "workflows";
  let disarmSignals = () => {};
  if (recordArtifacts) {
    trace.mirrorStart();
    // Even when cut off with Ctrl+C, the record up to here stays. The path is settled below, but
    // a signal can come at any time, so arm with targetRoot alone first.
    disarmSignals = trace.armSignals({ targetRoot: cwd, now: "", onCancel: () => printCancelNotice(trace.events) });
  }

  const facts = await detectInstallFacts({ opts, cwd, trace });
  if (facts.invalidPathsMessage) {
    console.error(facts.invalidPathsMessage);
    trace.mirrorStop();
    disarmSignals();
    return 1;
  }
  const { existing, types, version, versionCode, branch, repositoryDefaultBranch, repoName, paths } = facts;

  const { now, today } = clock || utcNow();
  const tempDir = join(cwd, PATHS.tempDir);

  const { resolved, sources, storeLocalesHint } = resolveInstallOptions({ opts, existing, types, cwd, paths, branch, trace });
  const { intent, deployTarget, publishTargets } = resolved;
  if (!reportReleaseLayout({ sources, resolved, branch, trace })) {
    trace.mirrorStop();
    disarmSignals();
    return 1;
  }

  const context = createContext({
    mode: opts.mode, force: true, types, version, versionCode, branch, paths,
    ...resolved,
    repoName,
    // The 4 real resolvers (including spring-app-yml)
    resolvers: makeResolvers(cwd, repoName, paths, types),
    now, today,
  });
  context.repositoryDefaultBranch = repositoryDefaultBranch;
  // An update refreshes what is installed; new workflows need --add-workflows or a choice named in this run
  context.isUpdate = hasInstalledAutomation(cwd);
  context.addNewWorkflows = opts.addNewWorkflows === true;
  context.askedWorkflowFolders = askedWorkflowFolders({
    // Without a stored type list nothing counts as newly added
    types, newTypes: existing?.types?.length ? types.filter((type) => !existing.types.includes(type)) : [],
    deployTarget: opts.deployTarget, publishTargets: opts.publishTargets, includeSecretBackup: opts.includeSecretBackup,
    aiPrSummary: opts.aiPrSummary, projectsSync: opts.projectsSync, issueAssignment: opts.issueAssignment,
  });

  traceResolvedContext({ trace, opts, context, existing, types, version, versionCode, branch, intent, deployTarget, publishTargets });

  let result = null;
  // Run boundary — the log alone must show "what ran with which arguments".
  trace.event("run", "start", opts.mode || "", {
    cli: "non-interactive", types, version, branch,
    force: true, deploy: deployTarget, publish: publishTargets, intent,
  });
  try {
    trace.step("acquire-template", () => acquireTemplate({ tempDir, source }), { source: source?.type || "git" });
    context.templateVersion = readTemplateVersion(tempDir);
    trace.event("detect", "template-version", context.templateVersion, { tempDir: PATHS.tempDir });

    // Short non-interactive banner (1 line, minimal log noise)
    printBannerCompact({ version: context.templateVersion, mode: opts.mode });

    // Checked before anything is written, migrations included
    if (context.isUpdate && recordArtifacts && !opts.allowBranchChange && reportTriggerBranchChanges({ context, tempDir, cwd, trace })) return 1;

    const gateResult = await runInstallGates({ opts, cwd, tempDir, context, types, deployTarget, recordArtifacts, trace });
    if (gateResult.isHalted) return 0;
    const { breakingReport, migrationsResult, orphanPending } = gateResult;

    switch (opts.mode) {
      case "full": result = trace.step("install-full", () => runFull(context, tempDir, cwd, { trace })); break;
      case "version": result = trace.step("install-version", () => runVersion(context, tempDir, cwd, { trace })); break;
      case "workflows": result = trace.step("install-workflows", () => runWorkflows(context, tempDir, cwd, { trace })); break;
      case "issues": result = trace.step("install-issues", () => runIssues(context, tempDir, cwd)); break;
      default:
        // Unknown mode → 0 copies, not an error
        break;
    }
    // Branch the layout needs: layout A creates the deploy branch (unless --no-create-branch), layout B the
    // development branch when the layout was picked in this run or --create-development-branch is given.
    // The run continues on failure (manual command shown)
    const layout = layoutBranches({ defaultBranch: branch, deployBranch: context.deployBranch, deployTriggerBranch: context.deployTriggerBranch });
    const isLayoutChosenNow = sources.release.source === "flag" || sources.release.source === "default";
    const releaseBranchResult = recordArtifacts && layout.layout === LAYOUT_A
      ? createReleaseBranch({ targetRoot: cwd, branch: layout.release, defaultBranch: branch, isRequested: !opts.noCreateBranch, trace })
      : null;
    const developmentBranchResult = await runDevelopmentBranchStep({
      isRequested: layout.layout !== LAYOUT_A && !opts.noCreateBranch
        && (opts.createDevelopmentBranch === true || (layout.layout === LAYOUT_B && isLayoutChosenNow && recordArtifacts)),
      targetRoot: cwd,
      branch: context.deployBranch || "develop", defaultBranch: branch, trace,
      say: (line) => console.error(line),
    });
    const isDevelopmentBranchReady = developmentBranchResult ? developmentBranchResult.status !== "failed" : null;
    // Typed branch values not applied — after branch creation, so a branch created just now is not reported.
    // A deploy branch the release step handled is reported by that step instead.
    const unappliedBranches = recordArtifacts ? listUnappliedBranchValues({
      targetRoot: cwd, defaultBranch: branch, deployBranch: context.deployBranch,
      deployTriggerBranch: releaseBranchResult ? "" : context.deployTriggerBranch,
      workflowsResult: result?.workflows, isBranchRecorded: result?.isBranchRecorded !== false, isNonInteractive: true, trace,
    }) : [];


    const { files, migrationGuidePath } = recordMigrationGuide({
      opts, cwd, now, trace, context, types, repoName, existing, branch, deployTarget, publishTargets, intent,
      storeLocalesHint, developmentBranchResult, isDevelopmentBranchReady, breakingReport, migrationsResult,
      orphanPending, result, recordArtifacts,
    });
    printFinishSummary({
      opts, cwd, context, types, version, branch, sources, storeLocalesHint, developmentBranchResult, releaseBranchResult, layout,
      unappliedBranches, migrationGuidePath, migrationsResult, result, files,
    });

    trace.event("run", "end", opts.mode || "", {
      workflowsCopied: result?.workflows?.copied ?? 0,
      workflowsSkipped: result?.workflows?.skipped ?? 0,
    });
  } catch (err) {
    // Log the failure cause — like a server log, it must be easy to pinpoint afterwards.
    trace.event("run", "error", opts.mode || "", {
      message: err?.message || String(err),
      stack: String(err?.stack || "").split("\n").slice(0, 3).join(" | "),
    });
    throw err;
  } finally {
    // Leave a record however it exits — including early return, mid-run cancel and exceptions.
    // The finish screen output must be inside try so it is captured in the mirror before closing here.
    if (recordArtifacts) {
      trace.finalize({ targetRoot: cwd, fromVersion: existing?.templateVersion || "", toVersion: context.templateVersion, now });
    } else {
      trace.mirrorStop();
    }
    // A Ctrl+C that arrived during the sync steps is handled here instead of being dropped by disarming
    await yieldToSignals();
    disarmSignals();
    remove(tempDir);
  }

  return 0;
}

// Detect what is already installed and the project facts (existing version.yml, types, version, branch, repo name, project paths)
// An invalid --paths value is returned as invalidPathsMessage so the caller can close the trace before exiting
async function detectInstallFacts({ opts, cwd, trace }) {
  // Load the existing version.yml — single source of truth for keeping version/version_code/project_paths
  const vyPath = join(cwd, "version.yml");
  const existing = existsSync(vyPath) ? parseExisting(readEditedText(vyPath)) : null;
  trace.event("detect", "existing-install", existing ? "found" : "none", {
    templateVersion: existing?.templateVersion || null,
    version: existing?.version || null,
    types: existing?.types || null,
  });

  // Detection (CLI args first, else auto-detect — the version.yml-first rule lives inside detectTypes/detectVersion)
  const types = opts.types.length ? opts.types : detectTypes(cwd);
  trace.event("detect", "types", types.join(",") || "(none)", {
    source: opts.types.length ? "cli-flag(--type)" : "auto-detect(marker file scan)",
  });
  // version: existing version.yml first (SSoT — prevents overwriting on re-run) → CLI value → file detection
  let version = (existing?.version) || opts.version || "";
  const versionCode = existing?.versionCode ?? 1; // Keep the existing build number
  // An installed repository keeps the branch its workflows were written for: the GitHub default branch can be the
  // development branch, and taking it would move the release pipeline there
  const repositoryDefaultBranch = detectDefaultBranch(cwd);
  const branch = releaseBaseBranch(existing, repositoryDefaultBranch);
  const repoName = detectRepoName(cwd);
  trace.event("detect", "repo", repoName || "(unknown)", { defaultBranch: branch, versionCode });
  let cliPaths;
  try {
    cliPaths = parsePathsCsv(opts.pathsCsv);
    validatePathsMap(cliPaths, { root: cwd, types });   // Filter before writing any file
  } catch (e) {
    if (e instanceof CliError) return { invalidPathsMessage: e.message };
    throw e;
  }
  const paths = await resolveProjectPaths({
    root: cwd, types, paths: cliPaths,
    existingPaths: existing?.paths ?? new Map(), force: true, tty: false, io: {},
  });
  // Read after the paths are settled: in a monorepo the version comes from the folders the install uses
  version ||= detectVersion(cwd, { types, paths });
  trace.event("detect", "version", version, {
    source: existing?.version ? "version.yml(existing value kept)"
      : (opts.version ? "cli-flag(--project-version)" : "project file detection"),
  });

  for (const [ty, pth] of paths) {
    // Record the basis too: "what was seen to choose that path" — the starting point for tracing a wrong path.
    const marker = markerForType(ty);
    const at = pth === "." ? marker : `${pth}/${marker}`;
    trace.event("detect", "project-path", ty, {
      path: pth,
      marker: existsSync(join(cwd, at)) ? at : `${at} (missing)`,
      source: parsePathsCsv(opts.pathsCsv).has(ty) ? "cli-flag(--paths)"
        : (existing?.paths?.has(ty) ? "version.yml(stored value)" : "marker file search"),
    });
  }
  return { existing, types, version, versionCode, branch, repositoryDefaultBranch, repoName, paths };
}

// Option values (intent, deploy, publish, ...) decided in resolve-options.js, with the basis of each recorded in the trace
function resolveInstallOptions({ opts, existing, types, cwd, paths, branch, trace }) {
  // Option values are decided in one place, resolve-options.js — same rules as interactive.
  const { values: resolved, sources } = resolveOptions({
    flags: {
      intent: opts.intent, deployTarget: opts.deployTarget, deployStyle: opts.deployStyle, publishTargets: opts.publishTargets,
      publishRemovals: opts.publishRemovals, includeSecretBackup: opts.includeSecretBackup, aiPrSummary: opts.aiPrSummary, projectsSync: opts.projectsSync, issueAssignment: opts.issueAssignment,
      deployBranch: opts.deployBranch, deployTriggerBranch: opts.deployTriggerBranch, ciMinutesSaver: opts.ciMinutesSaver, codeReviewCoderabbit: opts.codeReviewCoderabbit,
      releaseBranch: opts.releaseBranch, developmentBranch: opts.developmentBranch,
      language: opts.language, labelStyle: opts.labelStyle, issueCommentLanguage: opts.issueCommentLanguage,
    },
    existing, types, cwd, defaultBranch: branch,
  });
  const { intent, deployTarget, publishTargets } = resolved;
  const { before: beforeCleanup, applicable, droppedPublish } = sources;
  if (droppedPublish.length) console.error(t("options.publish.dropped", { value: droppedPublish.join(", ") }));
  // Multi-language store with store_locales unset: notice only — judged on the state before copying
  const storeLocalesHint = detectStoreLocalesHint({ root: cwd, existing, paths, trace });

  // Basis for settling the axes — "why this value" is the most confusing spot.
  // Records which won: CLI flag / saved value / intent derivation / type applicability cleanup.
  trace.event("resolve", "intent", String(intent ?? "(unset)"), { source: sources.intent });
  trace.event("resolve", "deploy", deployTarget, {
    source: sources.deploy,
    applicableForTypes: applicable.deploy,
    adjusted: beforeCleanup.deploy !== deployTarget
      ? `${beforeCleanup.deploy} → ${deployTarget} (not applicable to the selected types)` : null,
  });
  trace.event("resolve", "publish", publishTargets.join(",") || "(none)", {
    source: sources.publish,
    applicableForTypes: applicable.publish,
    adjusted: beforeCleanup.publish.join(",") !== publishTargets.join(",")
      ? `${beforeCleanup.publish.join(",") || "(none)"} → ${publishTargets.join(",") || "(none)"} (cleaned up, not applicable)` : null,
  });

  return { resolved, sources, storeLocalesHint };
}

// Release layout: stop on flags that cannot be combined, else print the notes and the resolved layout line.
// Returns false when the run must stop.
function reportReleaseLayout({ sources, resolved, branch, trace }) {
  const { release } = sources;
  const layout = layoutBranches({ defaultBranch: branch, deployBranch: resolved.deployBranch, deployTriggerBranch: resolved.deployTriggerBranch });
  const vars = { base: branch, release: layout.release, development: layout.work, work: layout.work, head: layout.head, deploy: layout.deploy || "" };
  if (release.error) {
    if (release.requested) Object.assign(vars, { release: release.requested.release || branch, development: release.requested.development || layout.work });
    trace.event("resolve", "release-layout-error", release.error, { defaultBranch: branch });
    console.error(t(release.error, vars));
    return false;
  }
  for (const note of release.notes) console.error(t(note, vars));
  const line = releaseLayoutLine(layout);
  console.error(t("release.resolved", { source: t(`release.source.${release.source}`), line }));
  trace.event("resolve", "release-layout", layout.layout, {
    source: release.source, work: layout.work, head: layout.head, base: layout.base,
    releaseBranch: resolved.releaseBranch || null, deployBranch: resolved.deployBranch || null, deployTriggerBranch: resolved.deployTriggerBranch || null,
  });
  return true;
}

// Snapshot of the final values: one trace line pins down what will be installed and how
function traceResolvedContext({ trace, opts, context, existing, types, version, versionCode, branch, intent, deployTarget, publishTargets }) {
  // Snapshot of the final values — this one line pins down "what will be installed and how".
  trace.event("resolve", "context", opts.mode || "", {
    types, version, versionCode, branch,
    deploy: deployTarget, publish: publishTargets, intent,
    secretBackup: context.includeSecretBackup,
    changelogProvider: context.changelogProvider,
    coderabbit: context.codeReviewCoderabbit,
    deployBranch: context.deployBranch || "(not given, falls back to develop)",
    deployTriggerBranch: context.deployTriggerBranch || "(not given, the default branch)",
    releaseBranch: context.releaseBranch || "(not recorded)",
    recordMode: context.recordMode,
  });
  trace.event("resolve", "semver-auto", String(context.semverAuto), {
    reason: existing?.options?.semverAuto != null ? "stored value in version.yml kept"
      : (existing ? "existing integrated repo without the key, turned on by default (announced in the summary)"
                  : "new integration, true"),
  });
  trace.event("resolve", "app-release", String(context.appRelease), {
    reason: existing?.options?.appRelease != null ? "stored value in version.yml kept" : "unset (key not written)",
  });
}

// An update that would move a workflow to another branch stops here and says which
function reportTriggerBranchChanges({ context, tempDir, cwd, trace }) {
  const changes = findTriggerBranchChanges({ context, tempDir, targetRoot: cwd });
  if (!changes.length) return false;
  console.error(t("run.branchChangeStopped", { count: changes.length }));
  for (const change of changes) {
    console.error(`   • ${change.file} (${change.event}): ${change.before} → ${change.after}`);
    trace.event("run", "cancelled", change.file, { event: change.event, before: change.before, after: change.after });
  }
  console.error(t("run.branchChangeHint"));
  return true;
}

// Pre-install gates: breaking-change warning > legacy migration > orphan workflow notice (isHalted stops the run)
async function runInstallGates({ opts, cwd, tempDir, context, types, deployTarget, recordArtifacts, trace }) {
  let breakingReport = null;
  let migrationsResult = null;
  let orphanPending = [];
  // Breaking changes gate (non-interactive warns and proceeds)
  const proceed = await trace.stepAsync("breaking-check", () => runBreakingCheck({
    cwd, tempDir, templateVersion: context.templateVersion, mode: opts.mode,
    onItems: (items) => { breakingReport = items; },
  }));
  trace.event("breaking", "result", proceed ? "proceed" : "halt", { items: (breakingReport ?? []).length });
  if (!proceed) {
    trace.event("run", "cancelled", "breaking-gate", { reason: "stopped by breaking-change warning" });
    return { isHalted: true };
  }

  // Legacy migration — only in modes that touch workflows. Non-interactive applies the safe tier automatically.
  if (recordArtifacts) {
    const history = createTemplateHistory(tempDir);
    const isUnchangedCopy = (fileName) => history.hasShipped(`${PATHS.workflowsDir}/${fileName}`, readFileSync(join(cwd, PATHS.workflowsDir, fileName), "utf8"));
    migrationsResult = await trace.stepAsync("legacy-migrations", () => runMigrations({ targetRoot: cwd, removeLegacy: opts.removeLegacy === true, isUnchangedCopy }));
    context.requiredWorkflows = migrationsResult.replacements ?? [];
    for (const a of migrationsResult.applied ?? []) trace.event("legacy", a.action === "error" ? "error" : "neutralized", a.from ?? a.id ?? "", { to: a.to ?? "", id: a.id ?? "" });
    for (const e of migrationsResult.confirmPending ?? []) trace.event("legacy", "leftover-old-gen", e.file, { replacement: e.replacedBy ?? "", reason: e.reason ?? "" });
  }

  // Orphan type workflow notice — non-interactive never neutralizes automatically (may be a deploy pipeline), notice only
  if (recordArtifacts) {
    const orphans = trace.step("orphan-scan",
      () => detectOrphanWorkflows({ tempDir, targetRoot: cwd, selectedTypes: types,
        // Also catch workflows that were turned off but remain and keep running
        options: { includeSecretBackup: context.includeSecretBackup, aiPrSummary: context.aiPrSummary, projectsSync: context.projectsSync, issueAssignment: context.issueAssignment, deployTarget } }),
      { selectedTypes: types });
    orphanPending = orphans.map((o) => o.filename);
    for (const o of orphans) trace.event("orphan", "detected", o.filename, { type: o.type, action: "notice only (non-interactive)" });
    for (const o of orphans) {
      console.error(t("run.orphanNotice", { type: o.type, file: o.filename }));
    }
  }

  return { isHalted: false, breakingReport, migrationsResult, orphanPending };
}

// Migration record: trace file paths first (the guide references them), the guide entry written only for full/workflows modes
function recordMigrationGuide({ opts, cwd, now, trace, context, types, repoName, existing, branch, deployTarget, publishTargets, intent,
  storeLocalesHint, developmentBranchResult, isDevelopmentBranchReady, breakingReport, migrationsResult, orphanPending, result, recordArtifacts }) {
  let migrationGuidePath = null;
  // Compute the record file paths first (the guide references them) and delay the actual write until after the finish screen —
  // so the terminal mirror captures the finish screen too.
  const files = recordArtifacts
    ? trace.paths({ fromVersion: existing?.templateVersion || "", toVersion: context.templateVersion, now })
    : null;
  if (recordArtifacts) {
    migrationGuidePath = appendGuideEntry(cwd, {
      now, mode: opts.mode, types, repoName,
      templateFrom: existing?.templateVersion || "", templateTo: context.templateVersion,
      options: { deploy: deployTarget, publish: publishTargets, secretBackup: context.includeSecretBackup, coderabbit: context.codeReviewCoderabbit, changelogProvider: context.changelogProvider, intent, semverAuto: context.semverAuto , appRelease: context.appRelease, language: context.language, labelStyle: context.labelStyle, closeOnRelease: context.closeOnRelease, projectsSync: context.projectsSync, excludedWorkflows: context.excludedWorkflows, storeLocales: context.storeLocales, storeLocalesIos: context.storeLocalesIos, storeLocalesPlay: context.storeLocalesPlay },
      storeLocalesHint,                                              // One checklist item
      branches: { defaultBranch: branch, deployBranch: context.deployBranch || "develop", ready: isDevelopmentBranchReady,
        created: developmentBranchResult ? developmentBranchResult.status === "created" : null, result: developmentBranchResult },
      breaking: breakingReport, migrations: migrationsResult, orphans: { cleaned: [], pending: orphanPending },
      events: trace.events, counters: { skipped: result?.workflows?.skipped ?? 0 },
      traceFile: files?.traceFile ?? "", logFile: files?.logFile ?? "",
    }).guidePath;
  }
  return { files, migrationGuidePath };
}

// Finish summary (printed in CLI mode too)
function printFinishSummary({ opts, cwd, context, types, version, branch, sources, storeLocalesHint, developmentBranchResult,
  releaseBranchResult, layout, unappliedBranches, migrationGuidePath, migrationsResult, result, files }) {
  printSummary({
    mode: opts.mode, types, version, deployBranch: context.deployBranch, migrationGuidePath,
    layout: layout.layout, releaseLine: releaseLayoutLine(layout), releaseBranch: layout.release, releaseBranchResult,
    developmentBranchResult,                                        // Creation result (null without the flag)
    shouldSuggestCreateBranchFlag: !developmentBranchResult && !opts.noCreateBranch, // Ran without the flag, so suggest it next time
    counters: { workflows: result?.workflows?.copied ?? 0, workflowFiles: result?.workflows?.copiedFiles ?? [], utilModules: 0 },
    skippedConflicts: result?.workflows?.skippedConflicts ?? [],   // Merge notice
    keptTemplates: result?.keptTemplates ?? [],                     // Changed templates left as they were
    isHistoryUnavailable: result?.isHistoryUnavailable,
    scriptCalls: result?.scriptCalls,                               // Workflow calls the installed scripts cannot answer
    legacyLeftover: migrationsResult?.confirmPending ?? [],         // Notice for old and new generations running together
    notInstalled: result?.workflows?.notInstalled ?? [],            // Notice for workflows not installed
    branchSynced: result?.workflows?.branchSynced ?? [],            // Kept files applied (branch-only diff)
    unappliedBranches, defaultBranch: branch,                       // Typed branch values not applied
    semverAutoNewlyOn: sources.semverAutoNewlyOn && context.semverAuto === true, // Notice that the update turned it on
    storeLocalesHint,                                               // Multi-language store notice
    verification: result?.verification,   // Post-install verification result (only in full/workflows modes)
    // The chosen values are needed to mention only what was picked
    aiPrSummary: context.aiPrSummary, codeReviewCoderabbit: context.codeReviewCoderabbit,
    logDir: files ? MIGRATION_DIR : null,   // Record location notice
    logFile: files?.logFile ?? null,
    traceFile: files?.traceFile ?? null,
  }, cwd);
}
