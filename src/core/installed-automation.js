// What the repository already runs before this update: an update must not change it unasked.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const workflowsDirOf = (targetRoot) => join(targetRoot, ".github", "workflows");

function workflowNames(targetRoot) {
  const dir = workflowsDirOf(targetRoot);
  return existsSync(dir) ? readdirSync(dir).filter((name) => /\.ya?ml$/.test(name)) : [];
}

// Template workflows are already installed > this run is an update
export function hasInstalledAutomation(targetRoot) {
  return workflowNames(targetRoot).some((name) => name.startsWith("PROJECT-"));
}

// Do the installed workflows already decide the version bump from commit titles
export function classifiesVersionBumps(targetRoot) {
  return workflowNames(targetRoot).some((name) => readFileSync(join(workflowsDirOf(targetRoot), name), "utf8").includes("classify-bump"));
}

// Template folders (relative to project-types/) whose new files this run asked for: what was newly chosen
export function askedWorkflowFolders({ types = [], newTypes = [], deployTarget = null, publishTargets = null,
  includeSecretBackup = null, aiPrSummary = null, projectsSync = null, issueAssignment = null }) {
  const folders = [];
  for (const type of types) {
    if (deployTarget === "docker-ssh") folders.push(`${type}/server-deploy`);
    for (const target of publishTargets ?? []) folders.push(`${type}/publish/${target}`);
  }
  for (const type of newTypes) folders.push(type, `${type}/server-deploy`);
  if (deployTarget) folders.push(`common/deploy/${deployTarget}`);
  if (includeSecretBackup === true) folders.push("common/secret-backup");
  if (aiPrSummary === true) folders.push("common/pr-summary");
  if (projectsSync === true) folders.push("common/projects-sync");
  if (issueAssignment === true) folders.push("common/issue-assignment");
  return folders;
}
