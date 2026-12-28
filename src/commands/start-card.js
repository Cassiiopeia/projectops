// New install at a real terminal: one card with every detected value. Starting takes one Enter,
// and a row is opened only to change it, so the card is also the menu.
import { applicableTargets } from "../core/options-ask.js";
import { detectDeploy, typeEvidence, versionEvidence } from "../core/start-defaults.js";
import { inferIntent } from "../core/version-yml.js";
import { layoutBranches, LAYOUT_A } from "../core/release-layout.js";
import { planReleaseBranch } from "../core/development-branch.js";
import { padEndVisual, truncateVisual, visualWidth, paint, A } from "../ui/ansi.js";
import { t } from "../i18n/index.js";

const isCancel = (value) => typeof value === "symbol";

// Types whose own workflows already publish to the app stores
const STORE_WORKFLOW_TYPES = ["flutter", "expo"];
// Columns taken by the menu's gutter and marker in front of a row
const MENU_GUTTER_COLUMNS = 8;
const MENU_LABEL_COLUMNS = 14;

// Deploy default of a new repo: what the files say, none without evidence
function applyDetectedDeploy(settings, cwd) {
  const found = detectDeploy(cwd, applicableTargets(settings.types).deploy);
  settings.deployTarget = found.deploy;
  settings.intent = inferIntent(found.deploy, settings.publishTargets);
  return found;
}

function releaseValue(settings) {
  const layout = layoutBranches({ defaultBranch: settings.branch, deployBranch: settings.deployBranch, deployTriggerBranch: settings.deployTriggerBranch });
  return `${layout.head} > ${layout.base}`;
}

function deployValue(settings, found) {
  const parts = [];
  if (settings.deployTarget !== "none") parts.push(`${t(`start.deploy.${settings.deployTarget}`)}${settings.deployStyle && settings.deployTarget === "docker-ssh" ? ` (${settings.deployStyle})` : ""}`);
  if (settings.publishTargets.length) parts.push(settings.publishTargets.join(", "));
  if (settings.includeSecretBackup) parts.push(t("start.deploy.secret"));
  if (parts.length) return parts.join(" + ");
  if (found.ownWorkflow) return t("start.deploy.own");
  return settings.types.some((type) => STORE_WORKFLOW_TYPES.includes(type)) ? t("start.deploy.store") : t("start.none");
}

function commentsValue(settings) {
  const comments = [settings.aiPrSummary !== false && t("card.prSummary"), settings.codeReviewCoderabbit === true && "CodeRabbit"].filter(Boolean);
  return comments.length ? comments.join(" + ") : t("start.none");
}

// Rows of the card: { value, label, shown, evidence, short?, names? }. shown is compared with the first draw to mark changes.
// short and names replace a value too long for its row, so no tool name is cut off
function cardRows({ cwd, settings, found, skillTargets, isInstallingSkills }) {
  const versionSource = versionEvidence(cwd, settings.version);
  const projectSources = [...new Set([...typeEvidence(cwd, settings.types), versionSource === "tag" ? t("start.tag") : versionSource])].filter(Boolean);
  const isSkillsOn = isInstallingSkills && skillTargets.length > 0;
  return [
    { value: "scope", shown: t("mode.full"), evidence: "" },
    { value: "project", shown: `${settings.types.join(", ")}, v${settings.version}, ${settings.branch}`, evidence: projectSources.join(", ") },
    { value: "release", shown: releaseValue(settings), evidence: "" },
    { value: "deploy", shown: deployValue(settings, found), evidence: found.evidence || found.ownWorkflow },
    { value: "comments", shown: commentsValue(settings), evidence: "" },
    { value: "language", shown: t(`language.name.${settings.language}`), evidence: "" },
    {
      value: "skills",
      shown: isSkillsOn ? t("start.skills.install", { targets: skillTargets.map((target) => target.label).join(", ") }) : t("start.none"),
      evidence: skillTargets.length ? "" : t("start.skills.noTool"),
      ...(isSkillsOn && { short: t("start.skills.count", { count: skillTargets.length }), names: skillTargets.map((target) => target.label).join(", ") }),
    },
  ].map((row) => ({ ...row, label: t(`start.row.${row.value}`) }));
}

// Numbered menu options; the evidence moves to its own line when the terminal is too narrow for one
function menuOptions(rows, firstShown, columns) {
  const width = columns - MENU_GUTTER_COLUMNS;
  const options = rows.map((row, index) => {
    const changed = firstShown.has(row.value) && firstShown.get(row.value) !== row.shown ? ` ${t("start.changed")}` : "";
    const head = `${index + 2} ${padEndVisual(row.label, MENU_LABEL_COLUMNS)}`;
    const isTooLong = row.short && visualWidth(head + row.shown + changed) > width;
    const value = truncateVisual(`${isTooLong ? row.short : row.shown}${changed}`, width - visualWidth(head));
    const evidence = isTooLong ? row.names : row.evidence;
    const isInline = evidence && visualWidth(head + value) + visualWidth(evidence) + 3 <= width;
    return {
      value: row.value,
      label: `${head}${value}${isInline ? `   ${paint(evidence, A.dim)}` : ""}`,
      detail: evidence && !isInline ? truncateVisual(evidence, width - 2) : "",
    };
  });
  return [{ value: "start", label: `1 ${t("start.go")}` }, ...options, { value: "cancel", label: `${rows.length + 2} ${t("start.cancel")}` }];
}

// What starting does, from the preview run and the repo's real branch state
function outcomeLines({ cwd, settings, preview }) {
  const lines = [];
  const result = preview(settings);
  if (result) {
    const modified = result.modified.length ? t("start.outcome.modified", { count: result.modified.length, files: result.modified.join(", ") }) : "";
    lines.push(`${t("start.outcome.added", { count: result.added })}${modified}`);
  }
  const layout = layoutBranches({ defaultBranch: settings.branch, deployBranch: settings.deployBranch, deployTriggerBranch: settings.deployTriggerBranch });
  if (layout.layout === LAYOUT_A) {
    const plan = planReleaseBranch({ targetRoot: cwd, branch: layout.release, defaultBranch: settings.branch, isNonInteractive: true });
    if (plan.reason !== "not-a-repo") lines.push(t(`start.branch.${plan.status}`, { branch: layout.release, base: settings.branch }));
  }
  lines.push(t("start.outcome.noCommit"));
  return lines;
}

// Sub-menu of a row that holds more than one setting; null when the person goes back
async function pickSetting(io, message, values) {
  const picked = await io.selectStart({
    message,
    options: [...values.map((value) => ({ value, label: t(`edit.${value}`) })), { value: "back", label: t("start.back") }],
  });
  return isCancel(picked) || picked === "back" ? null : picked;
}

/**
 * Shows the card until the person starts, cancels or picks another install scope.
 * edit(what): changes one setting in `settings` (type, version, branch, language or an option axis)
 * preview(settings): { added, modified } of the install, or null
 * Returns { action: "start"|"cancel"|"scope", mode, skillTargets: [ids], isDeployChosen }
 */
export async function runStartCard({ cwd, tempDir, settings, io, trace, edit, preview }) {
  const tools = io.skillTargets?.() ?? [];
  // A tool that did not answer is left out of the install and named under the card
  const skillTargets = tools.filter((tool) => !tool.isUnchecked);
  const unchecked = tools.filter((tool) => tool.isUnchecked).map((tool) => tool.label).join(", ");
  const uncheckedLines = unchecked ? [t("start.skills.unchecked", { names: unchecked })] : [];
  let isInstallingSkills = true;
  let isDeployChosen = false;

  // Nothing in the repo names a type: ask only that, instead of guessing
  if (settings.types.length === 1 && settings.types[0] === "basic") {
    io.note?.(t("start.unknownType"), t("start.unknownTypeTitle"));
    await edit("type");
  }
  let found = applyDetectedDeploy(settings, cwd);
  const firstShown = new Map();

  while (true) {
    const rows = cardRows({ cwd, settings, found, skillTargets, isInstallingSkills });
    if (!firstShown.size) for (const row of rows) firstShown.set(row.value, row.shown);
    const choice = await io.selectStart({
      message: t("start.title"),
      options: menuOptions(rows, firstShown, process.stdout.columns || 80),
      footer: [...outcomeLines({ cwd, settings, preview }), ...uncheckedLines],
    });
    trace.event("prompt", "start-card", isCancel(choice) ? "esc" : String(choice));

    if (choice === "start") {
      const targets = isInstallingSkills ? skillTargets.map((target) => target.id) : [];
      return { action: "start", mode: "full", skillTargets: targets, isDeployChosen };
    }
    if (choice === "cancel" || isCancel(choice)) return { action: "cancel" };
    if (choice === "scope") {
      const mode = await io.selectMode({});
      if (!isCancel(mode) && mode && mode !== "full") return { action: "scope", mode };
    } else if (choice === "project") {
      const what = await pickSetting(io, t("start.row.project"), ["type", "version", "branch"]);
      if (!what) continue;
      await edit(what);
      // Another type has other deploy targets: detect again unless the person already chose
      if (what === "type" && !isDeployChosen) found = applyDetectedDeploy(settings, cwd);
    } else if (choice === "release") {
      await edit("release-branch");
    } else if (choice === "deploy") {
      const axes = applicableTargets(settings.types);
      const what = await pickSetting(io, t("start.row.deploy"), [axes.deploy.length && "deploy", axes.publish.length && "publish", "secret"].filter(Boolean));
      if (!what) continue;
      await edit(what);
      if (what !== "secret") {
        isDeployChosen = true;
        settings.intent = inferIntent(settings.deployTarget, settings.publishTargets);
      }
    } else if (choice === "comments") {
      await edit("code-review");
    } else if (choice === "language") {
      await edit("language");
    } else if (choice === "skills" && skillTargets.length) {
      const picked = await io.selectStart({
        message: t("start.row.skills"),
        options: [
          { value: "install", label: t("start.skills.install", { targets: skillTargets.map((target) => target.label).join(", ") }) },
          { value: "none", label: t("start.none") },
        ],
      });
      if (!isCancel(picked)) isInstallingSkills = picked === "install";
    }
  }
}
