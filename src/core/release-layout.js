// Release layout: which branch deploys, and whether a development branch sits in front of it.
//
// Layout A (the default for new installs): work lands on the repository default branch, a PR from the default
//   branch into the deploy branch (default name `deploy`) is the release. No development branch.
// Layout B: the default branch itself deploys; work collects on a development branch (default `develop`) and a
//   development > default PR releases.
// Three tiers (develop > main > deploy) stay readable for installs that stored them; the new flags do not offer them.
//
// Internally the workflow substitution keeps its two fields (branch-sub.js):
//   deployBranch        = development branch (layout A writes the default branch here, so older CLIs and skills
//                         that read development_branch keep seeing layout A)
//   deployTriggerBranch = deploy branch when it is not the default branch ("" = the default branch deploys)

import { t } from "../i18n/index.js";

export const DEFAULT_RELEASE_BRANCH = "deploy";
export const DEFAULT_DEVELOPMENT_BRANCH = "develop";

export const LAYOUT_A = "default-to-deploy";
export const LAYOUT_B = "development-to-default";
export const LAYOUT_THREE_TIER = "three-tier";

// Layout of resolved internal values
export function layoutOf({ defaultBranch = "main", deployBranch = "", deployTriggerBranch = "" } = {}) {
  const db = defaultBranch || "main";
  if (deployTriggerBranch && deployTriggerBranch !== db) {
    return (deployBranch || DEFAULT_DEVELOPMENT_BRANCH) === db ? LAYOUT_A : LAYOUT_THREE_TIER;
  }
  return LAYOUT_B;
}

// The branch names a layout runs on: work branch, deploy branch, release PR head
export function layoutBranches({ defaultBranch = "main", deployBranch = "", deployTriggerBranch = "" } = {}) {
  const db = defaultBranch || "main";
  const layout = layoutOf({ defaultBranch: db, deployBranch, deployTriggerBranch });
  const development = deployBranch || DEFAULT_DEVELOPMENT_BRANCH;
  if (layout === LAYOUT_A) return { layout, work: db, release: deployTriggerBranch, head: db, base: deployTriggerBranch };
  if (layout === LAYOUT_THREE_TIER) return { layout, work: development, release: db, head: development, base: db, deploy: deployTriggerBranch };
  return { layout, work: development, release: db, head: development, base: db };
}

// New flag name wins over the old one; returns the value and the warning key when both disagree
function pickFlag(newValue, oldValue) {
  if (newValue && oldValue && newValue !== oldValue) return { value: newValue, conflict: true };
  return { value: newValue || oldValue || "", conflict: false };
}

/**
 * Decide the layout: flag > stored version.yml value > default (layout A for new installs only).
 * flags: { releaseBranch, developmentBranch, deployTriggerBranch (old name), deployBranch (old name) }
 * stored: parseTemplateOptions result ({ releaseBranch, deployTriggerBranch, deployBranch })
 * Returns { deployBranch, deployTriggerBranch, releaseBranch (value to record, "" = no key), layout, source, notes, error }
 *   notes: message keys to show (release.flagConflict, release.defaultIsDeploy)
 *   error: message key when the flags cannot be combined (the run stops)
 */
export function resolveReleaseLayout({ flags = {}, stored = {}, isExisting = false, defaultBranch = "main" } = {}) {
  const db = defaultBranch || "main";
  const notes = [];
  const release = pickFlag(flags.releaseBranch, flags.deployTriggerBranch);
  const development = pickFlag(flags.developmentBranch, flags.deployBranch);
  if (release.conflict) notes.push("release.flagConflictRelease");
  if (development.conflict) notes.push("release.flagConflictDevelopment");
  const isNewDevelopmentFlag = !!flags.developmentBranch;
  const storedRelease = stored.releaseBranch || stored.deployTriggerBranch || "";
  const storedDevelopment = stored.deployBranch || "";
  const done = (values, source) => {
    const out = { ...values, source, notes, error: null, requested: null };
    out.layout = layoutOf({ defaultBranch: db, ...out });
    return out;
  };
  // requested: the branches the flags asked for, so the error message can name them
  const fail = (error) => ({
    deployBranch: "", deployTriggerBranch: "", releaseBranch: "", layout: null, source: "flag", notes, error,
    requested: { release: release.value, development: development.value },
  });

  // Development branch for layout B: the flag, else the stored one; a stored value equal to the default branch
  // belonged to layout A and is replaced, or a workflows-mode update would keep it in version.yml
  const layoutBDevelopment = () => {
    if (development.value) return development.value;
    if (storedDevelopment && storedDevelopment !== db) return storedDevelopment;
    return storedDevelopment === db ? DEFAULT_DEVELOPMENT_BRANCH : "";
  };

  if (release.value) {
    if (release.value === db) {
      if (development.value === db) return fail("release.developmentIsRelease");
      return done({ deployBranch: layoutBDevelopment(), deployTriggerBranch: "", releaseBranch: db }, "flag");
    }
    if (development.value && development.value !== db) {
      if (isNewDevelopmentFlag) return fail("release.developmentInLayoutA");
      // Old flags only: develop > main > deploy, as they always produced
      return done({ deployBranch: development.value, deployTriggerBranch: release.value, releaseBranch: release.value }, "flag");
    }
    return done({ deployBranch: db, deployTriggerBranch: release.value, releaseBranch: release.value }, "flag");
  }

  if (development.value) {
    if (development.value !== db) {
      const keepTrigger = storedRelease && storedRelease !== db ? storedRelease : "";
      const record = stored.releaseBranch || keepTrigger || (isExisting ? "" : db);
      return done({ deployBranch: development.value, deployTriggerBranch: keepTrigger, releaseBranch: record }, "flag");
    }
    const target = storedRelease && storedRelease !== db ? storedRelease : DEFAULT_RELEASE_BRANCH;
    if (target === db) return fail("release.developmentIsRelease");
    return done({ deployBranch: db, deployTriggerBranch: target, releaseBranch: target }, "flag");
  }

  if (storedRelease || storedDevelopment) {
    const trigger = storedRelease && storedRelease !== db ? storedRelease : "";
    return done({ deployBranch: storedDevelopment, deployTriggerBranch: trigger, releaseBranch: storedRelease }, "stored");
  }
  // An existing install with no branch keys was set up as development > default: never flip it on update
  if (isExisting) return done({ deployBranch: "", deployTriggerBranch: "", releaseBranch: "" }, "existing");
  if (db === DEFAULT_RELEASE_BRANCH) {
    notes.push("release.defaultIsDeploy");
    return done({ deployBranch: "", deployTriggerBranch: "", releaseBranch: db }, "default");
  }
  return done({ deployBranch: db, deployTriggerBranch: DEFAULT_RELEASE_BRANCH, releaseBranch: DEFAULT_RELEASE_BRANCH }, "default");
}

// One line naming the work branch, the release PR and where the version goes up, with real branch names
export function releaseLayoutLine(layout) {
  const key = layout.deploy ? "release.lineThreeTier" : "release.line";
  return t(key, { work: layout.work, head: layout.head, base: layout.base, deploy: layout.deploy || "" });
}
