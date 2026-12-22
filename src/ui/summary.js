// Completion summary, printed to stderr after an install.
// ctx: { mode, types:[], version, counters:{ workflows, workflowFiles, utilModules }, ... }
// All wording lives in src/i18n/summary.*.js so the screen follows the display language.
import { isColorOff } from "./ansi.js";
import { AI_KEY_NAMES } from "../core/verify.js";
import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { WORKFLOW_COMMON_PREFIX, TEMPLATE_REPO_WEB_URL } from "../core/paths.js";
import { t } from "../i18n/index.js";
import { LAYOUT_A } from "../core/release-layout.js";
import { styleLabel } from "../core/label-style.js";

const SEPARATOR = "────────────────────────────────────────";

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
    BOLD: isTty ? "\u001b[1m" : "",
    YELLOW: isTty ? "\x1b[1;33m" : "",
    CYAN: isTty ? "\x1b[0;36m" : "",
    NC: isTty ? "\x1b[0m" : "",
    utilModulesCopied: (ctx?.counters ?? {}).utilModules ?? 0,
    // Without a README the version section is skipped, so do not claim it was added or auto-updated.
    hasReadme: existsSync(join(targetRoot, "README.md")),
  };
}

export function printSummary(ctx, targetRoot = ".", write = null) {
  const view = createView(ctx, targetRoot, write);
  printTitleAndFeatures(view);
  // Skills mode adds no files or workflows, so the screen ends here.
  if (view.mode === "skills") {
    printTemplateRepoOnly(view);
    return;
  }
  printAddedFiles(view);
  printWorkflowNotices(view);
  printScriptsAndUtilModules(view);
  printTypeTips(view);
  printLinksAndVerification(view);
  printTodoSteps(view);
  printGuideAndRunRecord(view);
}

function printTitleAndFeatures(view) {
  const { err, mode, hasReadme, utilModulesCopied } = view;
  err("");
  err(SEPARATOR);
  err("");
  err(t("done.title"));
  err("");
  err(SEPARATOR);
  err("");
  err(t("done.integrated"));

  switch (mode) {
    case "full":
      err(`  ✅ ${t("done.feat.version")}`);
      if (hasReadme) err(`  ✅ ${t("done.feat.readme")}`);
      err(`  ✅ ${t("done.feat.workflows")}`);
      if (utilModulesCopied > 0) err(`  ✅ ${t("done.feat.util", { count: utilModulesCopied })}`);
      err(`  ✅ ${t("done.feat.templates")}`);
      if (view.ctx?.codeReviewCoderabbit === true) err(`  ✅ ${t("done.feat.coderabbit")}`);
      err(`  ✅ ${t("done.feat.gitignore")}`);
      err(`  ✅ ${t("done.feat.guide")}`);
      break;
    case "version":
      err(`  ✅ ${t("done.feat.version")}`);
      if (hasReadme) err(`  ✅ ${t("done.feat.readme")}`);
      err(`  ✅ ${t("done.feat.gitignore")}`);
      err(`  ✅ ${t("done.feat.guide")}`);
      break;
    case "workflows":
      err(`  ✅ ${t("done.feat.workflows")}`);
      if (utilModulesCopied > 0) err(`  ✅ ${t("done.feat.util", { count: utilModulesCopied })}`);
      err(`  ✅ ${t("done.feat.guide")}`);
      break;
    case "issues":
      err(`  ✅ ${t("done.feat.templates")}`);
      break;
    case "skills":
      err(`  ✅ ${t("done.feat.skills")}`);
      break;
  }
}

function printTemplateRepoOnly({ err }) {
    err("");
    err(`  📖 TEMPLATE REPO: ${TEMPLATE_REPO_WEB_URL}`);
    err("");
    err(SEPARATOR);
    err("");
}

function printAddedFiles({ err, types, version, counters, hasReadme }) {
  err("");
  err(t("done.addedFiles"));
  err(`  📄 ${t("done.versionYml", { version, types: types.join(",") })}`);
  err(`  📝 ${hasReadme ? t("done.readmeAdded") : t("done.readmeMissing")}`);
  err("");
  err(t("done.addedWorkflows"));

  // Only files the copy engine actually wrote are listed (copiedFiles is the single source).
  const copiedFiles = counters.workflowFiles ?? [];
  const commonWorkflows = copiedFiles.filter((f) => f.startsWith(`${WORKFLOW_COMMON_PREFIX}-`));
  const typeWorkflows = copiedFiles.filter((f) => !f.startsWith(`${WORKFLOW_COMMON_PREFIX}-`));

  if (copiedFiles.length > 0) {
    err(`  📦 ${t("done.installedCount", { count: copiedFiles.length })}`);
    for (const wf of commonWorkflows) err(`     📌 ${wf}`);
    for (const wf of typeWorkflows) err(`     🎯 ${wf}`);
  } else {
    err(`  📦 ${t("done.noneInstalled")}`);
  }
}

// Notices about files the install kept, replaced or left out, each only when it applies
function printWorkflowNotices({ err, ctx, YELLOW, CYAN, NC }) {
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
    }
  }

  // No baseline to tell whether the file was edited: it was replaced and the original kept as .bak.
  const replaced = ctx?.replacedBak ?? [];
  if (replaced.length > 0) {
    err("");
    err(`  ${YELLOW}⚠️  ${t("done.replacedTitle", { count: replaced.length })}${NC}`);
    for (const f of replaced) err(`     💾 .github/workflows/${f}.bak`);
    err(`     ${t("done.replacedHint")}`);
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

function printScriptsAndUtilModules({ err, types, targetRoot, utilModulesCopied }) {
  err("");
  err("  🔧 .github/scripts/");
  err("     ├─ version_manager.sh");
  err("     └─ changelog_manager.py");
  err("");

  if (utilModulesCopied > 0) {
    err(`  🧙 ${t("done.utilTitle")}`);
    for (const type of types) {
      const utilDir = join(targetRoot, ".github/util", type);
      if (!existsSync(utilDir)) continue;
      let entries = [];
      try { entries = readdirSync(utilDir, { withFileTypes: true }); } catch { /* ignore */ }
      for (const e of entries) {
        if (e.isDirectory()) err(`     ├─ ${e.name} (${type})`);
      }
    }
    err("");
  }
}

function printTypeTips({ err, types, utilModulesCopied }) {
  if (types.includes("spring")) {
    err(`  💡 ${t("done.spring.title")}`);
    err(`     • ${t("done.spring.1")}`);
    err(`     • ${t("done.spring.2")}`);
    err(`     • ${t("done.spring.3")}`);
    err("");
  }
  if (types.includes("flutter") && utilModulesCopied > 0) {
    err(`  💡 ${t("done.flutter.title")}`);
    err("     • iOS TestFlight: .github/util/flutter/testflight-wizard/testflight-wizard.html");
    err("     • Android Play Store: .github/util/flutter/playstore-wizard/playstore-wizard.html");
    err("     • Firebase App Distribution: .github/util/flutter/firebase-wizard/firebase-wizard.html");
    err("     • Kakao / Google login (OAuth): .github/util/flutter/oauth-wizard/oauth-wizard.html");
    err(`     • ${t("done.flutter.open")}`);
    err("");
  }
  if (types.includes("react-native-expo")) {
    err(`  💡 ${t("done.expo.title")}`);
    err(`     • ${t("done.expo.1")}`);
    err(`     • ${t("done.expo.2")}`);
    err(`     • ${t("done.expo.3")}`);
    err("");
  }
  if (types.includes("react-native")) {
    err(`  ⚠️  ${t("done.reactNativeBare")}`);
    err("");
  }
}

function printLinksAndVerification({ err, ctx, YELLOW, CYAN, NC }) {
  err(`  📖 TEMPLATE REPO: ${TEMPLATE_REPO_WEB_URL}`);
  err(`  📚 ${t("done.workflowGuide")}`);

  // Post-install verification: expand only when something is wrong, one line otherwise.
  const verification = ctx?.verification;
  if (verification) {
    const unresolved = verification.unresolved || [];
    err(SEPARATOR);
    err("");
    if (unresolved.length === 0) {
      err(`✅ ${t("done.verify.ok")}`);
    } else {
      err(`${YELLOW}⚠️  ${t("done.verify.bad", { count: unresolved.length })}${NC}`);
      err("");
      err(`   ${t("done.verify.explain1")}`);
      err(`   ${t("done.verify.explain2")}`);
      err("");
      for (const u of unresolved.slice(0, 10)) {
        err(`   ${u.filename}:${u.line}  ${u.token}`);
      }
      if (unresolved.length > 10) err(`   ${t("done.verify.more", { count: unresolved.length - 10 })}`);
    }
    err("");

    printSecrets({ err, secrets: verification.secrets, CYAN, NC });
  }
}

// Secrets needed by the installed workflows only; optional AI keys are listed apart, on one line
function printSecrets({ err, secrets, CYAN, NC }) {
  if (!secrets || secrets.size === 0) return;
  const required = [...secrets].filter(([name]) => !AI_KEY_NAMES.includes(name));
  const optional = [...secrets.keys()].filter((name) => AI_KEY_NAMES.includes(name));
  if (required.length > 0) {
    err(`${CYAN}🔑 ${t("done.secrets.title", { count: required.length })}${NC}`);
    err("   → Repository Settings > Secrets and variables > Actions");
    err("");
    for (const [name, users] of required) {
      const where = users.length > 2 ? t("done.secrets.more", { list: users.slice(0, 2).join(", "), count: users.length - 2 }) : users.join(", ");
      err(`   ${name}`);
      err(`     └ ${where}`);
    }
    err("");
    err(`   💡 ${t("done.secrets.hint")}`);
    err("");
  }
  if (optional.length > 0) {
    err(`   ${t("done.secrets.optional", { list: optional.join(", ") })}`);
    err("");
  }
}

// Step 2 of layout A: the deploy branch (no development branch exists in this layout)
function printReleaseBranchStep(err, ctx) {
  const result = ctx.releaseBranchResult;
  const vars = { branch: ctx.releaseBranch, base: ctx.defaultBranch || "main", reason: result?.reason ?? "", command: result?.manualCommand ?? "" };
  const keyByStatus = { created: "release.branchCreated", skipped: "release.branchExists", waits: "release.branchWaitsForWorkflows",
    failed: "release.branchFailed", "not-requested": "release.branchNotRequested" };
  const key = keyByStatus[result?.status];
  if (!key) {
    err(`  2️⃣  ${t("release.branchWaitsForWorkflows", { ...vars, command: `git fetch origin ${vars.base}; git push origin origin/${vars.base}:refs/heads/${vars.branch}` })}`);
    return;
  }
  const isDone = result.status === "created" || result.status === "skipped";
  err(`  2️⃣  ${isDone ? "✅ " : ""}${t(key, vars)}`);
}

function printTodoSteps({ err, ctx, deployBranchName, BOLD, YELLOW, CYAN, NC }) {
  const deployBranchReady = ctx?.deployBranchReady === true; // the wizard confirmed or created it in this run
  err(SEPARATOR);
  err("");
  err(`${YELLOW}⚠️  ${t("done.todo.title")}${NC}`);
  err("");
  // The release layout in one line with the real branch names
  if (ctx?.releaseLine) {
    err(`  🌿 ${ctx.releaseLine}`);
    err("");
  }
  // A PAT is optional: releases complete without it, it only makes follow-up automation smoother.
  err(`  1️⃣  ${t("done.todo.pat")}`);
  err(`     → ${t("done.todo.pat1")}`);
  err(`        ${t("done.todo.pat2")}`);
  err("     → Repository Settings > Secrets > Actions");
  err("     → Secret Name: _GITHUB_PAT_TOKEN / Scopes: repo, workflow");
  err("");
  // Do not re-instruct a task the wizard already did.
  const branchResult = ctx?.developmentBranchResult ?? null; // --create-development-branch outcome
  if (ctx?.layout === LAYOUT_A) {
    printReleaseBranchStep(err, ctx);
  } else if (branchResult?.status === "created") {
    err(`  2️⃣  ✅ ${t("done.todo.branchCreated", { branch: deployBranchName, base: branchResult.base || "HEAD" })}`);
  } else if (branchResult?.status === "skipped") {
    err(`  2️⃣  ✅ ${t("done.todo.branchExists", { branch: deployBranchName })}`);
  } else if (branchResult?.status === "failed") {
    err(`  2️⃣  ${t("done.todo.branchFailed", { branch: deployBranchName, reason: branchResult.reason })}`);
    err(`     → ${branchResult.manualCommand}`);
  } else if (deployBranchReady) {
    err(`  2️⃣  ✅ ${t("done.todo.branchReady", { branch: deployBranchName })}`);
  } else if (ctx?.defaultBranch && deployBranchName === ctx.defaultBranch) {
    // Development on the default branch: it exists already, so there is nothing to create
    err(`  2️⃣  ✅ ${t("done.todo.branchIsDefault", { branch: deployBranchName })}`);
  } else {
    err(`  2️⃣  ${t("done.todo.branch", { branch: deployBranchName })}`);
    err(`     → git checkout -b ${deployBranchName} && git push -u origin ${deployBranchName}`);
    if (ctx?.shouldSuggestCreateBranchFlag === true) err(`     💡 ${t("done.todo.branchFlagHint")}`);
  }
  err("");
  // Only explain what the user selected: instructions for a disabled feature blur what to do.
  let step = 3;
  if (ctx?.aiPrSummary !== false) {
    err(`  ${step}️⃣  ${t("done.todo.ai")}`);
    err(`     → ${t("done.todo.ai1")}`);
    err(`        ${t("done.todo.ai2")}`);
    err("");
    err(`     ① ${t("done.todo.aiKey")}`);
    err("        https://aistudio.google.com/apikey");
    err(`     ② ${t("done.todo.aiRegister")}`);
    err("        Settings > Secrets and variables > Actions > New repository secret");
    err(`        ${BOLD}Name: GEMINI_API_KEY${NC}   Secret: ${t("done.todo.aiSecret")}`);
    err("");
    err(`     💡 ${t("done.todo.aiOthers")}`);
    err("        OPENAI_API_KEY, ANTHROPIC_API_KEY, GROQ_API_KEY, MISTRAL_API_KEY");
    err("");
    step++;
  }
  if (ctx?.codeReviewCoderabbit === true) {
    err(`  ${step}️⃣  ${t("done.todo.coderabbit")}`);
    err(`     → ${t("done.todo.coderabbit1")}`);
    err(`     → ${t("done.todo.coderabbit2")}`);
    err(`     → ${t("done.todo.coderabbit3")}`);
    err("");
    step++;
  }
  // Label sync only runs on pushes that change issue-labels.yml, and the first push after install can miss it.
  // Status labels missing means label automation is silently ignored, so ask for one manual run.
  err(`  ${step}️⃣  ${t("done.todo.labels")}`);
  err(`     → ${t("done.todo.labels1")}`);
  const [todoLabel, doingLabel] = ["status: todo", "status: in progress"].map((name) => styleLabel(name, ctx?.labelStyle));
  err(`     → ${t("done.todo.labels2", { todo: todoLabel, doing: doingLabel })}`);
  err("");
  step++;
  err(SEPARATOR);
}

function printGuideAndRunRecord({ err, ctx, CYAN, NC }) {
  err("");
  err(`${CYAN}📖 ${t("done.guide")}${NC}`);
  err("   → PROJECTOPS-SETUP-GUIDE.md");
  err("");
  // The run record goes last: with a long secret list the top scrolls away, and this is the first thing people need when something breaks.
  if (ctx?.logFile || ctx?.logDir || ctx?.migrationGuidePath) {
    err(`${CYAN}📁 ${t("done.log.title")}${NC}`);
    if (ctx?.logFile || ctx?.logDir) {
      err(`   ${t("done.log.log")}: ${ctx.logFile || `${ctx.logDir}/`}`);
      if (ctx.traceFile) err(`   ${t("done.log.events")}: ${ctx.traceFile}`);
    }
    if (ctx?.migrationGuidePath) err(`   ${t("done.log.guide")}: ${ctx.migrationGuidePath}`);
    err(`   ${t("done.log.note")}`);
    err(`   💡 ${t("done.log.ask")}`);
    err("");
  }
}

/**
 * One unapplied branch entry: kind + reason > files > next step (create command, deploy warning)
 */
function printUnappliedBranch(entry, defaultBranch, err) {
  const { kind, branch, reason, files = [] } = entry;
  err(`     ⏭️  ${t(`done.branchKind.${kind}`, { branch })}: ${t(`done.branchReason.${reason}`, { branch })}`);
  if (reason === "missing-on-remote" && files.length) err(`        ${t("done.branchFilesSkipped")}`);
  for (const f of files) err(`        • ${f}`);
  if (reason === "missing-on-remote") {
    err(`        ${t("done.branchCreateHint", { branch, base: defaultBranch })}`);
    if (kind === "deploy-trigger") err(`        ${t("done.branchDeployWarn")}`);
  }
}
