// Issue claiming: /assign · /unassign · free-form claim hint, per-person limits, daily reminder and release of old claims,
// stale handling of claimed pull requests waiting on their author, and pull requests from people who did not claim
// Called by PROJECT-COMMON-ISSUE-ASSIGNMENT.yaml (and this repository's template copy) via actions/github-script

const fs = require("node:fs");
const path = require("node:path");

// Labels whose issues are open for outside contributors
const CLAIMABLE_LABELS = ["good first issue", "help wanted"];
// Defaults of the optional metadata.template.options.issue_assignment_* keys in version.yml
const DEFAULT_OPTIONS = {
  claimDays: 7, // days a claim may sit without an open pull request
  reminderDays: 5, // day of the reminder comment (0 = no early reminder: it comes on the claim day); a release always follows one
  newcomerLimit: 1, // open claims without a linked pull request, for someone with no merged pull request here (0 = no limit)
  contributorLimit: 2, // the same after their first merged pull request (0 = no limit)
  closeIdlePrs: false, // true: warn and close claimed pull requests that wait on their author
  prIdleDays: 14, // days a claimed pull request waiting on its author may sit with no commit or comment from them before it is labeled stale
  prCloseDays: 7, // days after the stale label with still no author activity before the pull request is closed and the issue released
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
// Hidden markers on pull request comments: the stale notice (with the head commit it was posted on), and one note per linked issue and reason a pull request waits
const STALE_MARKER = "<!-- projectops:issue-assignment:stale";
const staleMarker = (headSha) => `${STALE_MARKER} head=${headSha} -->`;
const STALE_HEAD = /projectops:issue-assignment:stale head=(\S+) -->/;
const waitingMarker = (issueNumber, reason) => `<!-- projectops:issue-assignment:waiting #${issueNumber} ${reason.toLowerCase()} -->`;
// Labels the bot puts on pull requests
const STALE_LABEL = "stale";
const NEEDS_ASSIGNMENT_LABEL = "needs issue assignment";
// Closing keywords GitHub links an issue with ("Fixes #N", "closes owner/repo#N", "resolves https://github.com/owner/repo/issues/N")
const CLOSING_REFERENCE =
  /\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?[ \t]+(?:([\w.-]+\/[\w.-]+)#|https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/|#)(\d+)\b/gi;
// Check run results that leave a pull request waiting on its author ("action_required" waits on a maintainer's approval)
const FAILING_CONCLUSIONS = ["failure", "timed_out"];
const FAILING_STATUSES = ["failure", "error"];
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
    closeIdlePrs: unquote(value("close_idle_prs") || "").toLowerCase() === "true",
    prIdleDays: count("pr_idle_days", DEFAULT_OPTIONS.prIdleDays, 1),
    prCloseDays: count("pr_close_days", DEFAULT_OPTIONS.prCloseDays, 1),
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
    `If you are still working on it, comment \`/assign\` to take it back, then open the pull request with \`Fixes #${issueNumber}\`. Thanks for your interest!`,
  ].join("\n");
}

function releasedAfterClosedPullRequestText(login, issueNumber, pullNumber) {
  return [
    releaseMarker(login),
    `@${login}, pull request #${pullNumber} for this issue was closed without being merged, so I've released the assignment and it is free to claim again.`,
    `If you are still working on it, comment \`/assign\` to take it back and reopen the pull request. Thanks for your work!`,
  ].join("\n");
}

function releasedAfterStaleText(login, pullNumber, closeDays) {
  return [
    releaseMarker(login),
    `@${login}, pull request #${pullNumber} for this issue was closed after ${closeDays} more days as \`${STALE_LABEL}\`, so I've released the assignment and it is free to claim again.`,
  ].join("\n");
}

const waitReasonText = { draft: "it is still a draft", changes: "changes were requested", checks: "checks are failing" };

function staleText(login, reasons, idleDays, closeAt, issueNumbers, headSha) {
  const issues = issueNumbers.map((number) => `#${number}`).join(", ");
  return [
    staleMarker(headSha),
    `@${login}, this pull request is waiting on you (${reasons.map((reason) => waitReasonText[reason]).join(", ")}) and has had no commit or comment from you for ${idleDays} days, so I've labeled it \`${STALE_LABEL}\`.`,
    `It will be closed after **${utcText(closeAt)}** and ${issues} released, unless you push a commit or comment here. Need more time or help? A comment is enough.`,
  ].join("\n");
}

function closedStaleText(login, closeDays, issueNumbers) {
  const issues = issueNumbers.map((number) => `#${number}`).join(", ");
  return `@${login}, this pull request was labeled \`${STALE_LABEL}\` ${closeDays} days ago with no commit or comment from you since, so I've closed it and released ${issues} for someone else to pick up. Thanks for your work! You can reopen it and claim the issue again while it is free.`;
}

function assignedFromPullRequestText(login, issueNumber) {
  return `Thanks @${login}! #${issueNumber} had no assignee, so I've assigned it to you because this pull request links it. No \`/assign\` needed.`;
}

function waitingTakenText(login, issueNumber, assignees) {
  const owners = assignees.map((name) => `@${name}`).join(", ");
  return [
    `Thanks for the pull request, @${login}! It links #${issueNumber}, which is claimed by ${owners}, so I've labeled it \`${NEEDS_ASSIGNMENT_LABEL}\` and left it open.`,
    `If that claim is released, the issue is assigned to you and the label removed. A maintainer may also decide sooner.`,
  ].join("\n");
}

function waitingOverLimitText(login, issueNumber, claims, limit) {
  return [
    `Thanks for the pull request, @${login}! It links #${issueNumber}, which is free, but you already hold ${claims.length} claimed issue${claims.length === 1 ? "" : "s"} with no linked pull request and the limit is ${limit}:`,
    "",
    ...claims.map((issue) => `- #${issue.number} ${issue.title}`),
    "",
    `I've labeled this pull request \`${NEEDS_ASSIGNMENT_LABEL}\`. Open a pull request for one of them (a draft is fine) or comment \`/unassign\` on one, and the daily pass assigns #${issueNumber} to you.`,
  ].join("\n");
}

function waitingReleasedText(login, issueNumber, releases) {
  return `@${login}, #${issueNumber} was released from you ${releases} times, so the bot no longer assigns it to you. I've labeled this pull request \`${NEEDS_ASSIGNMENT_LABEL}\`; a maintainer can assign the issue by hand.`;
}

function waitingUnassignedText(login, issueNumber) {
  return `@${login}, you were unassigned from #${issueNumber} before, so the bot does not assign it to you by itself. Comment \`/assign\` on #${issueNumber} to take it again. Until then this pull request is labeled \`${NEEDS_ASSIGNMENT_LABEL}\`.`;
}

function waitingNotAssignableText(login, issueNumber) {
  return `Thanks @${login}! This pull request links #${issueNumber}, which is free, but GitHub did not let me assign it to you. Comment \`/assign\` on #${issueNumber} and the bot assigns it to you. Until then this pull request is labeled \`${NEEDS_ASSIGNMENT_LABEL}\`.`;
}

// When this person was last assigned (timeline 'assigned' events)
function lastAssignedAt(timeline, login) {
  const times = timeline
    .filter((event) => event.event === "assigned" && event.assignee && event.assignee.login.toLowerCase() === login.toLowerCase())
    .map((event) => Date.parse(event.created_at));
  return times.length ? Math.max(...times) : null;
}

// Pull requests that link this issue ("Fixes #N" or a link > 'cross-referenced' event)
const linkedPullRequests = (timeline) => timeline
  .filter((event) => event.event === "cross-referenced" && event.source && event.source.issue && event.source.issue.pull_request)
  .map((event) => event.source.issue);

// Does a linked pull request keep the claim? Any open one, or a merged one by one of these assignees: the issue stays
// open until a release when pull requests go to a development branch, and a merged fix must not lose its claim
function hasOpenLinkedPullRequest(timeline, assignees = []) {
  const holders = assignees.map((login) => login.toLowerCase());
  return linkedPullRequests(timeline).some((pull) => pull.state === "open"
    || (Boolean(pull.pull_request.merged_at) && Boolean(pull.user) && holders.includes(pull.user.login.toLowerCase())));
}

// This person's linked pull request that was closed without merge after they were assigned, or null
function closedUnmergedPullRequest(timeline, login, since) {
  return linkedPullRequests(timeline).find((pull) => pull.state === "closed" && !pull.pull_request.merged_at
    && pull.user && pull.user.login.toLowerCase() === login.toLowerCase() && Date.parse(pull.closed_at) >= since) || null;
}

// The bot's own comments on the timeline that carry a marker (a marker pasted by a person does not count)
function botCommentsWith(timeline, marker) {
  return timeline.filter((event) => event.event === "commented" && (event.body || "").includes(marker)
    && ((event.user && event.user.type === "Bot") || (event.actor && event.actor.type === "Bot")));
}

const releaseCount = (timeline, login) => botCommentsWith(timeline, releaseMarker(login)).length;

// Latest reminder to this person since that time, or 0
const remindedAt = (timeline, login, since) => latest(botCommentsWith(timeline, reminderMarker(login))
  .map((event) => Date.parse(event.created_at)).filter((time) => time >= since));

const wasUnassigned = (timeline, login) => timeline
  .some((event) => event.event === "unassigned" && event.assignee && sameLogin(event.assignee.login, login));

// Owner-side people the bot never releases: association seen on the pull request or their comments, else the
// collaborator check. An unreadable check counts as a collaborator, so a claim is kept rather than lost
async function isTeamMember({ github, repository, login, timeline = [], association, core }) {
  if (EXEMPT_ASSOCIATIONS.includes(association)) return true;
  if (timeline.some((event) => sameLogin((event.user || event.actor || {}).login, login) && EXEMPT_ASSOCIATIONS.includes(event.author_association))) return true;
  try {
    await github.rest.repos.checkCollaborator({ ...repository, username: login });
    return true;
  } catch (error) {
    if (error.status === 404) return false;
    core.warning(`could not check whether ${login} is a collaborator (${error.status || error.message}); claim kept`);
    return true;
  }
}

// Open claimable issues assigned to this person, other than this one, with no open linked pull request
async function openClaimsWithoutPullRequest({ github, repository, login, issueNumber }) {
  const assigned = await github.paginate(github.rest.issues.listForRepo, { ...repository, state: "open", assignee: login, per_page: 100 });
  const claims = [];
  for (const issue of assigned) {
    if (issue.pull_request || issue.number === issueNumber || !hasClaimableLabel(issue)) continue;
    const timeline = await github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: issue.number, per_page: 100 });
    if (!hasOpenLinkedPullRequest(timeline, [login])) claims.push(issue);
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

const sameLogin = (a, b) => Boolean(a && b) && a.toLowerCase() === b.toLowerCase();

const timelineOf = (github, repository, number) =>
  github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: number, per_page: 100 });

const latest = (times) => times.filter(Number.isFinite).reduce((max, time) => Math.max(max, time), 0);

// Pull request body > numbers of the issues in this repository it links with a closing keyword
function linkedIssueNumbers(body, repository) {
  const self = `${repository.owner}/${repository.repo}`.toLowerCase();
  const numbers = new Set();
  // HTML comments, fenced blocks and inline code are examples, not links
  const visible = (body || "").replace(/<!--[\s\S]*?(-->|$)|```[\s\S]*?(```|$)|`[^`\n]*`/g, " ");
  for (const match of visible.matchAll(CLOSING_REFERENCE)) {
    const other = match[1] || match[2];
    if (!other || other.toLowerCase() === self) numbers.add(Number(match[3]));
  }
  return [...numbers].sort((a, b) => a - b);
}

// The issues behind those numbers (a number that is a pull request or no longer exists links nothing)
async function linkedIssues({ github, repository, pullRequest }) {
  const issues = [];
  for (const number of linkedIssueNumbers(pullRequest.body, repository)) {
    try {
      const { data } = await github.rest.issues.get({ ...repository, issue_number: number });
      if (!data.pull_request) issues.push(data);
    } catch (error) {
      if (error.status !== 404 && error.status !== 410) throw error;
    }
  }
  return issues;
}

// Every write of the pull request stage goes through here, so a dry run lists it without sending it
function makeWriter({ github, repository, isDryRun = false }) {
  const planned = [];
  const run = async (what, call) => {
    planned.push(what);
    return isDryRun ? null : call();
  };
  const issue = (number) => ({ ...repository, issue_number: number });
  return {
    planned,
    isDryRun,
    comment: (number, text) => run(`comment #${number}`, () => comment(github, repository, number, text)),
    addLabel: (number, name) => run(`label #${number} +${name}`, () => github.rest.issues.addLabels({ ...issue(number), labels: [name] })),
    // A label someone removed a moment ago (404) is already gone
    removeLabel: (number, name) => run(`label #${number} -${name}`, () => github.rest.issues.removeLabel({ ...issue(number), name })
      .catch((error) => { if (error.status !== 404) throw error; })),
    assign: (number, login) => run(`assign #${number} > ${login}`, () => github.rest.issues.addAssignees({ ...issue(number), assignees: [login] })),
    unassign: (number, login) => run(`unassign #${number} < ${login}`, () => github.rest.issues.removeAssignees({ ...issue(number), assignees: [login] })),
    close: (number) => run(`close #${number}`, () => github.rest.pulls.update({ ...repository, pull_number: number, state: "closed" })),
  };
}

/**
 * Pull request from someone who did not claim a linked issue: free and within their limit > assign it to them ·
 * claimed by someone else, over the limit, released from them twice or not assignable > `needs issue assignment`
 * label and one note per issue and reason · nothing left waiting > the label comes off. Never closes anything.
 * Owner, collaborators, members and bots are left alone, and so are pull requests that link no claimable issue.
 */
async function claimForPullRequest({ github, repository, pullRequest, options, writer, core }) {
  const author = pullRequest.user;
  if (!isAssignableUser(author, repository.owner) || EXEMPT_ASSOCIATIONS.includes(pullRequest.author_association)) return null;
  const login = author.login;
  const issues = (await linkedIssues({ github, repository, pullRequest }))
    .filter((issue) => issue.state === "open" && hasClaimableLabel(issue) && !blockingLabelsOn(issue, options).length);
  const waiting = [];
  const assigned = [];
  let limit = null;
  for (const issue of issues) {
    const assignees = (issue.assignees || []).map((user) => user.login);
    if (assignees.some((name) => sameLogin(name, login))) continue;
    if (assignees.length) {
      waiting.push({ issue, reason: `taken @${assignees.join(" @")}`, text: waitingTakenText(login, issue.number, assignees) });
      continue;
    }
    const issueTimeline = await timelineOf(github, repository, issue.number);
    const releases = releaseCount(issueTimeline, login);
    if (releases >= MAX_RELEASES_PER_ISSUE) {
      waiting.push({ issue, reason: "released", text: waitingReleasedText(login, issue.number, releases) });
      continue;
    }
    if (wasUnassigned(issueTimeline, login)) {
      waiting.push({ issue, reason: "unassigned", text: waitingUnassignedText(login, issue.number) });
      continue;
    }
    if (limit === null) {
      const isContributor = await hasMergedPullRequest({ github, repository, login, association: pullRequest.author_association });
      limit = isContributor ? options.contributorLimit : options.newcomerLimit;
    }
    const claims = limit > 0 ? await openClaimsWithoutPullRequest({ github, repository, login, issueNumber: issue.number }) : [];
    if (limit > 0 && claims.length >= limit) {
      waiting.push({ issue, reason: "over-limit", text: waitingOverLimitText(login, issue.number, claims, limit) });
      continue;
    }
    // GitHub accepts only people it allows on the issue: confirm from the response (a dry run assumes it would)
    const response = await writer.assign(issue.number, login);
    if (response && !(response.data.assignees || []).some((user) => sameLogin(user.login, login))) {
      waiting.push({ issue, reason: "not-assignable", text: waitingNotAssignableText(login, issue.number) });
      continue;
    }
    assigned.push(issue.number);
    await writer.comment(pullRequest.number, assignedFromPullRequestText(login, issue.number));
  }
  const hasLabel = labelNames(pullRequest).includes(NEEDS_ASSIGNMENT_LABEL);
  if (waiting.length || hasLabel) {
    const timeline = await timelineOf(github, repository, pullRequest.number);
    if (waiting.length) {
      if (!hasLabel) await writer.addLabel(pullRequest.number, NEEDS_ASSIGNMENT_LABEL);
      for (const item of waiting) {
        const marker = waitingMarker(item.issue.number, item.reason);
        if (!botCommentsWith(timeline, marker).length) await writer.comment(pullRequest.number, `${marker}\n${item.text}`);
      }
    } else if (botCommentsWith(timeline, "<!-- projectops:issue-assignment:waiting ").length) {
      // Only a label this bot explained comes off; a maintainer's own label stays
      await writer.removeLabel(pullRequest.number, NEEDS_ASSIGNMENT_LABEL);
    }
  }
  for (const number of assigned) core.info(`${writer.isDryRun ? "would assign" : "assigned"} from pull request: #${number} > ${login} (#${pullRequest.number})`);
  for (const item of waiting) core.info(`waiting: #${pullRequest.number} on #${item.issue.number} (${item.reason})`);
  return { assigned, waiting: waiting.map((item) => `#${pullRequest.number}>#${item.issue.number}:${item.reason}`) };
}

// What the pull request waits on its author for (still a draft · changes requested and review not asked again ·
// failing checks) and when the latest of those began; no reasons = it waits on maintainers. Requested changes stop
// counting once the author was active or the head moved after the latest such review
async function waitingOnAuthor({ github, repository, pullRequest, timeline, activity, core }) {
  const login = pullRequest.user.login;
  const reasons = [];
  const starts = [];
  if (pullRequest.draft) {
    reasons.push("draft");
    starts.push(...timeline.filter((event) => event.event === "convert_to_draft").map((event) => Date.parse(event.created_at)));
  }
  const latestReview = new Map();
  for (const event of timeline) {
    if (event.event !== "reviewed" || !event.user || sameLogin(event.user.login, login)) continue;
    if (["approved", "changes_requested", "dismissed"].includes((event.state || "").toLowerCase())) latestReview.set(event.user.login.toLowerCase(), event);
  }
  const requested = new Set((pullRequest.requested_reviewers || []).map((user) => user.login.toLowerCase()));
  const changes = [...latestReview].filter(([name, event]) => event.state.toLowerCase() === "changes_requested" && !requested.has(name));
  const lastChanges = changes.map(([, event]) => event).sort((a, b) => Date.parse(a.submitted_at) - Date.parse(b.submitted_at)).pop();
  const isAnswered = lastChanges && (activity > Date.parse(lastChanges.submitted_at)
    || Boolean(lastChanges.commit_id && lastChanges.commit_id !== pullRequest.head.sha));
  if (lastChanges && !isAnswered) {
    reasons.push("changes");
    starts.push(Date.parse(lastChanges.submitted_at));
  }
  try {
    const ref = { ...repository, ref: pullRequest.head.sha };
    const runs = (await github.paginate(github.rest.checks.listForRef, { ...ref, per_page: 100 })).filter((run) => FAILING_CONCLUSIONS.includes(run.conclusion));
    const { data } = await github.rest.repos.getCombinedStatusForRef(ref);
    const statuses = (data.statuses || []).filter((status) => FAILING_STATUSES.includes(status.state));
    if (runs.length || statuses.length) {
      reasons.push("checks");
      starts.push(...runs.map((run) => Date.parse(run.completed_at)), ...statuses.map((status) => Date.parse(status.updated_at)));
    }
  } catch (error) {
    core.warning(`checks of #${pullRequest.number} could not be read (${error.status || error.message}); treated as passing`);
  }
  return { reasons, since: latest(starts) };
}

// Latest commit, comment, review, force push, reopen or ready-for-review by the author. A commit whose email links to
// no account counts as theirs; one dated in the future is ignored
async function lastAuthorActivity({ github, repository, pullRequest, timeline, now }) {
  const login = pullRequest.user.login;
  const times = [Date.parse(pullRequest.created_at)];
  for (const event of timeline) {
    if (!sameLogin((event.user || event.actor || {}).login, login)) continue;
    if (event.event === "reviewed") times.push(Date.parse(event.submitted_at));
    else if (["commented", "head_ref_force_pushed", "reopened", "ready_for_review"].includes(event.event)) times.push(Date.parse(event.created_at));
  }
  const commits = await github.paginate(github.rest.pulls.listCommits, { ...repository, pull_number: pullRequest.number, per_page: 100 });
  for (const commit of commits) {
    const users = [commit.author, commit.committer].filter(Boolean);
    if (users.length && !users.some((user) => sameLogin(user.login, login))) continue;
    const time = Date.parse(commit.commit.committer.date);
    if (time <= now) times.push(time);
  }
  return latest(times);
}

const labelEventTimes = (timeline, kind) => timeline
  .filter((event) => event.event === kind && event.label && event.label.name.toLowerCase() === STALE_LABEL)
  .map((event) => Date.parse(event.created_at));

/**
 * Runs only with issue_assignment_close_idle_prs: true
 * Claimed pull request (its author holds a linked claimable issue that is not pinned; owner, collaborators and members
 * are left alone): waiting on the author with no commit or comment from them for prIdleDays > `stale` label + notice
 * with the closing time · prCloseDays after that notice with no author activity and the same head > close it and
 * release the issue · author active, head moved or no longer waiting on them > the label comes off and the clock
 * restarts. A `stale` label without the bot's own notice never closes anything.
 */
async function reviewClaimedPullRequest({ github, repository, pullRequest, options, writer, core, now }) {
  if (!options.closeIdlePrs) return null;
  const author = pullRequest.user;
  if (!isAssignableUser(author, repository.owner) || EXEMPT_ASSOCIATIONS.includes(pullRequest.author_association)) return null;
  const login = author.login;
  const claimed = (await linkedIssues({ github, repository, pullRequest })).filter((issue) => issue.state === "open"
    && hasClaimableLabel(issue) && !isPinned(issue, options) && (issue.assignees || []).some((user) => sameLogin(user.login, login)));
  if (!claimed.length) return null;
  const numbers = claimed.map((issue) => issue.number);
  const timeline = await timelineOf(github, repository, pullRequest.number);
  if (await isTeamMember({ github, repository, login, timeline, association: pullRequest.author_association, core })) return null;
  const activity = await lastAuthorActivity({ github, repository, pullRequest, timeline, now });
  const waiting = await waitingOnAuthor({ github, repository, pullRequest, timeline, activity, core });
  const key = `#${pullRequest.number}`;
  const isLabeled = labelNames(pullRequest).includes(STALE_LABEL);
  // The bot's notice still in force (posted after the label last came off)
  const unlabeledAt = latest(labelEventTimes(timeline, "unlabeled"));
  const notice = botCommentsWith(timeline, STALE_MARKER).filter((event) => Date.parse(event.created_at) >= unlabeledAt).pop();
  if (isLabeled && notice) {
    const noticeAt = Date.parse(notice.created_at);
    const noticeHead = (notice.body.match(STALE_HEAD) || [])[1];
    const isHeadMoved = Boolean(noticeHead) && noticeHead !== pullRequest.head.sha;
    if (!waiting.reasons.length || activity > noticeAt || isHeadMoved) {
      await writer.removeLabel(pullRequest.number, STALE_LABEL);
      return { action: "unstaled", key };
    }
    if (now < noticeAt + options.prCloseDays * MILLISECONDS_PER_DAY) return { action: "stale", key };
    await writer.comment(pullRequest.number, closedStaleText(login, options.prCloseDays, numbers));
    await writer.close(pullRequest.number);
    for (const number of numbers) {
      await writer.unassign(number, login);
      await writer.comment(number, releasedAfterStaleText(login, pullRequest.number, options.prCloseDays));
    }
    return { action: "closed", key, released: numbers.map((number) => `#${number}:${login}`) };
  }
  if (!waiting.reasons.length) return { action: "waiting on maintainers", key };
  const idleSince = Math.max(activity, waiting.since, unlabeledAt);
  if (now < idleSince + options.prIdleDays * MILLISECONDS_PER_DAY) return { action: "active", key };
  if (!isLabeled) await writer.addLabel(pullRequest.number, STALE_LABEL);
  await writer.comment(pullRequest.number, staleText(login, waiting.reasons, options.prIdleDays, now + options.prCloseDays * MILLISECONDS_PER_DAY, numbers, pullRequest.head.sha));
  return { action: "staled", key: `${key} (${waiting.reasons.join(", ")})` };
}

// Daily pass over open pull requests: stale handling first, so an issue it frees goes to the oldest waiting pull request
async function reviewPullRequests({ github, repository, core, isDryRun, now, options }) {
  const writer = makeWriter({ github, repository, isDryRun });
  const pulls = await github.paginate(github.rest.pulls.list, { ...repository, state: "open", sort: "created", direction: "asc", per_page: 100 });
  const found = { staled: [], unstaled: [], closed: [], assigned: [], waiting: [] };
  const released = [];
  const open = [];
  for (const pullRequest of pulls) {
    const result = await reviewClaimedPullRequest({ github, repository, pullRequest, options, writer, core, now });
    if (result && found[result.action]) found[result.action].push(result.key);
    if (result && result.action === "closed") released.push(...result.released);
    else open.push(pullRequest);
  }
  for (const pullRequest of open) {
    const result = await claimForPullRequest({ github, repository, pullRequest, options, writer, core });
    if (result) {
      found.assigned.push(...result.assigned.map((number) => `#${number}>#${pullRequest.number}`));
      found.waiting.push(...result.waiting);
    }
  }
  const verb = (word) => (isDryRun ? `would ${word}` : word);
  const line = (word, list) => `${word} ${list.length}${list.length ? ` (${list.join(", ")})` : ""}`;
  core.info(`pull requests: ${[line(verb("mark stale"), found.staled), line(verb("unmark stale"), found.unstaled),
    line(verb("close stale"), found.closed), line(verb("assign issues"), found.assigned), line("waiting for an issue", found.waiting)].join(" · ")}`);
  return { released, planned: writer.planned };
}

// After a release by /unassign: the oldest pull request waiting for this issue gets it
async function handOverToWaitingPullRequests({ github, repository, issueNumber, options, core }) {
  const writer = makeWriter({ github, repository });
  const labeled = await github.paginate(github.rest.issues.listForRepo,
    { ...repository, state: "open", labels: NEEDS_ASSIGNMENT_LABEL, sort: "created", direction: "asc", per_page: 100 });
  for (const pullRequest of labeled) {
    if (!pullRequest.pull_request || !linkedIssueNumbers(pullRequest.body, repository).includes(issueNumber)) continue;
    await claimForPullRequest({ github, repository, pullRequest, options, writer, core });
  }
}

/**
 * Comment on a pull request labeled `stale` by its author > the label comes off and the clock restarts
 * (a push or review is seen by the daily pass before it decides to close)
 */
async function handlePullRequestComment({ github, context, core }) {
  const { issue: pullRequest, comment: reply } = context.payload;
  if (!pullRequest || !pullRequest.pull_request) return core.info("skip: not a pull request comment");
  if (!sameLogin(reply.user && reply.user.login, pullRequest.user && pullRequest.user.login)) return core.info("skip: not the pull request author");
  if (!labelNames(pullRequest).includes(STALE_LABEL)) return core.info(`skip: #${pullRequest.number} is not ${STALE_LABEL}`);
  await makeWriter({ github, repository: context.repo }).removeLabel(pullRequest.number, STALE_LABEL);
  core.info(`unmarked stale: #${pullRequest.number} (author comment)`);
}

/**
 * One comment: /unassign > release own claim (and hand the issue to a pull request waiting for it) · taken > say who has it · blocking label > not ready ·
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
    core.info(`unassigned: #${issue.number} < ${login}`);
    return handOverToWaitingPullRequests({ github, repository, issueNumber: issue.number, options, core });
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
 * Daily pass: labeled issues (not pinned) > assigned time per assignee, no open or merged linked PR >
 * their linked PR closed without merge since the assignment: unassign + comment ·
 * reminder day: one reminder comment · claim days, and the grace time after that reminder: unassign + comment.
 * Owner, collaborators and members are never reminded or released.
 * Then open pull requests: stale handling, and pull requests from people who did not claim (reviewPullRequests)
 */
async function releaseStaleClaims({ github, context, core, isDryRun = false, now = Date.now(), workspace }) {
  const repository = context.repo;
  const options = loadAssignmentOptions(workspace);
  const released = [];
  const reminded = [];
  const seen = new Set();
  // Warning day and the time a person gets after it (without an early reminder: the default grace after the claim day)
  const hasEarlyReminder = options.reminderDays > 0 && options.reminderDays < options.claimDays;
  const reminderDay = hasEarlyReminder ? options.reminderDays : options.claimDays;
  const graceDays = hasEarlyReminder ? options.claimDays - options.reminderDays : DEFAULT_OPTIONS.claimDays - DEFAULT_OPTIONS.reminderDays;
  for (const label of CLAIMABLE_LABELS) {
    const issues = await github.paginate(github.rest.issues.listForRepo, { ...repository, state: "open", labels: label, per_page: 100 });
    for (const issue of issues) {
      if (issue.pull_request || !(issue.assignees || []).length || seen.has(issue.number)) continue;
      seen.add(issue.number);
      if (isPinned(issue, options)) continue;
      const timeline = await github.paginate(github.rest.issues.listEventsForTimeline, { ...repository, issue_number: issue.number, per_page: 100 });
      if (hasOpenLinkedPullRequest(timeline, issue.assignees.map((user) => user.login))) continue;
      for (const user of issue.assignees) {
        // Never touch issues the owner took
        if (!isAssignableUser(user, repository.owner)) continue;
        const assignedAt = lastAssignedAt(timeline, user.login);
        if (assignedAt === null) continue;
        const key = `#${issue.number}:${user.login}`;
        const closedPull = closedUnmergedPullRequest(timeline, user.login, assignedAt);
        const reminderAt = remindedAt(timeline, user.login, assignedAt);
        const releaseAt = Math.max(assignedAt + options.claimDays * MILLISECONDS_PER_DAY,
          (reminderAt || now) + graceDays * MILLISECONDS_PER_DAY);
        const isReleaseDue = Boolean(closedPull) || (reminderAt > 0 && now >= releaseAt);
        const isReminderDue = !isReleaseDue && !reminderAt && now >= assignedAt + reminderDay * MILLISECONDS_PER_DAY;
        if (!isReleaseDue && !isReminderDue) continue;
        if (await isTeamMember({ github, repository, login: user.login, timeline, core })) continue;
        (isReleaseDue ? released : reminded).push(key);
        if (isDryRun) continue;
        if (isReminderDue) {
          await comment(github, repository, issue.number, reminderText(user.login, issue.number, releaseAt));
          continue;
        }
        await github.rest.issues.removeAssignees({ ...repository, issue_number: issue.number, assignees: [user.login] });
        await comment(github, repository, issue.number, closedPull
          ? releasedAfterClosedPullRequestText(user.login, issue.number, closedPull.number)
          : releasedText(user.login, issue.number, options.claimDays));
      }
    }
  }
  core.info(`${isDryRun ? "would remind" : "reminded"} ${reminded.length}: ${reminded.join(", ") || "none"}`);
  core.info(`${isDryRun ? "would release" : "released"} ${released.length}: ${released.join(", ") || "none"}`);
  const pullRequests = await reviewPullRequests({ github, repository, core, isDryRun, now, options });
  released.push(...pullRequests.released);
  return released;
}

module.exports = {
  handleClaimComment, handlePullRequestComment, releaseStaleClaims, classifyComment, hasClaimableLabel, readDevelopmentBranch,
  resolvePullRequestBase, repositoryLinks, readAssignmentOptions, linkedIssueNumbers, CLAIM_EXPIRY_DAYS, DEFAULT_OPTIONS,
};
