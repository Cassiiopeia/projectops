// Codex CLI adapter (skills management, marketplace registration/removal).
// Marketplace add/upgrade is the main path. The native ~/.agents/skills/projectops symlink is used for detection and removal.
import { join } from "node:path";
import { existsSync, lstatSync, rmSync } from "node:fs";
import { migrateConfigRoot } from "../legacy.js";
import { t } from "../../../i18n/index.js";
import { TEMPLATE_REPO_SLUG } from "../../paths.js";

const MARKETPLACE = TEMPLATE_REPO_SLUG;
const PLUGIN = "projectops";
// Advanced features plugin; Codex names the marketplace after its catalog name (projectops)
const EXTRAS_PLUGIN = "projectops-extras@projectops";
const EXTRAS_INSTALL_ARGS = ["plugin", "add", EXTRAS_PLUGIN];
const LEGACY_NATIVES = ["SUH-DEVOPS-TEMPLATE"];
const LEGACY_MARKETPLACES = ["SUH-DEVOPS-TEMPLATE"];

function nativeTarget(io) { return join(io.home(), ".agents/skills/projectops"); }

function detect(io) {
  const tgt = nativeTarget(io);
  const nativeInstalled = existsSync(tgt);
  if (nativeInstalled) return { installed: true, version: null, cliMissing: false, note: "native skills" };
  if (!io.which("codex")) return { installed: false, version: null, cliMissing: true, note: t("ide.cliMissing") };
  return { installed: false, version: null, cliMissing: false, note: t("ide.installable") };
}

function apply(io) {
  if (!io.which("codex")) { io.log(manualHint()); return false; }
  migrateLegacy(io);
  migrateConfigRoot(io);
  io.log(t("ide.codex.marketAdding"));
  const add = io.run("codex", ["plugin", "marketplace", "add", MARKETPLACE]);
  io.log(t(add.code === 0 ? "ide.codex.marketAdded" : "ide.codex.marketSkipped"));
  io.log(t("ide.codex.marketUpgrading"));
  if (io.run("codex", ["plugin", "marketplace", "upgrade", PLUGIN]).code === 0) { io.log(t("ide.codex.marketDone")); return true; }
  io.log(t("ide.codex.marketError", { market: MARKETPLACE }));
  return false;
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

// Advanced features: 'codex plugin list --json' > installed[].pluginId
function isExtrasInstalled(io) {
  const listResult = io.run("codex", ["plugin", "list", "--json"]);
  try {
    const installed = JSON.parse(listResult.stdout || "{}").installed;
    return Array.isArray(installed) && installed.some((plugin) => plugin && plugin.pluginId === EXTRAS_PLUGIN);
  } catch { return false; }
}

// Codex runs plugin hooks only after the user trusts them in /hooks
function installExtras(io) {
  const isInstalled = io.run("codex", EXTRAS_INSTALL_ARGS).code === 0 && isExtrasInstalled(io);
  if (isInstalled) io.log(t("ide.codex.extrasHooksTrust"));
  return isInstalled;
}

function manualHint() { return `  💡 Codex CLI: codex plugin marketplace add ${MARKETPLACE}`; }

// Clean up the old native skills folder/symlink + old marketplace. Failure is harmless.
function migrateLegacy(io) {
  for (const name of LEGACY_NATIVES) {
    const old = join(io.home(), ".agents/skills", name);
    if (existsSync(old) || isSymlink(old)) {
      try { rmSync(old, { recursive: true, force: true }); io.log(t("ide.codex.legacy", { name })); } catch { /* ignore */ }
    }
  }
  if (io.which("codex")) for (const mp of LEGACY_MARKETPLACES) io.run("codex", ["plugin", "marketplace", "remove", mp]);
}

function isSymlink(p) { try { return lstatSync(p).isSymbolicLink(); } catch { return false; } }

export const codexAdapter = {
  id: "codex", label: "Codex CLI", order: 40,
  detect, apply, remove, manualHint,
  extras: { isInstalled: isExtrasInstalled, install: installExtras, command: ["codex", ...EXTRAS_INSTALL_ARGS].join(" ") },
};
