// Codex CLI adapter (skills management, marketplace registration/removal).
// Marketplace registration and plugin installation are separate Codex operations.
import { join } from "node:path";
import { existsSync, lstatSync, rmSync } from "node:fs";
import { LEGACY_CODEX_NAME, migrateConfigRoot } from "../legacy.js";
import { t } from "../../../i18n/index.js";
import { TEMPLATE_REPO_SLUG } from "../../paths.js";

const MARKETPLACE = TEMPLATE_REPO_SLUG;
const PLUGIN = "projectops";
const CORE_PLUGIN = "projectops@projectops";
const OLD_PLUGIN = `${LEGACY_CODEX_NAME}@${LEGACY_CODEX_NAME}`;
const EXTRAS_PLUGIN = "projectops-extras@projectops";
const EXTRAS_INSTALL_ARGS = ["plugin", "add", EXTRAS_PLUGIN];
const LEGACY_NATIVES = [LEGACY_CODEX_NAME, "SUH-DEVOPS-TEMPLATE"];
const LEGACY_MARKETPLACES = [LEGACY_CODEX_NAME, "SUH-DEVOPS-TEMPLATE"];

function nativeTarget(io) { return join(io.home(), ".agents/skills/projectops"); }

function list(io, args, field) {
  const result = io.run("codex", ["plugin", ...args, "list", "--json"]);
  if (result.code !== 0) return null;
  try {
    const rows = JSON.parse(result.stdout)[field];
    return Array.isArray(rows) ? rows : null;
  } catch { return null; }
}

function installedPlugins(io) {
  return list(io, [], "installed")?.filter((p) => p?.installed === true);
}

function findPlugin(plugins, id) {
  return plugins?.find((p) => p.pluginId === id);
}

function detect(io) {
  const native = [PLUGIN, ...LEGACY_NATIVES].some((name) => existsSync(join(io.home(), ".agents/skills", name)));
  if (!io.which("codex")) return { installed: native, version: null, cliMissing: true, note: t("ide.cliMissing") };
  const plugins = installedPlugins(io);
  const core = findPlugin(plugins, CORE_PLUGIN) || findPlugin(plugins, OLD_PLUGIN);
  return { installed: native || !!core, version: core?.version || null, cliMissing: false,
    note: t(plugins ? "ide.installable" : "ide.codex.listError") };
}

function addPlugin(io, id) {
  if (io.run("codex", ["plugin", "add", id]).code !== 0) return false;
  return findPlugin(installedPlugins(io), id)?.enabled === true;
}

function apply(io) {
  if (!io.which("codex")) { io.log(manualHint()); return false; }
  // A stale legacy marketplace snapshot can make `plugin list` fail: remove it and list again
  const plugins = installedPlugins(io) ?? (removeLegacyMarketplaces(io) ? installedPlugins(io) : undefined);
  if (!plugins) { io.log(t("ide.codex.listError")); return false; }
  const current = findPlugin(plugins, CORE_PLUGIN);
  const legacy = findPlugin(plugins, OLD_PLUGIN);
  // Re-adding a plugin enables it, including during unattended updates.
  if ((current || legacy)?.enabled === false) {
    io.log(t("ide.codex.disabled"));
    // Stale registrations break `marketplace upgrade`; skip while the legacy plugin still depends on one
    if (!legacy) removeLegacyMarketplaces(io);
    return true;
  }

  const markets = list(io, ["marketplace"], "marketplaces");
  if (!markets) { io.log(t("ide.codex.listError")); return false; }
  const registered = markets.some((m) => m.name === PLUGIN);
  io.log(t(registered ? "ide.codex.marketUpgrading" : "ide.codex.marketAdding"));
  const action = registered ? ["upgrade", PLUGIN] : ["add", MARKETPLACE];
  if (io.run("codex", ["plugin", "marketplace", ...action]).code !== 0 || !addPlugin(io, CORE_PLUGIN)) {
    io.log(t("ide.codex.marketError", { command: manualHint() }));
    return false;
  }
  io.log(t("ide.codex.marketDone"));
  io.log(t("ide.codex.hooksTrust"));
  migrateConfigRoot(io);
  if (legacy?.enabled !== false && !migrateLegacy(io, legacy, markets)) {
    io.log(t("ide.codex.migrationFailed"));
    return false;
  }
  if (findPlugin(plugins, EXTRAS_PLUGIN)?.enabled && !addPlugin(io, EXTRAS_PLUGIN)) {
    io.log(t("skills.extras.failed", { command: codexAdapter.extras.command }));
    return false;
  }
  return true;
}

function remove(io) {
  const tgt = nativeTarget(io);
  let removed = false;
  if (existsSync(tgt) || isSymlink(tgt)) {
    try { rmSync(tgt, { recursive: true, force: true }); io.log(t("ide.codex.skillsRemoved", { path: tgt })); removed = true; } catch (e) { removed = true; io.log(t("ide.codex.removeFailed", { path: tgt, error: e.message })); }
  }
  if (!removed) io.log(t("ide.codex.removeNone"));
  if (io.which("codex")) io.log(t("ide.codex.unregisterManual", { plugin: PLUGIN }));
  return true;
}

function isExtrasInstalled(io) {
  return !!findPlugin(installedPlugins(io), EXTRAS_PLUGIN);
}

// Codex runs plugin hooks only after the user trusts them in /hooks
function installExtras(io) {
  const isInstalled = addPlugin(io, EXTRAS_PLUGIN);
  // With core enabled, apply has already printed the notice
  if (isInstalled && !findPlugin(installedPlugins(io), CORE_PLUGIN)?.enabled) io.log(t("ide.codex.hooksTrust"));
  return isInstalled;
}

function manualHint() { return `codex plugin marketplace add ${MARKETPLACE}; codex plugin add ${CORE_PLUGIN}`; }

function removeMarketplace(io, name) {
  return io.run("codex", ["plugin", "marketplace", "remove", name]).code === 0;
}

// Removal needs no plugin list and fails harmlessly for names that are not registered
function removeLegacyMarketplaces(io) {
  return LEGACY_MARKETPLACES.filter((name) => removeMarketplace(io, name)).length > 0;
}

// Retire legacy installations only once their replacement is verified.
function migrateLegacy(io, legacy, markets) {
  if (legacy && io.run("codex", ["plugin", "remove", OLD_PLUGIN]).code !== 0) return false;
  for (const name of LEGACY_MARKETPLACES) {
    if (markets.some((m) => m.name === name) && !removeMarketplace(io, name)) return false;
  }
  for (const name of LEGACY_NATIVES) {
    const old = join(io.home(), ".agents/skills", name);
    if (isSymlink(old) || (name !== LEGACY_CODEX_NAME && existsSync(old))) {
      try { rmSync(old, { recursive: true, force: true }); io.log(t("ide.codex.legacy", { name })); } catch { return false; }
    }
  }
  return true;
}

function isSymlink(p) { try { return lstatSync(p).isSymbolicLink(); } catch { return false; } }

export const codexAdapter = {
  id: "codex", label: "Codex CLI", order: 40,
  detect, apply, remove, manualHint,
  extras: { isInstalled: isExtrasInstalled, install: installExtras, command: ["codex", ...EXTRAS_INSTALL_ARGS].join(" ") },
};
