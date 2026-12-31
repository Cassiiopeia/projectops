# Issue-driven work (the principle behind every projectops skill)

> When to read: before starting work, before saying "done", and when you build a skill that touches work state.

## The principle

1. **Every piece of work has an issue.** It says why, what, the state, the evidence and what is left. No issue, no work.
2. **Chat is not a record.** A number, capture or decision that exists only in a session does not exist. Put it on the issue.
3. **Say what you did not check**, openly, in the result comment (`Not checked: ...`).
4. **Done means the result evidence is on the issue**, and the status label says so (one status label per issue; finished ones are closed).
5. **Work that waits for a person says so**: a status label (`status: feedback`, `status: needs review`) and one comment line that names the decision: `Decision needed: <question>`. A later `Decision made: <answer>` closes it.

The commands: `pro-github finish-issue` (state), `issue-proof` (each line's state), `resume` and `set-status` (where the work is), `defer-line` (move a line on), `pro-github evidence-gaps` (closed work without evidence), `pro-report` (the report).

These rules are the whole contract for a worker: a lead hands over an issue number and need not repeat them.

## The way of an issue

1. **Open**: problem, expected result, and **Done when**.
2. **Show first**: for anything visible, post mockups (`pro-ui-design`) before the code.
3. **Work**: branch from the issue comment; write on the issue only what was decided or found. Keep its Status section current at each milestone (§Status and resume).
4. **Prove**: run it, capture it, mask private data (`evidence-attach.md`). A bug is repeated before the fix and the same steps are run after it. A skipped step stays listed with its reason.
5. **Close**: one result comment repeats the lines with their proof, then `pro-github finish-issue`. It closes only when every line is proven or moved (§Line states and the close gate). Larger changes: `pro-report`.

## Done when

1 to 5 lines under a `Done when` heading, each naming its proof:

```
## Done when
- [ ] The save button stores the form (proof: screenshot)
- [ ] The API answers under 200 ms (proof: number, log)
- [ ] Old clients keep working (proof: none, no old client left to try)
```

Write the lines as a list. Sub-headings of a lower level (`### App` under `## Done when`) stay part of the section. A section with no readable list line refuses to close (`lines_missing`).

Proof words: `screenshot`, `gif`, `log`, `output`, `test`, `run`, `link`, `number` (give before and after, or a unit).
Korean, same order: heading `완료 조건`, `(증거: 화면, 영상, 로그, 출력, 테스트, 실행, 링크, 수치)`.

A named proof counts only in a **result comment**: the `pro-report` comment, or one whose first line or a heading says result, evidence, proof or verification (or their Korean words), or one that repeats the lines under a `Done when` heading with at least one ticked. So a mockup or a "before" picture never closes an issue.

Repeat the lines there as checkboxes: for each line the newest result comment that repeats it decides, so lines may be split over several comments. `- [ ]` is not done; `- [x]` is done when the named proof is found. A line it does not repeat is missing in `block`, a hint in `warn`.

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

`pro-github finish-issue --outcome done` (and `issue-proof`, read-only) reads proof from the comments, never the body (the body gives only the lines and their `Moved to` markers). It prints each line with the comments that hold its proof. `version.yml` `metadata.template.options.evidence.level`: `warn` (default) warns and closes, `block` refuses with `evidence_missing`, `off` skips. A missing "Done when" line refuses at `warn` and `block` (§Line states and the close gate). A line that names no proof counts only when a result comment ticks it. Proof is matched by kind, not by meaning: a person still judges whether the picture shows that line. Without the section any evidence counts, but `issue-proof` answers `unchecked_items`, not `proven`, while the body has open `- [ ]` items. A section with no list line reads each paragraph as one line. When nothing can be shown, say so in one line: `Evidence: none — <reason>`. A UI issue with no picture, GIF or video gets a `visual_evidence_recommended` warning (and `orchestra verify` the same); the issue as a whole is never refused for that, but its lines that name no proof want a picture or video (§Line states and the close gate, `evidence-attach.md`).

## Line states and the close gate

`issue-proof` gives every "Done when" line one state (`lines.proven|missing|deferred|moved`, and `state` on each `done_when.lines` row):

| State | When | Effect on `finish-issue --outcome done` |
|---|---|---|
| `proven` | its named proof is in a result comment (and it is ticked when it names none), or `(proof: none, reason)` | may close |
| `missing` | unticked, its named proof not found, or not repeated in any result comment (at `warn` such a line still counts as proven when every proof it names is found) | refuses with `lines_missing`, changes nothing, at `warn` and `block` |
| `deferred` | the newest result comment that repeats it does so as `- [ ] <line> — Deferred: <reason>` | keeps the issue open: `status: in progress`, `kept_open_deferred`, the lines and reasons in `summary` |
| `moved` | the issue line ends with `— Moved to #N`, or the newest result comment that repeats it says `Moved to #N` on it | may close |

```
## Result
- [x] The save button stores the form ![after](...)
- [ ] The Windows installer signs the binary — Deferred: needs a Windows device
- [x] Old clients keep working — Moved to #812
```

- **Picture first for UI**: in an issue that looks like a UI change (a `ui`/`design` label or title tag, a UI file, a screenshot or gif line), a line that names no proof also needs a picture or video in a result comment (`proof_default`).
- **Run it live**: a line is proven only by the kind it names, so a test result proves a `test` line, not a `screenshot`, `gif` or `run` line. When that proof cannot be had now (device off, no shared DB), mark the line Deferred with the reason instead of closing.
- **Move a deferred line**: `defer-line {owner} {repo} {number} --line N [--reason "..."] [--dry-run]` files a follow-up issue (the line, the reason, a link back; the parent's non-status labels and assignees) and appends `— Moved to #M` to that line of the parent. Without `--reason` it uses the line's `Deferred:` reason. Run `--dry-run` first: it prints the follow-up and the edited line.
- `finish-issue --post-result` also posts the per-line result comment (`## Result (per line)`) before it labels or closes; nothing is posted on a refusal. `--outcome in-progress` and `cancelled` never check lines.

## Status and resume

Any agent can pick an issue up from its number alone. The working agent keeps one Status section on the issue:

```
## Status
- Owner: worker-2 (Claude Code)
- Branch: 20261222_#812_title (worktree ../w812)
- Last step: per-line states in issue-proof
- Next step: close gate in finish-issue
- Blockers: none
- Updated: 2026-12-22T10:00:00Z
```

- Write it with `set-status {owner} {repo} {number} [--agent A] [--branch B] [--last S] [--next S] [--blockers S] [--as-comment] [--dry-run]` at each milestone (start, each finished piece, a blocker, a hand-over). Fields not given keep their value; `Updated` is set for you. Only the field lines are rewritten; notes, checklists and tables in the section stay. The default edits the issue body section (added at the end when missing); `--as-comment` posts it as a comment instead.
- Read it with `resume {owner} {repo} {number}`: `status.{owner,branch,last_step,next_step,blockers}`, `source` (`body` or `comment`), `updated`. **The newest wins**: the newest comment with a Status section (field lines, or a heading that is exactly `Status`) wins over the body section unless the body's `Updated` time is later. `code: no_status` when there is none.

## How skills split the work

- **Static work is Python** (same input, same answer): collecting issues and PRs, duplicate candidates, status and evidence gaps, waiting lists, digest numbers, label plans. JSON out, tests without network.
- **Judgement is the harness** (`SKILL.md`): splitting loose talk into issues, priority with a reason, wording, what to ask the person, what counts as good evidence for this change.
- **Growth is memory**, by `memory-principles.md`, not a second memory system: relevant items arrive inside the CLI answer, the tool records what it verified itself, the agent writes a lesson only when the tool hints at it. A preference applies only after it was confirmed or seen twice, and the person can list, correct and delete items. Never secrets, never chat text.
