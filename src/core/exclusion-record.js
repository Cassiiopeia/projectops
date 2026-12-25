// Where the "do not install these workflows" answer is kept, so a later run does not install them.
// version.yml (options.excluded_workflows) is the home; without an options block there, the install record holds it.
import { join } from "node:path";
import { existsSync, readFileSync } from "node:fs";
import { BASELINE_PATH, readBaseline } from "./baseline.js";
import { writeText, readEditedText } from "./fsutil.js";
import { PATHS } from "./paths.js";
import { commentsFor } from "./version-yml.js";

const OPTIONS_HEADER = /^ {4}options:\s*$/;
const EXCLUDED_KEY = /^ {6}excluded_workflows:/;

// Saved list: version.yml when it has a template block (removing the line there lifts the exclusion), else the install record
export function readExcludedWorkflows(targetRoot, existing) {
  if (existing?.templateVersion) return existing.options?.excludedWorkflows ?? null;
  return existing?.options?.excludedWorkflows ?? readBaseline(targetRoot)?.excludedWorkflows ?? null;
}

// Workflows mode does not regenerate version.yml, so the list is written here
export function recordExcludedWorkflows(targetRoot, context) {
  const excluded = context.excludedWorkflows;
  if (!excluded?.length) return;
  const versionFile = join(targetRoot, PATHS.versionFile);
  const content = existsSync(versionFile) ? readEditedText(versionFile) : "";
  const lines = content.split("\n");
  const headerIndex = lines.findIndex((line) => OPTIONS_HEADER.test(line));
  if (headerIndex >= 0) {
    if (lines.some((line) => EXCLUDED_KEY.test(line))) return; // Already the source of this run's list
    const eol = lines[headerIndex].endsWith("\r") ? "\r" : "";
    const comment = commentsFor(context.language === "ko" ? "ko" : "en").excluded;
    lines.splice(headerIndex + 1, 0, `      excluded_workflows: [${excluded.map((name) => `"${name}"`).join(", ")}]   # ${comment}${eol}`);
    writeText(versionFile, lines.join("\n"));
    return;
  }
  const recordFile = join(targetRoot, BASELINE_PATH);
  const baseline = readBaseline(targetRoot);
  if (!baseline && existsSync(recordFile)) return; // Unreadable record: leave it as is
  const record = baseline || { templateVersion: context.templateVersion || "unknown", installedAt: context.now || "", files: {} };
  writeText(recordFile, JSON.stringify({ ...record, excludedWorkflows: excluded }, null, 2) + "\n");
}
