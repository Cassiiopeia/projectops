// Post-install verification — rereads installed workflows to see "will this run as is".
//
// Why after, not before install: substitution happens scattered per file, and auto tokens depend on
// resolver results. Looking at the final disk content is the only way to see what will actually deploy.
import { join } from "node:path";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { PATHS } from "./paths.js";

// Tokens that are not substitution targets — heredoc delimiters inside workflow scripts. They are syntax,
// not values, so they are excluded from the unreplaced check. (e.g. cat <<'__SUH_FILE_CONTENT_EOF__')
const SENTINEL_RE = /^__SUH_[A-Z0-9_]*__$/;
const PLACEHOLDER_RE = /__[A-Z][A-Z0-9_]*__/g;

// Commented-out lines — they never run, so they are not checked.
// Templates ship whole "[optional] ..." sample steps commented out; counting them would
// tell users to "register" secrets they never use.
const isCommented = (line) => /^\s*#/.test(line);

// Files to check. If the caller does not specify, scan every installed workflow
// (looking at the final disk state fits the purpose better than assembling the copy result list).
function listWorkflowFiles(workflowsDir, filenames) {
  if (filenames && filenames.length) return filenames;
  if (!existsSync(workflowsDir)) return [];
  try {
    return readdirSync(workflowsDir, { withFileTypes: true })
      .filter((e) => e.isFile() && /\.ya?ml$/.test(e.name))
      .map((e) => e.name)
      .sort();
  } catch {
    return [];
  }
}

function readLines(workflowsDir, filename) {
  const p = join(workflowsDir, filename);
  if (!existsSync(p)) return null;
  try {
    return readFileSync(p, "utf8").split(/\r?\n/);
  } catch {
    return null;
  }
}

// Unreplaced placeholder scan.
// When an auto token computation fails (e.g. application.yaml not found, empty path), the line is left
// untouched, so a workflow still holding __APPLICATION_YML_DIR__ ends as "install succeeded".
// The problem only shows at deploy time, when a directory with that name gets created.
//
// Returns [{ filename, line, token, text }] — includes line numbers so people can fix it right away.
export function scanUnsubstituted(workflowsDir, filenames = []) {
  const found = [];
  for (const filename of listWorkflowFiles(workflowsDir, filenames)) {
    const lines = readLines(workflowsDir, filename);
    if (!lines) continue;
    lines.forEach((text, i) => {
      if (isCommented(text)) return;
      for (const token of text.match(PLACEHOLDER_RE) || []) {
        if (SENTINEL_RE.test(token)) continue;
        found.push({ filename, line: i + 1, token, text: text.trim() });
      }
    });
  }
  return found;
}

// GITHUB_TOKEN is injected by Actions automatically, so users do not register it.
const AUTO_SECRETS = new Set(["GITHUB_TOKEN"]);

// Secrets the workflow runs without — the fallback is documented. Mixing them with required ones under "needed to work"
// would make the notice itself untrustworthy, so they are kept separate.
//   MODEL_API_KEY      → if registered, external AI summary; otherwise Copilot → commit analysis (ladder)
//   _GITHUB_PAT_TOKEN  → if missing, merge with GITHUB_TOKEN and wake follow-up workflows directly
//   APPLE_EXTENSION_PROVISIONING_PROFILE_BASE64 → only for iOS apps with an extension target; skipped when empty
export const OPTIONAL_SECRETS = new Set(["MODEL_API_KEY", "_GITHUB_PAT_TOKEN", "APPLE_EXTENSION_PROVISIONING_PROFILE_BASE64"]);

const SECRET_RE = /secrets\.([A-Z_][A-Z0-9_]*)/g;

// One secret of each group is enough (the server login is a password or a key, chosen by SSH_AUTH_METHOD)
const ONE_OF_SECRET_GROUPS = [["SERVER_PASSWORD", "SSH_KEY"]];
// Optional only where the workflow writes the file when the secret has a value. Spring and Python write it
// even when empty and would replace a file in the repository, so there it stays required
const OPTIONAL_SERVER_FILES = ["ENV_FILE"];
const SERVER_WORKFLOW_RE = /^PROJECT-RUST-/;

/** Required secrets (name > files) split for the finish screen: required, one-of groups, optional */
export function groupSecrets(secrets) {
  const names = [...secrets.keys()];
  // grouped only when exactly the same files use every name: a workflow that takes just one of them needs that one
  const filesOf = (name) => (secrets.get(name) ?? []).join(",");
  const oneOf = ONE_OF_SECRET_GROUPS.filter((group) => group.every((name) => secrets.has(name) && filesOf(name) === filesOf(group[0])));
  const optional = OPTIONAL_SERVER_FILES.filter((name) => secrets.get(name)?.every((file) => SERVER_WORKFLOW_RE.test(file)));
  // a password some workflow cannot do without leaves the key needed only by SSH_AUTH_METHOD=key
  if (secrets.has("SERVER_PASSWORD") && secrets.has("SSH_KEY") && !oneOf.length) optional.push("SSH_KEY");
  const grouped = new Set([...oneOf.flat(), ...optional]);
  return { required: names.filter((name) => !grouped.has(name)), oneOf, optional };
}

// GitHub secrets required by the installed workflows.
// Because the finish screen said nothing, values the deploy workflows actually need, like
// SERVER_HOST and SSH_KEY, never surfaced. Right after install the deploy cannot run,
// and there was no way to know it.
//
// Returns Map<secretName, string[] file names using that secret> (sorted by name)
export function collectRequiredSecrets(workflowsDir, filenames = []) {
  const out = new Map();
  for (const filename of listWorkflowFiles(workflowsDir, filenames)) {
    const lines = readLines(workflowsDir, filename);
    if (!lines) continue;
    for (const line of lines) {
      if (isCommented(line)) continue;
      for (const m of line.matchAll(SECRET_RE)) {
        const name = m[1];
        if (AUTO_SECRETS.has(name) || OPTIONAL_SECRETS.has(name)) continue;
        if (!out.has(name)) out.set(name, []);
        const users = out.get(name);
        if (!users.includes(filename)) users.push(filename);
      }
    }
  }
  return new Map([...out.entries()].sort(([a], [b]) => a.localeCompare(b)));
}

// Optional keys that polish release notes with AI: workflows name them, but nothing requires them
export const AI_KEY_NAMES = ["GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY", "MODEL_API_KEY"];

// Entry point run once right after install. Finds the workflow folder under targetRoot.
// Returns { unresolved: [...], secrets: Map, ok: boolean }
export function verifyInstall(targetRoot = ".", filenames = []) {
  const workflowsDir = join(targetRoot, PATHS.workflowsDir);
  const unresolved = scanUnsubstituted(workflowsDir, filenames);
  const secrets = collectRequiredSecrets(workflowsDir, filenames);
  return { unresolved, secrets, ok: unresolved.length === 0 };
}
