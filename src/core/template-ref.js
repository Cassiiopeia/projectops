// Which template version an installer fetches: the release tag of its own version.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { compareVersions } from "./breaking.js";
import { nonInteractiveGitEnv } from "./git-branch.js";

const TAG_LOOKUP_TIMEOUT_MILLISECONDS = 30000;
const REGISTRY_TIMEOUT_MILLISECONDS = 5000;
const PRINT_PUBLISHED_VERSION = `fetch(process.argv[1], { signal: AbortSignal.timeout(${REGISTRY_TIMEOUT_MILLISECONDS}) })
  .then((response) => response.ok ? response.json() : null).then((body) => process.stdout.write(String(body?.version ?? "")));`;
const RELEASE_TAG_RE = /refs\/tags\/v(\d+\.\d+\.\d+)$/;

/** Version of the running installer (package.json); "" when it cannot be read */
export function installerVersion() {
  try {
    return JSON.parse(readFileSync(new URL("../../package.json", import.meta.url), "utf8")).version || "";
  } catch {
    return "";
  }
}

// Inside a git hook these point git at the user's repository, so a download would write there
const REPOSITORY_POINTER_VARIABLES = ["GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
  "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_PREFIX", "GIT_CONFIG"];

// Every git call that downloads or reads the template goes through here. Calls that read the user's repository do not
export function runTemplateGit(args, { env = process.env, ...options } = {}) {
  const templateEnv = { ...env };
  for (const name of REPOSITORY_POINTER_VARIABLES) delete templateEnv[name];
  return execFileSync("git", args, { ...options, env: templateEnv });
}

// Released versions of the template repository; null when they cannot be listed (offline, no access)
function listReleaseVersions(repo) {
  try {
    const listed = runTemplateGit(["ls-remote", "--tags", "--refs", repo, "refs/tags/v*"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: TAG_LOOKUP_TIMEOUT_MILLISECONDS, env: nonInteractiveGitEnv() });
    return listed.split("\n").map((line) => RELEASE_TAG_RE.exec(line.trim())?.[1]).filter(Boolean);
  } catch {
    return null;
  }
}

// npm's latest is what `npx projectops@latest` would run; "" when the registry cannot be asked
function latestPublishedVersion() {
  // npx hands its registry setting to child processes
  const registry = (process.env.npm_config_registry || "https://registry.npmjs.org").replace(/\/+$/, "");
  try {
    // a child node keeps the caller synchronous on every platform (npm itself needs a shell on Windows)
    const found = execFileSync(process.execPath, ["-e", PRINT_PUBLISHED_VERSION, `${registry}/projectops/latest`],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: REGISTRY_TIMEOUT_MILLISECONDS + 2000 });
    return /^\d+\.\d+\.\d+$/.test(found.trim()) ? found.trim() : "";
  } catch {
    return "";
  }
}

/**
 * Installer version > full tag ref (null = default branch), notice key, newer release on npm, whether npm's latest is this installer
 * A failed tag lookup still asks for the tag: main is never taken without knowing the tag is missing
 */
export function chooseTemplateRef({ repo, version = installerVersion(), isLatestWanted = false }) {
  const latest = version ? latestPublishedVersion() : "";
  const newerVersion = latest && compareVersions(latest, version) > 0 ? latest : null;
  const isInstallerLatest = latest !== "" && compareVersions(latest, version) === 0;
  if (isLatestWanted || !version) return { ref: null, notice: null, newerVersion, isInstallerLatest };
  const released = listReleaseVersions(repo);
  if (released && !released.includes(version)) return { ref: null, notice: "template.tagMissing", newerVersion, isInstallerLatest };
  return { ref: `refs/tags/v${version}`, notice: released ? null : "template.lookupFailed", newerVersion, isInstallerLatest };
}
