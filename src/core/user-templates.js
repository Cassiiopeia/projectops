// Files of the user's repo that an install writes and people edit: issue, discussion and PR templates, label list.
// A file that differs from every version we ever installed is the user's: the install runs as usual, then their
// content is put back and ours goes to incoming/ (the same rule as for user-modified workflows).
import { join } from "node:path";
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { BASELINE_PATH, readBaseline, sha256 } from "./baseline.js";
import { saveIncoming } from "./incoming.js";
import { writeText } from "./fsutil.js";
import { SHIPPED_TEMPLATES } from "./shipped-templates.js";

export const PROTECTED_PATHS = [
  ".github/ISSUE_TEMPLATE",
  ".github/DISCUSSION_TEMPLATE",
  ".github/PULL_REQUEST_TEMPLATE.md",
  ".github/config/issue-labels.yml",
];

// Short hash of the text with line endings unified (a Windows checkout turns LF into CRLF)
export function templateHash(text) {
  return sha256(String(text).replace(/\r\n/g, "\n")).slice("sha256:".length, "sha256:".length + 16);
}

// Repo-relative ('/') file paths under the protected paths of one root
function protectedFiles(root) {
  const found = [];
  const walk = (relative) => {
    const path = join(root, relative);
    if (!existsSync(path)) return;
    if (!statSync(path).isDirectory()) { found.push(relative); return; }
    for (const name of readdirSync(path)) walk(`${relative}/${name}`);
  };
  PROTECTED_PATHS.forEach(walk);
  return found;
}

// The install record decides when there is one; otherwise the list of everything shipped before there was one
function isUserContent(baseline, path, content) {
  const hash = templateHash(content);
  const recorded = baseline?.templates?.[path];
  if (recorded === hash) return false;
  return !(SHIPPED_TEMPLATES[path] || []).includes(hash);
}

/**
 * Call before the templates are copied; call finish() after the last step that rewrites them.
 * finish() > [{ path, incoming }] for every user file that was put back
 */
export function guardUserTemplates(tempDir, targetRoot = ".", { templateVersion = "", now = "" } = {}) {
  const baseline = readBaseline(targetRoot);
  const userFiles = new Map();
  for (const path of protectedFiles(targetRoot)) {
    const content = readFileSync(join(targetRoot, path), "utf8");
    if (isUserContent(baseline, path, content)) userFiles.set(path, content);
  }
  return {
    finish() {
      const kept = [];
      for (const [path, content] of userFiles) {
        const target = join(targetRoot, path);
        const ours = existsSync(target) ? readFileSync(target, "utf8") : content;
        if (ours === content) continue;
        const incoming = saveIncoming(targetRoot, path.replace(/^\.github\//, ""), ours);
        writeFileSync(target, content);
        kept.push({ path, incoming });
      }
      recordInstalled(tempDir, targetRoot, new Set(userFiles.keys()), { templateVersion, now });
      return kept;
    },
  };
}

// Install record of the written templates: the next update tells a user edit from an old version by it
function recordInstalled(tempDir, targetRoot, userPaths, { templateVersion, now }) {
  const file = join(targetRoot, BASELINE_PATH);
  const baseline = readBaseline(targetRoot);
  if (!baseline && existsSync(file)) return; // Unreadable record: leave it for the workflow step to replace
  const record = baseline || { templateVersion: templateVersion || "unknown", installedAt: now, files: {} };
  const templates = { ...(record.templates || {}) };
  for (const path of protectedFiles(tempDir)) {
    const target = join(targetRoot, path);
    if (!userPaths.has(path) && existsSync(target)) templates[path] = templateHash(readFileSync(target, "utf8"));
  }
  writeText(file, JSON.stringify({ ...record, templates }, null, 2) + "\n");
}
