// Git history of the downloaded template. Answers two questions about a file in the user's repo:
// was it ever shipped as is (otherwise the user edited it), and which fixes came after the version it is closest to.
// The history is fetched only when a question is asked, so an up-to-date install stays a depth-1 download.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { existsSync } from "node:fs";
import { lineDiffCounts } from "./incoming.js";

const HISTORY_PATHS = [".github/scripts", ".github/util", ".github/config", ".github/workflows",
  ".github/ISSUE_TEMPLATE", ".github/DISCUSSION_TEMPLATE", ".github/PULL_REQUEST_TEMPLATE.md", ".github/i18n/ko"];
const KOREAN_OVERLAY = ".github/i18n/ko/";
const WORKFLOWS_PREFIX = ".github/workflows/";
// Release, sync and merge commits carry no fix of their own
const NO_FIX_SUBJECT = /^(Merge |projectops version management|Sync plugin manifest)/;

// git object id of a text file as the repository stores it (LF)
function blobId(text) {
  const body = Buffer.from(String(text), "utf8");
  return createHash("sha1").update(`blob ${body.length}\0`).update(body).digest("hex");
}

// "Title : type : detail <issue urls>" > { title, issues }
function toFix(subject) {
  const title = subject.split(" : ")[0].trim();
  const issues = [...subject.matchAll(/\/issues\/(\d+)/g)].map((match) => `#${match[1]}`);
  return { title, issues: [...new Set(issues)] };
}

export const describeFix = ({ title, issues }) => (issues.length ? `${title} (${issues.join(", ")})` : title);

// Run log form of a missed-fix record
export const missedDetails = (missed) => ({ since: missed?.since || "", fixes: (missed?.fixes || []).map(describeFix) });

export function createTemplateHistory(tempDir) {
  let versionsByPath = null; // template path > [{ commit, subject, blob, order }] newest first
  const releases = new Map();
  const git = (...args) => execFileSync("git", ["-C", tempDir, ...args],
    { encoding: "utf8", maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "ignore"] });

  const load = () => {
    if (versionsByPath) return versionsByPath;
    versionsByPath = new Map();
    if (!existsSync(join(tempDir, ".git"))) return versionsByPath; // no history: every unknown file counts as edited
    try {
      if (git("rev-parse", "--is-shallow-repository").trim() === "true") {
        console.error("Reading template history to check your files…");
        try { git("fetch", "--quiet", "--unshallow", "--tags", "origin"); } catch { /* offline: use what is here */ }
      }
      let current = null;
      let order = 0;
      const log = git("log", "HEAD", "--topo-order", "--raw", "--no-renames", "--no-abbrev",
        "--format=%x01%H%x09%s", "--", ...HISTORY_PATHS);
      for (const line of log.split("\n")) {
        if (line.startsWith("\x01")) {
          const [commit, subject] = line.slice(1).split("\t");
          current = { commit, subject, order: order++ };
          continue;
        }
        const match = line.match(/^:\d+ \d+ [0-9a-f]+ ([0-9a-f]+) [AM]\t(.+)$/);
        if (!match || !current) continue;
        if (!versionsByPath.has(match[2])) versionsByPath.set(match[2], []);
        versionsByPath.get(match[2]).push({ ...current, blob: match[1] });
      }
    } catch { versionsByPath = new Map(); }
    return versionsByPath;
  };

  // Every shipped version of an installed path, newest first. Workflows move between type folders: match by file name.
  const versionsOf = (path) => {
    const all = load();
    let lists;
    if (path.startsWith(WORKFLOWS_PREFIX)) {
      const name = path.split("/").pop();
      lists = [...all].filter(([source]) => source.startsWith(WORKFLOWS_PREFIX) && source.split("/").pop() === name).map(([, list]) => list);
    } else {
      lists = [all.get(path) || [], all.get(path.replace(".github/", KOREAN_OVERLAY)) || []];
    }
    return lists.flat().sort((a, b) => a.order - b.order);
  };

  const releaseOf = (commit) => {
    if (!releases.has(commit)) {
      let tag = "";
      try { tag = git("tag", "--contains", commit, "--list", "v*", "--sort=v:refname").split("\n")[0]; } catch { /* no tags */ }
      releases.set(commit, tag);
    }
    return releases.get(commit);
  };

  return {
    hasShipped(path, content) {
      const ids = new Set([blobId(content), blobId(String(content).replace(/\r\n/g, "\n"))]);
      return versionsOf(path).some((version) => ids.has(version.blob));
    },

    /**
     * Fixes that the user's copy does not have: { since, fixes: [{ title, issues }] }, null when unknown.
     * The base version is the shipped one with the fewest differing lines (values filled in at install differ in every one alike).
     */
    missedFixes(path, content) {
      const versions = versionsOf(path);
      if (versions.length === 0) return null;
      const text = String(content).replace(/\r\n/g, "\n");
      let base = null;
      let smallest = Infinity;
      for (const version of versions) {
        let shipped;
        try { shipped = git("cat-file", "blob", version.blob); } catch { continue; }
        const { added, removed } = lineDiffCounts(text, shipped);
        if (added + removed < smallest) { smallest = added + removed; base = version; }
      }
      if (!base) return null;
      const fixes = new Map();
      for (const version of versions) {
        if (version.order >= base.order) break;
        if (NO_FIX_SUBJECT.test(version.subject)) continue;
        const fix = toFix(version.subject);
        if (!fixes.has(fix.title)) fixes.set(fix.title, fix);
      }
      return { since: releaseOf(base.commit), fixes: [...fixes.values()] };
    },
  };
}
