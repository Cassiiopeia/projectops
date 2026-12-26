// Interactive wizard flow: the order of questions and the files written per mode.
// A stub io answers every question; the template comes from this checkout (source local), the target is an empty git repo.
// Guards splitting runInteractive into steps: the question order and the written tree must not change (#1489).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, writeFileSync, statSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { runInteractive } from "../src/commands/interactive.js";
import { createContext } from "../src/context.js";
import { run } from "../src/index.js";
import { substituteBranches } from "../src/core/branch-sub.js";
import { templateHash } from "../src/core/user-templates.js";

const TEMPLATE_ROOT = fileURLToPath(new URL("..", import.meta.url));
const FIXED_CLOCK = { now: "2026-12-15 00:00:00", today: "2026-12-15" };

function listFiles(root, prefix = "") {
  return readdirSync(root).flatMap((name) => {
    const relative = prefix ? `${prefix}/${name}` : name;
    if (name === ".git") return [];
    return statSync(join(root, name)).isDirectory() ? listFiles(join(root, name), relative) : [relative];
  });
}

// Questions asked, in order, plus a hash of every written file except the run logs (they hold timestamps and durations)
async function runWizard(mode, { cwd, editSteps = ["version", "done"], texts = ["1.2.3"], confirmFirst = "edit", engineIo, yesNoAnswer } = {}) {
  const questions = [];
  const record = (name, answer) => (...args) => { questions.push(name); return typeof answer === "function" ? answer(...args) : answer; };
  let confirmCount = 0;
  const io = {
    selectMode: record("selectMode", mode), askYesNo: record("askYesNo", (_message, fallback) => yesNoAnswer ?? fallback), engineIo,
    askText: record("askText", () => texts.shift()),
    confirmProjectMenu: record("confirmProjectMenu", () => (confirmCount++ === 0 ? confirmFirst : "continue")),
    editMenu: record("editMenu", () => editSteps.shift()), selectTypes: record("selectTypes", (types) => types),
    note: record("note"), intro: record("intro"), outro: record("outro"), cancelMessage: record("cancelMessage"), summary: record("summary"),
  };
  const exitCode = await runInteractive(createContext({}), {
    cwd, source: { type: "local", path: TEMPLATE_ROOT }, clock: FIXED_CLOCK, io, skills: async () => 0,
  });
  const files = listFiles(cwd).filter((file) => !file.includes("/logs/")).sort();
  const hash = createHash("sha256");
  for (const file of files) { hash.update(file); hash.update(readFileSync(join(cwd, file))); }
  return { exitCode, questions, files, treeHash: hash.digest("hex").slice(0, 16) };
}

function newTargetRepo() {
  const cwd = mkdtempSync(join(tmpdir(), "projectops-interactive-"));
  execFileSync("git", ["init", "-q", cwd]);
  return cwd;
}


test("interactive: cancel at the mode question writes nothing", async () => {
  const cwd = newTargetRepo();
  try {
    const result = await runWizard(null, { cwd });
    assert.equal(result.exitCode, 0);
    assert.deepEqual(result.questions, ["intro", "selectMode", "cancelMessage"]);
    assert.deepEqual(result.files, []);
  } finally { rmSync(cwd, { recursive: true, force: true }); }
});

test("interactive: cancel at the confirm menu writes nothing", async () => {
  const cwd = newTargetRepo();
  try {
    const result = await runWizard("full", { cwd, confirmFirst: "cancel" });
    assert.equal(result.exitCode, 0);
    assert.deepEqual(result.questions, ["intro", "selectMode", "note", "confirmProjectMenu", "cancelMessage"]);
    assert.deepEqual(result.files, []);
  } finally { rmSync(cwd, { recursive: true, force: true }); }
});


// Hand-edited workflow files (every installed one): the conflict decision paths that the plain runs never reach
function editInstalledWorkflows(cwd) {
  const workflowsDir = join(cwd, ".github", "workflows");
  for (const filename of readdirSync(workflowsDir).filter((name) => name.endsWith(".yaml"))) {
    writeFileSync(join(workflowsDir, filename), `${readFileSync(join(workflowsDir, filename), "utf8")}# local edit\n`);
  }
}

for (const yesNoAnswer of [true, false]) {
  test(`interactive update: edited workflow asks one bulk question (answer ${yesNoAnswer})`, async () => {
    const cwd = newTargetRepo();
    try {
      await runWizard("full", { cwd });
      editInstalledWorkflows(cwd);
      const result = await runWizard("update", { cwd, yesNoAnswer });
      assert.equal(result.exitCode, 0);
      assert.ok(result.questions.includes("askYesNo"));
      if (process.env.PRINT_TREE_HASH) console.log(`TREE update-conflict-${yesNoAnswer} ${result.files.length} ${result.treeHash} ${result.questions.join(",")}`);
    } finally { rmSync(cwd, { recursive: true, force: true }); }
  });
}


// An update only refreshes what is installed: nothing new appears, an edited file without a record stays, patch bumps stay
test("update: adds no workflow by itself, keeps an edited unrecorded file and the bump policy", async () => {
  const cwd = newTargetRepo();
  const workflow = (name) => join(cwd, ".github", "workflows", name);
  const install = () => run(["--mode", "workflows", "--force", "--type", "spring", "--no-create-branch"],
    { cwd, source: { type: "local", path: TEMPLATE_ROOT }, clock: FIXED_CLOCK });
  try {
    writeFileSync(join(cwd, "version.yml"), 'version: "1.0.0"\nversion_code: 1\nproject_type: "spring"\n');
    assert.equal(await install(), 0);
    const removed = "PROJECT-COMMON-QA-ISSUE-CREATION-BOT.yaml";
    const edited = "PROJECT-COMMON-README-VERSION-UPDATE.yaml";
    rmSync(workflow(removed));
    rmSync(join(cwd, ".github", ".projectops", "baseline.json"));
    const mine = `${readFileSync(workflow(edited), "utf8")}# my own line\n`;
    writeFileSync(workflow(edited), mine);
    for (const name of readdirSync(join(cwd, ".github", "workflows"))) {
      if (name !== edited) writeFileSync(workflow(name), readFileSync(workflow(name), "utf8").replaceAll("classify-bump", "no-bump-choice"));
    }
    writeFileSync(workflow(edited), mine.replaceAll("classify-bump", "no-bump-choice"));
    assert.equal(await install(), 0);
    assert.ok(!readdirSync(join(cwd, ".github", "workflows")).includes(removed), "a new workflow appeared on update");
    assert.match(readFileSync(workflow(edited), "utf8"), /# my own line/);
    assert.match(readFileSync(join(cwd, "version.yml"), "utf8"), /semver_auto: false/);
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

// The GitHub default branch can be the development branch: an update keeps the recorded release branch, and stops
// before writing when a workflow would start on another branch
test("update: keeps the recorded release branch and stops on a trigger branch change", async () => {
  const cwd = newTargetRepo();
  const workflow = join(cwd, ".github", "workflows", "PROJECT-COMMON-VERSION-CONTROL.yaml");
  const install = () => run(["--mode", "workflows", "--force", "--type", "basic", "--no-create-branch"],
    { cwd, source: { type: "local", path: TEMPLATE_ROOT }, clock: FIXED_CLOCK });
  try {
    writeFileSync(join(cwd, "version.yml"), 'version: "1.0.0"\nversion_code: 1\nproject_types: ["basic"]\nmetadata:\n  default_branch: "main"\n  development_branch: "develop"\n');
    assert.equal(await install(), 0);
    execFileSync("git", ["-C", cwd, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop"]);
    assert.equal(await install(), 0);
    const kept = readFileSync(workflow, "utf8");
    assert.match(kept, /branches: \["main"\]/);
    assert.doesNotMatch(kept, /repository\.default_branch \|\| 'main'/);
    writeFileSync(join(cwd, "version.yml"), readFileSync(join(cwd, "version.yml"), "utf8").replace('default_branch: "main"', 'default_branch: "trunk"'));
    assert.equal(await install(), 1);
    assert.equal(readFileSync(workflow, "utf8"), kept);
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

// The template ships English label descriptions only: a repository without a saved language keeps its own
test("update: keeps the label descriptions unless English is chosen", async () => {
  const cwd = newTargetRepo();
  const labelsFile = join(cwd, ".github", "config", "issue-labels.yml");
  const install = (...flags) => run(["--mode", "workflows", "--force", "--type", "basic", "--no-create-branch", ...flags],
    { cwd, source: { type: "local", path: TEMPLATE_ROOT }, clock: FIXED_CLOCK });
  try {
    writeFileSync(join(cwd, "version.yml"), 'version: "1.0.0"\nversion_code: 1\nproject_type: "basic"\n');
    assert.equal(await install(), 0);
    // An untouched older copy: the install record says we wrote it
    const older = readFileSync(labelsFile, "utf8").replace("description: Urgent work", "description: 긴급한 작업");
    const baselineFile = join(cwd, ".github", ".projectops", "baseline.json");
    const baseline = JSON.parse(readFileSync(baselineFile, "utf8"));
    baseline.templates[".github/config/issue-labels.yml"] = templateHash(older);
    writeFileSync(labelsFile, older);
    writeFileSync(baselineFile, JSON.stringify(baseline));
    assert.equal(await install(), 0);
    assert.match(readFileSync(labelsFile, "utf8"), /description: 긴급한 작업/);
    assert.equal(await install("--language", "en"), 0);
    assert.match(readFileSync(labelsFile, "utf8"), /description: Urgent work/);
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

// A release branch recorded in version.yml (main > deploy) is not where labels are synced
test("branch settings: label sync keeps the repository branch, not the release branch", () => {
  const template = "on:\n  push:\n    branches: [main]\n";
  const branches = { defaultBranch: "deploy", deployBranch: "main", labelSyncBranch: "main" };
  assert.equal(substituteBranches(template, branches, "PROJECT-COMMON-SYNC-ISSUE-LABELS.yaml"), template);
  assert.match(substituteBranches(template, branches, "PROJECT-COMMON-VERSION-CONTROL.yaml"), /\[deploy\]/);
});
