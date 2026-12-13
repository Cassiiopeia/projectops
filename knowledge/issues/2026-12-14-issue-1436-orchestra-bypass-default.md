---
type: issue-knowledge
id: "issue-1436"
title: "Orchestra workers start without permission prompts by default"
created: 2026-12-14
topics: ["orchestra", "permissions"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1436"
capture_mode: "issue-end"
captured_by: "pro-brain"
project: "projectops"
issue: 1436
commit_head: "f1372eea"
---

# Orchestra workers start without permission prompts by default

## Decision
- `workers.permissions` defaults to `bypass`; `runtime-default` opts out. A shared `version.yml` can only tighten it.
- Safety rules are line 13 of the worker brief.

## Why
- The owner does not want to approve every worker command.

## Cautions
- The brief rules are instructions to the model, not enforcement.
- Orca has no permission flag (checked on 1.4.304): it adds its own `agentDefaultArgs`. An in-process sub-agent follows the lead's mode.
- Remote workers exist only on the #1432 branch, which still defaults them to `auto`.
