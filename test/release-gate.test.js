// Release gate (version.yml release_gate.workflow): the store workflows call it, a template update keeps it,
// and a missing gate file is reported. The template comes from this checkout; the target is a new Flutter repo.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync, mkdirSync, rmSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { run } from "../src/index.js";
import { substituteBranches } from "../src/core/branch-sub.js";
import { hasReleaseGateMarker } from "../src/core/release-gate.js";

const TEMPLATE_ROOT = fileURLToPath(new URL("..", import.meta.url));
const TYPES_DIR = join(TEMPLATE_ROOT, ".github", "workflows", "project-types");
const FIXED_CLOCK = { now: "2026-12-19 00:00:00", today: "2026-12-19" };
const GATE_FILE = "PROJECT-RELEASE-GATE.yaml";
const GATE_USES = `uses: ./.github/workflows/${GATE_FILE}`;
const STORE_WORKFLOWS = ["PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml", "PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml"];

function markedTemplates() {
  return readdirSync(TYPES_DIR, { withFileTypes: true }).filter((entry) => entry.isDirectory()).flatMap((entry) =>
    readdirSync(join(TYPES_DIR, entry.name)).filter((name) => name.endsWith(".yaml"))
      .map((name) => ({ name, path: join(TYPES_DIR, entry.name, name) }))
      .filter(({ path }) => hasReleaseGateMarker(readFileSync(path, "utf8"))));
}

// Job map of a workflow, parsed by PyYAML (the same parser the workflow permission guard uses)
function parseJobs(content) {
  const script = "import sys, json, yaml; print(json.dumps(yaml.safe_load(sys.stdin.read())['jobs']))";
  return JSON.parse(execFileSync("python3", ["-c", script], { input: content, encoding: "utf8" }));
}

function newFlutterRepo() {
  const cwd = mkdtempSync(join(tmpdir(), "projectops-release-gate-"));
  execFileSync("git", ["init", "-q", cwd]);
  writeFileSync(join(cwd, "pubspec.yaml"), "name: gate_app\nversion: 1.0.0+1\n");
  return cwd;
}

// Run the CLI in-process and collect what it prints to stderr
async function runCli(cwd, args) {
  const printed = [];
  const original = console.error;
  console.error = (...parts) => { printed.push(parts.join(" ")); };
  try {
    const exitCode = await run([...args, "--force", "--lang", "en"], { cwd, source: { type: "local", path: TEMPLATE_ROOT }, clock: FIXED_CLOCK });
    return { exitCode, stderr: printed.join("\n") };
  } finally { console.error = original; }
}

function setGate(cwd) {
  const versionYml = join(cwd, "version.yml");
  const text = readFileSync(versionYml, "utf8").replace(/^( {4}options:\n)/m, `$1      release_gate:\n        workflow: ${GATE_FILE}\n`);
  writeFileSync(versionYml, text);
}

function writeGateWorkflow(cwd) {
  mkdirSync(join(cwd, ".github", "workflows"), { recursive: true });
  writeFileSync(join(cwd, ".github", "workflows", GATE_FILE),
    "name: PROJECT-RELEASE-GATE\non:\n  workflow_call:\npermissions:\n  contents: read\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n");
}

const workflow = (cwd, name) => readFileSync(join(cwd, ".github", "workflows", name), "utf8");

test("the four store workflows carry the marker, and nothing else does", () => {
  assert.deepEqual(markedTemplates().map(({ name }) => name).sort(), [
    "PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml", "PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml",
    "PROJECT-REACT-NATIVE-EXPO-ANDROID-PLAYSTORE-CICD.yaml", "PROJECT-REACT-NATIVE-EXPO-IOS-TESTFLIGHT.yaml",
  ]);
});

for (const { name, path } of markedTemplates()) {
  test(`${name}: unchanged without a gate, gated and parseable with one`, () => {
    const raw = readFileSync(path, "utf8");
    assert.equal(substituteBranches(raw, { releaseGate: "" }, name), raw);
    const gated = substituteBranches(raw, { releaseGate: `./.github/workflows/${GATE_FILE}` }, name);
    const jobs = parseJobs(gated);
    const names = Object.keys(jobs);
    assert.deepEqual(names.slice(0, 2), ["release-gate", "release-gate-bypass"]);
    assert.equal(jobs["release-gate"].uses, `./.github/workflows/${GATE_FILE}`);
    assert.equal(jobs["release-gate"].secrets, "inherit");
    const gatedJob = jobs[names[2]];
    assert.deepEqual(gatedJob.needs, ["release-gate", "release-gate-bypass"]);
    assert.match(gatedJob.if, /^\$\{\{ !cancelled\(\) && \(needs\.release-gate\.result == 'success' \|\| needs\.release-gate-bypass\.result == 'success'/);
    // Jobs further down check their direct needs, so a skipped gate job up the chain cannot skip the release
    for (const jobName of names.slice(3)) {
      const job = jobs[jobName];
      if (!job.needs) continue;
      assert.match(job.if, /!cancelled\(\)|always\(\)/, `${name} ${jobName}: no explicit condition`);
    }
    // The raw template still parses with the marker as a comment
    assert.ok(parseJobs(raw));
  });
}

test("install with the gate, then template updates keep the key and the gate", async () => {
  const cwd = newFlutterRepo();
  try {
    assert.equal((await runCli(cwd, ["--mode", "full", "--type", "flutter"])).exitCode, 0);
    for (const name of STORE_WORKFLOWS) assert.ok(!workflow(cwd, name).includes(GATE_USES), `${name} is gated without a key`);

    setGate(cwd);
    writeGateWorkflow(cwd);
    const workflowsRun = await runCli(cwd, ["--mode", "workflows"]);
    assert.equal(workflowsRun.exitCode, 0);
    assert.doesNotMatch(workflowsRun.stderr, /Release gate:/);
    for (const name of STORE_WORKFLOWS) assert.ok(workflow(cwd, name).includes(GATE_USES), `${name} does not call the gate`);

    // full regenerates version.yml: the block must come back verbatim and the gate must stay
    const fullRun = await runCli(cwd, ["--mode", "full", "--type", "flutter"]);
    assert.equal(fullRun.exitCode, 0);
    assert.match(readFileSync(join(cwd, "version.yml"), "utf8"), new RegExp(`release_gate:\\n {8}workflow: ${GATE_FILE}`));
    for (const name of STORE_WORKFLOWS) assert.ok(workflow(cwd, name).includes(GATE_USES), `${name} lost the gate on update`);
    // Another update is a no-op for the gated files (no .bak churn)
    await runCli(cwd, ["--mode", "workflows"]);
    const leftovers = readdirSync(join(cwd, ".github", "workflows")).filter((file) => file.endsWith(".bak"));
    assert.deepEqual(leftovers, []);
  } finally { rmSync(cwd, { recursive: true, force: true }); }
});

test("a declared gate file that is missing is still called and reported", async () => {
  const cwd = newFlutterRepo();
  try {
    assert.equal((await runCli(cwd, ["--mode", "full", "--type", "flutter"])).exitCode, 0);
    setGate(cwd);
    const result = await runCli(cwd, ["--mode", "workflows"]);
    assert.equal(result.exitCode, 0);
    assert.match(result.stderr, new RegExp(`Release gate: version\\.yml release_gate\\.workflow names \\.github/workflows/${GATE_FILE}, which does not exist`));
    for (const name of STORE_WORKFLOWS) assert.ok(workflow(cwd, name).includes(GATE_USES));
    assert.match(readFileSync(join(cwd, "version.yml"), "utf8"), /release_gate:/);
  } finally { rmSync(cwd, { recursive: true, force: true }); }
});
