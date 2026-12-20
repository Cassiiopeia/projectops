# cleanup — shrink a tangled project, same behavior

> When to read: "this got tangled", "shrink it", "big cleanup", "too much code for what it does" (Korean: "꼬였어", "줄여줘", "대청소", "코드가 너무 많아").

Goal: the same behavior in far less code. Subtract before adding. One plan, one approval, then slice by slice.
Refactor fixes one item; cleanup questions the whole shape first, then runs refactor's safety steps on every slice.

## 1. Find the real intent

Read what the project was asked to do, newest first, with more weight on recent requests:
issues and PRs (`pro-github`), `git log --format=%s -200`, `CLAUDE.md`/`AGENTS.md`, README, and the current conversation.
Write the real goal in at most 3 sentences. Anything built that the goal does not need is a cut candidate.

## 2. Step back, then doubt

- Look up how strong practitioners solve this kind of app or library (framework docs, well-known repos). Sketch 2–3 shapes; pick the one that **removes the most work**, not the one closest to today's code.
- List the big earlier decisions (dependencies, layers, state management, feature flags, custom infrastructure). Rank the ones worth reconsidering, each with what it costs today.
- Facts: `detect`, `scan PATH --limit 50`, `deps`, `cochange`, `copies` (same reading rules as `audit.md` §2).

## 3. Measure before

Count owned code lines and files (`git ls-files` minus scan's `excluded`; production and tests apart), plus dependency count. Record `scan PATH --record`.
Pick 1–3 behaviors that prove the app still works (a total, a response, a screen) and pin them as in `refactor.md` §2.

## 4. First reply (one message, then stop)

Summary first, numbered, plain words, real numbers:

1. Real goal (≤ 3 sentences)
2. Doubts: decisions to reconsider, ranked
3. Missing: what the goal needs and the code lacks
4. Directions: the 2–3 shapes and the one chosen
5. Cut plan: what goes, what merges, lines/files/dependencies before → expected after
6. Verified vs guessed: what was run or read, and what is assumed
7. Questions, batched
8. Last line: "Fix all of this?"

No code changes before the answer. Deleting files, data, migrations or public API/contract names (`contract` tag) are named one by one in the plan.

## 5. After "fix all" — slice by slice

For each slice of the plan, smallest first, end to end:
delete dead code → merge copies into one place → rewrite the rest shorter → run tests and the pinned behaviors.
A slice that changes a pinned behavior is reverted, not explained away. No new dependencies unless the plan said so.

## 6. Prove and seal

- Measure again with the same rule as §3; report before → after and the pinned results side by side.
- Separate verified from guessed in the report; list what could not be done and why.
- Seal as `refactor.md` §5 (rules for common points, `ledger freeze`/`tighten`), and run the wide review of `refactor.md` §6 on the whole diff.
- Commit the way the repo commits (type `refactor`), one commit per slice.
