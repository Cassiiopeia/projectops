// Project detection on the real filesystem.
// Drives the SP2-A detect.js pure functions with fs/git.
import { readEditedText } from "./fsutil.js";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, basename } from "node:path";
import { execFileSync } from "node:child_process";
import { detectTypesFromMarkers, detectVersionFromFiles, highestFolderVersion, suggestTypesByExtScan } from "./detect.js";
import { existingMarkerInDir, findTypePathCandidates } from "./paths-resolve.js";
import { parseExisting, convertLegacySingularType } from "./version-yml.js";
import { VALID_TYPES } from "../context.js";
import { PROJECT_TYPES } from "./project-types.js";
import { serviceName } from "./wizard-env.js";
import { nonInteractiveGitEnv } from "./git-branch.js";

const hasFile = (root) => (rel) => existsSync(join(root, rel));
const readFile = (root) => (rel) => {
  try { return readFileSync(join(root, rel), "utf8"); } catch { return null; }
};

export function gitOut(root, args, env) {
  try {
    return execFileSync("git", args, { cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], env }).trim();
  } catch { return ""; }
}

// File list for the extension scan (depth≤3, vendor folders pruned).
const SCAN_PRUNE = new Set([
  "node_modules", ".git", "build", "dist", ".dart_tool",
  "android", "ios", ".gradle", "venv", ".venv", "__pycache__",
  // Keeps the template's own .github/scripts/*.py from being misdetected as python
  ".github",
  // Template download folder of this installer (holds the template's own scripts)
  ".template_download_temp",
]);
export function listScanFiles(root, maxDepth = 3) {
  const files = [];
  const walk = (rel, depth) => {
    if (depth > maxDepth) return;
    let entries;
    try { entries = readdirSync(join(root, rel), { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const childRel = rel ? `${rel}/${e.name}` : e.name;
      if (e.isDirectory()) {
        if (!SCAN_PRUNE.has(e.name)) walk(childRel, depth + 1);
      } else {
        files.push(childRel);
      }
    }
  };
  walk("", 1);
  return files;
}

// Monorepo marker scan: folders up to 2 levels down, a folder with markers is a project (not descended into)
const MONOREPO_MARKER_DEPTH = 2;
// Registry order = root scan order (first = primary type)
const MARKER_TYPE_ORDER = VALID_TYPES;
export function detectTypesInSubfolders(root, maxDepth = MONOREPO_MARKER_DEPTH) {
  const found = [];
  const walk = (rel, depth) => {
    if (depth > maxDepth) return;
    let entries;
    try { entries = readdirSync(join(root, rel), { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      if (!e.isDirectory() || e.name.startsWith(".") || SCAN_PRUNE.has(e.name)) continue;
      const childRel = rel ? `${rel}/${e.name}` : e.name;
      const dir = join(root, childRel);
      const types = detectTypesFromMarkers({ has: hasFile(dir), read: readFile(dir) });
      if (types.length === 1 && types[0] === "basic") walk(childRel, depth + 1);
      else found.push(...types);
    }
  };
  walk("", 1);
  // Same order as the root scan (first = primary type), not folder name order
  const unique = [...new Set(found)].sort((left, right) => MARKER_TYPE_ORDER.indexOf(left) - MARKER_TYPE_ORDER.indexOf(right));
  // Same rule as the root scan: a plain node folder (tooling scripts) does not count next to a real project
  const fallbackIds = new Set(PROJECT_TYPES.filter((type) => type.detect.fallback_only).map((type) => type.id));
  return unique.length > 1 ? unique.filter((type) => !fallbackIds.has(type)) : unique;
}

// Type detection — version.yml project_types first (source of truth), else a marker scan.
// No root markers: markers in subfolders (monorepo), then a recommendation from extension frequency.
export function detectTypes(root) {
  const vy = join(root, "version.yml");
  if (existsSync(vy)) {
    const { types } = parseExisting(readEditedText(vy));
    if (types.length) return types; // Includes basic; use as is when explicit
    // Singular project_type key from before v4.1.0 — restore the explicit value even without markers.
    // Otherwise a repo without markers drops to basic and the existing type's workflows are orphaned.
    const legacy = (convertLegacySingularType(readEditedText(vy)) || "").match(/^project_types: \["([a-z-]+)"\]/m);
    if (legacy && VALID_TYPES.includes(legacy[1])) return [legacy[1]];
  }
  const byMarkers = detectTypesFromMarkers({ has: hasFile(root), read: readFile(root) });
  if (byMarkers.length === 1 && byMarkers[0] === "basic") {
    const inSubfolders = detectTypesInSubfolders(root);
    if (inSubfolders.length) return inSubfolders; // Folders are settled by resolveProjectPaths (single candidate > automatic)
    const scanned = suggestTypesByExtScan(listScanFiles(root));
    if (scanned.length) return scanned; // Recommendation — the user confirms it in the wizard's confirm/edit loop
  }
  return byMarkers;
}

// Files of a project folder where version files can sit: itself, one folder down, and ios/<app>/
function versionFileList(folder) {
  const entries = (rel) => {
    try { return readdirSync(join(folder, rel), { withFileTypes: true }); } catch { return []; }
  };
  const files = (rel) => entries(rel).filter((e) => !e.isDirectory()).map((e) => (rel ? `${rel}/${e.name}` : e.name));
  const below = (rel) => entries(rel).filter((e) => e.isDirectory()).map((e) => (rel ? `${rel}/${e.name}` : e.name));
  return [...files(""), ...below("").flatMap(files), ...below("ios").flatMap(files)];
}

// The folder the install records for a type: the given path, else the choice resolveProjectPaths makes without asking
function projectFolder(root, type, path) {
  if (path) return path;
  const marker = existingMarkerInDir(type, root);
  if (marker && existsSync(join(root, marker))) return ".";
  const candidates = findTypePathCandidates(root, type);
  return candidates.length === 1 ? candidates[0] : ".";
}

/**
 * Publish targets the project files point to, to preselect in the question (never applied without an answer)
 * Rust: library (src/lib.rs, [lib]) > crates, unless publish = false · executable (src/main.rs, [[bin]]) > github-release
 */
export function suggestPublishTargets(root, types = []) {
  if (!types.includes("rust")) return [];
  const folder = join(root, projectFolder(root, "rust"));
  const manifestPath = join(folder, "Cargo.toml");
  if (!existsSync(manifestPath)) return [];
  const manifest = readFileSync(manifestPath, "utf8");
  const suggested = [];
  const isLibrary = existsSync(join(folder, "src", "lib.rs")) || /^\[lib\]/m.test(manifest);
  if (isLibrary && !/^publish\s*=\s*false/m.test(manifest)) suggested.push("crates");
  if (existsSync(join(folder, "src", "main.rs")) || /^\[\[bin\]\]/m.test(manifest)) suggested.push("github-release");
  return suggested;
}

/** The Rust project folder carries a Dockerfile: it is meant to run as a server */
export function hasRustServerFiles(root) {
  return existsSync(join(root, projectFolder(root, "rust"), "Dockerfile"));
}

// Version detection. jq availability is judged by the command existing.
// A repository with several types starts at the highest version among its projects, so no sync lowers one of them.
export function detectVersion(root, { hasJq, types = [], paths = new Map() } = {}) {
  if (types.length > 1) {
    const folders = types.map((type) => {
      const folder = join(root, projectFolder(root, type, paths.get(type)));
      return { type, read: readFile(folder), list: () => versionFileList(folder) };
    });
    const highest = highestFolderVersion(folders);
    if (highest) return highest;
  }
  const read = readFile(root);
  const readJson = (rel) => { const c = read(rel); try { return c ? JSON.parse(c) : null; } catch { return null; } };
  const jq = hasJq ?? hasCommand("jq");
  const gitTag = gitOut(root, ["describe", "--tags", "--abbrev=0"]);
  return detectVersionFromFiles({ read, readJson, hasJq: jq, gitTag });
}

// Not a usable branch name: characters git forbids in a ref, plus parentheses —
// an empty remote makes `git remote show origin` print the placeholder `HEAD branch: (unknown)`
const INVALID_BRANCH_NAME_RE = /[\s~^:?*[\\()]|\.\.|@\{/;
export const isValidBranchName = (name) => Boolean(name) && !INVALID_BRANCH_NAME_RE.test(name);

// Default branch detection — symbolic-ref → remote show → current branch → main.
export function detectDefaultBranch(root) {
  let b = gitOut(root, ["symbolic-ref", "refs/remotes/origin/HEAD"]);
  if (b) return b.replace(/^refs\/remotes\/origin\//, "");
  // 감지용 원격 조회는 아이디·비밀번호를 묻지 않음: 읽지 못하면 현재 브랜치로
  const show = gitOut(root, ["remote", "show", "origin"], nonInteractiveGitEnv());
  const m = show.match(/HEAD branch:\s*(\S+)/);
  if (m && isValidBranchName(m[1])) return m[1];
  // Local repo without origin — the current HEAD branch is the best guess (fixable in the interactive edit menu)
  const head = gitOut(root, ["branch", "--show-current"]);
  if (head) return head;
  return "main";
}

// The branch releases land on: what the install recorded, else the repository default
export function releaseBaseBranch(existing, repositoryDefaultBranch) {
  return isValidBranchName(existing?.defaultBranch) ? existing.defaultBranch : repositoryDefaultBranch;
}

// Repo name — last segment of git remote get-url origin, folder name on failure.
export function detectRepoName(root) {
  const url = gitOut(root, ["remote", "get-url", "origin"]);
  if (url) {
    const seg = url.replace(/\.git$/, "").split(/[/:]/).pop();
    if (seg) return seg;
  }
  return basename(root);
}

function hasCommand(cmd) {
  try {
    execFileSync(process.platform === "win32" ? "where" : "which", [cmd], { stdio: "ignore" });
    return true;
  } catch { return false; }
}

// Find Spring application*.yml
// fs recursive version of find {base} -path "*/src/main/resources/application*.yml" | head -1.
// Returns a path relative to root (e.g. "server/src/main/resources/application.yml") or "".
export function findSpringAppYml(root, base = ".") {
  const startRel = base === "." ? "" : base;
  const PRUNE = new Set(["node_modules", ".git", "build", ".gradle", "target", ".idea"]);
  let hit = "";
  const walk = (rel, depth) => {
    if (hit || depth > 8) return; // Equivalent to head -1 — stop at the first match
    let entries;
    try { entries = readdirSync(join(root, rel), { withFileTypes: true }); } catch { return; }
    // Sort to make traversal order deterministic (removes platform differences in find order)
    for (const e of entries.sort((a, b) => a.name.localeCompare(b.name))) {
      if (hit) return;
      const childRel = rel ? `${rel}/${e.name}` : e.name;
      if (e.isDirectory()) {
        if (PRUNE.has(e.name)) continue;
        walk(childRel, depth + 1);
      } else if (/^application.*\.yml$/.test(e.name) && childRel.includes("src/main/resources/")) {
        hit = childRel;
      }
    }
  };
  walk(startRel, 0);
  return hit;
}

// Builds the real set of resolvers — shared by index and interactive.
// paths: Map<type, path> (monorepo paths).
export function makeResolvers(root, repoName, paths, types = []) {
  const springBase = (t) => paths.get(t || "spring") || paths.get("spring") || ".";
  return {
    repo: (t) => serviceName(repoName, t, types),
    "project-path": (t) => paths.get(t) || ".",
    "spring-app-yml-dir": (t) => {
      const f = findSpringAppYml(root, springBase(t));
      return f ? f.split("/").slice(0, -1).join("/") : "";
    },
    "spring-app-yml-path": (t) => findSpringAppYml(root, springBase(t)) || "",
    // Type folder resolvers (APP_ROOT of app workflows): registry root_resolver names, e.g. flutter-root, expo-root
    ...Object.fromEntries(PROJECT_TYPES.filter((type) => type.root_resolver)
      .map((type) => [type.root_resolver, () => paths.get(type.id) || "."])),
  };
}
