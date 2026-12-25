// issues mode (installs issue/PR templates only).
// Copies only issue/PR templates + Discussion templates.
import { isHistoryUnavailable } from "../core/template-history.js";
import { applyLabelStyle } from "../core/label-style.js";
import { applyRepoLanguage } from "../core/repo-language.js";
import { guardUserTemplates } from "../core/user-templates.js";
import { t } from "../i18n/index.js";
import { copyIssueTemplates, copyDiscussionTemplates, stripIssueTemplateAssignees } from "../core/copy/simple.js";

export function runIssues(context, tempDir, targetRoot = ".") {
  const userTemplates = guardUserTemplates(tempDir, targetRoot, context);
  copyIssueTemplates(tempDir, targetRoot);
  copyDiscussionTemplates(tempDir, targetRoot); // Overlay and label conversion targets, so before them
  const { failed } = applyRepoLanguage(tempDir, targetRoot, context.language ?? "en"); // Before the label conversion
  if (failed.length) console.error(t("language.overlayFailed", { n: failed.length, files: failed.map((f) => f.file).join(", ") }));
  stripIssueTemplateAssignees(targetRoot); // The overlay puts it back, so after it
  applyLabelStyle(targetRoot, context.labelStyle ?? "en");
  const keptTemplates = userTemplates.finish();
  return { keptTemplates, isHistoryUnavailable: isHistoryUnavailable(tempDir) };
}
