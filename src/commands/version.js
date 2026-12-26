// version mode (generate/update version.yml).
// Order: version.yml → readme → scripts → config → gitignore → setup_guide.
// (No workflow copy → no deploy block. No util, issue or coderabbit either.)
import { isHistoryUnavailable } from "../core/template-history.js";
import { reportScriptCalls } from "../core/script-calls.js";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { writeText, readEditedText } from "../core/fsutil.js";
import { PATHS } from "../core/paths.js";
import { installAgentGuide } from "../core/agent-guide.js";
import { buildVersionYml, mergeDeployValues, resolveUpdatedBy, customYml, keepStampsIfUnchanged, parseExisting } from "../core/version-yml.js";
import { markerForType } from "../core/detect.js";
import { addVersionSectionToReadme } from "../core/copy/readme.js";
import { applyLabelStyle } from "../core/label-style.js";
import { copyScripts, copyConfigFolder, copySetupGuide } from "../core/copy/simple.js";
import { ensureGitignore } from "../core/copy/gitignore.js";
import { guardUserTemplates, traceKeptTemplates } from "../core/user-templates.js";
import { toTemplateOptions } from "../core/resolve-options.js";

export function runVersion(context, tempDir, targetRoot = ".", hooks = {}) {
  // Option values are decided by resolveOptions and put in context — defaults are not picked again here
  const { version, types = [], paths = new Map(), branch = "main", versionCode = 1,
    now, today, templateVersion, deployBranch = "", recordMode = "version", labelStyle } = context;

  const pathMarkers = new Map();
  for (const [t] of paths) pathMarkers.set(t, markerForType(t));

  // version.yml is fully regenerated, so without reading it, deploy values left by a previous integration (including user edits) vanish
  const vyFile = join(targetRoot, PATHS.versionFile);
  const deployValues = mergeDeployValues(existsSync(vyFile) ? readEditedText(vyFile) : "", new Map());

  // The stamps (last_updated and the dates) move only when something else in version.yml changed
  const previousYml = existsSync(vyFile) ? readEditedText(vyFile) : "";
  // Workflows stay as they are: keep the version they were last installed at, so a later run lists their changes
  const previous = parseExisting(previousYml);
  const isRaised = !!previous.templateVersion && previous.templateVersion !== templateVersion;
  const workflowsVersion = previous.workflowsVersion || (isRaised ? previous.templateVersion : "");
  writeText(vyFile, keepStampsIfUnchanged(previousYml,
    buildVersionYml({
      version, types, paths, pathMarkers, branch, deployBranch, versionCode, now, today,
      deployValues,
      // Keep keys the generator does not know (issue_helper, etc.) — version.yml is rewritten every time, so otherwise they vanish on every update
      ...customYml(vyFile),
      updatedBy: resolveUpdatedBy(previousYml, targetRoot),
      // mode: so version mode does not downgrade an existing full integration record to "version",
      // the caller passes the existing value as recordMode (full wins — prevents shrinking the update re-run scope).
      templateOptions: { ...toTemplateOptions(context, { mode: recordMode, optionsDate: today }), workflowsVersion },
    })));
  addVersionSectionToReadme(version, targetRoot, context.language);
  // Scripts and the label list the user changed are put back after the last step that rewrites them
  const userTemplates = guardUserTemplates(tempDir, targetRoot, { templateVersion, now, language: context.language });
  copyScripts(tempDir, targetRoot);
  copyConfigFolder(tempDir, targetRoot);
  applyLabelStyle(targetRoot, labelStyle);
  const keptTemplates = userTemplates.finish();
  traceKeptTemplates(hooks.trace, keptTemplates);
  ensureGitignore(targetRoot);
  copySetupGuide(tempDir, targetRoot, types, context.language);
  installAgentGuide(targetRoot, templateVersion);
  return { keptTemplates, scriptCalls: reportScriptCalls(targetRoot, hooks.trace), isHistoryUnavailable: isHistoryUnavailable(tempDir) };
}
