// doctor command — diagnoses integration state and repo settings. Read-only, touches no files.
//
// Output design:
//   ① Item names carry their purpose ("what the setting is for"). Seeing only `actions: write`
//      does not tell what it handles in your own release flow.
//   ② The tool does not rule "you must fix this". It states only the facts found; whether that is a
//      problem for you is the user's call — there is no reason to register secrets for workflows you do not use.
//   ③ Only problem items expand as `symptom → impact → action`; healthy items collapse to one line.
//   ④ Strings actually shown on GitHub settings screens ("Read and write permissions", etc.)
//      are not translated. Translated, the explanation reads fine but the item cannot be found on screen.
//
// Remote checks run only with GITHUB_TOKEN. Missing it is not a failure — local checks alone
// catch most common accidents (substitution failures, missing secrets).
import { readEditedText } from "../core/fsutil.js";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { PATHS } from "../core/paths.js";
import { parseExisting, readDevelopmentBranch } from "../core/version-yml.js";
import { verifyInstall, AI_KEY_NAMES } from "../core/verify.js";
import { readBaseline } from "../core/baseline.js";
import { detectRepoName, detectDefaultBranch, isValidBranchName } from "../core/detect-fs.js";
import { layoutBranches, releaseLayoutLine, LAYOUT_A } from "../core/release-layout.js";
import { detectMigrations } from "../core/migrations/index.js";
import { scanPlaceholderTriggers } from "../core/placeholder-triggers.js";
import { t } from "../i18n/index.js";
import { checkScriptCalls } from "../core/script-calls.js";
import { PYTHON_DOWNLOAD_URL, PYTHON_MINIMUM_VERSION, probePython, pythonInstallCommand } from "../core/python-check.js";

// Kept as a function so it is evaluated at language switch time (withLang, etc.)
const permPurpose = () => t("doctor.perm.purpose");

const GITHUB_CHECK_TIMEOUT_MILLISECONDS = 5000;

// GitHub REST call. Failure returns {ok:false} instead of throwing, so the diagnosis does not stop.
async function gh(path, token) {
  try {
    const res = await fetch(`https://api.github.com${path}`, {
      headers: { Authorization: `token ${token}`, Accept: "application/vnd.github+json",
                 "User-Agent": "projectops-doctor" },
      signal: AbortSignal.timeout(GITHUB_CHECK_TIMEOUT_MILLISECONDS),   // Keeps the diagnosis from hanging on a blocked network
    });
    if (!res.ok) return { ok: false, status: res.status };
    return { ok: true, data: await res.json() };
  } catch (e) {
    return { ok: false, error: e?.message || String(e) };
  }
}

// Extract owner/repo from the git remote. null if missing.
function detectSlug(cwd) {
  try {
    const url = execFileSync("git", ["remote", "get-url", "origin"],
      { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
    const m = url.match(/github\.com[:/]([^/]+)\/([^/.]+)(\.git)?$/);
    return m ? `${m[1]}/${m[2]}` : null;
  } catch {
    return null;
  }
}

// Optional keys that polish release notes with AI: workflows name them, but nothing requires them
// Secret name > provider label shown in the "AI summary key registered" row. Single source for every AI key check.
// Labels are functions so a translated label follows the language active at call time.
const AI_KEY_LABELS = {
  GEMINI_API_KEY: () => "Gemini",
  OPENAI_API_KEY: () => "OpenAI",
  ANTHROPIC_API_KEY: () => "Anthropic",
  GROQ_API_KEY: () => "Groq",
  MISTRAL_API_KEY: () => "Mistral",
  MODEL_API_KEY: () => t("doctor.air.legacy"),   // old name, read only for backward compatibility
};

// version.yml branch keys and workflow `branches:` entries whose value is not a usable branch name > [{ file, line, text }]
const BRANCH_KEY_LINE_RE = /^\s*(default_branch|development_branch|deploy_branch|deploy_trigger_branch|release_branch):\s*"?([^"#]*?)"?\s*(#.*)?$/;
const GIT_REMOTE_PLACEHOLDER = "(unknown)";
function findInvalidBranchLines(wfDir, workflowFiles, versionFilePath) {
  const found = [];
  const readLines = (path) => { try { return readFileSync(path, "utf8").split(/\r?\n/); } catch { return []; } };
  readLines(versionFilePath).forEach((text, index) => {
    const match = text.match(BRANCH_KEY_LINE_RE);
    if (match && match[2] && !isValidBranchName(match[2])) found.push({ file: PATHS.versionFile, line: index + 1, text: text.trim() });
  });
  for (const file of workflowFiles) {
    readLines(join(wfDir, file)).forEach((text, index) => {
      if (!/^\s*#/.test(text) && text.includes(GIT_REMOTE_PLACEHOLDER)) found.push({ file, line: index + 1, text: text.trim() });
    });
  }
  return found;
}

// Branch names the installed setup depends on > [{ name, file, line }]
// Sources 2: version.yml branch keys, workflow on.push / on.pull_request(_target) `branches:` (inline or block list).
// Glob and negation patterns and values that are not branch names (already reported by the "Branch names" row) are skipped.
const BRANCH_TRIGGER_EVENT_RE = /^(\s+)(push|pull_request|pull_request_target):/;
const BRANCH_LIST_KEY_RE = /^(\s+)branches:\s*(.*)$/;
const BRANCH_PATTERN_CHARS_RE = /[*?[\]!]/;
const cleanBranchEntry = (entry) => entry.replace(/\s+#.*$/, "").trim().replace(/^["']|["']$/g, "").trim();
export function collectTriggerBranches(cwd = ".") {
  const found = [];
  const readLines = (path) => { try { return readFileSync(path, "utf8").split(/\r?\n/); } catch { return []; } };
  const addBranch = (name, file, line) => {
    if (name && !BRANCH_PATTERN_CHARS_RE.test(name) && isValidBranchName(name)) found.push({ name, file, line });
  };

  readLines(join(cwd, PATHS.versionFile)).forEach((text, index) => {
    const match = text.match(BRANCH_KEY_LINE_RE);
    if (match) addBranch(match[2].trim(), PATHS.versionFile, index + 1);
  });

  const wfDir = join(cwd, PATHS.workflowsDir);
  const workflowFiles = existsSync(wfDir) ? readdirSync(wfDir).filter((f) => /\.ya?ml$/.test(f)) : [];
  for (const file of workflowFiles) {
    const lines = readLines(join(wfDir, file));
    let eventIndent = -1;   // indent of the enclosing push/pull_request key, -1 = outside one
    lines.forEach((text, index) => {
      if (/^\s*(#.*)?$/.test(text)) return;
      const indent = text.match(/^\s*/)[0].length;
      if (eventIndent >= 0 && indent <= eventIndent) eventIndent = -1;
      const eventMatch = text.match(BRANCH_TRIGGER_EVENT_RE);
      if (eventMatch) { eventIndent = eventMatch[1].length; return; }
      const listMatch = eventIndent >= 0 && text.match(BRANCH_LIST_KEY_RE);
      if (!listMatch) return;
      const inlineValue = listMatch[2].replace(/\s+#.*$/, "").trim();
      // Inline list: branches: ["main", develop]
      if (inlineValue.startsWith("[")) {
        inlineValue.replace(/^\[|\]$/g, "").split(",").forEach((entry) => addBranch(cleanBranchEntry(entry), file, index + 1));
        return;
      }
      // Block list: following "- name" lines indented deeper than the key
      for (let next = index + 1; next < lines.length; next++) {
        const item = lines[next].match(/^(\s+)-\s*(.+)$/);
        if (/^\s*(#.*)?$/.test(lines[next])) continue;
        if (!item || item[1].length <= listMatch[1].length) break;
        addBranch(cleanBranchEntry(item[2]), file, next + 1);
      }
    });
  }
  return found;
}

// Release workflows and the branch each must trigger on: the release PR base, or the branch whose push releases
const RELEASE_TRIGGERS = [
  "PROJECT-COMMON-RELEASE-CHANGELOG.yaml",
  "PROJECT-COMMON-VERSION-CONTROL.yaml",
  "PROJECT-COMMON-README-VERSION-UPDATE.yaml",
  "PROJECT-COMMON-CLOSE-ISSUES-ON-RELEASE.yaml",
];

// Whether a branch is known to this clone (local branch or origin tracking ref). No network: doctor works offline.
function isBranchKnown(cwd, name) {
  for (const ref of [`refs/heads/${name}`, `refs/remotes/origin/${name}`]) {
    try {
      execFileSync("git", ["show-ref", "--verify", "--quiet", ref], { cwd, stdio: "ignore" });
      return true;
    } catch { /* not this ref */ }
  }
  return false;
}

// Release layout row: the layout in one line, whether its branches exist, and release workflows triggering elsewhere
function releaseLayoutRow(cwd, existing, workflowFiles) {
  const defaultBranch = existing.defaultBranch || detectDefaultBranch(cwd);
  const stored = existing.options ?? {};
  const release = stored.releaseBranch || stored.deployTriggerBranch || "";
  const layout = layoutBranches({
    defaultBranch, deployBranch: existing.deployBranch || "", deployTriggerBranch: release && release !== defaultBranch ? release : "",
  });
  const detail = [];
  const branches = layout.layout === LAYOUT_A ? [layout.work, layout.release] : [layout.release, layout.work, layout.deploy].filter(Boolean);
  const unknown = [...new Set(branches)].filter((name) => !isBranchKnown(cwd, name));
  if (unknown.length) detail.push(t("doctor.layout.missing", { names: unknown.join(", ") }));
  const triggersByFile = new Map();
  for (const found of collectTriggerBranches(cwd)) {
    if (!triggersByFile.has(found.file)) triggersByFile.set(found.file, []);
    triggersByFile.get(found.file).push(found.name);
  }
  const mismatched = RELEASE_TRIGGERS.filter((file) => workflowFiles.includes(file) && !(triggersByFile.get(file) ?? []).includes(layout.base));
  for (const file of mismatched) detail.push(t("doctor.layout.mismatch", { file, branch: layout.base, found: (triggersByFile.get(file) ?? []).join(", ") || "-" }));
  if (mismatched.length) detail.push(t("doctor.layout.fix"));
  return {
    name: t("doctor.layout.name"), purpose: t("doctor.layout.purpose"),
    status: mismatched.length ? "WARN" : (unknown.length ? "INFO" : "OK"),
    value: releaseLayoutLine(layout),
    detail: detail.length ? detail : null,
  };
}

// ── Local checks ─────────────────────────────────────────────────────────
// Skills need Python on this computer: one row, with the install command only when something is wrong
function pythonRow() {
  const python = probePython();
  const isUsable = python.state === "ok";
  const command = isUsable ? null : pythonInstallCommand();
  return {
    name: t("doctor.py.name"), purpose: t("doctor.py.purpose"), status: isUsable ? "OK" : "WARN",
    value: t(`doctor.py.${python.state}`, { version: python.version, minimum: PYTHON_MINIMUM_VERSION }),
    detail: isUsable ? null : [
      t("doctor.py.impact"),
      ...(command ? [t("doctor.py.install", { command })] : []),
      t("doctor.py.download", { url: PYTHON_DOWNLOAD_URL }),
    ],
  };
}

export function localChecks(cwd = ".") {
  const rows = [];
  const add = (r) => rows.push(r);

  const vyPath = join(cwd, PATHS.versionFile);
  const existing = existsSync(vyPath) ? parseExisting(readEditedText(vyPath)) : null;

  add(pythonRow());

  if (!existing) {
    add({ name: t("doctor.integ.name"), purpose: t("doctor.integ.purpose"), status: "INFO",
          value: t("doctor.integ.noVersionYml"),
          detail: [t("doctor.integ.notIntegrated"),
                   t("doctor.integ.howTo")] });
    return rows; // Before integration the remaining checks are meaningless
  }

  add({ name: t("doctor.integ.name"), purpose: t("doctor.integ.purpose"), status: "OK",
        // Without a recorded template version, show readable text instead of "vunknown" — old installs lack this value in version.yml
        value: existing.templateVersion
          ? t("doctor.integ.versions", { tpl: existing.templateVersion, proj: existing.version })
          : t("doctor.integ.versionsNoTemplate", { proj: existing.version }) });

  const wfDir = join(cwd, PATHS.workflowsDir);
  const files = existsSync(wfDir)
    ? readdirSync(wfDir).filter((f) => /\.ya?ml$/.test(f))
    : [];
  add({ name: t("doctor.wf.name"), purpose: t("doctor.wf.purpose"), status: files.length ? "OK" : "WARN",
        value: t("doctor.count", { n: files.length }),
        detail: files.length ? null : [t("doctor.wf.none"),
                                       t("doctor.wf.noneHint")] });

  // Substitution and secret checks use the same module as post-install verification — two copies would split the criteria.
  const v = verifyInstall(cwd);
  add({
    name: t("doctor.unres.name"), purpose: t("doctor.unres.purpose"),
    status: v.unresolved.length === 0 ? "OK" : "WARN",
    value: v.unresolved.length === 0 ? t("doctor.none") : t("doctor.cases", { n: v.unresolved.length }),
    detail: v.unresolved.length === 0 ? null : [
      t("doctor.unres.intro"),
      ...v.unresolved.slice(0, 8).map((u) => `  ${u.filename}:${u.line}  ${u.token}`),
      ...(v.unresolved.length > 8 ? [t("doctor.unres.more", { n: v.unresolved.length - 8 })] : []),
      t("doctor.unres.outro"),
    ],
  });

  // Automatic trigger + sample values — your-project-style values slip past the unreplaced token check and keep producing failed runs
  const autoPlaceholders = scanPlaceholderTriggers(wfDir);
  add({
    name: t("doctor.ph.name"), purpose: t("doctor.ph.purpose"),
    status: autoPlaceholders.length ? "WARN" : "OK",
    value: autoPlaceholders.length ? t("doctor.count", { n: autoPlaceholders.length }) : t("doctor.none"),
    detail: autoPlaceholders.length ? [
      t("doctor.ph.l1"),
      ...autoPlaceholders.flatMap((w) => [
        `  ${w.file}  (${w.triggers.join(", ")})`,
        ...w.values.map((p) => `    ${w.file}:${p.line}  ${p.key}: "${p.value}"`),
      ]),
      t("doctor.ph.fix"),
    ] : null,
  });

  // Workflows calling a script, command or option the installed scripts do not have
  const calls = checkScriptCalls(cwd);
  add({
    name: t("doctor.calls.name"), purpose: t("doctor.calls.purpose"),
    status: calls.length ? "WARN" : "OK",
    value: calls.length ? t("doctor.cases", { n: calls.length }) : t("doctor.none"),
    detail: calls.length ? [
      t("doctor.calls.l1"),
      ...calls.slice(0, 8).map((call) => `  ${call.workflow}:${call.line}  ${t(`done.scriptCall.${call.kind}`, { script: call.script, detail: call.detail })}`),
      ...(calls.length > 8 ? [t("doctor.unres.more", { n: calls.length - 8 })] : []),
      t("doctor.calls.fix"),
    ] : null,
  });

  // Branch names that cannot be real branches: saved in version.yml or substituted into workflow triggers
  const invalidBranchLines = findInvalidBranchLines(wfDir, files, vyPath);
  add({
    name: t("doctor.br.name"), purpose: t("doctor.br.purpose"),
    status: invalidBranchLines.length ? "WARN" : "OK",
    value: invalidBranchLines.length ? t("doctor.cases", { n: invalidBranchLines.length }) : t("doctor.none"),
    detail: invalidBranchLines.length ? [
      t("doctor.br.l1"),
      ...invalidBranchLines.slice(0, 8).map((found) => `  ${found.file}:${found.line}  ${found.text}`),
      ...(invalidBranchLines.length > 8 ? [t("doctor.unres.more", { n: invalidBranchLines.length - 8 })] : []),
      t("doctor.br.fix"),
    ] : null,
  });

  add(releaseLayoutRow(cwd, existing, files));

  // AI summary keys are optional and explained in their own row below, so they stay out of this list
  const secretNames = [...v.secrets.keys()].filter((n) => !AI_KEY_NAMES.includes(n));
  add({
    name: t("doctor.sec.name"), purpose: t("doctor.sec.purpose"),
    status: "INFO", value: secretNames.length ? t("doctor.count", { n: secretNames.length }) : t("doctor.none"),
    detail: secretNames.length ? [
      ...secretNames.map((n) => t("doctor.sec.line", { name: n, n: v.secrets.get(n).length })),
      t("doctor.sec.skipUnused"),
    ] : null,
  });

  // AI summary keys — there was no way to check "I registered it, does it work?".
  // Repo secrets cannot be read locally, so this tells which names to use
  // and that not registering is fine. Whether they are actually registered is checked remotely.
  const hasSummaryWf = files.some((f) => /AI-PR-SUMMARY|RELEASE-CHANGELOG/.test(f));
  if (hasSummaryWf) {
    add({
      name: t("doctor.ai.name"), purpose: t("doctor.ai.purpose"),
      status: "INFO", value: t("doctor.ai.optional"),
      detail: [
        t("doctor.ai.l1"),
        t("doctor.ai.l2"),
        t("doctor.ai.gemini"),
        t("doctor.ai.groq"),
        t("doctor.ai.mistral"),
        t("doctor.ai.paid"),
        t("doctor.ai.l3"),
      ],
    });
  }

  // Check permissions declarations in workflow files.
  // Repo settings (Settings > Actions) are "the maximum that can be requested", while a workflow's
  // permissions block is "what is actually requested". They are different layers, so even with healthy repo settings
  // a missing declaration gets a 403 from the API.
  const needsActionsWrite = [];
  for (const f of files) {
    const body = readFileSync(join(wfDir, f), "utf8");
    // Only files that wake other workflows — a mention in a comment line (describing the woken side) is not a call
    const code = body.split("\n").filter((line) => !/^\s*#/.test(line)).join("\n");
    if (!code.includes("dispatch_downstream.py")) continue;
    const perm = body.match(/^permissions:\r?\n((?:\s+.*\r?\n)+)/m);
    const hasActionsWrite = perm ? /^\s+actions:\s*write/m.test(perm[1]) : false;
    if (!hasActionsWrite) needsActionsWrite.push(f);
  }
  if (files.length) {
    add({
      name: t("doctor.pd.name"), purpose: t("doctor.pd.purpose"),
      status: needsActionsWrite.length ? "WARN" : "OK",
      value: needsActionsWrite.length ? t("doctor.pd.missing", { n: needsActionsWrite.length }) : t("doctor.ok"),
      detail: needsActionsWrite.length ? [
        ...needsActionsWrite.map((f) => `  ${f}`),
        t("doctor.pd.l1"),
        t("doctor.pd.l2"),
        t("doctor.pd.l3"),
      ] : null,
    });
  }

  // Retired old-generation workflows — updates only detect and leave them, so they run alongside the new ones.
  // Logging alone would make doctor report "no problems", so they are caught here.
  const legacy = detectMigrations(cwd).confirm;
  add({
    name: t("doctor.legacy.name"), purpose: t("doctor.legacy.purpose"),
    status: legacy.length ? "WARN" : "OK",
    value: legacy.length ? t("doctor.count", { n: legacy.length }) : t("doctor.none"),
    detail: legacy.length ? [
      ...legacy.map((e) => `  ${e.file}${e.replacedBy ? `  →  ${e.replacedBy}` : ""}`),
      t("doctor.legacy.l1"),
      ...legacy.map((e) => `  git rm .github/workflows/${e.file}`),
      t("doctor.legacy.l2"),
    ] : null,
  });

  const baseline = readBaseline(cwd);
  add({
    name: t("doctor.bl.name"), purpose: t("doctor.bl.purpose"),
    status: baseline ? "OK" : "INFO",
    value: baseline ? t("doctor.bl.recorded", { n: Object.keys(baseline.files).length }) : t("doctor.none"),
    detail: baseline ? null : [
      t("doctor.bl.l1"),
      t("doctor.bl.l2"),
    ],
  });

  return rows;
}

// ── Remote checks ─────────────────────────────────────────────────────────
// Workflows that never declare a permissions block — only then do the repo default permissions (Settings) apply as is.
// With a declaration, it runs with the declared scope even if the repo default is read (measured on release automerge with an org read default).
export function workflowsWithoutPermissions(cwd = ".") {
  const wfDir = join(cwd, PATHS.workflowsDir);
  if (!existsSync(wfDir)) return [];
  return readdirSync(wfDir).filter((f) => /\.ya?ml$/.test(f))
    .filter((f) => !/^\s*permissions:/m.test(readFileSync(join(wfDir, f), "utf8")));
}

export async function remoteChecks(slug, token, requiredSecrets = [], undeclared = []) {
  const rows = [];
  const add = (r) => rows.push(r);

  const perm = await gh(`/repos/${slug}/actions/permissions/workflow`, token);
  if (!perm.ok) {
    add({ name: "Workflow permissions", purpose: permPurpose(), status: "INFO",
          value: perm.status === 403 ? t("doctor.rm.noAccess") : t("doctor.rm.failed"),
          detail: [t("doctor.rm.permNoAdmin"),
                   t("doctor.rm.permCheck")] });
  } else if (perm.data?.default_workflow_permissions === "write") {
    add({ name: "Workflow permissions", purpose: permPurpose(), status: "OK",
          value: "Read and write permissions" });
  } else if (undeclared.length === 0) {
    // Every workflow declares permissions itself → the repo default (read) does not affect actual behavior
    add({ name: "Workflow permissions", purpose: permPurpose(), status: "INFO",
          value: t("doctor.rm.roOk"),
          detail: [t("doctor.rm.roOkDetail")] });
  } else {
    add({
      name: "Workflow permissions", purpose: permPurpose(), status: "WARN",
      value: t("doctor.rm.roWarn"),
      detail: [
        t("doctor.rm.l1"),
        ...undeclared.map((f) => `  ${f}`),
        t("doctor.rm.fix1"),
        t("doctor.rm.fix2"),
      ],
    });
  }

  const repo = await gh(`/repos/${slug}`, token);
  if (repo.ok) {
    const allowed = repo.data?.allow_merge_commit === true;
    add({
      name: t("doctor.mc.name"), purpose: t("doctor.mc.purpose"),
      status: allowed ? "OK" : "WARN",
      value: allowed ? t("doctor.mc.on") : t("doctor.mc.off"),
      detail: allowed ? null : [
        t("doctor.mc.l1"),
        t("doctor.mc.l2"),
        t("doctor.mc.fix"),
      ],
    });
  }

  if (requiredSecrets.length) {
    const sec = await gh(`/repos/${slug}/actions/secrets?per_page=100`, token);
    if (!sec.ok) {
      add({ name: t("doctor.sr.name"), purpose: t("doctor.sr.purpose"), status: "INFO",
            value: t("doctor.rm.noAccess"),
            detail: [t("doctor.sr.noAccess")] });
    } else {
      const have = new Set((sec.data?.secrets || []).map((s) => s.name));

      // Whether AI summary keys are actually registered — if so, also shows which service.
      const foundAi = AI_KEY_NAMES.filter((n) => have.has(n)).map((n) => [n, AI_KEY_LABELS[n]()]);
      rows.push({
        name: t("doctor.air.name"), purpose: t("doctor.ai.purpose"),
        status: "INFO",
        value: foundAi.length ? foundAi.map(([n, label]) => `${n} (${label})`).join(", ") : t("doctor.air.none"),
        detail: foundAi.length ? null : [
          t("doctor.air.l1"),
          t("doctor.air.l2"),
        ],
      });
      // AI keys are optional items covered separately above — mixing them into the unregistered 'needed for deploy' list makes them read as required
      const missing = requiredSecrets.filter((n) => !have.has(n) && !AI_KEY_NAMES.includes(n));
      add({
        name: t("doctor.sr.name"), purpose: t("doctor.sr.purpose"),
        status: missing.length ? "WARN" : "OK",
        value: missing.length ? t("doctor.sr.missing", { n: missing.length }) : t("doctor.sr.all"),
        detail: missing.length ? [
          ...missing.map((n) => `  ${n}`),
          t("doctor.sr.l1"),
          t("doctor.sr.fix"),
        ] : null,
      });
    }
  }

  return rows;
}

// Every branch of the repo, paginated. null when the list cannot be fetched completely.
const BRANCH_PAGE_SIZE = 100;
const BRANCH_PAGE_LIMIT = 50;   // 5000 branches; past that the list is treated as unknown
async function fetchRemoteBranchNames(slug, token) {
  const names = new Set();
  for (let page = 1; page <= BRANCH_PAGE_LIMIT; page++) {
    const response = await gh(`/repos/${slug}/branches?per_page=${BRANCH_PAGE_SIZE}&page=${page}`, token);
    if (!response.ok || !Array.isArray(response.data)) return null;
    response.data.forEach((branch) => names.add(branch.name));
    if (response.data.length < BRANCH_PAGE_SIZE) return names;
  }
  return null;
}

// Trigger branches that do not exist on the remote — a typo such as "mian" passes every local check and the workflow never runs.
// The development branch is often created after integration, so a missing one is only noted, not warned about.
export async function remoteBranchCheck(slug, token, cwd = ".") {
  const triggerBranches = collectTriggerBranches(cwd);
  if (!triggerBranches.length) return [];
  const row = { name: t("doctor.rb.name"), purpose: t("doctor.rb.purpose") };
  const remoteNames = await fetchRemoteBranchNames(slug, token);
  if (!remoteNames) return [{ ...row, status: "INFO", value: t("doctor.rm.failed"), detail: [t("doctor.rb.listFailed")] }];

  const versionFilePath = join(cwd, PATHS.versionFile);
  const developmentBranch = existsSync(versionFilePath) ? readDevelopmentBranch(readFileSync(versionFilePath, "utf8")) : null;
  const missing = triggerBranches.filter((branch) => !remoteNames.has(branch.name));
  const missingOthers = missing.filter((branch) => branch.name !== developmentBranch);
  const notes = missing.length > missingOthers.length ? [t("doctor.rb.devNotPushed", { name: developmentBranch })] : [];
  if (!missingOthers.length) {
    return [{ ...row, status: notes.length ? "INFO" : "OK", value: notes.length ? t("doctor.rb.devNotPushedValue") : t("doctor.none"),
              detail: notes.length ? notes : null }];
  }
  return [{
    ...row, status: "WARN", value: t("doctor.cases", { n: missingOthers.length }),
    detail: [
      t("doctor.rb.l1"),
      ...missingOthers.slice(0, 8).map((branch) => `  ${branch.file}:${branch.line}  ${branch.name}`),
      ...(missingOthers.length > 8 ? [t("doctor.unres.more", { n: missingOthers.length - 8 })] : []),
      ...notes,
      t("doctor.rb.fix"),
    ],
  }];
}

// ── Render ──────────────────────────────────────────────────────────────
const ICON = { OK: "✅", WARN: "⚠️", FAIL: "❌", INFO: "ℹ️" };

export function renderRows(rows, write = (s) => process.stderr.write(s + "\n")) {
  const head = (r) => `${r.name}${r.purpose ? ` - ${r.purpose}` : ""}`;
  for (const r of rows) {
    write(`${ICON[r.status] || "·"} ${head(r)}: ${r.value}`);
    // Healthy items collapse to one line. Expand only when the user needs to do something.
    if (r.detail && r.status !== "OK") {
      for (const line of r.detail) write(`     ${line}`);
      write("");
    }
  }
  const warn = rows.filter((r) => r.status === "WARN" || r.status === "FAIL").length;
  write("");
  write(warn === 0
    ? t("doctor.render.clean")
    : t("doctor.render.warn", { n: warn }));
  return warn;
}

// Entry point. Returns the number of items to look at (not used as the exit code — a diagnosis is not a failure)
export async function runDoctor({ cwd = ".", token = process.env.GITHUB_TOKEN || "" } = {}) {
  const write = (s) => process.stderr.write(s + "\n");
  write("");
  write(t("doctor.title"));
  write("────────────────────────────────────────");
  write("");

  const rows = localChecks(cwd);
  const slug = detectSlug(cwd);
  const repoName = detectRepoName(cwd);
  rows.push({ name: t("doctor.gh.name"), purpose: t("doctor.gh.purpose"), status: slug ? "OK" : "INFO",
              value: slug || t("doctor.gh.noOrigin", { folder: repoName ? t("doctor.gh.folder", { name: repoName }) : "" }),
              detail: slug ? null : [t("doctor.gh.noRemote")] });

  if (slug && token) {
    const v = verifyInstall(cwd);
    rows.push(...await remoteChecks(slug, token, [...v.secrets.keys()], workflowsWithoutPermissions(cwd)));
    rows.push(...await remoteBranchCheck(slug, token, cwd));
  } else if (slug) {
    rows.push({ name: t("doctor.skip.name"), purpose: t("doctor.skip.purpose"), status: "INFO",
                value: t("doctor.skip.value"),
                detail: [t("doctor.skip.l1"),
                         "  GITHUB_TOKEN=ghp_... npx projectops --mode doctor"] });
  }

  return renderRows(rows, write);
}
