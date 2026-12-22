// Checks that the option source of truth (options-schema.js) does not drift from the real code.
// If it drifts, AI agents use options that do not exist or miss ones that do.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { FLAGS, MODES, VERSION_YML } from "../src/core/options-schema.js";
import { MODE_VALUES } from "../src/cli/args.js";
import { VALID_TYPES } from "../src/context.js";
import { parseTemplateOptions } from "../src/core/version-yml.js";

const ARGS_SRC = readFileSync(new URL("../src/cli/args.js", import.meta.url), "utf8");

test("every CLI flag in args.js is in the source of truth", () => {
  const inCode = new Set([...ARGS_SRC.matchAll(/case "(-{1,2}[a-z-]+)"/g)].map((m) => m[1]));
  const inSchema = new Set(FLAGS.flatMap((f) => [f.flag, f.alias, ...(f.aliases ?? []), f.negation].filter(Boolean)));
  const missing = [...inCode].filter((f) => !inSchema.has(f));
  assert.deepEqual(missing, [], `flags missing from the source of truth (src/core/options-schema.js): ${missing.join(", ")}`);
  const ghost = [...inSchema].filter((f) => !inCode.has(f));
  assert.deepEqual(ghost, [], `flags only in the source of truth, not in the code: ${ghost.join(", ")}`);
});

test("the mode list matches the code", () => {
  assert.deepEqual(MODES.map((m) => m.name).sort(), [...MODE_VALUES].sort());
});


test("every key parseTemplateOptions returns is in the version.yml source of truth", () => {
  const parsed = Object.keys(parseTemplateOptions(""));
  const documented = new Set(VERSION_YML.map((k) => k.parserKey).filter(Boolean));
  const missing = parsed.filter((k) => !documented.has(k));
  assert.deepEqual(missing, [], `options without a description in the source of truth: ${missing.join(", ")}`);
});


// ── agent guide file ──────────────────────────────────────────────────────
import { readdirSync } from "node:fs";
import { join } from "node:path";


// ── Detailed enough for an agent to read and decide? (#835 follow-up) ──────────────────────────────
// This CLI is called by AI agents without a person. A short one-line description does not say "when to use it · what changes in the repo ·
// what happens if omitted", so agents guess. New flags and options cannot pass without details.


// ── project type registry (#1244) ────────────────────────────────────────
// src/core/project-types.json is the only source of type facts; these checks keep it valid and in step with the repo.
import { PROJECT_TYPES, VALID_TYPES as REGISTRY_TYPES, validateRegistry, deployTriggerWorkflows } from "../src/core/project-types.js";

const PROJECT_TYPES_DIR = ".github/workflows/project-types";

// Every file name under a folder, recursively
function listFileNames(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? listFileNames(join(directory, entry.name)) : [entry.name]);
}

test("registry validates", () => {
  assert.deepEqual(validateRegistry(PROJECT_TYPES), []);
});


test("every workflow folder is a registry type", () => {
  const folders = readdirSync(PROJECT_TYPES_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && entry.name !== "common").map((entry) => entry.name);
  assert.deepEqual(folders.filter((name) => !REGISTRY_TYPES.includes(name)), []);
});

test("deploy trigger workflows exist", () => {
  const existing = new Set(listFileNames(PROJECT_TYPES_DIR));
  assert.deepEqual(deployTriggerWorkflows().filter((name) => !existing.has(name)), []);
});


test("generated project type copies and doc blocks are current", () => {
  // Throws (exit 1) when a copy or a <!-- generated: project-types:* --> block is stale
  execFileSync("node", ["scripts/build_project_types.mjs", "--check"], { encoding: "utf8", stdio: "pipe" });
});

test("generated skill routing tables and skill counts are current", () => {
  // Throws (exit 1) when a skill folder has no catalog entry, or a routing table or count phrase is stale
  execFileSync("node", ["scripts/build_skill_catalog.mjs", "--check"], { encoding: "utf8", stdio: "pipe" });
  execFileSync(process.platform === "win32" ? "python" : "python3", ["scripts/build_settings_reference.py", "--check"], { encoding: "utf8", stdio: "pipe" });
});

test("every registry version handler exists in version_manager.py", () => {
  // Handler table keys, read as text so the check stays in Node: "name": VersionFormat(... / "name": sync_...
  const versionManagerText = readFileSync(".github/scripts/version_manager.py", "utf8");
  const tableKeys = (tableName) => {
    const tableText = versionManagerText.slice(versionManagerText.indexOf(`${tableName} = {`));
    return new Set([...tableText.slice(0, tableText.indexOf("\n}")).matchAll(/^\s+"([a-z_]+)":/gm)].map((match) => match[1]));
  };
  const formats = tableKeys("VERSION_FORMAT_HANDLERS");
  const buildNumbers = tableKeys("BUILD_NUMBER_HANDLERS");
  for (const type of PROJECT_TYPES) {
    if (type.version.format) assert.ok(formats.has(type.version.format), `${type.id}: no version format handler "${type.version.format}"`);
    if (type.version.build_number) assert.ok(buildNumbers.has(type.version.build_number), `${type.id}: no build number handler "${type.version.build_number}"`);
  }
});
