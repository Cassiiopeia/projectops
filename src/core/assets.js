// Fetch template assets + apply exclusions.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { exists, readText, copyDirSync, remove } from "./fsutil.js";
import { DOCS_TO_REMOVE, PLUGIN_ITEMS_TO_REMOVE } from "./exclusions.js";
import { DEFAULT_VERSION } from "../context.js";
import { TEMPLATE_REPO } from "./paths.js";
import { chooseTemplateRef, installerVersion, runTemplateGit } from "./template-ref.js";
import { t } from "../i18n/index.js";

// Set by a fetch that saw a later release: the run says it once more when it ends
let newerReleaseMessage = "";
export function takeNewerReleaseMessage() {
  const message = newerReleaseMessage;
  newerReleaseMessage = "";
  return message;
}

// Set by the same fetch: npm's latest is this installer, so "run npx projectops@latest" would change nothing
let isFetchingInstallerLatest = false;
export function isInstallerPublishedLatest() {
  return isFetchingInstallerLatest;
}

// Folders this process fetched; anything else left there is from a run that did not finish
const acquired = new Set();

// Install the files with the line endings the repository stores: a CRLF shell script fails on a Linux runner
const CHECKOUT_SETTINGS = ["core.longpaths=true", "core.autocrlf=false", "core.eol=lf"];
const DOWNLOAD_OPTIONS = { stdio: ["ignore", "ignore", "pipe"] };

function cloneDefaultBranch({ tempDir, repo }) {
  runTemplateGit(["clone", ...CHECKOUT_SETTINGS.flatMap((setting) => ["-c", setting]), "--depth", "1", "--quiet", repo, tempDir], DOWNLOAD_OPTIONS);
}

// The full tag ref, so a branch of the same name is never taken. The remote stays: template history reads from it
function fetchReleaseTag({ tempDir, repo, ref }) {
  const git = (...args) => runTemplateGit(["-C", tempDir, ...args], DOWNLOAD_OPTIONS);
  git("init", "--quiet");
  for (const setting of CHECKOUT_SETTINGS) git("config", ...setting.split("="));
  git("remote", "add", "origin", repo);
  git("fetch", "--depth", "1", "--quiet", "origin", ref);
  git("checkout", "--quiet", "FETCH_HEAD");
  // a moved tag holds another version than its name says
  const expected = ref.replace("refs/tags/v", "");
  const found = readTemplateVersion(tempDir);
  if (found !== expected) {
    remove(tempDir);
    throw new Error(t("template.mismatch", { expected, found }));
  }
}

// Fetch the template into tempDir.
// source:
//   {type:'git', repo?, isLatestWanted?} → depth-1 fetch of the installer's release tag (default repo=TEMPLATE_REPO)
//   {type:'local', path}  → copy a local tree (for offline equivalence checks)
// Skip if this process already fetched it (prevents duplicate calls). Calls applyExclusions automatically after fetching.
// keep: exclusion entries to keep (skill install path needs scripts/common > ["scripts"])
export function acquireTemplate({ tempDir, source = { type: "git" }, keep = [], onStatus = (msg) => console.error(msg) }) {
  if (acquired.has(tempDir) && exists(join(tempDir, ".github"))) {
    applyExclusions(tempDir, { keep });
    return;
  }
  remove(tempDir);
  // The clone is synchronous and silent (--quiet, stdio ignored) — without a status line the
  // terminal looks frozen for the whole download (10-60s+ on a slow network). Announce first.
  const started = Date.now();
  onStatus(source.type === "local" ? "Copying projectops template…" : "Downloading projectops template…");
  if (source.type === "local") {
    copyDirSync(source.path, tempDir);
  } else {
    const repo = source.repo || TEMPLATE_REPO;
    // clone discards stdio, so the cause of failure is lost — a read-only folder would be misreported as "could not download".
    // Create it first so permission errors (EACCES/EPERM/EROFS) surface as is. clone works into an empty folder.
    mkdirSync(tempDir, { recursive: true });
    const { ref, notice, newerVersion, isInstallerLatest } = chooseTemplateRef({ repo, isLatestWanted: source.isLatestWanted });
    isFetchingInstallerLatest = isInstallerLatest;
    if (notice) onStatus(t(notice, { version: installerVersion() }));
    if (newerVersion) {
      newerReleaseMessage = t(source.isLatestWanted ? "template.newerInstaller" : "template.newer", { newer: newerVersion, version: installerVersion() });
      onStatus(newerReleaseMessage);
    }
    if (ref) fetchReleaseTag({ tempDir, repo, ref });
    else cloneDefaultBranch({ tempDir, repo });
  }
  acquired.add(tempDir);
  onStatus(`Template ready (${((Date.now() - started) / 1000).toFixed(1)}s)`);
  applyExclusions(tempDir, { keep });
}

// Delete DOCS_TO_REMOVE + PLUGIN_ITEMS_TO_REMOVE (except keep entries). skills/ is kept.
// The integration copy reads only explicit paths such as .github > scripts/ left in tempDir never reaches the user repo
export function applyExclusions(tempDir, { keep = [] } = {}) {
  const keptItems = new Set(keep);
  for (const doc of DOCS_TO_REMOVE) remove(join(tempDir, doc));
  for (const item of PLUGIN_ITEMS_TO_REMOVE) if (!keptItems.has(item)) remove(join(tempDir, item));
}

// The ^version: value in tempDir/version.yml. DEFAULT_VERSION if missing.
export function readTemplateVersion(tempDir) {
  const p = join(tempDir, "version.yml");
  if (!exists(p)) return DEFAULT_VERSION;
  for (const line of readText(p).split("\n")) {
    const m = line.match(/^version:\s*["']?([^"'\s]+)["']?/);
    if (m) return m[1];
  }
  return DEFAULT_VERSION;
}
