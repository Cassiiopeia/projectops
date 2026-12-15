// Completion summary screen: the exact text per mode and per notice, in both languages.
// Guards splitting printSummary into sections: the output must not change (#1489).
// Golden file: test/fixtures/print-summary.golden.txt (regenerate with UPDATE_GOLDEN=1 only when the screen is meant to change).
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { printSummary } from "../src/ui/summary.js";
import { withLang } from "../src/i18n/index.js";

const GOLDEN_PATH = fileURLToPath(new URL("./fixtures/print-summary.golden.txt", import.meta.url));

const BASE = {
  types: ["spring", "flutter"], version: "1.2.3",
  counters: { workflows: 3, workflowFiles: ["PROJECT-COMMON-A.yaml", "PROJECT-SPRING-B.yaml", "PROJECT-FLUTTER-C.yaml"], utilModules: 2 },
};
const NOTICES = {
  skippedConflicts: [{ filename: "PROJECT-COMMON-A.yaml", added: 3, removed: 1, incoming: "/tmp/in/A.yaml" }, { filename: "PROJECT-X.yaml" }],
  replacedBak: ["PROJECT-COMMON-B.yaml"],
  semverAutoNewlyOn: true,
  storeLocalesHint: { locales: ["ko", "en"] },
  notInstalled: [{ filename: "PROJECT-N.yaml", reason: "deleted", incoming: "/tmp/in/N.yaml" }, { filename: "PROJECT-M.yaml", reason: "missing-branch" }],
  branchSynced: ["PROJECT-S.yaml"],
  unappliedBranches: [{ kind: "deploy", branch: "release", reason: "missing-on-remote", files: ["a.yaml", "b.yaml"] }, { kind: "deploy-trigger", branch: "prod", reason: "missing-on-remote", files: [] }],
  legacyLeftover: [{ file: "OLD.yaml", replacedBy: "NEW.yaml" }, { file: "OLD2.yaml" }],
  defaultBranch: "main",
};
const VERIFICATION = {
  unresolved: Array.from({ length: 12 }, (_, i) => ({ filename: `f${i}.yaml`, line: i + 1, token: `{{T${i}}}` })),
  secrets: new Map([["A_SECRET", ["x.yaml"]], ["B_SECRET", ["x.yaml", "y.yaml", "z.yaml"]]]),
};
const BRANCH_RESULTS = [
  { status: "created", base: "main" }, { status: "skipped" },
  { status: "failed", reason: "no remote", manualCommand: "git push -u origin develop" },
];

// Each case: name, mode, ctx, whether README.md exists in the target
const CASES = [
  ["full all notices", "full", { ...BASE, ...NOTICES, verification: VERIFICATION, codeReviewCoderabbit: true, logFile: "log/run.log", traceFile: "log/run.trace", migrationGuidePath: "docs/guide.md" }, true],
  ["full minimal no readme", "full", { ...BASE, counters: { workflowFiles: [] }, types: ["basic"], aiPrSummary: false, verification: { unresolved: [] } }, false],
  ["version", "version", { ...BASE }, true],
  ["workflows", "workflows", { ...BASE, types: ["react-native", "react-native-expo"] }, true],
  ["issues", "issues", { ...BASE }, true],
  ["skills", "skills", { ...BASE }, true],
  ["no ctx details", "full", {}, true],
  ["branch ready", "full", { ...BASE, deployBranch: "dev", deployBranchReady: true }, true],
  ["branch is default", "full", { ...BASE, deployBranch: "main", defaultBranch: "main" }, true],
  ["branch missing with flag hint", "full", { ...BASE, deployBranch: "dev", shouldSuggestCreateBranchFlag: true }, true],
  ...BRANCH_RESULTS.map((developmentBranchResult, index) => [`branch result ${index}`, "full", { ...BASE, developmentBranchResult }, true]),
];

function renderAll(targetWithReadme, targetWithoutReadme) {
  const out = [];
  for (const lang of ["en", "ko"]) {
    for (const [name, mode, ctx, hasReadme] of CASES) {
      const lines = [];
      withLang(lang, () => printSummary({ ...ctx, mode }, hasReadme ? targetWithReadme : targetWithoutReadme, (line) => lines.push(line)));
      out.push(`===== ${lang} / ${name} =====\n${lines.join("")}`);
    }
  }
  return out.join("\n");
}

test("printSummary: every mode and notice renders the recorded text", () => {
  const withReadme = mkdtempSync(join(tmpdir(), "po-summary-"));
  const withoutReadme = mkdtempSync(join(tmpdir(), "po-summary-"));
  try {
    writeFileSync(join(withReadme, "README.md"), "# x\n");
    // util wizard folders listed by the screen: one per type that has a folder
    mkdirSync(join(withReadme, ".github/util/flutter/testflight-wizard"), { recursive: true });
    mkdirSync(join(withReadme, ".github/util/spring/db-wizard"), { recursive: true });
    const actual = renderAll(withReadme, withoutReadme).replaceAll(withReadme, "<ROOT>").replaceAll(withoutReadme, "<ROOT>");
    if (process.env.UPDATE_GOLDEN) writeFileSync(GOLDEN_PATH, actual);
    assert.ok(existsSync(GOLDEN_PATH), "golden file missing: run once with UPDATE_GOLDEN=1");
    assert.equal(actual, readFileSync(GOLDEN_PATH, "utf8"));
  } finally {
    rmSync(withReadme, { recursive: true, force: true });
    rmSync(withoutReadme, { recursive: true, force: true });
  }
});

test("printSummary: on a terminal the same text is written to stderr with color codes", () => {
  const [, mode, ctx] = CASES[0];
  const plainLines = [];
  withLang("en", () => printSummary({ ...ctx, mode }, ".", (line) => plainLines.push(line)));
  const colorChunks = [];
  const realWrite = process.stderr.write;
  const realIsTty = process.stderr.isTTY;
  process.stderr.write = (chunk) => { colorChunks.push(String(chunk)); return true; };
  process.stderr.isTTY = true;
  try {
    withLang("en", () => printSummary({ ...ctx, mode }, "."));
  } finally {
    process.stderr.write = realWrite;
    process.stderr.isTTY = realIsTty;
  }
  const colored = colorChunks.join("");
  assert.match(colored, /\u001b\[1;33m/);
  assert.equal(colored.replace(/\u001b\[[0-9;]*m/g, ""), plainLines.join(""));
});
