---
type: issue-knowledge
id: "issue-1338"
title: "finish-issue looks for result evidence in comments through a kind registry; warn by default, a repo can block"
created: 2026-12-02
topics: ["pro-github", "pro-report", "evidence", "issue-state"]
status: active
related: []
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1338"
issues: [1338]
commits: ["eb8163e7", "bfbc445e", "30c1822e"]
capture_mode: "issue-end"
captured_at: "2026-12-02T12:31:40+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.127.0"
build_number: 
changed_modules: ["scripts", "skills", "src"]
main_files: ["scripts/common/evidence.py", "scripts/common/version_options.py", "skills/pro-github/scripts/pro_github/issue_evidence.py", "skills/pro-github/scripts/pro_github/commands/evidence_gaps.py"]
---

# Result evidence before an issue is closed

## Summary
Issues were closed with only a summary; the reader never saw what the agent saw. Closing as done now checks issue comments for evidence and the report template requires an Evidence section.

## Decisions
- **Registry, not regexes in finish-issue**: `EVIDENCE_KINDS` in `scripts/common/evidence.py`; a new kind is one entry. finish-issue, evidence-gaps and pro-report share it.
- **Warn by default** (owner: extensible, not strict). `version.yml` `metadata.template.options.evidence.level` = warn | block | off, `kinds` narrows; `--evidence-level` overrides one run.
- **Comments only**: the issue body describes the problem, so a bug screenshot there is not proof of the result.
- An explicit `Evidence: none — <reason>` (or `증거 없음: <이유>`) counts, so config or doc changes are not forced to fake a capture.

## Code pointers
- `scripts/common/evidence.py` > `find_evidence()`
- `skills/pro-github/scripts/pro_github/commands/finish.py` (`evidence_missing`)
- `skills/pro-report/references/output-template.md` (`## Evidence`)

## Cautions
- cancelled and in-progress outcomes never check.
- Level is read from the default branch on GitHub; an unreadable version.yml falls back to warn.

## Verification
- Real throwaway issue: block refused without a comment, passed after a reason line. Mocked cases 10/10. evidence-gaps on this repo: 12 of 20 recent done issues lack evidence.
