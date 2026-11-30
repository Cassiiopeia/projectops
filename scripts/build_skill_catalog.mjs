#!/usr/bin/env node
// Build skill routing tables and skill counts from scripts/skill-catalog.json and the skill folders
//
//   node scripts/build_skill_catalog.mjs          # rewrite tables and counts
//   node scripts/build_skill_catalog.mjs --check  # check freshness only, no writes (exit 1 if stale)
//
// Tables live between <!-- generated: skill-catalog:<name> --> and <!-- /generated -->; never hand-edit them.
// Counts come from the folders (skills/pro-*, plugins/projectops-extras/skills/pro-*), not from the catalog.
import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const repositoryRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const CATALOG_PATH = "scripts/skill-catalog.json";
const BLOCK_END_MARKER = "<!-- /generated -->";
const PLUGIN_FOLDERS = { core: "skills", extras: "plugins/projectops-extras/skills", entry: "skills" };
const EXTRAS_NOTE = " (optional `projectops-extras` plugin)";

const catalog = JSON.parse(readFileSync(join(repositoryRoot, CATALOG_PATH), "utf8"));
const skillFolders = (folder, prefix) => readdirSync(join(repositoryRoot, folder))
  .filter((name) => name.startsWith(prefix) && existsSync(join(repositoryRoot, folder, name, "SKILL.md"))).sort();
const coreSkills = skillFolders(PLUGIN_FOLDERS.core, "pro-");
const extrasSkills = skillFolders(PLUGIN_FOLDERS.extras, "pro-");

// Every skill folder has exactly one catalog entry, and every entry has a folder
function checkCatalogCoverage() {
  const problems = [];
  for (const skill of catalog.skills) {
    const folder = PLUGIN_FOLDERS[skill.plugin];
    if (!folder) problems.push(`${skill.name}: unknown plugin "${skill.plugin}"`);
    else if (!existsSync(join(repositoryRoot, folder, skill.name, "SKILL.md"))) problems.push(`${skill.name}: no ${folder}/${skill.name}/SKILL.md`);
  }
  const listed = new Set(catalog.skills.map((skill) => skill.name));
  for (const name of [...coreSkills, ...extrasSkills]) if (!listed.has(name)) problems.push(`${name}: missing from ${CATALOG_PATH}`);
  if (problems.length) {
    console.error(`[skill catalog] ${problems.join("; ")}`);
    process.exit(1);
  }
}

const routingRow = (skill) => `| ${skill.intent} | \`${skill.name}\`${skill.plugin === "extras" ? EXTRAS_NOTE : ""} |`;
const agentsRows = () => catalog.skills.map(routingRow);
const entrySkillRows = () => [
  ...catalog.skills.filter((skill) => skill.plugin !== "entry").map(routingRow),
  ...catalog.workflow_rows.map((row) => `| ${row.intent} | \`${row.skill}\` |`),
];

// Whole markdown table; the header and separator rows already in the block are kept (each document keeps its wording)
function renderTable(rows) {
  return (currentBlockText) => {
    const [headerRow, separatorRow] = currentBlockText.split("\n").filter((line) => line.startsWith("|"));
    if (!headerRow || !separatorRow) throw new Error("[skill catalog] table block needs its header and separator rows");
    return `\n${[headerRow, separatorRow, ...rows].join("\n")}\n`;
  };
}

const DOCUMENT_BLOCKS = [
  { path: "AGENTS.md", blocks: { routing: renderTable(agentsRows()) } },
  { path: "skills/using-projectops/SKILL.md", blocks: { routing: renderTable(entrySkillRows()) } },
];

// Count phrases: {core} and {extras} are replaced by the folder counts
const COUNT_PHRASES = [
  { path: "README.md", phrases: ["**Agent Skills** ({core})", "See all {core} Agent Skills", "{core} skills give consistent results"] },
  { path: "docs/i18n/README.ko.md", phrases: ["{core}종 Skills로"] },
  { path: "docs/i18n/README.zh-CN.md", phrases: ["{core} 个 Skills"] },
  { path: "docs/i18n/README.ja.md", phrases: ["{core} 種の Skills"] },
  { path: "CLAUDE.md", phrases: ["core {core} + extras {extras}"] },
  { path: "docs/README.md", phrases: ["쓰는 {core}종 Skill"] },
  { path: "docs/en/readme.md", phrases: ["The {core} Skills used in"] },
  { path: "docs/SKILLS.md", phrases: ["Skill 전체 목록 ({core}종)", "개발/DevOps Skill {core}종"] },
  { path: "docs/en/skills.md", phrases: ["Full Skill list ({core})", "provides {core} development/DevOps Skills"] },
  { path: ".claude-plugin/plugin.json", phrases: ["({core} skills)"] },
  { path: ".codex-plugin/plugin.json", phrases: ["({core} skills)"] },
];
// Manifests listing both plugins: the count inside each plugin's own description
const MARKETPLACE_PATH = ".claude-plugin/marketplace.json";
const MARKETPLACE_COUNTS = { projectops: coreSkills.length, "projectops-extras": extrasSkills.length };

const escapeRegex = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
function replaceCountPhrase(text, phrase, documentPath) {
  const parts = phrase.split(/(\{core\}|\{extras\})/);
  const pattern = new RegExp(parts.map((part) => (part === "{core}" || part === "{extras}") ? "\\d+" : escapeRegex(part)).join(""), "g");
  const replacement = phrase.replace("{core}", String(coreSkills.length)).replace("{extras}", String(extrasSkills.length));
  if (!pattern.test(text)) throw new Error(`[skill catalog] "${phrase}" not found in ${documentPath}`);
  return text.replace(pattern, replacement);
}

function replaceMarketplaceCounts(text) {
  for (const plugin of JSON.parse(text).plugins) {
    const count = MARKETPLACE_COUNTS[plugin.name];
    if (count === undefined) continue;
    const nextDescription = plugin.description.replace(/\(\d+ skills\)/, `(${count} skills)`);
    text = text.replace(JSON.stringify(plugin.description), JSON.stringify(nextDescription));
  }
  return text;
}

function replaceBlock(documentText, blockName, render, documentPath) {
  const startMarker = `<!-- generated: skill-catalog:${blockName} -->`;
  const startIndex = documentText.indexOf(startMarker);
  const endIndex = documentText.indexOf(BLOCK_END_MARKER, startIndex);
  if (startIndex < 0 || endIndex < 0) throw new Error(`[skill catalog] markers for "${blockName}" missing in ${documentPath}`);
  const currentBlockText = documentText.slice(startIndex + startMarker.length, endIndex);
  return documentText.slice(0, startIndex + startMarker.length) + render(currentBlockText) + documentText.slice(endIndex);
}

const isCheckMode = process.argv.includes("--check");
const stalePaths = [];
// Line endings are ignored: Git for Windows (core.autocrlf) checks files out with CRLF
const withLf = (text) => text.replace(/\r\n/g, "\n");
function syncFile(relativePath, transform) {
  const absolutePath = join(repositoryRoot, relativePath);
  const currentText = readFileSync(absolutePath, "utf8");
  const nextText = transform(withLf(currentText));
  if (withLf(currentText) === nextText) return;
  stalePaths.push(relativePath);
  if (!isCheckMode) writeFileSync(absolutePath, nextText);
}

checkCatalogCoverage();
for (const document of DOCUMENT_BLOCKS) {
  syncFile(document.path, (text) => Object.entries(document.blocks)
    .reduce((current, [blockName, render]) => replaceBlock(current, blockName, render, document.path), text));
}
for (const document of COUNT_PHRASES) {
  syncFile(document.path, (text) => document.phrases.reduce((current, phrase) => replaceCountPhrase(current, phrase, document.path), text));
}
syncFile(MARKETPLACE_PATH, replaceMarketplaceCounts);

if (isCheckMode && stalePaths.length) {
  console.error(`[skill catalog] out of date: ${stalePaths.join(", ")}`);
  console.error("Run: node scripts/build_skill_catalog.mjs");
  process.exit(1);
}
console.log(stalePaths.length ? `[skill catalog] updated: ${stalePaths.join(", ")}` : "[skill catalog] up to date");
