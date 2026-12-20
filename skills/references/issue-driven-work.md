# Issue-driven work (the principle behind every projectops skill)

> When to read: before starting work, before saying "done", and when you build a skill that touches work state.

## The principle

1. **Every piece of work has an issue.** It says why, what, the state, the evidence and what is left. No issue, no work.
2. **Chat is not a record.** A number, capture or decision that exists only in a session does not exist. Put it on the issue.
3. **Say what you did not check**, openly, in the result comment (`Not checked: ...`).
4. **Done means the result evidence is on the issue**, and the status label says so (one status label per issue; finished ones are closed).
5. **Work that waits for a person says so**: a status label (`status: feedback`, `status: needs review`) and one comment line that names the decision: `Decision needed: <question>`. A later `Decision made: <answer>` closes it.

The commands: `pro-github finish-issue` (state), `pro-github evidence-gaps` (closed work without evidence), `pro-report` (the report), `pro-pm` (the whole project: status, waiting, gaps, digest).

## The way of an issue

1. **Open**: problem, expected result, and **Done when**.
2. **Show first**: for anything visible, post mockups (`pro-ui-design`) before the code.
3. **Work**: branch from the issue comment; write on the issue only what was decided or found.
4. **Prove**: run it, capture it, mask private data (`evidence-attach.md`). A bug is repeated before the fix and the same steps are run after it. A skipped step stays listed with its reason.
5. **Close**: one result comment repeats the lines with their proof, then `pro-github finish-issue`. Larger changes: `pro-report`.

## Done when

1 to 5 lines under a `Done when` heading, each naming its proof:

```
## Done when
- [ ] The save button stores the form (proof: screenshot)
- [ ] The API answers under 200 ms (proof: number, log)
- [ ] Old clients keep working (proof: none, no old client left to try)
```

Proof words: `screenshot`, `gif`, `log`, `output`, `test`, `run`, `link`, `number` (give before and after, or a unit).
Korean, same order: heading `완료 조건`, `(증거: 화면, 영상, 로그, 출력, 테스트, 실행, 링크, 수치)`.

A named proof counts only in a **result comment**: the `pro-report` comment, or one whose first line or a heading says result, evidence, proof or verification (or their Korean words). So a mockup or a "before" picture never closes an issue.

Repeat the lines there as checkboxes: the newest result comment that does so decides. `- [ ]` is not done; `- [x]` is done when the named proof is found. A line it does not repeat is missing in `block`, a hint in `warn`.

| Kind | At the start | Proof at the end |
|---|---|---|
| Bug | steps, expected and real result, log with time and version | the same steps before and after |
| Screen or motion | picture of today, mockup | before and after pictures; a GIF or mp4 when it moves (`upload-image` takes mp4) |
| Server, API, CLI | request or command and today's answer | new output, test result, live log after a deploy |
| Speed, memory | numbers, device, how measured | the same measurement before and after |
| Release | what goes out | the public version seen from outside, the run link |
| Docs, settings | what is wrong | link to the result, or a command showing it works |
| Research | the question | the answer with sources, and the decision |

## The check

`pro-github finish-issue --outcome done` (and `issue-proof`, read-only) reads the comments, never the body. It prints each line with the comments that hold its proof. `version.yml` `metadata.template.options.evidence.level`: `warn` (default) warns and closes, `block` refuses with `evidence_missing`, `off` skips. A line that names no proof counts only when a result comment ticks it. Proof is matched by kind, not by meaning: a person still judges whether the picture shows that line. Without the section any evidence counts, as before. When nothing can be shown, say so in one line: `Evidence: none — <reason>`. A UI issue with no picture, GIF or video gets a `visual_evidence_recommended` warning (and `orchestra verify` the same); it is never refused for it (`evidence-attach.md`).

## How skills split the work

- **Static work is Python** (same input, same answer): collecting issues and PRs, duplicate candidates, status and evidence gaps, waiting lists, digest numbers, label plans. JSON out, tests without network.
- **Judgement is the harness** (`SKILL.md`): splitting loose talk into issues, priority with a reason, wording, what to ask the person, what counts as good evidence for this change.
- **Growth is memory**, by `memory-principles.md`, not a second memory system: relevant items arrive inside the CLI answer, the tool records what it verified itself, the agent writes a lesson only when the tool hints at it. A preference applies only after it was confirmed or seen twice, and the person can list, correct and delete items. Never secrets, never chat text.
