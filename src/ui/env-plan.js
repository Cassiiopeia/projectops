// @wizard env plan question UI: build usages, collect ask KEYs, field cards, defaults and per-field input.
// io-injected — tests pass {select, multiselect, text} stubs. Default is the real readline-engine.
import { join } from "node:path";
import { readFileSync } from "node:fs";
import { stdin, stderr } from "node:process";
import { PATHS } from "../core/paths.js";
import { exists, listYamlFiles } from "../core/fsutil.js";
import { typeById } from "../core/project-types.js";
import { isServerDeployWanted } from "../core/workflow-groups.js";
import { isChosenDeploy } from "../core/deploy-style.js";
import { parseWizardLine, resolveToken, resolveGlobalTokens, typedKey, isPlaceholderDefault } from "../core/wizard-env.js";
import { loadWizardPrompts, wfField, workflowDisplayName } from "../core/wizard-labels.js";
import * as engine from "./readline-engine.js";
import { t } from "../i18n/index.js";

const CANCEL = engine.CANCEL;

// Progress notices go to stderr (keeps the stdout pipe clean).
const defaultLog = (s = "") => stderr.write(s + "\n");

// Keys with a fixed set of values are picked from a list
const CHOICE_VALUES_BY_KEY = { SSH_AUTH_METHOD: ["password", "key"] };
// Keys typed as a whole number: key > [min, max]
const NUMBER_RANGE_BY_KEY = { DEPLOY_PORT: [1, 65535], JAVA_VERSION: [8, 99] };

function isAcceptedValue(key, value) {
  const range = NUMBER_RANGE_BY_KEY[key];
  if (!range) return true;
  return /^\d+$/.test(value) && Number(value) >= range[0] && Number(value) <= range[1];
}

// Label of one field; with several types the type is named, so the same question does not read as a repeat
function fieldLabel(prompts, { type, key }, isMultiType) {
  const label = wfField(prompts, type, key, "label");
  return isMultiType ? `${label} (${typeById(type)?.label ?? type})` : label;
}

function hasSeveralTypes(asks) {
  return new Set(asks.fields.map((field) => field.type)).size > 1;
}

// Build the usages string.
// usages: [{type, workflowName}] — with several types, just "t1·t2"; with one, "type name1·name2".
export function scopeString(usages = []) {
  const types = []; const names = [];
  for (const { type, workflowName } of usages) {
    if (!types.includes(type)) types.push(type);
    if (!names.includes(workflowName)) names.push(workflowName);
  }
  if (types.length > 1) return types.join("·");
  return `${types.join("·")} ${names.join("·")}`.trim();
}

// Collect ask KEYs — scans the same source as the workflows actually installed.
// tempDir: downloaded source root. types: list of types to install.
// opts:
//   resolvers      - for resolving @-prefixed defaults (@repo, etc.) (resolved at collection time)
//   deployTarget   - deploy axis: scan server-deploy only for docker-ssh (default) (matches the copy engine)
//   publishTargets - publish axis: scan publish/<target>/ of the selected targets
//   prompts        - wizard-labels parsed object (for workflow display names; null falls back to stripping the extension)
// Returns { keys:[], defaults:Map<key,default>, typeDefaults:Map<"type|key",default>,
//        usages:Map<key,[{type,workflowName}]>, fields:[{type,key}] }
// fields: one entry per (type, KEY) in type order — the unit the wizard asks (every type answers its own deploy questions).
export function collectAsks(tempDir, types = [], opts = {}) {
  const { resolvers = {}, deployTarget = "docker-ssh", publishTargets = [], prompts = null, repoName = "", excludedWorkflows = [], deployStyle = "" } = opts;
  const baseDir = join(tempDir, PATHS.workflowsDir, PATHS.projectTypesDir);
  const keys = [];
  const defaults = new Map();
  const typeDefaults = new Map();
  const usages = new Map();
  const fields = [];

  for (const type of types) {
    const typeDir = join(baseDir, type);
    if (!exists(typeDir)) continue;
    // Same folder set as the copy engine: type direct children + (with docker-ssh) server-deploy + selected publish/<target>
    const dirs = [typeDir];
    if ((deployTarget || "docker-ssh") === "docker-ssh" && isServerDeployWanted(type, { types, paths: opts.paths, targetRoot: opts.targetRoot })) {
      dirs.push(join(typeDir, "server-deploy"));
    }
    for (const pt of publishTargets) dirs.push(join(typeDir, "publish", pt));

    for (const dir of dirs) {
      if (!exists(dir)) continue;
      for (const filename of listYamlFiles(dir)) {
        if (excludedWorkflows.includes(filename) || isChosenDeploy(filename, deployStyle) === false) continue; // Not installed, so nothing to ask
        const content = readFileSync(join(dir, filename), "utf8");
        if (!content.includes("@wizard")) continue;
        const workflowName = workflowDisplayName(prompts, filename);
        for (const line of content.split(/\r?\n/)) {
          const p = parseWizardLine(line); // KEY regex [A-Z_]+
          if (!p || p.action !== "ask") continue;
          // Per-type default: resolve via resolver if @-prefixed, else literal
          // Global tokens like __PROJECT_NAME__ are resolved before showing the card.
          //        Not showing the same value as the install (global substitution when copying files)
          //        would make users think "the literal gets written as is?".
          const typeDefault = resolveGlobalTokens(
            p.arg.startsWith("@") ? resolveToken(p.arg.slice(1), type, resolvers) : p.arg,
            resolvers.repo?.(type) || repoName,
          );
          if (!typeDefaults.has(typedKey(type, p.key))) fields.push({ type, key: p.key });
          typeDefaults.set(typedKey(type, p.key), typeDefault);
          if (!defaults.has(p.key)) { keys.push(p.key); defaults.set(p.key, typeDefault); }
          const list = usages.get(p.key) || [];
          list.push({ type, workflowName });
          usages.set(p.key, list);
        }
      }
    }
  }
  return { keys, defaults, typeDefaults, usages, fields };
}

// Workflows of this field's type that use the KEY (the card scope shows the type and its workflow names).
function fieldUsages(asks, { type, key }) {
  return (asks.usages.get(key) || []).filter((u) => u.type === type);
}

// Card info for one (type, KEY) field: that type's own default and the workflows of that type.
function fieldInfo(asks, field) {
  return { default: asks.typeDefaults.get(typedKey(field.type, field.key)) ?? "", usages: fieldUsages(asks, field) };
}

// Print one field as a 'label · usages · description · example · default' card.
// info: { default, usages } — with idx/tot, shows "(i/t)" progress. log is injectable (silenced in tests).
export function printFieldCard(prompts, key, info, idx = null, tot = null, log = defaultLog, isMultiType = false) {
  const ty = info.usages?.[0]?.type ?? "";
  const label = fieldLabel(prompts, { type: ty, key }, isMultiType);
  const help = wfField(prompts, ty, key, "help");
  const ex = wfField(prompts, ty, key, "example");
  const scope = scopeString(info.usages || []);
  const head = idx != null && tot != null
    ? `   ▸ (${idx}/${tot}) ${label}  [${scope}]`
    : `   ▸ ${label}  [${scope}]`;
  log(head);
  if (help) log(`       ${help}`);
  if (ex) log(t("envPlan.example", { ex }));
  log(t("envPlan.default", { value: info.default ?? "" }));
  log("");
}

// One answer: a list for fixed values, otherwise text re-asked until it fits. Empty input/ESC keeps the default.
async function askValue(io, key, def, log) {
  const choices = CHOICE_VALUES_BY_KEY[key];
  if (choices) {
    const picked = await io.select({
      message: t("envPlan.choicePrompt"),
      options: choices.map((value) => ({ value, label: value })),
      initialIndex: Math.max(0, choices.indexOf(def)),
    });
    return picked === CANCEL || picked == null ? def : picked;
  }
  for (;;) {
    const input = await io.text({ message: t("envPlan.valuePrompt", { def }), defaultValue: def });
    if (input === CANCEL || input == null || input === "") return def;
    const value = String(input).trim();
    if (isAcceptedValue(key, value)) return value;
    const [min, max] = NUMBER_RANGE_BY_KEY[key];
    log(t("envPlan.numberOnly", { min, max }));
  }
}

// Ask for the given (type, KEY) fields one by one and record each answer under the type's own key.
// Empty input (Enter)/ESC → keep that type's default.
async function promptEach(io, prompts, asks, todoFields, values, log) {
  const tot = todoFields.length;
  if (tot === 0) return;
  log("");
  log(t("envPlan.enterValues"));
  log("");
  let i = 0;
  for (const field of todoFields) {
    i++;
    const info = fieldInfo(asks, field);
    const def = info.default;
    const isMultiType = hasSeveralTypes(asks);
    printFieldCard(prompts, field.key, info, i, tot, log, isMultiType);
    const input = await askValue(io, field.key, def, log);
    // A sample default confirmed with Enter is not a value: leave the token so verification reports it
    if (!isPlaceholderDefault(input)) values.set(typedKey(field.type, field.key), input);
    log(`         → ${fieldLabel(prompts, field, isMultiType)} = ${input}`);
    log("");
  }
}

// Deploy env setup plan.
// Returns { values: Map<key|"type|key", value>, useDefaults: boolean }
//  - useDefaults=true  → the caller passes it as is to substituteEnv for the per-type default path
//  - useDefaults=false → only keys in values are substituted with confirmed user values; the rest use defaults
//    (⚠️ substituteEnv reads values only when useDefaults=false, so always pass this flag along)
// Arguments:
//   tempDir/types/resolvers/deployTarget/publishTargets — same meaning as in collectAsks
//   targetRoot — first place to look for wizard-prompts.yml (default ".")
//   force      — when true, all defaults without questions
//   io         — {select, multiselect, text} injection (default readline-engine). Test stub point.
//   log        — injected output function for cards and notices (default stderr)
export async function promptEnvPlan({
  tempDir, types = [], io = null, force = false, resolvers = {},
  deployTarget = "docker-ssh", deployStyle = "", publishTargets = [], targetRoot = ".", repoName = "", log = defaultLog, excludedWorkflows = [], paths,
} = {}) {
  const prompts = loadWizardPrompts(targetRoot, tempDir);
  const asks = collectAsks(tempDir, types, { resolvers, deployTarget, deployStyle, publishTargets, prompts, repoName, excludedWorkflows, paths, targetRoot });
  const defaults = asks.defaults;

  // 0 collected keys → no questions at all
  if (asks.keys.length === 0) return { values: new Map(), useDefaults: true };

  // Non-interactive: force or (no io injected && non-TTY) → all defaults
  // If io is injected (tests/parent wizard), proceed interactively regardless of TTY.
  const interactive = !force && (io != null || stdin.isTTY);
  if (!interactive) return { values: new Map(defaults), useDefaults: true };

  const ui = io ?? engine;

  // Print the whole default preview card
  log("");
  log(t("envPlan.title"));
  log("");
  log(t("envPlan.intro1"));
  log(t("envPlan.intro2"));
  log("");
  const tot = asks.fields.length;
  asks.fields.forEach((field, i) => {
    printFieldCard(prompts, field.key, fieldInfo(asks, field), i + 1, tot, log, hasSeveralTypes(asks));
  });
  log("   ─────────────────────────────────────────────");

  const choice = await ui.select({
    message: t("envPlan.how"),
    options: [
      { value: "all", label: t("envPlan.optAll") },
      { value: "each", label: t("envPlan.optEach") },
      { value: "some", label: t("envPlan.optSome") },
    ],
  });
  // ESC/cancel → all defaults
  if (choice === CANCEL || choice == null || choice === "all") {
    return { values: new Map(defaults), useDefaults: true };
  }

  // Only fields the user confirmed go into values, under "type|key" — substituteEnv (useDefaults:false)
  // fills fields missing from values with per-type defaults (input overrides defaults).
  const values = new Map();
  if (choice === "each") {
    await promptEach(ui, prompts, asks, asks.fields, values, log);
    return { values, useDefaults: false };
  }

  // some: multi-select only the items to change → input only those
  // With one type the scope tag only repeats what the card header says, so it is shown for several types only.
  const severalTypes = hasSeveralTypes(asks);
  const options = asks.fields.map((field) => {
    const info = fieldInfo(asks, field);
    const label = fieldLabel(prompts, field, severalTypes);
    const scope = severalTypes ? `  [${scopeString(info.usages)}]` : "";
    return { value: typedKey(field.type, field.key), label: `${label}${scope}  ${t("envPlan.defaultTag", { value: info.default })}` };
  });
  const selected = await ui.multiselect({
    message: t("envPlan.pickPrompt"),
    options,
    initialValues: [],
  });
  // ESC/empty selection → all defaults
  if (selected === CANCEL || !Array.isArray(selected) || selected.length === 0) {
    return { values: new Map(defaults), useDefaults: true };
  }
  // Keep the collected field order + accept only collected ask fields
  const todo = asks.fields.filter((field) => selected.includes(typedKey(field.type, field.key)));
  await promptEach(ui, prompts, asks, todo, values, log);
  return { values, useDefaults: false };
}
