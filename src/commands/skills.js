// IDE skills install orchestrator.
// Registry based — does not know individual IDEs by name, only iterates the ADAPTERS array.
// A new IDE works with just a file in adapters/ + registry entry, with no changes here.
import { ADAPTERS } from "../core/ide/registry.js";
import { versionTag } from "../core/ide/util.js";
import { defaultIo } from "../core/ide/runner.js";
import * as skillsPrompts from "../ui/skills-prompts.js";
import { t } from "../i18n/index.js";
import { yieldToSignals } from "../core/run-trace.js";
import { PYTHON_DOWNLOAD_URL, PYTHON_MINIMUM_VERSION, probePython, pythonInstallCommand } from "../core/python-check.js";

// Collect status → [{adapter, status}]. Optional adapters are left out when undetectable (cliMissing).
export function collectStatuses(io) {
  const rows = [];
  for (const a of ADAPTERS) {
    const status = safe(() => a.detect(io), { installed: false, version: null, cliMissing: true });
    if (a.optional && status.cliMissing) continue; // Conditional items like the harness are hidden when unavailable
    rows.push({ adapter: a, status });
  }
  return rows;
}

// Status display strings (for display, pure).
export function formatStatuses(rows, templateVersion) {
  return rows.map(({ adapter, status }) => {
    const label = adapter.label.padEnd(12);
    if (status.cliMissing) return `${label}: ${status.note || t("skills.status.noCli")}`;
    if (status.installed) {
      const v = status.version ? ` (v${status.version})` : "";
      return `${label}: ${t("skills.status.installed")}${v}${versionTag(status.version, templateVersion)}`;
    }
    return `${label}: ${status.note || t("skills.status.notInstalled")}`;
  });
}

// Shared entry for interactive/non-interactive. opts: {io, templateVersion, sourceSkillsDir, tempDir, interactive, ui, installedOnly}
// installedOnly (update mode): limits non-interactive apply to already-installed adapters.
// targets: adapter ids to limit non-interactive apply to (the tools the start card named).
// Never installs into IDEs not yet installed — an update's contract is "bring what exists up to date".
export async function runSkills(opts = {}) {
  const io = opts.io || defaultIo();
  const ui = opts.ui || skillsPrompts;
  const ctx = { templateVersion: opts.templateVersion || "", sourceSkillsDir: opts.sourceSkillsDir, tempDir: opts.tempDir };

  const rows = collectStatuses(io);
  io.log("");
  io.log(t("skills.statusTitle"));
  for (const line of formatStatuses(rows, ctx.templateVersion)) io.log(line);
  io.log("");

  // Non-interactive: run apply (install/update) in order on every detected (= manageable) adapter.
  // With installedOnly, installed adapters only (update mode — IDEs not installed are left alone).
  let exitCode = 0;
  if (!opts.interactive) {
    for (const { adapter, status } of rows) {
      if (opts.installedOnly && !status.installed) continue;
      if (opts.targets && !opts.targets.includes(adapter.id)) continue;
      const ok = safe(() => adapter.apply(io, ctx), false);
      if (!ok && !status.cliMissing) exitCode = 1;
      // Each adapter runs synchronously (spawnSync, file copies): let a Ctrl+C stop the run before the next one
      await yieldToSignals();
    }
    // The start card asks nothing about the advanced features, so say how to add them
    if (opts.targets) showExtrasCommands(io, rows.filter(({ adapter }) => opts.targets.includes(adapter.id)));
    showPythonNotice(io, opts);
    return exitCode;
  }

  // Interactive: choose action → IDE multiselect → run.
  const action = await ui.selectAction();
  if (action == null || action === skillsPrompts.CANCEL || action === "skip") {
    io.log(t("skills.unchanged"));
    return 0;
  }

  const choices = rows.map(({ adapter, status }) => ({
    id: adapter.id, label: adapter.label,
    disabled: action === "apply" && status.cliMissing, // Install needs the CLI; removal is always a candidate
  }));
  const preselect = rows
    .filter(({ status }) => action === "apply" ? !status.cliMissing : true)
    .map(({ adapter }) => adapter.id);

  const targets = await ui.selectTargets(choices, preselect, action);
  if (targets == null || targets === skillsPrompts.CANCEL || !targets.length) {
    io.log(t("skills.noneSelected"));
    return 0;
  }

  const selected = new Set(targets);
  for (const { adapter } of rows) {
    if (!selected.has(adapter.id)) continue;
    io.log("");
    io.log(t(action === "apply" ? "skills.header.apply" : "skills.header.remove", { label: adapter.label }));
    const ok = safe(() => (action === "apply" ? adapter.apply(io, ctx) : adapter.remove(io, ctx)), false);
    if (!ok) { selected.delete(adapter.id); exitCode = 1; }
    await yieldToSignals();
  }
  if (action === "apply" && await offerExtras(io, ui, rows, selected)) exitCode = 1;
  if (action === "apply") showPythonNotice(io, opts);
  return exitCode;
}

// Advanced features (extras plugin) after an install: only for chosen IDEs that offer it and do not have it yet
// Already in another IDE on this machine > offer to match it (default yes); nowhere yet > ask once (default no) and show the commands on no
async function offerExtras(io, ui, rows, selected) {
  const extrasRows = rows.filter(({ adapter, status }) => adapter.extras && !status.cliMissing);
  if (!extrasRows.some(({ adapter }) => selected.has(adapter.id))) return;
  const installedIn = extrasRows.filter(({ adapter }) => safe(() => adapter.extras.isInstalled(io), false));
  const missing = extrasRows.filter(({ adapter }) => selected.has(adapter.id) && !installedIn.some((row) => row.adapter === adapter));
  if (!missing.length) return;

  const labelsOf = (list) => list.map(({ adapter }) => adapter.label).join(", ");
  io.log("");
  const isAlreadyUsed = installedIn.length > 0;
  const message = isAlreadyUsed
    ? t("skills.extras.promptMatch", { targets: labelsOf(missing), installed: labelsOf(installedIn) })
    : t("skills.extras.prompt");
  const answer = await ui.confirmExtras(message, isAlreadyUsed);
  if (answer !== true) {
    io.log(t("skills.extras.later"));
    for (const { adapter } of missing) io.log(`  ${adapter.label}: ${adapter.extras.command}`);
    return;
  }
  let failed = false;
  for (const { adapter } of missing) {
    io.log(t("skills.extras.header", { label: adapter.label }));
    const isInstalled = safe(() => adapter.extras.install(io), false);
    if (!isInstalled) failed = true;
    io.log(isInstalled ? t("skills.extras.installed") : t("skills.extras.failed", { command: adapter.extras.command }));
    await yieldToSignals();
  }
  return failed;
}

function showExtrasCommands(io, rows) {
  const missing = rows.filter(({ adapter, status }) => adapter.extras && !status.cliMissing && !safe(() => adapter.extras.isInstalled(io), false));
  if (!missing.length) return;
  io.log("");
  io.log(t("skills.extras.later"));
  for (const { adapter } of missing) io.log(`  ${adapter.label}: ${adapter.extras.command}`);
}

// Last line after an install: the skills will not run without Python. opts.probePython is a test seam
function showPythonNotice(io, opts) {
  const python = safe(opts.probePython || probePython, { state: "ok" });
  if (python.state === "ok") return;
  io.log("");
  const howTo = safe(pythonInstallCommand, null) || PYTHON_DOWNLOAD_URL;
  io.log(t("skills.python.needed", { minimum: PYTHON_MINIMUM_VERSION, howTo }));
}

function safe(fn, fallback) { try { return fn(); } catch { return fallback; } }
