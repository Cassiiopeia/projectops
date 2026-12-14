// Issue claiming logic (.github/scripts/issue_assignment.cjs) against a mocked GitHub API.
// The script runs in other people's repositories, so nothing in its comments may name this repository.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const assignment = require("../.github/scripts/issue_assignment.cjs");

const DAY = 24 * 60 * 60 * 1000;
const silentCore = { info() {}, warning() {} };

// Records every write; branches lists the branches that exist on the remote
function mockGithub({ branches = [], issues = [], timelines = {} } = {}) {
  const calls = [];
  const github = {
    paginate: async (method, params) => method(params),
    rest: {
      repos: {
        getBranch: async ({ branch }) => {
          if (!branches.includes(branch)) throw Object.assign(new Error("Branch not found"), { status: 404 });
          return { data: { name: branch } };
        },
      },
      issues: {
        createComment: async (params) => { calls.push(["comment", params]); return { data: {} }; },
        addAssignees: async (params) => { calls.push(["add", params]); return { data: { assignees: params.assignees.map((login) => ({ login })) } }; },
        removeAssignees: async (params) => { calls.push(["remove", params]); return { data: {} }; },
        listForRepo: async ({ labels }) => issues.filter((issue) => issue.labels.some((label) => label.name === labels)),
        listEventsForTimeline: async ({ issue_number: number }) => timelines[number] || [],
      },
    },
  };
  return { github, calls };
}

function claimContext({ body, login = "contributor", owner = "acme", repo = "widget", assignees = [], labels = ["good first issue"] }) {
  return {
    repo: { owner, repo },
    payload: {
      repository: { default_branch: "main" },
      issue: { number: 7, state: "open", labels: labels.map((name) => ({ name })), assignees: assignees.map((name) => ({ login: name })) },
      comment: { body, user: { login, type: "User" } },
    },
  };
}

function workspaceWith(versionYml) {
  const directory = mkdtempSync(join(tmpdir(), "issue-assignment-"));
  if (versionYml !== null) writeFileSync(join(directory, "version.yml"), versionYml);
  return directory;
}

test("comment classification", () => {
  assert.equal(assignment.classifyComment("/assign"), "assign");
  assert.equal(assignment.classifyComment("  /unassign  "), "unassign");
  assert.equal(assignment.classifyComment("I'm on it!"), "hint");
  assert.equal(assignment.classifyComment("please /assign me later"), null);
  assert.equal(assignment.classifyComment("nice idea"), null);
});

test("development branch is read from either version.yml key", () => {
  assert.equal(assignment.readDevelopmentBranch("metadata:\n  development_branch: \"develop\"\n"), "develop");
  assert.equal(assignment.readDevelopmentBranch("metadata:\n  deploy_branch: dev   # old key\n"), "dev");
  assert.equal(assignment.readDevelopmentBranch("version: 1.0.0\n"), null);
});

test("/assign assigns and the welcome names this repository and its development branch", async () => {
  const { github, calls } = mockGithub({ branches: ["develop"] });
  const workspace = workspaceWith("metadata:\n  default_branch: main\n  development_branch: develop\n");
  await assignment.handleClaimComment({ github, context: claimContext({ body: "/assign" }), core: silentCore, workspace });
  assert.deepEqual(calls.map(([kind]) => kind), ["add", "comment"]);
  const body = calls[1][1].body;
  assert.match(body, /against `develop`/);
  assert.match(body, /https:\/\/github\.com\/acme\/widget\/contribute/);
  assert.doesNotMatch(body, /Cassiiopeia\/projectops/);
});

test("the welcome falls back to the default branch when the development branch is missing", async () => {
  for (const workspace of [workspaceWith(null), workspaceWith("metadata:\n  development_branch: develop\n")]) {
    const { github, calls } = mockGithub({ branches: [] });
    await assignment.handleClaimComment({ github, context: claimContext({ body: "/assign" }), core: silentCore, workspace });
    assert.match(calls[1][1].body, /against `main`/);
  }
});

test("a taken issue gets a pointer to free issues of the same repository", async () => {
  const { github, calls } = mockGithub();
  await assignment.handleClaimComment({ github, context: claimContext({ body: "/assign", assignees: ["someone"] }), core: silentCore, workspace: workspaceWith(null) });
  assert.deepEqual(calls.map(([kind]) => kind), ["comment"]);
  assert.match(calls[0][1].body, /already assigned to @someone/);
  assert.match(calls[0][1].body, /github\.com\/acme\/widget\/issues\?q=/);
});

test("the owner, bots and unlabeled issues are never assigned", async () => {
  const cases = [
    claimContext({ body: "/assign", login: "acme" }),
    claimContext({ body: "/assign", labels: ["bug"] }),
    { ...claimContext({ body: "/assign" }), payload: { ...claimContext({ body: "/assign" }).payload, comment: { body: "/assign", user: { login: "helper[bot]", type: "Bot" } } } },
  ];
  for (const context of cases) {
    const { github, calls } = mockGithub();
    await assignment.handleClaimComment({ github, context, core: silentCore, workspace: workspaceWith(null) });
    assert.deepEqual(calls, []);
  }
});

test("/unassign releases only the commenter's own claim", async () => {
  const { github, calls } = mockGithub();
  await assignment.handleClaimComment({ github, context: claimContext({ body: "/unassign", assignees: ["contributor"] }), core: silentCore, workspace: workspaceWith(null) });
  assert.deepEqual(calls.map(([kind]) => kind), ["remove", "comment"]);
});

test("daily pass releases a claim older than 7 days with no open linked pull request", async () => {
  const now = Date.parse("2026-12-14T00:00:00Z");
  const issue = (number, login) => ({ number, labels: [{ name: "good first issue" }], assignees: [{ login, type: "User" }] });
  const assigned = (login, daysAgo) => ({ event: "assigned", assignee: { login }, created_at: new Date(now - daysAgo * DAY).toISOString() });
  const { github, calls } = mockGithub({
    issues: [issue(1, "old"), issue(2, "fresh"), issue(3, "linked")],
    timelines: {
      1: [assigned("old", 9)],
      2: [assigned("fresh", 2)],
      3: [assigned("linked", 9), { event: "cross-referenced", source: { issue: { pull_request: {}, state: "open" } } }],
    },
  });
  const context = { repo: { owner: "acme", repo: "widget" }, payload: {} };
  const released = await assignment.releaseStaleClaims({ github, context, core: silentCore, now });
  assert.deepEqual(released, ["#1:old"]);
  assert.deepEqual(calls.map(([kind]) => kind), ["remove", "comment"]);
  const preview = mockGithub({ issues: [issue(1, "old")], timelines: { 1: [assigned("old", 9)] } });
  assert.deepEqual(await assignment.releaseStaleClaims({ github: preview.github, context, core: silentCore, now, isDryRun: true }), ["#1:old"]);
  assert.deepEqual(preview.calls, []);
});
