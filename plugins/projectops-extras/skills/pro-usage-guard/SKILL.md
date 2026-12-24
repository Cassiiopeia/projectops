---
name: pro-usage-guard
description: "Read usage limits of every AI coding tool profile on this machine (Claude Code folders, Codex, Antigravity, Cursor, Copilot...) and answer go/stop from the owner's rules before work is handed to a profile. Use for 'how much usage is left', 'check before dispatch', 'use b only up to 80% on weekdays'."
---

# Usage guard

## When to use

- "How much of my Claude / Codex limit is left?", "show usage for every account", "when does it reset?"
- Before handing work to a session or spawning a sub-agent (Paseo, Orca, Claude Code orchestration), and when starting orchestration of several sessions: is this profile allowed now? (Orchestrator procedure, step 0)
- Rules in the user's words: "use b only up to 80% on weekdays 9 to 18", "keep 10% of the weekly limit on main", "if it resets in 30 minutes, ignore the cap".
- Choosing the best allowed profile for a model (`pick --model <model>`: model rules plus usage rules > `selected`, `selected_agents`). Launching the worker stays with Paseo, Orca or the agent.

**The CLI reads usage and applies rules. You turn the user's words into commands and relay the answer.**
Reply in the user's language and pass `--lang ko` (or `en`) so `summary`, labels and hints match it.

**Not a public API.** Usage comes from the same private endpoints and CLIs that Orca and Paseo read
(`api.anthropic.com/api/oauth/usage`, `chatgpt.com/backend-api/wham/usage`, `agy -p /usage`, ...). Fields are read
defensively; a changed answer shows as `parse_error`. Say so if the user relies on exact numbers.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py usage-guard <command> [args]` (Windows: `python`). Later blocks write `{PYTHON} {SCRIPTS}/usage_cli.py` for this entry point.
If that file is missing or answers `scripts_not_found` or `bad_args`, find the scripts with the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-usage-guard`) and call `usage_cli.py` directly.

Output is always JSON (`ok`, `code`, `summary`, `next`); `--brief` keeps only the summary keys.

| You want | Command |
|---|---|
| Usage table, provider x profile (plan, % per window, local reset time, "1h 49m" left, weekly date and weekday) | `status [--profile A ...] [--provider P]` — show `table_markdown` |
| May this profile take work now? | `check --profile A` / `check --agent paseo:claude-b` / `check --all` |
| Exit code for a scheduler precheck (0 only on `go`, 3 on stop or unknown) | `check --profile A --exit-code` |
| Check with model policy and model weekly window | `check --profile A --model opus5.5` |
| Pick best allowed profile for a model (returns Paseo/Orca agent names too) | `pick --model sonnet5.5 [--profiles a,b] [--provider claude]` |
| Same answer at another moment (rules only; usage stays current) | `check --profile A --at 2026-12-04T10:00` |
| Profiles found on this machine, their aliases, where the login is (keychain, file, env, none) | `profiles list` |
| Which profile a config folder is | `profiles current --provider claude --folder ~/.claude` |
| Name a profile | `profiles alias --profile claude:.claude-b --alias b` |
| A folder the scan misses (another `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `KIMI_CODE_HOME`) | `profiles add --provider claude --path ~/work/.claude-team [--alias work]` |
| Forget a saved alias | `profiles remove --alias A` |
| Stopped: sleep until it frees up, then answer once (`go`, `unknown` or `timeout`) | `wait --profile A [--max 8h]` / `wait --agent paseo:claude-b` (run in the background) |
| Usage rules | `rules list` / `rules add --target b --window five_hour --cap 80 --days mon-fri --from 09:00 --to 18:00` / `rules add --target b --window seven_day --pace --margin 10` / `rules add ... --until 2026-12-20` (temporary rule) / `rules add ... --until-reset` (only until the next reset) / `rules add ... --keep-near-reset` (holds up to the reset) / `rules remove --index N` |
| Model policy rules (`only`, `deny`, `prefer`, with optional days/time) | `model-rules list` / `model-rules add --action only --model opus* --profiles main` / `model-rules add --action prefer --model sonnet* --profiles b,main` / `model-rules remove --index N` |
| Options (unknown handling, reset-soon, timezone, hooks, handoff prefix) | `rules options [--on-unknown stop\|go] [--on-lookup-error go\|stop] [--reset-soon-minutes 30] [--timezone Asia/Seoul] [--ask-on-orchestration on\|off] [--enforce-hook on\|off] [--enforce-prompt-hook on\|off] [--handoff-prefix "[handoff]"]` |
| Paseo / Orca provider name > profile | `agent-map set --tool orca --name <name> --alias b` / `agent-map list` |
| omp (oh-my-pi) guard extension (blocks `task` subagents and optional prompts) | `omp-hook status` / `omp-hook install --config-dir ~/.omp/agent --profile b` / `omp-hook remove --config-dir ~/.omp/agent` |

Every call reads usage right away (a reading another session made in the last 60 s is reused); there is no polling. Do not loop Antigravity's `agy /usage` (it refreshes the quota on Google's side each time).

Profiles are found every run; the default alias is `<provider>:<folder>` (`claude:.claude-b`). Tools with no usage source
(Gemini CLI, Droid, Devin, ...) are listed as `unsupported`. Paseo provider names resolve through `~/.paseo/config.json`;
Orca names need `agent-map set`. Scanned folders and logins, windows and sources: `references/providers.md` (ported code and licenses: `THIRD_PARTY_NOTICES.md`).

## Rules

Settings live in `~/.projectops/config/config.json` under the `usage-guard` key (`../references/config-rules.md` §2~3
for the file). Edit them only through `rules`, `profiles` and `agent-map`; they re-read the file and change this key only.

When the user states a rule, read `references/rule-phrases.md` (words > `rules add` / `model-rules add` / `rules options`, pace rules, temporary rules, reset-soon exceptions) and show `rules list` afterwards. Order of the check answer and the meaning of each field: `references/rules.md`.

## Orchestrator procedure

0. When orchestration starts (several sessions or sub-agents), and this conversation has not settled it yet: run
   `rules list` and `status` for the profiles you will use.
   - `ask_on_orchestration: true` and at least one rule: ask once, in the user's language, "Apply the usage limit rules
     (pro-usage-guard) for this run?" with `rules_text` in one line and each profile's current percent.
   - No rules: do not ask; say in one line that only the real 100% limit will stop a profile.
   - `ask_on_orchestration: false`: apply the rules without asking.
   Keep the answer for the rest of the conversation. If the user says no, skip steps 1 to 3.
1. Before sending work to a session or spawning a sub-agent, run `pick --model <name>` (best allowed profile and its Paseo/Orca `selected_agents`) or `check --agent <tool>:<name> --model <name>` / `check --profile <alias> --model <name>`. Pass `--model` whenever the model is known so `model_rules` and model weekly windows apply.
2. Act on `action` (`verdict` is `go`, `stop` or `unknown`; `unknown` becomes `on_unknown`, or `on_lookup_error` when
   only the usage endpoint failed):
   - `go`: proceed with `selected` (or the checked profile).
   - `stop`: do not start new work on that profile. Tell the user in one line: `summary` and `free_at_local`. If `pick` returned another candidate, switch to it; otherwise wait.
   - To resume on the same profile: start `wait --profile <alias>` (or `--agent`) in the background (Claude Code: Bash
     `run_in_background`; you are woken when it ends). It sleeps until the profile frees up and prints one JSON line:
     `go` (resume where you stopped, tell the user in one line), `unknown` (already retried once; report the hint) or
     `timeout` (not free within `--max`; report `free_at_local`). Never poll `check` in a loop instead.
3. In long work, `check` again at each new step (before the next sub-agent or session), not on a timer.
4. Work already running is not stopped by this skill; it only answers before new work starts.

**Physical guards (hooks)** can enforce the rules: the Claude Code / Paseo hook and the omp extension. They are off by
default: turn them on (`rules options --enforce-hook on`, optionally `--enforce-prompt-hook on`) only after the user
agrees. What each blocks, the `[handoff]` wrap-up escape and the safety-buffer advice: `references/hooks.md`.

**Lifting the guard when every Claude profile is stopped:** a stopped Claude session cannot run the CLI itself (its tools are denied). Run it from a tool the hook does not cover (Codex, a plain terminal): `usage_cli.py rules options --enforce-hook off` (everything off), or `rules list` then `rules remove --index N` (one rule). Turn it back on with `--enforce-hook on`. Do this only when the owner asks.

**Handoff without draining a blocked profile:** when a worker hits its cap, recover its state with 0 tokens first (`git diff`, terminal screen, session logs) and dispatch the rest to the next `pick` candidate; use `[handoff]` only if that context is not enough.

## Never

- Never print, log, copy or save a token. The CLI reads it inside one call and drops it; do not read keychain items or
  credential files yourself.
- Never refresh or re-create a login. `stale_token` means the user opens that tool once on that profile (`error_hint`
  has the exact command).
- Never edit the `usage-guard` section by hand when a command exists, and never store emails or usage numbers there.

## Status codes

| `status` | Meaning | Do |
|---|---|---|
| `ok` | Usage read | — |
| `stale_token` | Sign-in ran out or refused (401, most 403) | Show `error_hint` |
| `renews_on_start` | Signed in, only the short token ran out | Use it; the next start renews |
| `missing_scope` | Login lacks the scope the endpoint needs | Sign in again (`/login`) on that profile |
| `rate_limited` | The usage endpoint answered 429: a short limit on reading usage, not the work limit being full | Nothing; the answer is estimated. No call is made before `retry_after_local` |
| `server` · `network` | 5xx, other HTTP answer, or no answer | Same as `rate_limited` |
| `no_credential` | No stored login, or the CLI (agy) is missing | Sign in or install |
| `unsupported` | No usage source for this tool or plan | Nothing to read; rules cannot apply |
| `parse_error` | The answer changed shape | Report with `pro-skill-bug` |

When usage cannot be read (429, 5xx, network), the answer is estimated from the last reading (`estimated: true`) and
work is not stopped by the lookup error alone; with no reading ever, `on_lookup_error` (default `go`) decides, and an
expired or missing login follows `on_unknown` (default `stop`). Sources, estimate rates and the full table: `references/unreadable-usage.md`.
