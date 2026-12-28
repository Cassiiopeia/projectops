// First-install question: which server deploy workflows to install, for types that ship more than one.
import { join } from "node:path";
import { PATHS } from "../core/paths.js";
import { exists, listYamlFiles } from "../core/fsutil.js";
import { isChosenDeploy } from "../core/deploy-style.js";
import { SERVER_DEPLOY_DIR } from "../core/workflow-groups.js";
import { loadWizardPrompts, workflowDisplayName } from "../core/wizard-labels.js";
import * as engine from "./readline-engine.js";
import { t } from "../i18n/index.js";

// Returns the workflow file names left unchecked (everything is checked at first; ESC installs all)
export async function pickDeployWorkflows({ tempDir, types = [], deployStyle = "", targetRoot = ".", io = null, realTty = false }) {
  if (!io && !realTty) return [];
  const ui = io ?? engine;
  if (!ui.multiselect) return [];
  const prompts = loadWizardPrompts(targetRoot, tempDir);
  const options = [];
  for (const type of types) {
    const dir = join(tempDir, PATHS.workflowsDir, PATHS.projectTypesDir, type, SERVER_DEPLOY_DIR);
    if (!exists(dir)) continue;
    // The style question already chose between the deploys; previews are still optional
    const files = listYamlFiles(dir).filter((filename) => isChosenDeploy(filename, deployStyle) !== false);
    if (files.length < 2) continue; // A single workflow is no choice
    for (const filename of files) options.push({ value: filename, label: `${type}: ${workflowDisplayName(prompts, filename)}` });
  }
  if (options.length === 0) return [];
  const all = options.map((option) => option.value);
  const picked = await ui.multiselect({ message: t("envPlan.pickDeploy"), options, initialValues: all });
  if (!Array.isArray(picked)) return []; // Cancelled
  return all.filter((filename) => !picked.includes(filename));
}
