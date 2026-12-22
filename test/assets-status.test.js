import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { acquireTemplate } from "../src/core/assets.js";

// The clone is silent and synchronous; the status lines are what keeps the
// terminal from looking frozen while the template downloads.
test("acquireTemplate announces start and finish", () => {
  const root = mkdtempSync(join(tmpdir(), "po-assets-"));
  const source = join(root, "source");
  mkdirSync(join(source, ".github"), { recursive: true });
  writeFileSync(join(source, "version.yml"), "version: 1.0.0\n");
  const tempDir = join(root, "temp");
  const messages = [];
  acquireTemplate({ tempDir, source: { type: "local", path: source }, onStatus: (m) => messages.push(m) });
  assert.equal(messages.length, 2);
  assert.match(messages[0], /Copying projectops template/);
  assert.match(messages[1], /Template ready \([\d.]+s\)/);
  assert.ok(existsSync(join(tempDir, "version.yml")));
});

test("acquireTemplate skips status when the template is already cached", () => {
  const root = mkdtempSync(join(tmpdir(), "po-assets-"));
  const tempDir = join(root, "temp");
  mkdirSync(join(tempDir, ".github"), { recursive: true });
  const messages = [];
  acquireTemplate({ tempDir, source: { type: "git" }, onStatus: (m) => messages.push(m) });
  assert.deepEqual(messages, []);
});
