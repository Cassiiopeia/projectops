# Lean harness guide

> When to read: before writing or reviewing any SKILL.md, reference or hook (CREATE Phase 3, REVIEW Phase 2, IMPROVE Phase 2).

Current models judge well on their own. Scaffolding written for older models now costs tokens and often lowers results:
forced verification passes, forced reasoning formats, shouted rules and forced delegation each made runs dearer
without making them better, and removing them kept or raised quality. Each line of a skill has to earn its place.

## Seven rules

| # | Rule | In practice |
|---|---|---|
| 1 | Leave judgment to the model | State the goal, the constraint and why. Do not script how to think, which order to reason in, or what to write before acting |
| 2 | Meters instead of rules | Show the number the agent needs (tokens left, files changed, time spent, attempts) instead of a rule about it. A visible limit beats a hidden one |
| 3 | No forced checks or delegation | No "double-check", "re-read what you wrote", "verify with a sub-agent", "repeat until 0 violations". Delegate when the work is long or parallel, not by rule |
| 4 | Plain tools before wrappers | bash, git, grep, SQL and the repo's own CLI first. Add a script only for work repeated on every call or that must be exact |
| 5 | Start from the intent | Open with what the user is trying to get and when the skill is done. Steps come after, and only the non-obvious ones |
| 6 | Subtract first | Before adding a line, look for one to remove. At equal results the shorter skill wins |
| 7 | Keep the real gates | Safety, permissions, secrets and irreversible actions (deploy, delete, publish, money, store review, force push) keep their approval step, written in plain words with the reason |

## Tone

- Normal case. No ALL CAPS words (`MUST`, `NEVER`, `CRITICAL`, `IMPORTANT`) and no warning emoji (⚠️ 🔒 ❗): they raise cost and add no accuracy. A rule with its reason is followed better than a shouted one.
- One reason per rule, in a short clause: "never force push (it deletes other sessions' commits)".
- Bold only for the few real gates, so they stand out.

## What stays

Checks against the outside world stay: tests, a real run, proof on the issue, the owner's approval. They measure reality; a self-check only repeats the model's own view.

## Counting it in a review

No test enforces this (tests slow every change down). The meter counts it and the reviewer judges each hit:

```bash
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py skill-creator measure --skill <name>        # one skill, with hit lines
PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py skill-creator measure                       # every skill, a table
```

A quoted example (like the list above) or a literal string a tool prints is fine: add its pattern with the reason to `scripts/harness_rules.json` `allowed` so the meter stops listing it. Change thresholds in the same file.

## Measuring a change

A trim passes when 3 fixed requests give the same or better result with fewer tokens, each run in a fresh sub-agent before and after (`size_rule.md`).
