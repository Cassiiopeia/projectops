// Values and evidence shown on the start card of a new install, and a preview of what starting would write.
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PROJECT_TYPES } from "./project-types.js";
import { gitOut } from "./detect-fs.js";
import { PATHS } from "./paths.js";
import { copyDirSync, copyFileSync } from "./fsutil.js";

const DEPLOY_WORKFLOW_NAME_RE = /deploy|release|publish|cd\b/i;
// Larger root files cannot be install targets, so the preview copy leaves them out
const PREVIEW_MAX_FILE_BYTES = 1024 * 1024;

// Marker files at the root that made the detection say these types
export function typeEvidence(cwd, types) {
  const markers = PROJECT_TYPES.filter((type) => types.includes(type.id)).flatMap((type) => type.detect.markers ?? []);
  return [...new Set(markers)].filter((marker) => existsSync(join(cwd, marker)));
}

// Where the detected version came from: file name, "tag", or "" (nothing found, the default applies)
export function versionEvidence(cwd, version) {
  const files = ["package.json", "pubspec.yaml", "build.gradle", "build.gradle.kts", "pyproject.toml", "pom.xml", "app.json"];
  const file = files.find((name) => {
    const path = join(cwd, name);
    return existsSync(path) && readFileSync(path, "utf8").includes(version);
  });
  if (file) return file;
  return gitOut(cwd, ["tag", "--list", `v${version}`, version]) ? "tag" : "";
}

// Whether the template ships a Docker + SSH deploy for any of these types: not every type that may choose it has one
export function hasServerDeployWorkflows(tempDir, types) {
  return types.some((type) => existsSync(join(tempDir, PATHS.workflowsDir, PATHS.projectTypesDir, type, "server-deploy")));
}

/**
 * Server deploy of a new repo, decided only by what is in the repo: none unless a file says otherwise.
 * Returns { deploy: "none"|"docker-ssh"|"vercel", evidence: file name or "", ownWorkflow: file name or "" }
 */
export function detectDeploy(cwd, applicableDeploy = []) {
  const workflowDir = join(cwd, ".github", "workflows");
  const own = existsSync(workflowDir)
    ? readdirSync(workflowDir).find((name) => !name.startsWith("PROJECT-") && DEPLOY_WORKFLOW_NAME_RE.test(name))
    : undefined;
  // The repo already deploys on its own: adding a second pipeline would deploy twice
  if (own) return { deploy: "none", evidence: "", ownWorkflow: own };
  if (applicableDeploy.includes("vercel") && existsSync(join(cwd, "vercel.json"))) return { deploy: "vercel", evidence: "vercel.json", ownWorkflow: "" };
  if (applicableDeploy.includes("docker-ssh") && existsSync(join(cwd, "Dockerfile"))) return { deploy: "docker-ssh", evidence: "Dockerfile", ownWorkflow: "" };
  return { deploy: "none", evidence: "", ownWorkflow: "" };
}

// Every file under dir as relative path > content, skipping git internals
function snapshot(dir, base = "", out = new Map()) {
  for (const entry of readdirSync(join(dir, base), { withFileTypes: true })) {
    if (entry.name === ".git") continue;
    const rel = base ? `${base}/${entry.name}` : entry.name;
    if (entry.isDirectory()) snapshot(dir, rel, out);
    else if (entry.isFile()) out.set(rel, readFileSync(join(dir, rel)).toString("base64"));
  }
  return out;
}

// Runs fn with screen output muted: the preview must not print what the real install prints
function muted(fn) {
  const { write: out } = process.stdout;
  const { write: err } = process.stderr;
  process.stdout.write = () => true;
  process.stderr.write = () => true;
  try { return fn(); } finally { process.stdout.write = out; process.stderr.write = err; }
}

/**
 * Runs install(targetDir) on a throwaway copy of the files an install can touch (root files and .github)
 * and compares the result: { added, modified: [paths] }. null when it cannot be worked out.
 */
export function previewInstall(cwd, install) {
  let sandbox = null;
  try {
    sandbox = mkdtempSync(join(tmpdir(), "projectops-preview-"));
    for (const entry of readdirSync(cwd, { withFileTypes: true })) {
      const from = join(cwd, entry.name);
      const isSmallFile = entry.isFile() && statSync(from).size <= PREVIEW_MAX_FILE_BYTES;
      if (isSmallFile) copyFileSync(from, join(sandbox, entry.name));
      else if (entry.isDirectory() && entry.name === ".github") copyDirSync(from, join(sandbox, entry.name));
    }
    const before = snapshot(sandbox);
    muted(() => install(sandbox));
    const after = snapshot(sandbox);
    let added = 0;
    const modified = [];
    for (const [path, content] of after) {
      if (!before.has(path)) added += 1;
      else if (before.get(path) !== content) modified.push(path);
    }
    return { added, modified };
  } catch {
    return null;
  } finally {
    if (sandbox) rmSync(sandbox, { recursive: true, force: true });
  }
}
