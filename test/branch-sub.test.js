import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { substituteBranches } from "../src/core/branch-sub.js";

// 예약 실행에는 push 브랜치가 없으므로 실제 템플릿의 체크아웃 대상을 검증한다.
for (const [defaultBranch, deployBranch, deployTriggerBranch, expected] of [
  ["main", "develop", "", "main"],
  ["main", "main", "deploy", "deploy"],
  ["main", "develop", "release", "release"],
  ["master", "develop", "", "master"],
  ["develop", "main", "", "develop"],
  ["develop", "develop", "main", "main"],
]) {
  test(`queue checkout: ${defaultBranch}/${deployBranch}/${deployTriggerBranch} -> ${expected}`, () => {
    for (const type of ["flutter", "react-native-expo"]) {
      const name = `PROJECT-${type.toUpperCase()}-IOS-STORE-QUEUE.yaml`;
      const raw = readFileSync(new URL(`../.github/workflows/project-types/${type}/${name}`, import.meta.url), "utf8");
      const branches = { defaultBranch, deployBranch, deployTriggerBranch };
      const rendered = substituteBranches(raw, branches, name);
      assert.equal(rendered.match(/ref: refs\/heads\/(\S+)/)?.[1], expected);
      assert.equal(substituteBranches("ref: refs/heads/main", branches, "other.yaml"), "ref: refs/heads/main");
    }
  });
}
