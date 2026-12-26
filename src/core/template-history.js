// Git history of the downloaded template. Answers two questions about a file in the user's repo:
// was it ever shipped as is (otherwise the user edited it), and which fixes came after the version it is closest to.
// The history is fetched only when a question is asked, so an up-to-date install stays a depth-1 download.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { existsSync } from "node:fs";
import { lineDiffCounts } from "./incoming.js";
import { t } from "../i18n/index.js";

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

// The install must not look hung on a slow or blocked network
const HISTORY_FETCH_TIMEOUT_MILLISECONDS = 60_000;
// Downloads whose history could not be read: not asked for again in the same run
const unavailableDownloads = new Set();

export const isHistoryUnavailable = (tempDir) => unavailableDownloads.has(tempDir);

export function createTemplateHistory(tempDir) {
  let versionsByPath = null; // template path > [{ commit, subject, blob, order }] newest first
  const releases = new Map();
  const git = (...args) => execFileSync("git", ["-C", tempDir, ...args],
    { encoding: "utf8", maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "ignore"] });

  const load = () => {
    if (versionsByPath) return versionsByPath;
    versionsByPath = new Map();
    if (unavailableDownloads.has(tempDir)) return versionsByPath;
    const giveUp = () => {
      unavailableDownloads.add(tempDir);
      console.error(t("done.historyUnavailable"));
      return versionsByPath;
    };
    if (!existsSync(join(tempDir, ".git"))) return giveUp(); // no history: every unknown file counts as edited
    try {
      if (git("rev-parse", "--is-shallow-repository").trim() === "true") {
        console.error("Reading template history to check your files…");
        // No prompt and no pipe: a password question or a stuck helper must not hold the install
        execFileSync("git", ["-C", tempDir, "fetch", "--quiet", "--unshallow", "--tags", "origin"], {
          stdio: "ignore", timeout: HISTORY_FETCH_TIMEOUT_MILLISECONDS,
          env: { ...process.env, GIT_TERMINAL_PROMPT: "0", GCM_INTERACTIVE: "never" },
        });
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
    } catch {
      versionsByPath = new Map(); // the depth-1 history alone would report every file as having no missed fix
      return giveUp();
    }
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

  // File contents by blob id, all missing ones read by one git process (one per version costs seconds)
  const blobs = new Map();
  const readBlobs = (ids) => {
    const missing = [...new Set(ids)].filter((id) => !blobs.has(id));
    if (missing.length) {
      try {
        const output = execFileSync("git", ["-C", tempDir, "cat-file", "--batch"],
          { input: `${missing.join("\n")}\n`, maxBuffer: 1 << 28, stdio: ["pipe", "pipe", "ignore"] });
        // Each answer: "<id> blob <bytes>\n<content>\n", or "<id> missing\n"
        for (let offset = 0; offset < output.length;) {
          const headerEnd = output.indexOf(10, offset);
          const [id, type, size] = output.toString("utf8", offset, headerEnd).split(" ");
          offset = headerEnd + 1;
          if (type === "missing") continue;
          blobs.set(id, output.toString("utf8", offset, offset + Number(size)));
          offset += Number(size) + 1;
        }
      } catch { /* unreadable objects: those versions are skipped */ }
    }
    return blobs;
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
    // Same as hasShipped, for a file whose placeholders were filled at install: render fills each shipped version alike
    hasShippedRendered(path, content, render) {
      const versions = versionsOf(path);
      const contents = readBlobs(versions.map((version) => version.blob));
      const text = String(content).replace(/\r\n/g, "\n");
      return versions.some((version) => contents.has(version.blob) && render(contents.get(version.blob)).replace(/\r\n/g, "\n") === text);
    },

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
      const contents = readBlobs(versions.map((version) => version.blob));
      for (const version of versions) {
        const shipped = contents.get(version.blob);
        if (shipped === undefined) continue;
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
