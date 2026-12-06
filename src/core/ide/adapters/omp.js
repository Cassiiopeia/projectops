// omp (oh-my-pi) adapter: installs from the same marketplace as Claude Code via 'omp plugin'.
// omp exit codes are unreliable for "already exists", so results are read back from 'omp plugin list --json'.
import { migrateConfigRoot } from "../legacy.js";
import { t } from "../../../i18n/index.js";
import { TEMPLATE_REPO_SLUG } from "../../paths.js";

const CLI = "omp";
const MARKETPLACE_SOURCE = TEMPLATE_REPO_SLUG;
const MARKETPLACE_NAME = "projectops-marketplace";
const PLUGIN = `projectops@${MARKETPLACE_NAME}`;
const EXTRAS_PLUGIN = `projectops-extras@${MARKETPLACE_NAME}`;

// 'omp plugin list --json' → marketplace: [{ id, scope, entries: [{ version }] }]
function listPlugins(io) {
  const listResult = io.run(CLI, ["plugin", "list", "--json"]);
  try {
    const pluginList = JSON.parse(listResult.stdout || "{}");
    return Array.isArray(pluginList.marketplace) ? pluginList.marketplace : [];
  } catch { return []; }
}

function findPlugin(list, id) {
  const hit = list.find((p) => p && p.id === id);
  if (!hit) return null;
  const entry = Array.isArray(hit.entries) && hit.entries.length ? hit.entries[0] : {};
  return { scope: hit.scope || entry.scope || "user", version: entry.version || null };
}

function detect(io) {
  if (!io.which(CLI)) return { installed: false, version: null, cliMissing: true, note: t("ide.cliMissing") };
  const hit = findPlugin(listPlugins(io), PLUGIN);
  return { installed: !!hit, version: hit ? hit.version : null, cliMissing: false, scope: hit ? hit.scope : "" };
}

function apply(io) {
  if (!io.which(CLI)) { io.log(manualHint()); return false; }
  migrateConfigRoot(io);
  const before = listPlugins(io);
  if (findPlugin(before, PLUGIN)) return update(io, before);
  return install(io);
}

function install(io) {
  io.log(t("ide.omp.marketAdding"));
  const add = io.run(CLI, ["plugin", "marketplace", "add", MARKETPLACE_SOURCE]);
  io.log(t(add.code === 0 ? "ide.omp.marketAdded" : "ide.omp.marketSkipped"));
  io.log(t("ide.omp.installing"));
  io.run(CLI, ["plugin", "install", PLUGIN, "--scope", "user"]);
  const hit = findPlugin(listPlugins(io), PLUGIN);
  if (hit) { io.log(t("ide.omp.installed", { version: hit.version || "?" })); io.log(t("ide.omp.afterInstall")); return true; }
  io.log(t("ide.omp.installFailed", { market: MARKETPLACE_SOURCE, plugin: PLUGIN }));
  return false;
}

// 'plugin upgrade' only sees versions in the local catalog, so refresh it first. Extras share the marketplace.
function update(io, before) {
  io.log(t("ide.omp.updating"));
  io.run(CLI, ["plugin", "marketplace", "update", MARKETPLACE_NAME]);
  const targets = [PLUGIN];
  if (findPlugin(before, EXTRAS_PLUGIN)) targets.push(EXTRAS_PLUGIN);
  const up = io.run(CLI, ["plugin", "upgrade", ...targets]);
  const hit = findPlugin(listPlugins(io), PLUGIN);
  if (up.code === 0 && hit) { io.log(t("ide.omp.updated", { version: hit.version || "?" })); return true; }
  io.log(t("ide.omp.updateFailed", { plugin: PLUGIN }));
  return false;
}

function remove(io) {
  if (!io.which(CLI)) { io.log(t("ide.omp.notFound")); return true; }
  const before = listPlugins(io);
  if (!findPlugin(before, PLUGIN)) { io.log(t("ide.omp.removeNone")); return true; }
  io.log(t("ide.omp.removeTarget", { plugin: PLUGIN }));
  io.run(CLI, ["plugin", "uninstall", PLUGIN]);
  if (findPlugin(listPlugins(io), PLUGIN)) { io.log(t("ide.omp.removeFailed", { plugin: PLUGIN })); return false; }
  io.log(t("ide.omp.removed"));
  if (findPlugin(before, EXTRAS_PLUGIN)) io.log(t("ide.omp.extrasKept", { plugin: EXTRAS_PLUGIN }));
  return true;
}

const EXTRAS_INSTALL_ARGS = ["plugin", "install", EXTRAS_PLUGIN, "--scope", "user"];

function isExtrasInstalled(io) {
  return !!findPlugin(listPlugins(io), EXTRAS_PLUGIN);
}

function installExtras(io) {
  io.run(CLI, EXTRAS_INSTALL_ARGS);
  return isExtrasInstalled(io);
}

function manualHint() { return t("ide.omp.manual", { market: MARKETPLACE_SOURCE, plugin: PLUGIN }); }

export const ompAdapter = {
  id: "omp", label: "omp (oh-my-pi)", order: 65,
  detect, apply, remove, manualHint,
  extras: { isInstalled: isExtrasInstalled, install: installExtras, command: [CLI, ...EXTRAS_INSTALL_ARGS].join(" ") },
};
