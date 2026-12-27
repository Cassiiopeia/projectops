// Completion summary, printed to stderr after an install.
// ctx: { mode, types:[], version, counters:{ workflows, workflowFiles, utilModules }, ... }
// All wording lives in src/i18n/summary.*.js so the screen follows the display language.
import { AI_KEY_NAMES, groupSecrets } from "../core/verify.js";
import { isColorOff } from "./ansi.js";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { TEMPLATE_REPO_WEB_URL } from "../core/paths.js";
import { t } from "../i18n/index.js";
import { describeFix } from "../core/template-history.js";
import { LAYOUT_A } from "../core/release-layout.js";

const SEPARATOR = "────────────────────────────────────────";

const CRATES_PUBLISH_WORKFLOW = "PROJECT-RUST-CRATES-PUBLISH.yaml";
const RUST_SERVER_WORKFLOW = "PROJECT-RUST-SIMPLE-CICD.yaml";

// What the section functions share: the output writer, colors and the install facts of this run
// (colors only on a TTY; none when a writer is injected)
function createView(ctx, targetRoot, write) {
  const isTty = !isColorOff() && (write ? false : !!process.stderr.isTTY);
  return {
    ctx,
    targetRoot,
    mode: ctx?.mode,
    types: ctx?.types ?? [],
    version: ctx?.version ?? "",
    counters: ctx?.counters ?? {},
    deployBranchName: ctx?.deployBranch || "develop",
    err: (s = "") => (write ? write(`${s}\n`) : process.stderr.write(`${s}\n`)),
    YELLOW: isTty ? "\x1b[1;33m" : "",
    CYAN: isTty ? "\x1b[0;36m" : "",
    NC: isTty ? "\x1b[0m" : "",
    // Without a README the version section is skipped, so do not claim it was added or auto-updated.
    hasReadme: existsSync(join(targetRoot, "README.md")),
  };
}

export function printSummary(ctx, targetRoot = ".", write = null) {
  const view = createView(ctx, targetRoot, write);
  printInstalled(view);
  // Skills mode adds no files or workflows, so the screen ends here.
  if (view.mode === "skills") {
    printTemplateRepoOnly(view);
    return;
  }
  // What to do next comes first; notices and optional settings follow
  printNextSteps(view);
  printRequiredSecrets(view);
  printUnresolvedValues(view);
  printWorkflowNotices(view);
  printOptionalSteps(view);
  printGuideAndRunRecord(view);
}

// Title and one line naming what was installed (file names are in git status and the run log)
function printInstalled({ err, ctx, mode, types, version, counters, hasReadme }) {
  err("");
  err(SEPARATOR);
  err(t("done.title"));
  err(SEPARATOR);
  if (mode === "skills") {
    err(`  ✅ ${t("done.feat.skills")}`);
    return;
  }
  const workflowCount = (counters.workflowFiles ?? []).length;
  const parts = [];
  if (mode === "full" || mode === "version") parts.push(t("done.part.version", { version, types: types.join(",") }));
  if (mode === "full" || mode === "workflows") {
    parts.push(workflowCount > 0 ? t("done.part.workflows", { count: workflowCount }) : t("done.part.noWorkflowChange"));
  }
  if (mode === "full" || mode === "issues") parts.push(t("done.part.templates"));
  if (hasReadme && (mode === "full" || mode === "version")) parts.push(t("done.part.readme"));
  err(`  ✅ ${parts.join(", ")}`);
  if (ctx?.codeReviewCoderabbit === true) err(`  ✅ ${t("done.part.coderabbit")}`);
  if (types.includes("react-native")) err(`  ⚠️  ${t("done.reactNativeBare")}`);
  if (counters?.workflowFiles?.includes(RUST_SERVER_WORKFLOW)) err(`  ⚠️  ${t("done.rustHealthcheck")}`);
  // A published crate version cannot be removed: say when the first publish happens
  if (counters?.workflowFiles?.includes(CRATES_PUBLISH_WORKFLOW)) {
    err(`  ⚠️  ${t("done.cratesFirstPublish", { branch: ctx.releaseBranch || ctx.defaultBranch || "main" })}`);
  }
}

function printTemplateRepoOnly({ err }) {
  err("");
  err(`  📖 TEMPLATE REPO: ${TEMPLATE_REPO_WEB_URL}`);
  err("");
  err(SEPARATOR);
  err("");
}

// A command someone copies sits on its own line, so wrapping never breaks it
function printCommands(err, commands) {
  for (const command of commands) err(`       ${command}`);
}

// "a; b" (the manual command of the branch step) > one command per line
const splitCommands = (commandLine) => String(commandLine ?? "").split("; ").filter(Boolean);

function printNextSteps(view) {
  const { err, ctx, YELLOW, NC } = view;
  const base = ctx?.defaultBranch || "main";
  err("");
  err(`${YELLOW}${t("done.todo.title")}${NC}`);
  err(`  1. ${t("done.todo.push", { base })}`);
  const isOriginMissing = ctx?.releaseBranchResult?.reason === "no-origin";
  printCommands(err, [
    "git add .", 'git commit -m "chore: set up projectops"',
    ...(isOriginMissing ? ["git remote add origin <repository URL>"] : []),
    `git push -u origin ${base}`,
  ]);
  if (ctx?.layout === LAYOUT_A) printReleaseBranchStep(err, ctx);
  else printDevelopmentBranchStep(view);
  // The release layout in one line with the real branch names
  if (ctx?.releaseLine) err(`  🌿 ${ctx.releaseLine}`);
}

// Step 2 of layout A: the deploy branch (no development branch exists in this layout)
function printReleaseBranchStep(err, ctx) {
  const result = ctx.releaseBranchResult;
  const base = ctx.defaultBranch || "main";
  const vars = { branch: ctx.releaseBranch, base, reason: result?.reason ?? "" };
  if (result?.status === "created" || result?.status === "skipped") {
    err(`  2. ✅ ${t(result.status === "created" ? "release.branchCreated" : "release.branchExists", vars)}`);
    return;
  }
  // Without origin the push of step 1 comes first, so the branch is simply waiting for it
  const isOriginMissing = result?.reason === "no-origin";
  const keyByStatus = { failed: "release.branchFailed", "not-requested": "release.branchNotRequested" };
  const key = isOriginMissing ? null : keyByStatus[result?.status];
  err(`  2. ${t(key ?? "release.branchWaitsForWorkflows", vars)}`);
  const commands = isOriginMissing ? [] : splitCommands(result?.manualCommand);
  printCommands(err, commands.length ? commands
    : [`git fetch origin ${base}`, `git push origin origin/${base}:refs/heads/${ctx.releaseBranch}`]);
}

// Step 2 when a development branch feeds the release
function printDevelopmentBranchStep({ err, ctx, deployBranchName }) {
  const branchResult = ctx?.developmentBranchResult ?? null; // --create-development-branch outcome
  const vars = { branch: deployBranchName, base: branchResult?.base || "HEAD", reason: branchResult?.reason ?? "" };
  if (branchResult?.status === "created") {
    err(`  2. ✅ ${t("done.todo.branchCreated", vars)}`);
  } else if (branchResult?.status === "skipped") {
    err(`  2. ✅ ${t("done.todo.branchExists", vars)}`);
  } else if (branchResult?.status === "failed") {
    err(`  2. ${t("done.todo.branchFailed", vars)}`);
    printCommands(err, splitCommands(branchResult.manualCommand));
  } else if (ctx?.deployBranchReady === true) { // the wizard confirmed or created it in this run
    err(`  2. ✅ ${t("done.todo.branchReady", vars)}`);
  } else if (ctx?.defaultBranch && deployBranchName === ctx.defaultBranch) {
    return; // Development on the default branch: nothing to create
  } else {
    err(`  2. ${t("done.todo.branch", vars)}`);
    printCommands(err, [`git checkout -b ${deployBranchName}`, `git push -u origin ${deployBranchName}`]);
    if (ctx?.shouldSuggestCreateBranchFlag === true) err(`     💡 ${t("done.todo.branchFlagHint")}`);
  }
}

// Comma list wrapped to the terminal width (80 columns)
function printWrappedList(err, items) {
  let line = "";
  for (const item of items) {
    if (line && line.length + item.length > 72) {
      err(`   ${line.trimEnd()}`);
      line = "";
    }
    line += `${item}, `;
  }
  if (line) err(`   ${line.slice(0, -2)}`);
}

// Secrets the installed workflows cannot run without (optional AI keys are in the optional list)
function printRequiredSecrets({ err, ctx, CYAN, NC }) {
  const secrets = new Map([...(ctx?.verification?.secrets ?? [])].filter(([name]) => !AI_KEY_NAMES.includes(name)));
  if (secrets.size === 0) return;
  const { required, oneOf, optional } = groupSecrets(secrets);
  err("");
  err(`${CYAN}🔑 ${t("done.secrets.title", { count: required.length + oneOf.length })}${NC}`);
  err("   Settings > Secrets and variables > Actions");
  printWrappedList(err, required);
  for (const group of oneOf) err(`   ${t("done.secrets.oneOf", { names: group.join(" | ") })}`);
  if (optional.length) err(`   ${t("done.secrets.optional", { names: optional.join(", ") })}`);
}

// Post-install check: silent when clean
function printUnresolvedValues({ err, ctx, YELLOW, NC }) {
  const unresolved = ctx?.verification?.unresolved ?? [];
  if (unresolved.length === 0) return;
  err("");
  err(`${YELLOW}⚠️  ${t("done.verify.bad")}${NC}`);
  printWrappedList(err, [...new Set(unresolved.map((u) => u.token))]);
}

// A Play upload workflow is installed and store-deploy.json never answered android.wait_for_review
function isPlayReviewGuardUnanswered(targetRoot) {
  const workflowDir = join(targetRoot, ".github", "workflows");
  if (!existsSync(workflowDir) || !readdirSync(workflowDir).some((file) => file.endsWith("ANDROID-PLAYSTORE-CICD.yaml"))) return false;
  const configPath = join(targetRoot, ".github", "config", "store-deploy.json");
  if (!existsSync(configPath)) return true;
  try {
    return JSON.parse(readFileSync(configPath, "utf8")).android?.wait_for_review === undefined;
  } catch {
    return false; // a broken file is reported by the workflows and doctor
  }
}

const MISSED_FIX_SCREEN_LIMIT = 8;

// What a kept file goes without; the run log holds the whole list
function printMissedFixes(err, missed) {
  if (!missed || missed.fixes.length === 0) return;
  err(`        ${missed.since ? t("done.missedSince", { version: missed.since }) : t("done.missedSinceUnknown")}`);
  for (const fix of missed.fixes.slice(0, MISSED_FIX_SCREEN_LIMIT)) err(`          - ${describeFix(fix)}`);
  if (missed.fixes.length > MISSED_FIX_SCREEN_LIMIT) err(`          ${t("done.missedMore", { n: missed.fixes.length - MISSED_FIX_SCREEN_LIMIT })}`);
}

// Notices about files the install kept, replaced or left out, each only when it applies
function printWorkflowNotices({ err, ctx, targetRoot, YELLOW, CYAN, NC }) {
  // Workflows the user modified are kept as-is: say what differs and how to merge.
  const kept = ctx?.skippedConflicts ?? [];
  if (kept.length > 0) {
    err("");
    err(`  ${YELLOW}✋ ${t("done.keptTitle", { count: kept.length })}${NC}`);
    for (const k of kept) {
      const cnt = k.added != null && k.removed != null ? ` (${t("done.keptDiff", { added: k.added, removed: k.removed })})` : "";
      err(`     📝 ${k.filename}${cnt}`);
      if (k.incoming) {
        err(`        diff -u .github/workflows/${k.filename} ${k.incoming}`);
        err(`        git diff --no-index .github/workflows/${k.filename} ${k.incoming}`);
      }
      printMissedFixes(err, k.missed);
    }
    if (kept.some((k) => k.incoming)) {
      err(`     💡 ${t("done.keptHint1")}`);
      err(`        ${t("done.keptHint2")}`);
    }
  }

  // Templates and the label list the user changed stay; ours is next to them in incoming/
  const keptTemplates = ctx?.keptTemplates ?? [];
  if (keptTemplates.length > 0) {
    err("");
    err(`  ${YELLOW}✋ ${t("done.keptTemplatesTitle", { count: keptTemplates.length })}${NC}`);
    for (const k of keptTemplates) {
      err(`     📝 ${k.path}`);
      err(`        git diff --no-index ${k.path} ${k.incoming}`);
      printMissedFixes(err, k.missed);
    }
  }

  if (ctx?.isHistoryUnavailable) {
    err("");
    err(`  ${YELLOW}⚠️  ${t("done.historyUnavailable")}${NC}`);
  }

  // Workflows and scripts may now be of different versions: say whether every call still has its target
  const scriptCalls = ctx?.scriptCalls;
  if (scriptCalls) {
    err("");
    if (scriptCalls.length === 0) err(`  ✓ ${t("done.scriptCallsOk")}`);
    else {
      err(`  ${YELLOW}⚠️  ${t("done.scriptCallsTitle", { count: scriptCalls.length })}${NC}`);
      for (const problem of scriptCalls) {
        err(`     ${problem.workflow}:${problem.line}  ${t(`done.scriptCall.${problem.kind}`, { script: problem.script, detail: problem.detail })}`);
      }
    }
  }

  // The update turned on automatic semver for a repo that did not have the key: tell them, because the next release can jump.
  if (ctx?.semverAutoNewlyOn) {
    err("");
    err(`  ${YELLOW}⚠️  ${t("done.semverTitle")}${NC}`);
    err(`     ${t("done.semverBody")}`);
    err(`     ${t("done.semverOff")}`);
  }

  // Several store languages but no store_locales: every language still gets the same text. Notice only.
  if (ctx?.storeLocalesHint) {
    err("");
    err(`  ${CYAN}ℹ️  ${t("done.storeLocalesTitle", { locales: ctx.storeLocalesHint.locales.join(", ") })}${NC}`);
    err(`     ${t("done.storeLocalesHint")}`);
  }

  if (targetRoot && isPlayReviewGuardUnanswered(targetRoot)) {
    err("");
    err(`  ${CYAN}ℹ️  ${t("done.playReviewGuard")}${NC}`);
  }

  // Workflows left out on purpose: deleted by the user, listed in excluded_workflows, or needing a branch this repo lacks.
  const skippedNew = ctx?.notInstalled ?? [];
  if (skippedNew.length > 0) {
    err("");
    err(`  ${CYAN}ℹ️  ${t("done.notInstalledTitle", { count: skippedNew.length })}${NC}`);
    for (const s of skippedNew) {
      err(`     ⏭️  ${s.filename}  (${t(`done.notInstalled.${s.reason}`, { branch: ctx?.deployBranch || "develop" })})`);
      if (s.incoming) err(`        cp ${s.incoming} .github/workflows/${s.filename}`);
    }
    err(`     ${t("done.notInstalledHint")}`);
  }

  // Kept user-modified workflows that differed only in branch names were applied.
  const branchSynced = ctx?.branchSynced ?? [];
  if (branchSynced.length > 0) {
    err("");
    err(`  ${CYAN}ℹ️  ${t("done.branchSyncedTitle", { count: branchSynced.length })}${NC}`);
    for (const f of branchSynced) err(`     🔀 .github/workflows/${f}  (.bak)`);
  }

  // Typed branch values this run could not apply, with the reason — never keep the old branch silently.
  const unappliedBranches = ctx?.unappliedBranches ?? [];
  if (unappliedBranches.length > 0) {
    err("");
    err(`  ${YELLOW}⚠️  ${t("done.branchNotAppliedTitle", { count: unappliedBranches.length })}${NC}`);
    for (const entry of unappliedBranches) printUnappliedBranch(entry, ctx?.defaultBranch || "main", err);
  }

  // Retired old-generation workflows still installed: they run next to their replacements.
  const legacy = ctx?.legacyLeftover ?? [];
  if (legacy.length > 0) {
    err("");
    err(`  ${YELLOW}⚠️  ${t("done.legacyTitle", { count: legacy.length })}${NC}`);
    for (const e of legacy) {
      err(`     🗑️  ${e.file}${e.replacedBy ? `  →  ${e.replacedBy}` : ""}`);
      err(`        git rm .github/workflows/${e.file}`);
    }
    err(`     ${t("done.legacyHint")}`);
  }
}

// One line per optional setting; the how-to is in the setup guide. Disabled features are not listed
function printOptionalSteps({ err, ctx, types, counters }) {
  err("");
  err(t("done.optional.title"));
  err(`  • ${t("done.optional.pat")}`);
  if (ctx?.aiPrSummary !== false) err(`  • ${t("done.optional.ai")}`);
  if (ctx?.codeReviewCoderabbit === true) err(`  • ${t("done.optional.coderabbit")}`);
  // Status labels missing means label automation is silently ignored
  err(`  • ${t("done.optional.labels")}`);
  err(`    ${t("done.optional.labelsWhy")}`);
  if (types.includes("flutter") && (counters.utilModules ?? 0) > 0) err(`  • ${t("done.optional.flutter")}`);
  if (types.includes("react-native-expo")) err(`  • ${t("done.optional.expo")}`);
}

function printGuideAndRunRecord({ err, ctx, CYAN, NC }) {
  err("");
  err(`${CYAN}📖 ${t("done.guide")}${NC} .github/PROJECTOPS-SETUP-GUIDE.md`);
  const logDir = ctx?.logDir || (ctx?.logFile ? dirname(ctx.logFile) : "");
  if (logDir) err(`📁 ${t("done.log.title")}: ${logDir}/`);
  err(SEPARATOR);
}

/**
 * One unapplied branch entry: kind + reason > files > next step (create command, deploy warning)
 */
function printUnappliedBranch(entry, defaultBranch, err) {
  const { kind, branch, reason, files = [] } = entry;
  err(`     ⏭️  ${t(`done.branchKind.${kind}`, { branch })}: ${t(`done.branchReason.${reason}`, { branch })}`);
  if (reason === "missing-on-remote" && files.length) err(`        ${t("done.branchFilesSkipped")}`);
  for (const f of files) err(`        • ${f}`);
  if (reason === "not-pushed") printCommands(err, [`git push -u origin ${branch}`]);
  if (reason === "missing-on-remote") {
    err(`        ${t("done.branchCreateHint", { branch, base: defaultBranch })}`);
    printCommands(err, [`git branch ${branch} ${defaultBranch}`, `git push -u origin ${branch}`]);
    if (kind === "deploy-trigger") err(`        ${t("done.branchDeployWarn")}`);
  }
}
