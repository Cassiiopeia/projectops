// CLI argument parsing.
import { existsSync, statSync, realpathSync } from "node:fs";
import { join, relative, isAbsolute } from "node:path";
import { VALID_TYPES } from "../context.js";
import { SUPPORTED_LANGS, t } from "../i18n/index.js";
import { REPO_LANGUAGES } from "../core/repo-language.js";

import { DEPLOY_STYLES } from "../core/deploy-style.js";
import { DEPLOY_TARGETS, PUBLISH_TARGETS, INTENT_VALUES, LABEL_STYLES, ISSUE_COMMENT_LANGUAGES } from "../core/constants.js";

// core/constants.js owns the value lists. Re-exported here so existing import paths keep working.
export { DEPLOY_TARGETS, PUBLISH_TARGETS, INTENT_VALUES };
export const LABEL_STYLE_VALUES = LABEL_STYLES;
// repo-language.js holds the single list of supported languages. A separate copy here would drift.
export const LANGUAGE_VALUES = REPO_LANGUAGES;
const SEMVER_RE = /^\d+\.\d+\.\d+$/;
// Unicode letters and digits allowed — spaces and shell metacharacters are not in the class, so still rejected.
const BRANCH_RE = /^[\p{L}\p{N}][\p{L}\p{N}._/-]*$/u;
// Allowed run modes — keeps a typo from ending silently as "0 copies, success".
export const MODE_VALUES = ["full", "version", "workflows", "issues", "skills", "doctor", "options", "interactive"];

// argv (process.argv.slice(2)) → parse result. Throws on error (caller exits 1).
// Without an explicit list yet, remember the removal instead of turning "not given" into "publish nothing"
function removePublishTarget(result, target) {
  if (result.publishTargets === null) result.publishRemovals.push(target);
  else result.publishTargets = result.publishTargets.filter((t) => t !== target);
}

// Branch value of a branch flag. It is inserted as is into workflow yaml and shell, so only safe names pass.
function readBranchValue(args, errorKey) {
  const v = (args.shift() ?? "").trim();
  if (v && (!BRANCH_RE.test(v) || v.includes("..") || v.endsWith("/") || v.endsWith(".lock"))) {
    throw new CliError(t(errorKey, { v }));
  }
  return v;
}

export function parseArgs(argv) {
  const result = {
    mode: "interactive",
    version: "",             // Initial version of the target project (--project-version)
    types: [],
    primaryType: "",
    deployTarget: null,      // Deploy axis: docker-ssh|vercel|none, null = unset
    deployStyle: null,       // Server deploy style: simple|nginx|traefik, null = unset
    publishTargets: null,    // Publish axis: target array, null = unset
    publishRemovals: [],     // --no-nexus, --no-npm-publish without --publish: taken out of the stored list
    releaseBranch: "",       // Deploy branch: --release-branch, empty = not given (stored value, else layout A with deploy)
    developmentBranch: "",   // Development branch, layout B only: --development-branch, empty = not given
    deployBranch: "",        // Old name of --development-branch: --deploy-branch, empty = not given
    deployTriggerBranch: "", // Old name of --release-branch: --deploy-trigger-branch, empty = not given
    noCreateBranch: false,   // --no-create-branch: never create the deploy or development branch
    issueCommentLanguage: null, // --issue-comment-language repo|auto|en|ko
    language: null,          // Repo text language: --language en|ko (differs from the screen language --lang)
    labelStyle: null,        // Status label style: --label-style en|ko
    intent: null,            // Project nature: --intent app|library|both|none|manual, null = unset (inferred)
    includeSecretBackup: null,
    aiPrSummary: null,   // Whether to include the AI change summary workflow
    codeReviewCoderabbit: null, // --coderabbit: whether to install the CodeRabbit code review config (.coderabbit.yaml) (null = not given → saved value, else off)
    projectsSync: null,  // Whether to include the Projects board sync workflow (null = not given)
    issueAssignment: null, // Whether to include the /assign issue claiming workflow (null = not given)
    ciMinutesSaver: null, // CI minutes saver substitution (null = not given → saved value, else off)
    json: false,         // --json: machine-readable output (--mode options)
    removeLegacy: false, // Also move old-generation deploy workflows (confirm tier) aside as .bak
    addNewWorkflows: false, // --add-workflows: an update also installs workflows that are new since the install
    allowBranchChange: false, // --allow-branch-change: apply an update that moves workflows to another branch
    allowDowngrade: false, // --allow-downgrade: install over a later template version
    isLatestTemplateWanted: false, // --template latest: templates of the default branch instead of the installer's version
    createDevelopmentBranch: false, // Create and push the development branch non-interactively (writes to the remote, so only when explicit)
    pathsCsv: "",            // Raw "flutter=app,react=client" (normalized in the resolve step)
    force: false,
    lang: null,              // --lang en|ko (null = decided by src/i18n resolveLang)
    help: false,
    showVersion: false,      // -v/--version → print the projectops package version (npm convention)
  };
  const args = [...argv];
  while (args.length > 0) {
    const a = args.shift();
    switch (a) {
      case "-m": case "--mode":
      {
        const v = (args.shift() ?? "").trim();
        if (!MODE_VALUES.includes(v)) {
          throw new CliError(t("args.mode", { values: MODE_VALUES.join(" | "), v }));
        }
        result.mode = v;
        break;
      }
      case "-v": case "--version":
        // npm convention: -v/--version prints the package version. (The initial version is set with --project-version)
        result.showVersion = true; break;
      case "--project-version":
      {
        // version.yml and shell scripts read this value as is, so only x.y.z is accepted
        // 'v1.0.0' is a common user notation, so it is accepted with the prefix stripped rather than rejected
        const v = (args.shift() ?? "").trim().replace(/^[vV](?=\d)/, "");
        if (!SEMVER_RE.test(v)) {
          throw new CliError(t("args.projectVersion", { v }));
        }
        result.version = v;
        break;
      }
      case "-t": case "--type": {
        const csv = args.shift() ?? "";
        const seen = new Set();
        const types = [];
        for (let ty of csv.split(",")) {
          ty = ty.replace(/\s/g, "");
          if (ty === "") continue;
          if (seen.has(ty)) continue;         // dedup
          if (!VALID_TYPES.includes(ty)) {
            throw new CliError(t("args.unsupportedType", { type: ty, valid: VALID_TYPES.join(" ") }));
          }
          seen.add(ty);
          types.push(ty);
        }
        if (types.length === 0) throw new CliError(t("args.typeEmpty"));
        result.types = types;
        result.primaryType = types[0];
        break;
      }
      case "--force": case "-y": case "--yes": result.force = true; break;
      case "--lang": {
        const v = (args.shift() ?? "").trim().toLowerCase();
        if (!SUPPORTED_LANGS.includes(v)) {
          throw new CliError(t("cli.langInvalid", { values: SUPPORTED_LANGS.join(" | "), value: v }));
        }
        result.lang = v;
        break;
      }
      case "--deploy": {
        const v = args.shift() ?? "";
        if (!DEPLOY_TARGETS.includes(v)) {
          throw new CliError(t("args.deploy", { values: DEPLOY_TARGETS.join(" | "), v }));
        }
        result.deployTarget = v;
        break;
      }
      case "--deploy-style": {
        const v = args.shift() ?? "";
        if (!DEPLOY_STYLES.includes(v)) {
          throw new CliError(t("args.deployStyle", { values: DEPLOY_STYLES.join(" | "), v }));
        }
        result.deployStyle = v;
        break;
      }
      case "--publish": {
        const csv = args.shift() ?? "";
        const targets = [];
        for (let pt of csv.split(",")) {
          pt = pt.replace(/\s/g, "");
          if (pt === "") continue;
          if (!PUBLISH_TARGETS.includes(pt)) {
            throw new CliError(t("args.publish", { values: PUBLISH_TARGETS.join(" | "), v: pt }));
          }
          if (!targets.includes(pt)) targets.push(pt);
        }
        result.publishTargets = targets;
        result.publishRemovals = [];
        break;
      }
      case "--release-branch": {
        // Deploy branch. Equal to the default branch = development branch flow (layout B).
        const v = readBranchValue(args, "args.releaseBranch");
        if (v) result.releaseBranch = v;
        break;
      }
      case "--development-branch": {
        // Development branch, layout B only. Goes into workflow yaml and shell, so only safe branch names.
        const v = readBranchValue(args, "args.developmentBranch");
        if (v) result.developmentBranch = v;
        break;
      }
      case "--deploy-branch": {
        // Old name of --development-branch
        process.stderr.write(t("args.deployBranchDeprecated") + "\n");
        const v = readBranchValue(args, "args.deployBranch");
        if (v) result.deployBranch = v;
        break;
      }
      case "--deploy-trigger-branch": {
        // Old name of --release-branch
        process.stderr.write(t("args.deployTriggerBranchDeprecated") + "\n");
        const v = readBranchValue(args, "args.deployTriggerBranch");
        if (v) result.deployTriggerBranch = v;
        break;
      }
      case "--no-create-branch": result.noCreateBranch = true; break;
      case "--intent": {
        // Project nature. If not given, inferred from --deploy/--publish.
        const v = (args.shift() ?? "").trim();
        if (!INTENT_VALUES.includes(v)) {
          throw new CliError(t("args.intent", { values: INTENT_VALUES.join(" | "), v }));
        }
        result.intent = v;
        break;
      }
      case "--language": {
        // Repo text language. If not given, saved version.yml value → (new en / existing ko).
        // Differs from the screen language (--lang): this is the language of templates written into the user repo.
        const v = (args.shift() ?? "").trim();
        if (!LANGUAGE_VALUES.includes(v)) {
          throw new CliError(t("args.language", { values: LANGUAGE_VALUES.join(" | "), v }));
        }
        result.language = v;
        break;
      }
      case "--issue-comment-language": {
        const v = (args.shift() ?? "").trim();
        if (!ISSUE_COMMENT_LANGUAGES.includes(v)) {
          throw new CliError(t("args.issueCommentLanguage", { values: ISSUE_COMMENT_LANGUAGES.join(" | "), v }));
        }
        result.issueCommentLanguage = v;
        break;
      }

      case "--label-style": {
        // Status label style. If not given, saved version.yml value → (new en / existing ko).
        const v = (args.shift() ?? "").trim();
        if (!LABEL_STYLE_VALUES.includes(v)) {
          throw new CliError(t("args.labelStyle", { values: LABEL_STYLE_VALUES.join(" | "), v }));
        }
        result.labelStyle = v;
        break;
      }
      // ── deprecated alias (kept for 1 minor) ──
      case "--nexus":
        process.stderr.write(t("args.nexusDeprecated") + "\n");
        result.publishTargets = [...new Set([...(result.publishTargets ?? []), "nexus"])];
        result.publishRemovals = result.publishRemovals.filter((t) => t !== "nexus");
        if (result.deployTarget === null) result.deployTarget = "none";
        break;
      case "--no-nexus":
        removePublishTarget(result, "nexus");
        break;
      case "--secret-backup": result.includeSecretBackup = true; break;
      case "--no-secret-backup": result.includeSecretBackup = false; break;
      // Must be switchable non-interactively too. Otherwise automation has no choice.
      case "--coderabbit": result.codeReviewCoderabbit = true; break;
      case "--no-coderabbit": result.codeReviewCoderabbit = false; break;
      case "--ai-summary": result.aiPrSummary = true; break;
      case "--no-ai-summary": result.aiPrSummary = false; break;
      case "--projects-sync": result.projectsSync = true; break;
      case "--no-projects-sync": result.projectsSync = false; break;
      case "--issue-assignment": result.issueAssignment = true; break;
      case "--no-issue-assignment": result.issueAssignment = false; break;
      case "--ci-minutes-saver": result.ciMinutesSaver = true; break;
      case "--no-ci-minutes-saver": result.ciMinutesSaver = false; break;
      case "--remove-legacy": result.removeLegacy = true; break;
      case "--add-workflows": result.addNewWorkflows = true; break;
      case "--allow-branch-change": result.allowBranchChange = true; break;
      case "--allow-downgrade": result.allowDowngrade = true; break;
      case "--template": {
        const v = args.shift() ?? "";
        if (v !== "latest") throw new CliError(t("args.template", { v }));
        result.isLatestTemplateWanted = true;
        break;
      }
      case "--create-development-branch": result.createDevelopmentBranch = true; break;
      case "--json": result.json = true; break;
      case "--npm-publish":
        process.stderr.write(t("args.npmPublishDeprecated") + "\n");
        result.publishTargets = [...new Set([...(result.publishTargets ?? []), "npm"])];
        result.publishRemovals = result.publishRemovals.filter((t) => t !== "npm");
        break;
      case "--no-npm-publish":
        removePublishTarget(result, "npm");
        break;
      case "--paths": result.pathsCsv = args.shift() ?? ""; break;
      case "-h": case "--help": result.help = true; break;
      default:
        throw new CliError(t("args.unknownOption", { opt: a }));
    }
  }
  return result;
}

export class CliError extends Error {}

// Path normalization: trim spaces, \→/, strip trailing / and leading ./, empty→"."
export function normalizePath(p) {
  let s = String(p).trim();
  s = s.replace(/\\/g, "/");
  s = s.replace(/\/+$/, "");   // Trailing /
  s = s.replace(/^\.\//, "");  // Leading ./
  return s === "" ? "." : s;
}

// --paths map validation — a path outside the repo is the most dangerous, since version_manager actually edits that file.
//   · reject absolute paths and `..` segments (only paths relative to the repo root)
//   · reject type keys not chosen with --type
//   · reject folders that do not exist (realpath also blocks symlinks pointing outside)
export function validatePathsMap(map, { root, types }) {
  for (const [type, p] of map) {
    if (!types.includes(type)) {
      throw new CliError(t("args.paths.unselected", { type, types: types.join(",") || t("args.paths.none") }));
    }
    if (p.startsWith("/") || /^[A-Za-z]:/.test(p) || p.split("/").includes("..")) {
      throw new CliError(t("args.paths.relative", { type, path: p }));
    }
    const abs = join(root, p);
    if (!existsSync(abs) || !statSync(abs).isDirectory()) {
      throw new CliError(t("args.paths.missing", { type, path: p }));
    }
    const rel = relative(realpathSync(root), realpathSync(abs));
    if (rel.startsWith("..") || isAbsolute(rel)) {
      throw new CliError(t("args.paths.outside", { type, path: p }));
    }
  }
}

// "flutter=app,react=client" → Map<type, normalizedPath>. Validates types (invalid → throw).
export function parsePathsCsv(csv) {
  const map = new Map();
  if (!csv) return map;
  for (const pair of csv.split(",")) {
    if (pair.trim() === "") continue;
    const eq = pair.indexOf("=");
    const type = (eq >= 0 ? pair.slice(0, eq) : pair).trim();
    const rawPath = eq >= 0 ? pair.slice(eq + 1) : "";
    if (!VALID_TYPES.includes(type)) {
      throw new CliError(t("args.paths.badType", { type }));
    }
    map.set(type, normalizePath(rawPath));
  }
  return map;
}
