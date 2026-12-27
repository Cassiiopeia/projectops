// Which template version an installer fetches: the release tag of its own version.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { compareVersions } from "./breaking.js";
import { nonInteractiveGitEnv } from "./git-branch.js";

const TAG_LOOKUP_TIMEOUT_MILLISECONDS = 30000;
const RELEASE_TAG_RE = /refs\/tags\/v(\d+\.\d+\.\d+)$/;

/** Version of the running installer (package.json); "" when it cannot be read */
export function installerVersion() {
  try {
    return JSON.parse(readFileSync(new URL("../../package.json", import.meta.url), "utf8")).version || "";
  } catch {
    return "";
  }
}

// Released versions of the template repository; null when they cannot be listed (offline, no access)
function listReleaseVersions(repo) {
  try {
    const listed = execFileSync("git", ["ls-remote", "--tags", "--refs", repo, "refs/tags/v*"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: TAG_LOOKUP_TIMEOUT_MILLISECONDS, env: nonInteractiveGitEnv() });
    return listed.split("\n").map((line) => RELEASE_TAG_RE.exec(line.trim())?.[1]).filter(Boolean);
  } catch {
    return null;
  }
}

/**
 * Installer version > { ref: tag to clone or null for the default branch, notice: message key or null,
 * newerVersion: a later release or null }
 * A failed lookup still asks for the tag: the default branch is never taken without knowing the tag is missing
 */
export function chooseTemplateRef({ repo, version = installerVersion(), isLatestWanted = false }) {
  const released = listReleaseVersions(repo);
  const highest = (released ?? []).reduce((top, each) => (compareVersions(each, top) > 0 ? each : top), version);
  const newerVersion = version && compareVersions(highest, version) > 0 ? highest : null;
  if (isLatestWanted || !version) return { ref: null, notice: null, newerVersion };
  if (released && !released.includes(version)) return { ref: null, notice: "template.tagMissing", newerVersion };
  return { ref: `v${version}`, notice: released ? null : "template.lookupFailed", newerVersion };
}
