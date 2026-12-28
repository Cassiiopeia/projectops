// Wizard global state made explicit as one object (replaces the bash global variables)
// The next type was merged into react in v4.1.0 (breaking)
// Project types come from the registry (src/core/project-types.json)
export { VALID_TYPES } from "./core/project-types.js";

export const DEFAULT_VERSION = "1.3.14"; // When the template version is unknown (banner fallback — not used for breaking comparison)

export function createContext(overrides = {}) {
  return {
    mode: "interactive",
    force: false,
    types: [],
    version: "",
    branch: "",
    paths: new Map(),        // type -> path
    // Deploy/publish axes (type-independent. null = unset)
    deployTarget: null,      // 'docker-ssh' (default) | 'vercel' | 'none'
    deployStyle: "",         // Server deploy style: simple | nginx | traefik, "" = not chosen
    publishTargets: null,    // subset of ['nexus','npm','github-packages']
    includeSecretBackup: null,
    projectsSync: null,  // Whether to include Projects board sync. null = unset (new false / already-installed repos keep it)
    issueAssignment: null, // Whether to include /assign issue claiming. null = unset (new false / already-installed repos keep it)
    aiPrSummary: null,   // Whether to include the AI change summary workflow
    // changelog provider axis (null = unset)
    changelogProvider: null, // 'commit' (default) | 'coderabbit' | 'openai' | 'gemini' | 'claude' | 'ollama' | 'commit'
    changelogBaseUrl: null,  // Only for ollama
    codeReviewCoderabbit: null,
    deployBranch: "",        // Release PR head branch. Empty = metadata.development_branch not written
    deployTriggerBranch: "", // Branch whose push runs the deploy. Empty = same as the default branch (workflows as is)
    releaseBranch: "",       // metadata.release_branch to record. Empty = no key (existing install kept as installed)
    ciMinutesSaver: false,   // CI minutes saver substitution. false = workflows as is
    intent: null,            // Project nature (app/library/both/none/manual). null = unset (inferred)
    semverAuto: null,        // Automatic semver bump. null = unset → true for new and existing. Only an explicit false turns it off
    closeOnRelease: null,    // Close done issues on release. null = unset (new true / no key in existing repos)
    issueCommentLanguage: null, // Issue helper comment language: repo | auto | en | ko. null = unset (repo)
    language: null,          // Repo text language. null = unset (new en / existing repos ko)
    labelStyle: null,        // Status label style. null = unset (new en / existing repos ko)
    excludedWorkflows: null, // Workflow file names not to install. null = none
    storeLocales: null,      // Store release note languages. null = unset → current behavior kept
    storeLocalesIos: null,   // When only the App Store has a different language set. null = use the shared store_locales
    storeLocalesPlay: null,  // When only Play has a different language set
    appRelease: null,        // Whether the repo deploys through app review. null = unset (no key written)
    templateVersion: "",
    tempDir: "",
    deployValues: new Map(), // "type.KEY" -> value
    counters: {},
    ...overrides,
  };
}
