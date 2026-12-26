// Which branches start each installed workflow, and whether an update would change that. A changed branch silently
// moves releases and deploys (a repository whose GitHub default is develop had its release pipeline moved there)
import { existsSync, mkdtempSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runWorkflows } from "../commands/workflows.js";
import { copyPathSync, remove } from "./fsutil.js";

// { push: "main", pull_request: "develop,main" } for the events of the on: block that filter by branch
export function triggerBranches(content) {
  const block = String(content).replace(/\r\n/g, "\n").match(/^["']?on["']?:\s*\n((?:(?:[ \t]+.*|[ \t]*|#.*)\n)+)/m)?.[1] ?? "";
  const events = {};
  for (const section of block.split(/^(?= {2}[a-z_]+:)/m)) {
    const event = section.match(/^ {2}([a-z_]+):/)?.[1];
    const inline = section.match(/^\s+branches:\s*\[([^\]]*)\]/m)?.[1]?.split(",");
    const listed = section.match(/^\s+branches:\s*\n((?:\s+(?:-|#).*\n)+)/m)?.[1]?.split("\n").map((line) => line.match(/^\s*-\s*([^#]+)/)?.[1] ?? "");
    const names = (inline ?? listed ?? []).map((name) => name.trim().replace(/^["']|["']$/g, "")).filter(Boolean);
    if (event && names.length) events[event] = [...new Set(names)].sort().join(",");
  }
  return events;
}

// Branch filters that differ between the installed workflow and the one that would replace it
export function changedTriggerBranches(beforeDir, afterDir) {
  if (!existsSync(beforeDir)) return [];
  return readdirSync(beforeDir).filter((name) => /\.ya?ml$/.test(name) && existsSync(join(afterDir, name))).flatMap((name) => {
    const before = triggerBranches(readFileSync(join(beforeDir, name), "utf8"));
    const after = triggerBranches(readFileSync(join(afterDir, name), "utf8"));
    return Object.keys(before).filter((event) => after[event] && after[event] !== before[event])
      .map((event) => ({ file: name, event, before: before[event], after: after[event] }));
  });
}

// Run the workflow install on a copy first: the repository is not touched until the answer is known
export function findTriggerBranchChanges({ context, tempDir, targetRoot }) {
  const sandbox = mkdtempSync(join(tmpdir(), "projectops-branch-check-"));
  try {
    for (const entry of [".github", "version.yml"]) {
      if (existsSync(join(targetRoot, entry))) copyPathSync(join(targetRoot, entry), join(sandbox, entry));
    }
    runWorkflows({ ...context }, tempDir, sandbox);
    return changedTriggerBranches(join(targetRoot, ".github", "workflows"), join(sandbox, ".github", "workflows"));
  } finally {
    remove(sandbox);
  }
}
