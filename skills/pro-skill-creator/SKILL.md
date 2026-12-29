---
name: pro-skill-creator
description: Create, review or improve a standard skill. Classifies intent as create/review/improve, then runs the matching phases. Use for 'make a skill', 'review this skill', 'improve this skill'.
version: 2.5
---

# Skill Creator

The user wants to make a new skill, or review or improve an existing one. On invocation, decide the mode (§1), register that mode's phases with `TaskCreate`, and start at its first phase without writing analysis first. Each phase ends at its exit condition; do not move on before it is met.
Decision rules: if unclear, ask right away (one question per message, never again for what was already given); confirm risky work before running it. Talk to the user in the user's language (or the configured `language` preference).

## Where to read

| What you are doing | Details |
|---|---|
| CREATE Phase 0 — agree on scope, approach, boundaries | `references/phase0_brainstorming.md` |
| CREATE Phase 1 — define the 6 slots, automatic inference | `references/phase1_slots.md` |
| CREATE Phase 2 — one-question-at-a-time format | `references/phase2_question_format.md` |
| Writing or reviewing any skill text — judgment to the model, meters instead of rules, no forced checks, keep real gates | `references/harness_guide.md` |
| CREATE Phase 3 · IMPROVE Phase 2 — meta principles, body skeleton (§4), the Python CLI 3-layer standard for new skills | `references/meta_principles.md` |
| Attaching official troubleshooting knowledge to a skill (`troubleshooting/`, `known_fix` in failure responses) | `references/meta_principles.md` §3 |
| CREATE Phase 4 · REVIEW Phase 2 — 8-principle checklist | `references/phase4_checklist.md` |
| Any size or token question (create, review, improve) — limits, what stays, before/after proof | `references/size_rule.md` |
| CREATE Phase 5 advanced — quantitative optimization with the official `run_loop.py` | `references/trigger_optimization.md` |
| CREATE Phase 6 · IMPROVE Phase 4 — standard report format | `references/phase6_report_format.md` |
| Full REVIEW · IMPROVE procedure | `references/review_improve.md` |
| When stuck — failure patterns | `references/anti_patterns.md` |
| config / Python CLI skeleton | `templates/config.json.example` · `templates/python_cli_script.py` |

## Measure first

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py skill-creator measure [--skill <name> ...] [--path <skill folder>]` shows per skill: size against the target, shouted lines, forced self-checks, orphan references, long descriptions (one skill: with the hit lines). It is a meter, not a gate: judge each hit with `references/harness_guide.md`, fix it, or add the pattern with its reason to `scripts/harness_rules.json` `allowed`. Thresholds live in that file; `--rules FILE` overrides keys. Run it at the start of every REVIEW and IMPROVE, after CREATE Phase 3, and over all skills (no `--skill`) when asked to review everything.

`skill-creator check [--repo <path>]` is the same meter as a gate for CI (hard limit, `skill-size.allow` growth, long description, broken link fail; target, growth since the last tag and deep references warn). `skill-creator install-ci --repo <path>` adds that workflow to another repo with skills.

## 0. Hard constraints

These hold in every phase and mode; if one is broken, say so and fix it.

| ID | Rule | Why it matters |
|----|------|-----------|
| H1 | At most 1 question per message | With several questions, the user answers one or two, and the agent reads the rest as "declined" and proceeds on wrong guesses. |
| H2 | Never ask again for information the user already gave | It is the agent's failure to extract it, and trust is lost. |
| H3 | No real domains, IPs, emails, employee IDs or company names in the SKILL.md body | When the skill moves to another project, someone else's details are baked in. Use placeholders. |
| H4 | Values that differ per user go in a separate config, not in SKILL.md | PEM keys, PATs and accounts differ per teammate; personal values in a shared document collide. |
| H5 | Explain a technical term in one line the first time it appears | Users who get stuck on a term stop using the skill. |
| H6 | Give UI directions down to the menu path and field name ("Control Panel → External Access → DDNS tab → Hostname column") | "Find it there" is useless once the UI changes. |

The remaining 2 principles (automatic inference first, flexible input) are enforced by the Phase 1 procedure.

## 1. Determine the mode

| Mode | Example utterances | Go to |
|------|----------------|-----------|
| **CREATE** | "make a skill", "turn this task into a skill", "add a skill for ~" | §2 |
| **REVIEW** | "review this skill", "anything to fix?", "evaluate it", "check it" | `references/review_improve.md` |
| **IMPROVE** | "apply the review results", "fix only items 1~4", "improve the skill + an existing skill named" | `references/review_improve.md` |

Priority: (1) a specific existing skill path + "review"/"check" → REVIEW; (2) an existing skill path + "improve"/"fix" → IMPROVE; (3) neither, and a new capability is proposed → CREATE; (4) unclear → ask once: "Should I create a new one, or review/improve an existing skill?"

## 2. CREATE mode — create a new skill

Phases: 0 Brainstorming (what to build and why) · 1 Absorb intent + automatic extraction · 2 Ask only for missing information, one at a time · 3 Write SKILL.md (+ config/scripts) · 4 8-principle review + size · 5 Trigger utterance check · 6 Report + agreement · 7 Check real invocation.

### Phase 0 — Brainstorming

- Goal: agree on scope, approach, boundaries and the relation to existing skills. Output: a one-line agreement on "what to build" + the chosen approach.
- Exit condition: scope is right / 1 approach chosen / boundaries clear / overlap resolved (all 4) → Phase 1.
- It can be short but is not skipped: five minutes of design decides the quality of hundreds of calls. Procedure, the format for presenting 2~3 approaches, and scope criteria: `references/phase0_brainstorming.md`.
- Skip it only when the user already stated scope, approach and the relation to existing skills; say in one line "Skipping Phase 0 because: ~".

### Phase 1 — Absorb intent + automatic extraction

- Keep a status table of the 6 slots `purpose`, `triggers`, `inputs`, `outputs`, `auto_extract`, `pain_points` in memory only (definitions and inference rules: `references/phase1_slots.md`).
- Exit condition: all 6 are "has value" or "inferable". 0 empty slots → Phase 3 / 1 or more → Phase 2.
- Show the user only a one-line summary of the intent and confirm "Did I understand this right?"; the whole slot table overwhelms them.

### Phase 2 — Ask only for missing information, one at a time

One message = one slot (`references/phase2_question_format.md`). If the user answers several slots at once, take them all and re-check only the empty slots. If no slot is empty, skip this phase.

### Phase 3 — Write SKILL.md (+ config/scripts)

- Output: SKILL.md (required) + config.json.example (optional) + scripts/ (optional). Exit condition: the files exist and the required sections are present.
- Frontmatter: `name` and `description` required, `version` recommended. Body skeleton: `references/meta_principles.md` §4.
- Write the new skill's prose in English by default (frontmatter `description`, headings and body). If its users speak another language, add their trigger phrases next to the English ones in `description` and "When to use", and tell the skill to reply in the user's language. Use another language for the prose only when the user asks for it.
- For scripts or a config, copy `templates/config.json.example` (the standard for separating accounts and URLs into settings) and `templates/python_cli_script.py` (stdlib CLI skeleton: UTF-8 console, SSL opt-out, structured errors). Python calls follow the 3-layer standard and the router form "find the scripts once, reuse `"{PYTHON}" "{SCRIPTS}/x_cli.py"`" → `references/meta_principles.md` §2.
- How to write (give reasons, prefer multiple choice, length matched to complexity, confirm section by section, go back when needed): `references/meta_principles.md` §1.

### Phase 4 — 8-principle review + size

Check the file as written against `references/phase4_checklist.md` (one line per principle) and run `measure --path <skill folder>` against `references/size_rule.md` (5,000 tokens hard, 2,500 target). Fix what fails.

### Phase 5 — Trigger utterance check

The agent simulates this without a separate CLI: 3 should-trigger utterances a user would really say (without naming the skill) and 2 should-not-trigger nearby topics. For each, "would I call this skill from the description alone?" If any is wrong, fix the description. Quantitative optimization (the official `run_loop.py`) is optional: `references/trigger_optimization.md`.

### Phase 6 — Report to the user + agreement

Use the format in `references/phase6_report_format.md`.

### Phase 7 — Check real invocation behavior (strongly recommended)

Offer "Shall we invoke it once now to test it?": using it immediately exposes missing description triggers, script errors and config mismatches. If the user says "later", skip it.

## Shared references

| Document | Read when |
|---|---|
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/skill-authoring.md` | When writing or editing skill docs: path rules, what goes where |
| `../references/mcp-subcommand-rules.md` | When the skill needs a Python CLI subcommand |
| `../references/memory-principles.md` | When the skill stores and recalls knowledge for next time (memory, troubleshooting entries) |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-skill-creator`.
Keys for this skill: the common `language`, `tone`, `rules` only.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.
