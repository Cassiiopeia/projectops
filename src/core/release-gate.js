// Release gate: a repo-local reusable workflow that must pass before a store upload.
//
// version.yml names it (metadata.template.options.release_gate.workflow). GitHub Actions resolves `uses:` paths when it
// loads a workflow, so the path cannot come from a variable at run time. The installer writes it in instead: template store
// workflows carry one `# @release-gate` marker line right above the job that starts the release, and substituteReleaseGate
// turns that line into the gate jobs and makes the job below wait for them. Without a gate the marker stays a comment, so
// the workflow runs exactly as before.
//
// Marker forms (the line sits under `jobs:` at two spaces, directly above the gated job):
//   # @release-gate                 every run of the workflow goes through the gate
//   # @release-gate when: <expr>    only runs where <expr> is true (for example release builds, not test builds)
//
// Emergency bypass: the repository variable RELEASE_GATE_BYPASS_REASON. While it is set the gate is skipped, the reason is
// written to the run summary, and the release goes on.

import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

export const RELEASE_GATE_BYPASS_VARIABLE = "RELEASE_GATE_BYPASS_REASON";
export const RELEASE_GATE_JOB = "release-gate";
export const RELEASE_GATE_BYPASS_JOB = "release-gate-bypass";

const MARKER_RE = /^ {2}# @release-gate(?:[ \t]+when:[ \t]*(\S.*?))?[ \t]*\r?\n/m;
const WORKFLOW_FILE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*\.ya?ml$/;
const WORKFLOWS_PREFIX_RE = /^(?:\.\/)?\.github\/workflows\//;

// Does this template file carry a release gate marker?
export function hasReleaseGateMarker(content) {
  return MARKER_RE.test(String(content));
}

// Normalize the declared value to the `uses:` path. Accepts a bare file name or a path under .github/workflows/.
// Returns { file, usesPath } or { error } (reusable workflows must sit directly in .github/workflows/, no subfolders).
export function normalizeReleaseGateWorkflow(value) {
  const raw = String(value ?? "").trim().replace(/^["']|["']$/g, "");
  if (!raw) return { error: "empty" };
  const file = raw.replace(WORKFLOWS_PREFIX_RE, "");
  if (!WORKFLOW_FILE_RE.test(file)) return { error: "not-a-workflow-file" };
  return { file, usesPath: `./.github/workflows/${file}` };
}

// Expression inside `if:` without the ${{ }} wrapper; comment keeps a trailing comment and a CR line ending
function splitIfLine(rest) {
  const lineEnd = rest.endsWith("\r") ? "\r" : "";
  const text = lineEnd ? rest.slice(0, -1) : rest;
  const wrapped = text.match(/^\$\{\{\s*(.*?)\s*\}\}(\s+#.*)?$/);
  if (wrapped) return { expression: wrapped[1], comment: (wrapped[2] || "") + lineEnd };
  const bare = text.match(/^(.*?)(\s+#.*)?$/);
  return { expression: bare[1].trim(), comment: (bare[2] || "") + lineEnd };
}

function gateJobs(usesPath, when) {
  const scope = when ? ` && (${when})` : "";
  return [
    `  # Release gate (version.yml metadata.template.options.release_gate.workflow). Written by the projectops installer:`,
    `  # change version.yml, not these jobs. A failed gate stops the release below. Emergency bypass: set the repository`,
    `  # variable ${RELEASE_GATE_BYPASS_VARIABLE}; the reason goes to the run summary. Delete it once the release is out.`,
    `  ${RELEASE_GATE_JOB}:`,
    `    name: Release gate`,
    `    if: \${{ vars.${RELEASE_GATE_BYPASS_VARIABLE} == ''${scope} }}`,
    `    uses: ${usesPath}`,
    `    secrets: inherit`,
    ``,
    `  ${RELEASE_GATE_BYPASS_JOB}:`,
    `    name: Release gate bypassed`,
    `    if: \${{ vars.${RELEASE_GATE_BYPASS_VARIABLE} != ''${scope} }}`,
    `    runs-on: ubuntu-latest`,
    `    steps:`,
    `      - name: Record the bypass reason`,
    `        env:`,
    `          BYPASS_REASON: \${{ vars.${RELEASE_GATE_BYPASS_VARIABLE} }}`,
    `        run: |`,
    `          echo "::warning title=Release gate bypassed::$BYPASS_REASON"`,
    `          {`,
    `            echo "### Release gate bypassed"`,
    `            echo ""`,
    `            echo "- Gate: \\\`${usesPath}\\\` did not run"`,
    `            echo "- Reason: $BYPASS_REASON"`,
    `            echo "- Set by the repository variable ${RELEASE_GATE_BYPASS_VARIABLE}. Delete it once the release is out."`,
    `          } >> "$GITHUB_STEP_SUMMARY"`,
    ``,
  ].join("\n") + "\n";
}

// Gated job: wait for both gate jobs, run only when the gate passed or was bypassed (or the run is out of the gate's scope)
function gateJob(jobText, when) {
  const lines = jobText.split("\n");
  if (lines.slice(1).some((line) => /^ {4}needs:/.test(line))) {
    throw new Error("release gate: the gated job already has needs:, the marker must sit above a first job");
  }
  const passed = `needs.${RELEASE_GATE_JOB}.result == 'success' || needs.${RELEASE_GATE_BYPASS_JOB}.result == 'success'`;
  const allowed = when ? `${passed} || !(${when})` : passed;
  const needsLine = `    needs: [${RELEASE_GATE_JOB}, ${RELEASE_GATE_BYPASS_JOB}]`;
  const ifIndex = lines.findIndex((line, i) => i > 0 && /^ {4}if:/.test(line));
  if (ifIndex >= 0) {
    const rest = lines[ifIndex].replace(/^ {4}if:\s*/, "");
    if (/^[>|]/.test(rest)) throw new Error("release gate: the gated job's if: must be on one line");
    const { expression, comment } = splitIfLine(rest);
    lines[ifIndex] = `    if: \${{ !cancelled() && (${allowed}) && (${expression}) }}${comment}`;
    lines.splice(1, 0, needsLine);
  } else {
    lines.splice(1, 0, needsLine, `    if: \${{ !cancelled() && (${allowed}) }}`);
  }
  return lines.join("\n");
}

// Jobs below the gated one: a job with no status function in its if: runs only when every job above it in the needs
// chain succeeded, and one of the two gate jobs is always skipped. So each such job checks its direct needs instead.
const STATUS_FUNCTION_RE = /\b(always|success|failure|cancelled)\(\)/;

function guardDescendants(text, gatedJob) {
  const lines = text.split("\n");
  const jobsStart = lines.findIndex((line) => /^jobs:[ \t]*\r?$/.test(line));
  if (jobsStart < 0) return text;
  const jobs = [];
  for (let i = jobsStart + 1; i < lines.length; i++) {
    if (/^\S/.test(lines[i])) break;
    const header = lines[i].match(/^ {2}([A-Za-z0-9_-]+):[ \t]*\r?$/);
    if (header) { jobs.push({ name: header[1], start: i, needs: [], ifIndex: -1 }); continue; }
    const job = jobs[jobs.length - 1];
    if (!job) continue;
    const needs = lines[i].match(/^ {4}needs:\s*(?:\[([^\]]*)\]|([A-Za-z0-9_-]+))/);
    if (needs) job.needs = (needs[1] ?? needs[2]).split(",").map((n) => n.trim()).filter(Boolean);
    if (/^ {4}if:/.test(lines[i])) job.ifIndex = i;
  }
  const below = new Set([gatedJob]);
  let isGrowing = true;
  while (isGrowing) {
    isGrowing = false;
    for (const job of jobs) {
      if (!below.has(job.name) && job.needs.some((n) => below.has(n))) { below.add(job.name); isGrowing = true; }
    }
  }
  // Insert from the bottom so earlier line numbers stay valid
  for (const job of [...jobs].reverse()) {
    if (job.name === gatedJob || !below.has(job.name)) continue;
    const directNeeds = job.needs.map((n) => `needs.${n}.result == 'success'`).join(" && ");
    if (job.ifIndex < 0) { lines.splice(job.start + 1, 0, `    if: \${{ !cancelled() && ${directNeeds} }}`); continue; }
    const rest = lines[job.ifIndex].replace(/^ {4}if:\s*/, "");
    if (/^[>|]/.test(rest)) throw new Error(`release gate: job ${job.name} has a multi-line if:`);
    const { expression, comment } = splitIfLine(rest);
    if (STATUS_FUNCTION_RE.test(expression)) continue;
    lines[job.ifIndex] = `    if: \${{ !cancelled() && ${directNeeds} && (${expression}) }}${comment}`;
  }
  return lines.join("\n");
}

// Rendered workflow with the gate in place of the marker. usesPath empty = only the marker line is kept (no-op).
export function substituteReleaseGate(content, usesPath) {
  const s = String(content);
  if (!usesPath) return s;
  const marker = s.match(MARKER_RE);
  if (!marker) return s;
  const when = marker[1] || "";
  const before = s.slice(0, marker.index);
  const after = s.slice(marker.index + marker[0].length);
  // The gated job runs from its `  name:` line up to the next line at two spaces (next job) or at column 0
  const jobMatch = after.match(/^ {2}[A-Za-z0-9_-]+:[ \t]*\r?\n(?:(?: {4,}.*| {2}#.*|[ \t]*)(?:\r?\n|$))*/);
  if (!jobMatch) throw new Error("release gate: no job follows the @release-gate marker");
  const gatedJob = jobMatch[0].match(/^ {2}([A-Za-z0-9_-]+):/)[1];
  return guardDescendants(before + gateJobs(usesPath, when) + gateJob(jobMatch[0], when) + after.slice(jobMatch[0].length), gatedJob);
}

// Release gate as written in version.yml (raw text) > { usesPath, file, raw, error }. Missing key = null.
export function resolveReleaseGate(raw) {
  if (raw === null || raw === undefined || raw === "") return null;
  return { raw, ...normalizeReleaseGateWorkflow(raw) };
}

// Problems an install should report: invalid value, missing file, a file that cannot be called.
// Returns [{ code, file, value }] — the caller prints them through i18n.
export function releaseGateProblems(gate, targetRoot = ".") {
  if (!gate) return [];
  if (gate.error) return [{ code: "invalid", value: gate.raw }];
  const path = join(targetRoot, ".github", "workflows", gate.file);
  if (!existsSync(path)) return [{ code: "missing", file: gate.file }];
  let content = "";
  try { content = readFileSync(path, "utf8"); } catch { return [{ code: "missing", file: gate.file }]; }
  const triggers = content.match(/^on:[ \t]*(.*)\r?\n((?:[ \t]+.*\r?\n|[ \t]*\r?\n)*)/m);
  const onText = triggers ? `${triggers[1]}\n${triggers[2]}` : "";
  if (!/\bworkflow_call\b/.test(onText)) return [{ code: "no-workflow-call", file: gate.file }];
  return [];
}

// Installed workflows that carry the marker in the template but do not call the gate (kept user edits)
export function workflowsMissingGate(gate, installed) {
  if (!gate || gate.error) return [];
  return installed.filter(({ content }) => !content.includes(`uses: ${gate.usesPath}`)).map(({ filename }) => filename);
}
