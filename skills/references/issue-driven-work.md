# Issue-driven work (the principle behind every projectops skill)

> When to read: before starting work, before saying "done", and when you build a skill that touches work state.

## The principle

1. **Every piece of work has an issue.** It says why, what, the state, the evidence and what is left. No issue, no work.
2. **Chat is not a record.** A number, capture or decision that exists only in a session does not exist. Put it on the issue.
3. **Say what you did not check**, openly, in the result comment (`Not checked: ...`).
4. **Done means the result evidence is on the issue**, and the status label says so (one status label per issue; finished ones are closed).
5. **Work that waits for a person says so**: a status label (`status: feedback`, `status: needs review`) and one comment line that names the decision: `Decision needed: <question>`. A later `Decision made: <answer>` closes it.

The commands: `pro-github finish-issue` (state), `pro-github evidence-gaps` (closed work without evidence), `pro-report` (the report), `pro-pm` (the whole project: status, waiting, gaps, digest).

## Evidence

Result evidence is on the issue, and the report explains it. `finish-issue --outcome done` looks for it in the issue comments, not the body (kinds in `scripts/common/evidence.py`). The repo's `version.yml` `metadata.template.options.evidence.level` decides what happens without it: `warn` (default) warns and closes, `block` refuses with `evidence_missing`, `off` skips. When nothing can be shown, the report says so in one line: `Evidence: none — <reason>`.

| Change type | Acceptable evidence |
|---|---|
| UI or app change | Capture or recording of the final state |
| Deploy or release | Workflow run link plus a capture or response showing the live result |
| Backend or API | Log excerpt, or request and response |
| Workflow or CI | Run link of a passing run |
| Docs or config only | Diff link or the command output that proves it |

  How to pick, mask and upload: `evidence-attach.md`.

## How skills split the work

- **Static work is Python** (same input, same answer): collecting issues and PRs, duplicate candidates, status and evidence gaps, waiting lists, digest numbers, label plans. JSON out, tests without network.
- **Judgement is the harness** (`SKILL.md`): splitting loose talk into issues, priority with a reason, wording, what to ask the person, what counts as good evidence for this change.
- **Growth is memory**, by `memory-principles.md`, not a second memory system: relevant items arrive inside the CLI answer, the tool records what it verified itself, the agent writes a lesson only when the tool hints at it. A preference applies only after it was confirmed or seen twice, and the person can list, correct and delete items. Never secrets, never chat text.
