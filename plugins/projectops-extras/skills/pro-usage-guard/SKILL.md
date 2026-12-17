---
name: pro-usage-guard
description: "Read usage limits of every AI coding tool profile on this machine (Claude Code folders, Codex, Antigravity, Cursor, Copilot...) and answer go/stop from the owner's rules before work is handed to a profile. Use for 'how much usage is left', 'check before dispatch', 'use b only up to 80% on weekdays'."
---

# Usage guard

## When to use

- "How much of my Claude / Codex limit is left?", "show usage for every account", "when does it reset?"
- Starting work that directs several sessions or sub-agents (orchestration, handing work to Paseo sessions, launching
  several agents): ask once whether to apply the usage rules (see "Orchestrator procedure" step 0).
- Before handing work to a session or spawning a sub-agent (Paseo, Orca, Claude Code orchestration): is this profile allowed now?
- "Use b only up to 80% on weekdays 9 to 18", "keep 10% of the weekly limit on main", "if it resets in 30 minutes, ignore the cap".
- Choosing the best allowed profile for a model (`pick --model <model>`): applies `model_rules` (`only`/`deny`/`prefer`)
  plus usage rules and returns `selected` and reverse-mapped `selected_agents` (Paseo/Orca). Actual worker launch stays with Paseo, Orca or the agent.

**The CLI reads usage and applies rules. You turn the user's words into commands and relay the answer.**
Reply in the user's language and pass `--lang ko` (or `en`) so `summary`, labels and hints match it.

**Not a public API.** Usage comes from the same private endpoints and CLIs that Orca and Paseo read
(`api.anthropic.com/api/oauth/usage`, `chatgpt.com/backend-api/wham/usage`, `agy -p /usage`, ...). Fields are read
defensively; a changed answer shows as `parse_error`. Say so if the user relies on exact numbers.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py usage-guard <command> [args]` (Windows: `python`). Later blocks write `{PYTHON} {SCRIPTS}/usage_cli.py` for this entry point.
If that file is missing or answers `scripts_not_found` or `bad_args`, find the scripts with the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-usage-guard`) and call `usage_cli.py` directly.

## What you want → command

Every command is `PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/usage_cli.py <command> ... --lang ko`. Output is always JSON
(`ok`, `code`, `summary`, `next`); `--brief` keeps only the summary keys.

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
| Usage rules | `rules list` / `rules add --target b --window five_hour --cap 80 --days mon-fri --from 09:00 --to 18:00` / `rules add --target b --window seven_day --pace --margin 10` / `rules add ... --until 2026-12-20` (temporary rule) / `rules remove --index N` |
| Model policy rules (`only`, `deny`, `prefer`, with optional days/time) | `model-rules list` / `model-rules add --action only --model opus* --profiles main` / `model-rules add --action prefer --model sonnet* --profiles b,main` / `model-rules remove --index N` |
| Options (unknown handling, reset-soon, timezone, hooks, handoff prefix) | `rules options [--on-unknown stop\|go] [--on-lookup-error go\|stop] [--reset-soon-minutes 30] [--timezone Asia/Seoul] [--ask-on-orchestration on\|off] [--enforce-hook on\|off] [--enforce-prompt-hook on\|off] [--handoff-prefix "[handoff]"]` |
| Paseo / Orca provider name > profile | `agent-map set --tool orca --name <name> --alias b` / `agent-map list` |
| omp (oh-my-pi) guard extension (blocks `task` subagents and optional prompts) | `omp-hook status` / `omp-hook install --config-dir ~/.omp/agent --profile b` / `omp-hook remove --config-dir ~/.omp/agent` |

Every call reads usage right away (a reading another session made in the last 60 s is reused); there is no polling. Antigravity's `agy /usage` refreshes the quota on
Google's side each time, so do not loop it.

Profiles are found every run: `~/.claude` and `~/.claude-*` folders, `CLAUDE_CONFIG_DIR`, `~/.codex` and `CODEX_HOME`,
the agy login, Cursor's desktop and cursor-agent logins, the GitHub CLI login (Copilot), `~/.grok`, Kimi and MiniMax
credential files. A profile's default alias is `<provider>:<folder>` (`claude:.claude-b`). Tools with no usage source
(Gemini CLI, Droid, Devin, ...) are listed as `unsupported`. Paseo provider names resolve by themselves through
`~/.paseo/config.json` (`CLAUDE_CONFIG_DIR` / `CODEX_HOME` of the provider); Orca names need `agent-map set`.
Providers, windows and sources: `references/providers.md` (ported code and its licenses: `THIRD_PARTY_NOTICES.md`).

## Rules

Settings live in `~/.projectops/config/config.json` under the `usage-guard` key (`../references/config-rules.md` §2~3
for the file). Edit them only through `rules`, `profiles` and `agent-map`; they re-read the file and change this key only.

Turn the user's words into `rules add` and show `rules list` afterwards:

| User says | Command |
|---|---|
| "b only up to 80% of the 5-hour limit on weekdays 9 to 18" | `rules add --target b --window five_hour --cap 80 --days mon-fri --from 09:00 --to 18:00` |
| "keep every Claude account under 90% weekly" | `rules add --target provider:claude --window seven_day --cap 90` |
| "on b, keep Fable under 70% of its weekly limit" | `rules add --target b --window weekly:fable --cap 70` |
| "don't burn the week early: stop if b is more than 10 points ahead of the week" | `rules add --target b --window seven_day --pace --margin 10` |
| "at night use anything up to 95%" | `rules add --target '*' --window five_hour --cap 95 --from 22:00 --to 07:00` |
| "this week only, keep b's weekly usage under 50%" | `rules add --target b --window seven_day --cap 50 --until <last day of this week, YYYY-MM-DD>` (work out the date in the configured timezone and say it back) |
| "ignore the cap if it resets within 20 minutes" | `rules options --reset-soon-minutes 20` |
| "on the weekly reset day, drop only the weekly cap (keep the 5-hour cap)" | `rules options --reset-soon-minutes-for seven_day=1440` (per window; `seven_day=default` removes it) |
| "weekly cap 90% except on the day it resets" | `rules add --target b --window seven_day --exempt-on-reset-day` (`--cap` defaults to 90 for `seven_day`) |
| "if a login is expired and usage cannot be read, go ahead anyway" | `rules options --on-unknown go` (default `stop`) |
| "if the usage endpoint is down and there is no earlier reading, stop" | `rules options --on-lookup-error stop` (default `go`) |
| "don't ask me about the rules when you orchestrate" | `rules options --ask-on-orchestration off` |
| "only run opus on main" | `model-rules add --action only --model opus* --profiles main` |
| "never run opus on b on weekdays 9 to 18" | `model-rules add --action deny --model opus* --profiles b --days mon-fri --from 09:00 --to 18:00` |
| "prefer b for sonnet and haiku, fall back to main" | `model-rules add --action prefer --model sonnet* --profiles b,main` |
| "block prompts too on capped sessions (allow `[handoff]` wrap-up)" | `rules options --enforce-hook on --enforce-prompt-hook on` |
A pace rule compares used percent with the share of the window already gone (`1 - time left / window length`): 3.5 days
into the week with margin 10 allows 60%; more than that stops until time catches up. Cap rules and pace rules on the
same window both apply.

Order of the answer and the meaning of each field: `references/rules.md`.

## Orchestrator procedure

Two layers: this procedure (the agent checks/picks by itself) and optional physical guards:

- **Claude Code / Paseo hook** (`hooks/usage_guard_hook.py` in `projectops-extras`):
  - `PreToolUse` on `Agent` and `mcp__paseo__create_agent`: enforces both usage rules and `model_rules` (using `model` from tool input when present). Never bypassed by `[handoff]`.
  - `PreToolUse` on `mcp__paseo__send_agent_prompt`: never gated by usage, so stop/handoff messages get through; caps at 6 sends per 10 minutes per sender/receiver to stop wake loops.
  - `PreToolUse` on every other tool: denied when this session's own profile answers `stop`, so a running turn or a `/goal` loop ends at its next tool call (usage that cannot be read never blocks here). A config folder that is not a listed profile (for example an Orca-managed Claude home) uses the listed profile signed in to the same account.
  - `UserPromptSubmit` (when `enforce_hook` and `enforce_prompt_hook` are both on): blocks new prompts on capped/disallowed sessions. For usage-only blocks, a prompt starting with `handoff_prefix` (default `[handoff]`) is allowed once to summarize state for handoff (subagents stay blocked; model `only`/`deny` is never bypassed).
- **omp / Orca(omp) extension** (`omp-hook install --config-dir <dir> --profile <alias>`):
  - `tool_call` on `task`: hard-blocks subagent spawns when `enforce_hook` is on (never bypassed by `[handoff]`).
  - `input` (when `enforce_hook` and `enforce_prompt_hook` are both on): blocks main prompts with the same `[handoff]` 1-turn wrap-up escape for usage-only blocks. Reads options live from `config.json`.

Off by default: `rules options --enforce-hook on` (and optionally `--enforce-prompt-hook on`) only after the user agrees. Because an in-flight API response cannot be aborted mid-turn, set a safety buffer cap (for example `cap: 75` for an 80% hard line) and `on_lookup_error: stop` when strict ceilings matter.

**Lifting the guard when every Claude profile is stopped:** a stopped Claude session cannot run the CLI itself (its tools are denied). Run it from a tool the hook does not cover (Codex, a plain terminal): `usage_cli.py rules options --enforce-hook off` (everything off), or `rules list` then `rules remove --index N` (one rule). Turn it back on with `--enforce-hook on`. Do this only when the owner asks.

**Handoff without draining a blocked profile:** when a worker hits its usage cap, recover its state with 0 tokens first (`git diff`, terminal screen, session logs) and dispatch the rest to the next `pick` candidate; use `[handoff]` only if screen/diff context is not enough.

0. When orchestration starts (several sessions or sub-agents), and this conversation has not settled it yet: run
   `rules list` and `status` for the profiles you will use.
   - `ask_on_orchestration: true` and at least one rule: ask once, in the user's language, "Apply the usage limit rules
     (pro-usage-guard) for this run?" with `rules_text` in one line and each profile's current percent.
   - No rules: do not ask; say in one line that only the real 100% limit will stop a profile.
   - `ask_on_orchestration: false`: apply the rules without asking.
   Keep the answer for the rest of the conversation. If the user says no, skip steps 1 to 3.
1. Before sending work to a session or spawning a sub-agent, run `pick --model <name>` (to choose the best allowed profile and its Paseo/Orca `selected_agents`) or `check --agent <tool>:<name> --model <name>` / `check --profile <alias> --model <name>`.
2. Act on `action` (`verdict` is `go`, `stop` or `unknown`; `unknown` becomes `on_unknown`, or `on_lookup_error` when
   only the usage endpoint failed). Pass `--model <name>` whenever the model is known so `model_rules` (`only`/`deny`/`prefer`) and model weekly windows apply:
   - `go`: proceed with `selected` (or the checked profile).
   - `stop`: do not start new work on that profile. Tell the user in one line: `summary` and `free_at_local`. If `pick` returned another candidate, switch to it; otherwise wait.
   - To resume on the same profile: start `wait --profile <alias>` (or `--agent`) in the background (Claude Code: Bash
     `run_in_background`; you are woken when it ends). It sleeps until `free_at` + 30 s, checks once, and prints one
     JSON line: `go` (resume from where you stopped and tell the user in one line), `unknown` (it already retried once
     after 10 minutes; report the hint) or `timeout` (still not free within `--max`; report `free_at_local`).
     Never poll `check` in a loop instead.
3. In long work, `check` again at each new step (before the next sub-agent or session), not on a timer.
4. Work already running is not stopped by this skill; it only answers before new work starts.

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
| `rate_limited` | The **usage endpoint** answered 429. This is a short limit on reading usage, not the work limit being full | Nothing; the answer is estimated (below). No call is made before `retry_after_local` |
| `server` · `network` | 5xx, other HTTP answer, or no answer | Same as `rate_limited` |
| `no_credential` | No stored login, or the CLI (agy) is missing | Sign in or install |
| `unsupported` | No usage source for this tool or plan | Nothing to read; rules cannot apply |
| `parse_error` | The answer changed shape | Report with `pro-skill-bug` |

## When usage cannot be read right now

Paseo, Orca and this skill read the same accounts, so the usage endpoint answers 429 now and then. That must not stop
work. Every session and the hook share one state folder, `~/.projectops/work/usage-guard/<profile>.json` (600; latest
percents, reset times, recent readings, last error, Retry-After; no tokens), separate from the policy in config.json.

| Situation | Answer |
|---|---|
| Read fine | Rules decide (`stale: false`) |
| Another session read this profile in the last 60 s | That reading is reused, no call (`shared: true`) |
| 429 / 5xx / network, an earlier reading exists | Estimated: last percent + time since x burn rate (from recent readings in the same reset period, else 25 points/h for 5-hour and 3 points/h for weekly windows; `estimate_rate_five_hour`, `estimate_rate_weekly`). A window whose reset passed restarts at 0. Rules decide on the estimate (`estimated: true`, `age`, `stale_error`); an estimated `stop` says to check again after `retry_after_local` |
| 429 inside `Retry-After` | No call at all; the estimate above |
| 429 / 5xx / network, no reading ever | `on_lookup_error` (default `go`), with a warning in `summary` |
| A hook check does not answer within `check_timeout_seconds` (default 10) or crashes | `on_lookup_error`; the block message gives the unlock command |
| Login expired, missing, wrong scope | `on_unknown` (default `stop`): this is real "unknown" |
