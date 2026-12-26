// Files of the user's repo that an install writes and people edit: issue, discussion and PR templates, label list,
// helper scripts, wizards and config. A file that differs from every version we ever installed is the user's: the install runs as usual, then their
// content is put back and ours goes to incoming/ (the same rule as for user-modified workflows).
import { join } from "node:path";
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { BASELINE_PATH, readBaseline, sha256 } from "./baseline.js";
import { saveIncoming } from "./incoming.js";
import { writeText } from "./fsutil.js";
import { SHIPPED_TEMPLATES } from "./shipped-templates.js";
import { createTemplateHistory, missedDetails } from "./template-history.js";
import { keepLabelDescriptions } from "./label-style.js";

export const PROTECTED_PATHS = [
  ".github/ISSUE_TEMPLATE",
  ".github/DISCUSSION_TEMPLATE",
  ".github/PULL_REQUEST_TEMPLATE.md",
  ".github/config/issue-labels.yml",
];
// Folders checked against the template's git history instead of the generated list
const HISTORY_PROTECTED_PATHS = [".github/scripts", ".github/util", ".github/config"];
const LABELS_PATH = ".github/config/issue-labels.yml";
// Made by running the scripts or appended to by the installer
const NEVER_PROTECTED = /(^|\/)(__pycache__|\.gitignore|\.DS_Store)$|\.pyc$/;
// Generated copies: installed path > template path they are made from
const GENERATED_FROM = {
  ".github/scripts/ios_fastlane/Fastfile.ios.template": ".github/util/flutter/testflight-wizard/templates/Fastfile.ios.template",
};

// Short hash of the text with line endings unified (a Windows checkout turns LF into CRLF)
export function templateHash(text) {
  return sha256(String(text).replace(/\r\n/g, "\n")).slice("sha256:".length, "sha256:".length + 16);
}

// Repo-relative ('/') file paths under the protected paths of one root
function protectedFiles(root) {
  const found = [];
  const walk = (relative) => {
    const path = join(root, relative);
    if (NEVER_PROTECTED.test(relative) || !existsSync(path)) return;
    if (!statSync(path).isDirectory()) { found.push(relative); return; }
    for (const name of readdirSync(path)) walk(`${relative}/${name}`);
  };
  [...PROTECTED_PATHS, ...HISTORY_PROTECTED_PATHS].forEach(walk);
  return [...new Set(found)];
}

// Same as what this run installs > ours. Then the install record, then everything shipped before there was one.
function isUserContent({ baseline, history, tempDir }, path, content) {
  const source = GENERATED_FROM[path] || path;
  const incoming = join(tempDir, source);
  if (existsSync(incoming) && readFileSync(incoming, "utf8").replace(/\r\n/g, "\n") === content.replace(/\r\n/g, "\n")) return false;
  const hash = templateHash(content);
  if (baseline?.templates?.[path] === hash) return false;
  if ((SHIPPED_TEMPLATES[path] || []).includes(hash)) return false;
  return !history.hasShipped(source, content);
}

// Run log record of every user file that was put back
export function traceKeptTemplates(trace, keptTemplates) {
  for (const kept of keptTemplates) trace?.event("copy", "kept-user-template", kept.path, { incoming: kept.incoming, ...missedDetails(kept.missed) });
}

/**
 * Call before the templates and scripts are copied; call finish() after the last step that rewrites them.
 * finish() > [{ path, incoming, missed }] for every user file that was put back
 */
export function guardUserTemplates(tempDir, targetRoot = ".", { templateVersion = "", now = "", language = "" } = {}) {
  const context = { baseline: readBaseline(targetRoot), history: createTemplateHistory(tempDir), tempDir };
  const userFiles = new Map();
  for (const path of protectedFiles(targetRoot)) {
    // Kept as bytes: a file that is not UTF-8 must come back exactly as it was
    const bytes = readFileSync(join(targetRoot, path));
    if (isUserContent(context, path, bytes.toString("utf8"))) userFiles.set(path, bytes);
  }
  const labelsFile = join(targetRoot, LABELS_PATH);
  // Not English (an existing repo without a saved language is Korean): the label descriptions stay as they are
  const previousLabels = language === "ko" && existsSync(labelsFile) ? readFileSync(labelsFile, "utf8") : null;
  return {
    finish() {
      if (previousLabels !== null && !userFiles.has(LABELS_PATH) && existsSync(labelsFile)) {
        writeText(labelsFile, keepLabelDescriptions(previousLabels, readFileSync(labelsFile, "utf8")));
      }
      const kept = [];
      for (const [path, bytes] of userFiles) {
        const target = join(targetRoot, path);
        const ours = existsSync(target) ? readFileSync(target) : bytes;
        if (ours.equals(bytes)) continue;
        const incoming = saveIncoming(targetRoot, path.replace(/^\.github\//, ""), ours.toString("utf8"));
        writeFileSync(target, bytes);
        kept.push({ path, incoming, missed: context.history.missedFixes(GENERATED_FROM[path] || path, bytes.toString("utf8")) });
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
  const written = [...protectedFiles(tempDir), ...Object.keys(GENERATED_FROM)];
  for (const path of written) {
    const target = join(targetRoot, path);
    if (!userPaths.has(path) && existsSync(target)) templates[path] = templateHash(readFileSync(target, "utf8"));
  }
  writeText(file, JSON.stringify({ ...record, templates }, null, 2) + "\n");
}
