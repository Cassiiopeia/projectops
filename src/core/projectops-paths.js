// Every path under the projectops home, plus the scratch folder in the OS temp folder.
// Same layout and names as scripts/common/projectops_paths.py (the Python side also runs the migration):
//   <home>/config/  <home>/work/<skill>/  <home>/log/<skill>/  <home>/bin/  <OS temp>/projectops[-uid]/<skill>/
// <home> is PROJECTOPS_HOME or ~/.projectops. Code never builds these paths by hand
// (rule docs/architecture/rules/no-hand-built-projectops-home.rule).
import { join } from "node:path";
import { homedir, tmpdir } from "node:os";

const HOME_FOLDER_NAME = ".projectops";
const SKILL_NAME_PATTERN = /^[a-z0-9][a-z0-9-]*$/;

function checkedSkillName(skill) {
  if (!SKILL_NAME_PATTERN.test(skill || "")) {
    throw new Error(`skill folder name must be lowercase letters, digits and dashes: ${skill}`);
  }
  return skill;
}

// PROJECTOPS_HOME > <home>/.projectops; home is injectable for IDE adapter tests
export function projectopsHome(home = homedir()) {
  return process.env.PROJECTOPS_HOME || join(home, HOME_FOLDER_NAME);
}

export function configDir(home) {
  return join(projectopsHome(home), "config");
}

export function configFile(home) {
  return join(configDir(home), "config.json");
}

export function binDir(home) {
  return join(projectopsHome(home), "bin");
}

export function workDir(skill, home) {
  return join(projectopsHome(home), "work", checkedSkillName(skill));
}

export function logDir(skill, home) {
  return join(projectopsHome(home), "log", checkedSkillName(skill));
}

// OS temp > projectops[-uid] (a shared /tmp on Linux needs a per-user name); PROJECTOPS_TEMP replaces it
export function tempRoot() {
  if (process.env.PROJECTOPS_TEMP) return process.env.PROJECTOPS_TEMP;
  const folderName = typeof process.getuid === "function" ? `projectops-${process.getuid()}` : "projectops";
  return join(tmpdir(), folderName);
}

export function tempDir(skill) {
  return join(tempRoot(), checkedSkillName(skill));
}
