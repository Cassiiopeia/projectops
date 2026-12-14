---
type: issue-knowledge
id: "issue-1450"
title: "Issue helper comment language is an opt-in option"
created: 2026-12-15
topics: ["issue-helper", "i18n"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1450"
capture_mode: "issue-end"
captured_by: "pro-brain"
project: "projectops"
issue: 1450
commit_head: "c5ae7203"
---

# Issue helper comment language is an opt-in option

## Decision
- `--issue-comment-language repo|auto|en|ko`; `repo` is the default and leaves the comment unchanged.
- `auto` reads the title first (Hangul means Korean), without its `[tags]`.

## Why
- An update alone must not change the text in user repositories.

## Cautions
- `### 브랜치` is a machine contract: the app build trigger and PR preview workflows parse it. A translated heading must keep that block in a hidden comment.
- The new key is a top-level template option, not part of `issue_helper`, so the installer can write and keep it.
