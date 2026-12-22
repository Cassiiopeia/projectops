import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// A bare "<default branch>" in the generated options table was parsed as an
// HTML tag and broke the VitePress docs build (#1700). Prose "<" must be
// rendered as an entity in both language pages.
for (const rel of ["docs/en/cli.md", "docs/CLI.md"]) {
  test(`${rel}: generated options block has no raw "<" in prose`, () => {
    const text = readFileSync(join(root, rel), "utf8");
    const block = text.split("<!-- generated: options -->")[1]?.split("<!-- /generated -->")[0] ?? "";
    assert.ok(block, "generated block not found");
    assert.ok(block.includes("&lt;default branch>"), "placeholder should be escaped");
    assert.ok(!block.includes("<default branch>"), "raw placeholder leaked into the docs");
    // No other bare "<word" outside code spans / entities
    const stripped = block.replace(/`[^`]*`/g, "").replace(/&lt;/g, "");
    assert.ok(!/<[a-z]/i.test(stripped), "bare HTML-like tag in generated block");
  });
}
