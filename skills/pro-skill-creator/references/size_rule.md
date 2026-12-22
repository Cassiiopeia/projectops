# Size rule: judge a skill by what it costs

Read in CREATE Phase 4, REVIEW Phase 2 and IMPROVE. Sources: Claude Code skills docs, Agent Skills spec (500 lines, 5,000 tokens, references one level deep), SkillsBench (compact and standard files gain more than long ones). Target and the question below are ours.

| Limit | Value | Why |
|---|---|---|
| `SKILL.md` hard | 5,000 tokens (about 20,000 characters) | After a compaction Claude Code re-attaches only the first 5,000 tokens of a skill; the rest is lost |
| `SKILL.md` target | 2,500 tokens (about 10,000 characters) | Above it, ask what moves to a reference |
| `SKILL.md` outer | 500 lines | Lines alone do not decide: count characters too |
| `description` | main use first, 300 characters | Both tools cut the list of descriptions when it is full |

Count: `projectops_cli.py skill-creator measure --path <skill folder>` (characters divided by 4 until a real tokenizer count exists; thresholds in `scripts/harness_rules.json`).

## What stays

1. Safety, permission and data rules, word for word, at the top, inside the part that survives a compaction.
2. Our commands, traps, formats and decisions: what the agent cannot know or infer.
3. One line per reference: "read X if Y happens", never a bare "see references/".

## Per line: would the agent get this wrong without it?

No: cut it. This includes self-check lines ("double-check", "verify with a sub-agent"), shouted MUST/ALWAYS (give the reason instead) and text written for older models. Checks against the outside world (tests, a real run, proof on the issue) and the owner's approval gates stay: they are project rules.

A command that prints the next step beats text that explains it; command output stays short by default.

## Pass = same or better result with fewer tokens

Review: take 3 fixed requests, run each in a fresh sub-agent before and after (same model, with the skill), compare steps and questions. Report characters, tokens and model in one table. A line whose removal changed a result goes back.
