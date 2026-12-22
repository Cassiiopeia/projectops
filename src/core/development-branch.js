// Non-interactive development (release source) branch creation — only when --create-development-branch is given.
// Reuses the interactive ensureDeployBranch as "yes to every question": one code path for existence check, creation and push.
// Never throws on failure — leaves a manual command instead of failing the whole integration.
import { ensureDeployBranch } from "./options-ask.js";
import { branchStatus, createBranchFromRemote, hasOriginRemote, pushBranch, remoteBranchHasFile } from "./git-branch.js";

// ensureDeployBranch state > 3 results (created · skipped · failed)
const STATUS_BY_STATE = {
  "exists-local": "skipped",
  "exists-remote": "skipped",
  "pushed": "created",
  "push-failed": "failed",
  "create-failed": "failed",
  "not-a-repo": "failed",
  "not-checked": "failed",
};

// Manual command per failure reason (push failure: the local branch already exists, so push only)
function manualCommandFor(state, branch, base) {
  if (state === "push-failed") return `git push -u origin ${branch}`;
  if (state === "create-failed" && base) return `git branch ${branch} ${base} && git push -u origin ${branch}`;
  return `git checkout -b ${branch} && git push -u origin ${branch}`;
}

/**
 * Check the development branch > create it from the default branch if missing > push to origin
 * Returns { status, reason, branch, base, pushed, manualCommand (on failure only) }
 */
export async function createDevelopmentBranchUnattended({ targetRoot = ".", branch = "develop", defaultBranch = "", say = () => {} }) {
  const answerYes = { confirm: async () => true };
  // Unattended run: fail instead of asking for credentials, sending it to the failed path (manual command)
  const outcome = await ensureDeployBranch({ targetRoot, deployBranch: branch, defaultBranch, io: answerYes, say, isNonInteractive: true });
  const status = STATUS_BY_STATE[outcome.state] ?? "failed";
  return {
    status,
    reason: outcome.state,
    branch,
    base: defaultBranch,
    pushed: outcome.pushed === true,
    manualCommand: status === "failed" ? manualCommandFor(outcome.state, branch, defaultBranch) : null,
  };
}

/**
 * Step wrapper: check the flag > try to create > write the run trace
 * Without the flag, creates nothing and records only why. Returns result | null (no flag)
 */
export async function runDevelopmentBranchStep({ isRequested = false, targetRoot, branch, defaultBranch, trace = null, say = () => {} }) {
  const name = branch || "develop";
  if (!isRequested) {
    trace?.event("dev-branch", "not-requested", name, { flag: "--create-development-branch", note: "left as a manual step" });
    return null;
  }
  const result = await createDevelopmentBranchUnattended({ targetRoot, branch: name, defaultBranch, say });
  // action is the result — failed shows as ERROR in the log (run-trace levelOf)
  trace?.event("dev-branch", result.status, name, {
    base: defaultBranch || null, reason: result.reason, pushed: result.pushed, manualCommand: result.manualCommand,
  });
  return result;
}

// The workflow a release PR into the deploy branch runs. pull_request_target reads it from the deploy branch,
// so the deploy branch is created only once the default branch on origin carries it.
export const RELEASE_WORKFLOW_PATH = ".github/workflows/PROJECT-COMMON-RELEASE-CHANGELOG.yaml";

/**
 * What createReleaseBranch would do now, without changing anything.
 * Returns { status: create|skipped|waits|failed, reason, command?, isLocal? }
 */
export function planReleaseBranch({ targetRoot = ".", branch, defaultBranch, isNonInteractive = true }) {
  const st = branchStatus(targetRoot, branch, { isNonInteractive });
  if (!st.isRepo) return { status: "failed", reason: "not-a-repo" };
  // Without an origin remote a fetch/push command cannot work: the hint adds the remote first
  if (!hasOriginRemote(targetRoot)) {
    const command = `git remote add origin <repository URL>; git push -u origin ${defaultBranch}; git fetch origin ${defaultBranch}; git push origin origin/${defaultBranch}:refs/heads/${branch}`;
    return { status: "failed", reason: "no-origin", command };
  }
  if (st.remote === true) return { status: "skipped", reason: "exists-remote" };
  if (st.remote === null) return { status: "failed", reason: "remote-unreachable" };
  const hasWorkflow = remoteBranchHasFile(targetRoot, defaultBranch, RELEASE_WORKFLOW_PATH, { isNonInteractive });
  if (hasWorkflow === null) return { status: "failed", reason: "remote-unreachable" };
  if (!hasWorkflow) return { status: "waits", reason: "workflows-not-on-default-branch" };
  return { status: "create", reason: "ready", isLocal: st.local };
}

/**
 * Deploy branch of layout A (default branch > deploy branch): create it from origin/<default> and push it.
 * isRequested false (--no-create-branch, or a layout kept from an existing install) creates nothing.
 * Returns { status: created|skipped|waits|failed|not-requested, branch, base, reason, manualCommand }
 */
export function createReleaseBranch({ targetRoot = ".", branch, defaultBranch, isRequested = true, isNonInteractive = true, trace = null }) {
  const manualCommand = `git fetch origin ${defaultBranch}; git push origin origin/${defaultBranch}:refs/heads/${branch}`;
  const finish = (status, reason, command = manualCommand) => {
    const result = { status, branch, base: defaultBranch, reason, manualCommand: status === "created" || status === "skipped" ? null : command };
    trace?.event("release-branch", status, branch, { base: defaultBranch, reason, manualCommand: result.manualCommand });
    return result;
  };
  if (!isRequested) return finish("not-requested", "not-requested");
  const plan = planReleaseBranch({ targetRoot, branch, defaultBranch, isNonInteractive });
  if (plan.status !== "create") return finish(plan.status, plan.reason, plan.command ?? manualCommand);
  if (!plan.isLocal && !createBranchFromRemote(targetRoot, branch, defaultBranch)) return finish("failed", "create-failed");
  if (!pushBranch(targetRoot, branch, { isNonInteractive })) return finish("failed", "push-failed");
  return finish("created", "pushed");
}
