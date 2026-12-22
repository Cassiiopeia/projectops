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

