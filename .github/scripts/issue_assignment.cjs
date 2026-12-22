// Issue claiming: /assign · /unassign · free-form claim hint, per-person limits, daily reminder and release of old claims
// Called by PROJECT-COMMON-ISSUE-ASSIGNMENT.yaml (and this repository's template copy) via actions/github-script

const fs = require("node:fs");
const path = require("node:path");

// Labels whose issues are open for outside contributors
const CLAIMABLE_LABELS = ["good first issue", "help wanted"];
// Defaults of the optional metadata.template.options.issue_assignment_* keys in version.yml
const DEFAULT_OPTIONS = {
  claimDays: 7, // days a claim may sit without an open pull request
  reminderDays: 5, // day of the reminder comment (0 = no reminder)
  newcomerLimit: 1, // open claims without a linked pull request, for someone with no merged pull request here (0 = no limit)
  contributorLimit: 2, // the same after their first merged pull request (0 = no limit)
  pinLabel: "pinned", // issues with this label are never reminded or released
  blockingLabels: ["needs triage", "status: on hold", "status: feedback"], // issues with one of these cannot be claimed
};
const CLAIM_EXPIRY_DAYS = DEFAULT_OPTIONS.claimDays;
const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
// Korean names of the status labels (label_style: ko), added next to the English blocking labels; Korean because they are compared with the issue's label names
const KOREAN_STATUS_LABELS = { "status: on hold": "보류", "status: feedback": "피드백" };
// Comment authors exempt from the per-person limit (owner, collaborators, organization members)
const EXEMPT_ASSOCIATIONS = ["OWNER", "MEMBER", "COLLABORATOR"];
// Releases of the same person on the same issue after which /assign no longer assigns them there
const MAX_RELEASES_PER_ISSUE = 2;
// Commands (one per comment, first line): "/assign" takes the issue, "/unassign" gives it back
const ASSIGN_COMMAND = /^\s*\/assign\s*$/im;
const UNASSIGN_COMMAND = /^\s*\/unassign\s*$/im;
// Free-form claims ("I'm on it", "can I take this") get a hint to use /assign, nothing else
const CLAIM_PHRASE =
  /\b(i'?m|i am) on it\b|\bi('d| would) (like|love) to (work on|take|tackle|pick up)\b|\b(can|could|may) i (work on|take|tackle|pick up|have)\b|\bi('ll| will) (work on|take|tackle|pick up)\b|\bassign (this|it) to me\b|\bplease assign me\b/i;
// Marker so the bot can find its own comments
const BOT_MARKER = "<!-- projectops:issue-assignment -->";
// Hidden per-person markers on reminder and release comments, read back from the timeline instead of an external store
const reminderMarker = (login) => `<!-- projectops:issue-assignment:reminder @${login.toLowerCase()} -->`;
const releaseMarker = (login) => `<!-- projectops:issue-assignment:released @${login.toLowerCase()} -->`;
// version.yml keys that name the branch pull requests go to (current name first, then the older name)
const DEVELOPMENT_BRANCH_KEYS = ["development_branch", "deploy_branch"];

const labelNames = (issue) => (issue.labels || []).map((label) => (label.name || label).toLowerCase());

function hasClaimableLabel(issue) {
  return labelNames(issue).some((name) => CLAIMABLE_LABELS.includes(name));
}

// Blocking labels the issue carries (empty = claimable)
function blockingLabelsOn(issue, options) {
  return labelNames(issue).filter((name) => options.blockingLabels.includes(name));
}

const isPinned = (issue, options) => Boolean(options.pinLabel) && labelNames(issue).includes(options.pinLabel);

// version.yml text > claiming options (every key optional; a missing or invalid value keeps the default)
function readAssignmentOptions(versionYmlText) {
  const text = versionYmlText || "";
  const value = (key) => {
    const match = text.match(new RegExp(`^\\s+issue_assignment_${key}:[ \\t]*(.*)$`, "m"));
    return match ? match[1].replace(/(^|\s+)#.*$/, "").trim() : null;
  };
  const unquote = (item) => item.trim().replace(/^["']|["']$/g, "").trim();
  const count = (key, fallback, min) => {
    const raw = unquote(value(key) || "");
    return /^\d+$/.test(raw) && Number(raw) >= min ? Number(raw) : fallback;
  };
  const options = {
    claimDays: count("claim_days", DEFAULT_OPTIONS.claimDays, 1),
    reminderDays: count("reminder_days", DEFAULT_OPTIONS.reminderDays, 0),
    newcomerLimit: count("newcomer_limit", DEFAULT_OPTIONS.newcomerLimit, 0),
    contributorLimit: count("contributor_limit", DEFAULT_OPTIONS.contributorLimit, 0),
    pinLabel: value("pin_label") !== null ? unquote(value("pin_label")).toLowerCase() : DEFAULT_OPTIONS.pinLabel,
    blockingLabels: [...DEFAULT_OPTIONS.blockingLabels],
  };
  const blocking = value("blocking_labels");
  if (blocking !== null) {
    options.blockingLabels = blocking.replace(/^\[|\]$/g, "").split(",").map((item) => unquote(item).toLowerCase()).filter(Boolean);
  }
  if (/^\s+label_style:\s*["']?ko["']?/m.test(text)) {
    for (const name of [...options.blockingLabels]) {
      if (KOREAN_STATUS_LABELS[name] && !options.blockingLabels.includes(KOREAN_STATUS_LABELS[name])) {
        options.blockingLabels.push(KOREAN_STATUS_LABELS[name]);
      }
    }
  }
  return options;
}

function loadAssignmentOptions(workspace = process.env.GITHUB_WORKSPACE || ".") {
  try {
    return readAssignmentOptions(fs.readFileSync(path.join(workspace, "version.yml"), "utf8"));
  } catch {
    return readAssignmentOptions("");
  }
}

// Time > "2026-12-29 14:03 UTC"
const utcText = (time) => `${new Date(time).toISOString().slice(0, 16).replace("T", " ")} UTC`;

// Comment > "assign" · "unassign" · "hint" (free-form claim) · null
function classifyComment(body) {
  const text = body || "";
  if (UNASSIGN_COMMAND.test(text)) return "unassign";
  if (ASSIGN_COMMAND.test(text)) return "assign";
  return CLAIM_PHRASE.test(text) ? "hint" : null;
}

// Owner and bots never get an issue through this workflow (the owner assigns themselves by hand)
function isAssignableUser(user, ownerLogin) {
  if (!user || user.type === "Bot" || user.login.endsWith("[bot]")) return false;
  return user.login.toLowerCase() !== ownerLogin.toLowerCase();
}

// version.yml text > the development branch it names, or null (no such key)
function readDevelopmentBranch(versionYmlText) {
  for (const key of DEVELOPMENT_BRANCH_KEYS) {
    const match = (versionYmlText || "").match(new RegExp(`^\\s*${key}:\\s*["']?([^"'\\s#]+)`, "m"));
    if (match) return match[1];
  }
  return null;
}

// Branch the welcome comment names for pull requests: version.yml's development branch (develop when the key is
// missing, the same fallback the other projectops scripts use) when it exists on the remote, otherwise the
// repository's default branch. Read at run time because the workflow also runs in repositories that keep no
// development branch, or no version.yml at all.
async function resolvePullRequestBase({ github, context, workspace = process.env.GITHUB_WORKSPACE || "." }) {
  const defaultBranch = (context.payload.repository && context.payload.repository.default_branch) || "main";
  let configured = null;
  try {
    configured = readDevelopmentBranch(fs.readFileSync(path.join(workspace, "version.yml"), "utf8")) || "develop";
  } catch {
    return defaultBranch;
  }
  if (configured === defaultBranch) return defaultBranch;
  try {
    await github.rest.repos.getBranch({ ...context.repo, branch: configured });
    return configured;
  } catch {
    return defaultBranch;
  }
}

// Links built from the repository the workflow runs in
function repositoryLinks(repository) {
  const base = `https://github.com/${repository.owner}/${repository.repo}`;
  const freeIssues = (label) => `${base}/issues?q=${encodeURIComponent(`is:issue is:open label:"${label}" no:assignee`)}`;
  return { contribute: `${base}/contribute`, freeIssues };
}

async function comment(github, repository, issueNumber, text) {
  await github.rest.issues.createComment({ ...repository, issue_number: issueNumber, body: `${BOT_MARKER}\n${text}` });
}

function welcomeText(login, issueNumber, baseBranch, links, releaseAt) {
  return [
    `Thanks @${login}, this issue is now assigned to you. 🙌`,
    "",
    `- Open your pull request against \`${baseBranch}\` and write \`Fixes #${issueNumber}\` in its description. A draft pull request counts.`,
    `- If no open pull request is linked to this issue by **${utcText(releaseAt)}**, the assignment is released so someone else can pick it up. You can claim it again while it is free.`,
    "- Changed your mind? Comment `/unassign` and the issue is free again.",
    `- Questions are welcome right here. The [contributing page](${links.contribute}) has the setup and checks.`,
  ].join("\n");
}

function takenText(login, assignees, links) {
  const owners = assignees.map((name) => `@${name}`).join(", ");
  return [
    `Thanks for your interest, @${login}! This issue is already assigned to ${owners}.`,
    `Free issues to claim instead: [\`good first issue\`](${links.freeIssues("good first issue")}) · [\`help wanted\`](${links.freeIssues("help wanted")}).`,
  ].join("\n");
}

function notReadyText(login, labels) {
  const names = labels.map((name) => `\`${name}\``).join(", ");
  return `Thanks @${login}! This issue is labeled ${names}, so it is not ready to be claimed yet. Please wait until a maintainer removes the label.`;
}

function overLimitText(login, claims, limit) {
  const list = claims.map((issue) => `- #${issue.number} ${issue.title}`);
  return [
    `Thanks @${login}! You already hold ${claims.length} claimed issue${claims.length === 1 ? "" : "s"} with no linked pull request, and the limit is ${limit}:`,
    "",
    ...list,
    "",
    "Please open a pull request for one of them (a draft is fine) or comment `/unassign` on one you are no longer working on, then claim this one again.",
  ].join("\n");
}

function repeatReleaseText(login, releases) {
  return `@${login}, this issue was released from you ${releases} times, so the bot no longer assigns it to you. A maintainer can still assign it by hand if you ask here.`;
}

function reminderText(login, issueNumber, releaseAt) {
  return [
    reminderMarker(login),
    `@${login}, a reminder: this claim is released after **${utcText(releaseAt)}** unless a pull request (a draft is fine) with \`Fixes #${issueNumber}\` is linked to this issue.`,
    "If you are no longer working on it, comment `/unassign` so someone else can pick it up.",
  ].join("\n");
}

function hintText(login) {
  return `Thanks @${login}! To take this issue, comment \`/assign\` on its own line and the bot will assign it to you.`;
}

function unassignedText(login) {
  return `@${login} has released this issue, so it is free to claim with \`/assign\`. Thanks!`;
}

function releasedText(login, issueNumber, claimDays = CLAIM_EXPIRY_DAYS) {
  return [
    releaseMarker(login),
    `@${login}, this issue was assigned to you ${claimDays}+ days ago with no open pull request linked to it, so I've released the assignment and it is free to claim again.`,
    `If you are still working on it, comment \`/assign\` to take it back, or open the pull request with \`Fixes #${issueNumber}\`. Thanks for your interest!`,
  ].join("\n");
}

// When this person was last assigned (timeline 'assigned' events)
function lastAssignedAt(timeline, login) {
  const times = timeline
    .filter((event) => event.event === "assigned" && event.assignee && event.assignee.login.toLowerCase() === login.toLowerCase())
    .map((event) => Date.parse(event.created_at));
  return times.length ? Math.max(...times) : null;
}

// Is an open pull request linked to this issue? (Fixes #N or a link > 'cross-referenced' event)
function hasOpenLinkedPullRequest(timeline) {
  return timeline.some((event) => event.event === "cross-referenced" && event.source && event.source.issue
    && event.source.issue.pull_request && event.source.issue.state === "open");
}

// The bot's own comments on the timeline that carry a marker (a marker pasted by a person does not count)
function botCommentsWith(timeline, marker) {
  return timeline.filter((event) => event.event === "commented" && (event.body || "").includes(marker)
    && ((event.user && event.user.type === "Bot") || (event.actor && event.actor.type === "Bot")));
}

const releaseCount = (timeline, login) => botCommentsWith(timeline, releaseMarker(login)).length;

const wasRemindedSince = (timeline, login, since) =>
  botCommentsWith(timeline, reminderMarker(login)).some((event) => Date.parse(event.created_at) >= since);

// Open claimable issues assigned to this person, other than this one, with no open linked pull request
async function openClaimsWithoutPullRequest({ github, repository, login, issueNumber }) {
  const assigned = await github.paginate(github.rest.issues.listForRepo, { ...repository, state: "open", assignee: login, per_page: 100 });
  const claims = [];
  for (const issue of assigned) {
    if (issue.pull_request || issue.number === issueNumber || !hasClaimableLabel(issue)) continue;
    const timeline = await github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: issue.number, per_page: 100 });
    if (!hasOpenLinkedPullRequest(timeline)) claims.push(issue);
  }
  return claims;
}

// Has this person had a pull request merged in this repository? (search; the comment's association if search fails)
async function hasMergedPullRequest({ github, repository, login, association }) {
  try {
    const { data } = await github.rest.search.issuesAndPullRequests({
      q: `repo:${repository.owner}/${repository.repo} is:pr is:merged author:${login}`, per_page: 1,
    });
    return data.total_count > 0;
  } catch {
    return association === "CONTRIBUTOR";
  }
}

/**
 * One comment: /unassign > release own claim · taken > say who has it · blocking label > not ready ·
 * free-form claim > /assign hint · released twice > refuse · over the limit > list claims · /assign > assign + welcome
 */
async function handleClaimComment({ github, context, core, workspace, now = Date.now() }) {
  const { issue, comment: claim } = context.payload;
  const repository = context.repo;
  const links = repositoryLinks(repository);
  const options = loadAssignmentOptions(workspace);
  // Target check (issue, open, label, claim wording, assignable person)
  if (issue.pull_request || issue.state !== "open" || !hasClaimableLabel(issue)) return core.info("skip: not a claimable issue");
  const kind = classifyComment(claim.body);
  if (!kind) return core.info("skip: not a claim comment");
  if (!isAssignableUser(claim.user, repository.owner)) return core.info(`skip: ${claim.user.login} is the owner or a bot`);
  const login = claim.user.login;
  const assignees = (issue.assignees || []).map((user) => user.login);
  const isMine = assignees.some((name) => name.toLowerCase() === login.toLowerCase());
  if (kind === "unassign") {
    if (!isMine) return core.info("skip: /unassign from someone not assigned");
    await github.rest.issues.removeAssignees({ ...repository, issue_number: issue.number, assignees: [login] });
    await comment(github, repository, issue.number, unassignedText(login));
    return core.info(`unassigned: #${issue.number} < ${login}`);
  }
  if (isMine) return core.info("skip: already assigned to the commenter");
  if (assignees.length > 0) {
    await comment(github, repository, issue.number, takenText(login, assignees, links));
    return core.info(`taken: #${issue.number} belongs to ${assignees.join(", ")}`);
  }
  const blocking = blockingLabelsOn(issue, options);
  if (blocking.length) {
    await comment(github, repository, issue.number, notReadyText(login, blocking));
    return core.info(`not ready: #${issue.number} has ${blocking.join(", ")}`);
  }
  if (kind === "hint") {
    await comment(github, repository, issue.number, hintText(login));
    return core.info(`hint: #${issue.number} > ${login}`);
  }
  const timeline = await github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: issue.number, per_page: 100 });
  const releases = releaseCount(timeline, login);
  if (releases >= MAX_RELEASES_PER_ISSUE) {
    await comment(github, repository, issue.number, repeatReleaseText(login, releases));
    return core.info(`refused: #${issue.number} released from ${login} ${releases} times`);
  }
  // Per-person limit: only claims with no linked pull request count; owner, collaborators and members are exempt
  if (!EXEMPT_ASSOCIATIONS.includes(claim.author_association)) {
    const isContributor = await hasMergedPullRequest({ github, repository, login, association: claim.author_association });
    const limit = isContributor ? options.contributorLimit : options.newcomerLimit;
    if (limit > 0) {
      const claims = await openClaimsWithoutPullRequest({ github, repository, login, issueNumber: issue.number });
      if (claims.length >= limit) {
        await comment(github, repository, issue.number, overLimitText(login, claims, limit));
        return core.info(`over limit: ${login} holds ${claims.map((item) => `#${item.number}`).join(", ")} (limit ${limit})`);
      }
    }
  }
  // Assign (GitHub accepts only people who commented — confirm from the response)
  const { data } = await github.rest.issues.addAssignees({ ...repository, issue_number: issue.number, assignees: [login] });
  const isAssigned = (data.assignees || []).some((user) => user.login.toLowerCase() === login.toLowerCase());
  if (!isAssigned) return core.warning(`GitHub did not assign ${login} to #${issue.number}`);
  const baseBranch = await resolvePullRequestBase({ github, context, workspace });
  const releaseAt = now + options.claimDays * MILLISECONDS_PER_DAY;
  await comment(github, repository, issue.number, welcomeText(login, issue.number, baseBranch, links, releaseAt));
  core.info(`assigned: #${issue.number} > ${login}`);
}

/**
 * Daily pass: labeled issues (not pinned) > assigned time per assignee, no open linked PR >
 * reminder day: one reminder comment · claim days: unassign + comment
 */
async function releaseStaleClaims({ github, context, core, isDryRun = false, now = Date.now(), workspace }) {
  const repository = context.repo;
  const options = loadAssignmentOptions(workspace);
  const released = [];
  const reminded = [];
  const seen = new Set();
  for (const label of CLAIMABLE_LABELS) {
    const issues = await github.paginate(github.rest.issues.listForRepo, { ...repository, state: "open", labels: label, per_page: 100 });
    for (const issue of issues) {
      if (issue.pull_request || !(issue.assignees || []).length || seen.has(issue.number)) continue;
      seen.add(issue.number);
      if (isPinned(issue, options)) continue;
      const timeline = await github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: issue.number, per_page: 100 });
      if (hasOpenLinkedPullRequest(timeline)) continue;
      for (const user of issue.assignees) {
        // Never touch issues the owner took
        if (!isAssignableUser(user, repository.owner)) continue;
        const assignedAt = lastAssignedAt(timeline, user.login);
        if (assignedAt === null) continue;
        const key = `#${issue.number}:${user.login}`;
        const releaseAt = assignedAt + options.claimDays * MILLISECONDS_PER_DAY;
        if (now >= releaseAt) {
          released.push(key);
          if (isDryRun) continue;
          await github.rest.issues.removeAssignees({ ...repository, issue_number: issue.number, assignees: [user.login] });
          await comment(github, repository, issue.number, releasedText(user.login, issue.number, options.claimDays));
        } else if (options.reminderDays > 0 && now >= assignedAt + options.reminderDays * MILLISECONDS_PER_DAY
          && !wasRemindedSince(timeline, user.login, assignedAt)) {
          reminded.push(key);
          if (isDryRun) continue;
          await comment(github, repository, issue.number, reminderText(user.login, issue.number, releaseAt));
        }
      }
    }
  }
  core.info(`${isDryRun ? "would remind" : "reminded"} ${reminded.length}: ${reminded.join(", ") || "none"}`);
  core.info(`${isDryRun ? "would release" : "released"} ${released.length}: ${released.join(", ") || "none"}`);
  return released;
}

module.exports = {
  handleClaimComment, releaseStaleClaims, classifyComment, hasClaimableLabel, readDevelopmentBranch, resolvePullRequestBase,
  repositoryLinks, readAssignmentOptions, CLAIM_EXPIRY_DAYS, DEFAULT_OPTIONS,
};
