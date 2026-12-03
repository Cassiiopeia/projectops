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
- Not this skill: picking accounts automatically. Orchestration stays with Paseo, Orca or the agent; this skill answers,
  and `wait` sleeps until a stopped profile is free again.

**The CLI reads usage and applies rules. You turn the user's words into commands and relay the answer.**
Reply in the user's language and pass `--lang ko` (or `en`) so `summary`, labels and hints match it.

**Not a public API.** Usage comes from the same private endpoints and CLIs that Orca and Paseo read
(`api.anthropic.com/api/oauth/usage`, `chatgpt.com/backend-api/wham/usage`, `agy -p /usage`, ...). Fields are read
defensively; a changed answer shows as `parse_error`. Say so if the user relies on exact numbers.

## Find the scripts

```bash
PYTHON=$(for _py in python3 python; do _path=$(command -v "$_py" 2>/dev/null) || continue; "$_path" -c "import sys; sys.exit(0)" 2>/dev/null && echo "$_path" && break; done)
[ -z "$PYTHON" ] && { echo "Python not found"; exit 1; }
ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
SCRIPTS="$ROOT/plugins/projectops-extras/skills/pro-usage-guard/scripts"
[ -d "$SCRIPTS" ] || for B in ~/.claude/plugins/cache ~/.codex/plugins/cache ~/.gemini/extensions ~/.pi/agent/git; do
  H=$(find "$B" -maxdepth 8 -type d -path "*/projectops-extras/*skills/pro-usage-guard/scripts" 2>/dev/null | sort -V | tail -1)
  [ -n "$H" ] && { SCRIPTS="$H"; break; }
done
[ -d "$SCRIPTS" ] || { echo "pro-usage-guard scripts not found. Check the projectops-extras installation."; exit 1; }
echo "PYTHON=$PYTHON SCRIPTS=$SCRIPTS"
```

The Bash tool resets its state on every call. Put the printed paths into `{PYTHON}` and `{SCRIPTS}` in later commands.
On Windows (PowerShell) run `python {SCRIPTS}\usage_cli.py ...`.

## What you want → command

Every command is `PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/usage_cli.py <command> ... --lang ko`. Output is always JSON
(`ok`, `code`, `summary`, `next`); `--brief` keeps only the summary keys.

| You want | Command |
|---|---|
| Usage table, provider x profile (plan, % per window, local reset time, "1h 49m" left, weekly date and weekday) | `status [--profile A ...] [--provider P]` — show `table_markdown` |
| May this profile take work now? | `check --profile A` · `check --agent paseo:claude-b` · `check --all` |
| The work will use one model (its own weekly window at 100% then stops too) | `check --profile A --model fable` |
| Same answer at another moment (rules only; usage stays current) | `check --profile A --at 2026-12-04T10:00` |
| Profiles found on this machine, their aliases, where the login is (keychain, file, env, none) | `profiles list` |
| Name a profile | `profiles alias --profile claude:.claude-b --alias b` |
| A folder the scan misses (another `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `KIMI_CODE_HOME`) | `profiles add --provider claude --path ~/work/.claude-team [--alias work]` |
| Forget a saved alias | `profiles remove --alias A` |
| Stopped: sleep until it frees up, then answer once (`go`, `unknown` or `timeout`) | `wait --profile A [--max 8h]` · `wait --agent paseo:claude-b` (run in the background) |
| Rules | `rules list` · `rules add --target b --window five_hour --cap 80 --days mon-fri --from 09:00 --to 18:00` · `rules add --target b --window seven_day --pace --margin 10` · `rules remove --index N` |
| Unknown handling, reset-soon minutes, time zone, the orchestration question, the enforcing hook | `rules options [--on-unknown stop\|go] [--on-lookup-error go\|stop] [--reset-soon-minutes 30] [--timezone Asia/Seoul] [--ask-on-orchestration on\|off] [--enforce-hook on\|off]` |
| Paseo / Orca provider name > profile | `agent-map set --tool orca --name <name> --alias b` · `agent-map list` |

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
| "ignore the cap if it resets within 20 minutes" | `rules options --reset-soon-minutes 20` |
| "if a login is expired and usage cannot be read, go ahead anyway" | `rules options --on-unknown go` (default `stop`) |
| "if the usage endpoint is down and there is no earlier reading, stop" | `rules options --on-lookup-error stop` (default `go`) |
| "don't ask me about the rules when you orchestrate" | `rules options --ask-on-orchestration off` |

A pace rule compares used percent with the share of the window already gone (`1 - time left / window length`): 3.5 days
into the week with margin 10 allows 60%; more than that stops until time catches up. Cap rules and pace rules on the
same window both apply.

Order of the answer and the meaning of each field: `references/rules.md`.

## Orchestrator procedure

Two layers: this procedure (the agent checks by itself) and, in Claude Code, an optional hook that enforces it.
The hook (`hooks/usage_guard_hook.py` in the projectops-extras plugin, `PreToolUse` on `Agent`,
`mcp__paseo__create_agent`, `mcp__paseo__send_agent_prompt`) denies the call when `check` says stop and returns the
reason, the percent and `free_at`. It resolves the target from the Paseo provider of the new or receiving agent
(`agent_map`, then `~/.paseo/config.json`), else this session's folder (`CLAUDE_CONFIG_DIR` or `~/.claude`). It reads
usage within 3 s (else `on_unknown`). Off by default: `rules options --enforce-hook on` (only after the user agrees);
when off it passes without reading anything.

0. When orchestration starts (several sessions or sub-agents), and this conversation has not settled it yet: run
   `rules list` and `status` for the profiles you will use.
   - `ask_on_orchestration: true` and at least one rule: ask once, in the user's language, "Apply the usage limit rules
     (pro-usage-guard) for this run?" with `rules_text` in one line and each profile's current percent.
   - No rules: do not ask; say in one line that only the real 100% limit will stop a profile.
   - `ask_on_orchestration: false`: apply the rules without asking.
   Keep the answer for the rest of the conversation. If the user says no, skip steps 1 to 3.
1. Before sending work to a session or spawning a sub-agent, run `check --agent <tool>:<name>` or `check --profile <alias>`.
2. Act on `action` (`verdict` is `go`, `stop` or `unknown`; `unknown` becomes `on_unknown`, or `on_lookup_error` when
   only the usage endpoint failed). Pass `--model <name>`
   when the work is pinned to one model; otherwise a full model or pool window is only listed in `warnings`:
   - `go`: proceed.
   - `stop`: do not start new work on that profile. Tell the user in one line: `summary` (which rule or limit, the current
     percent) and `free_at_local`. If another profile exists, `check` it, or `check --all` and pick a `go` one with the
     most `headroom_percent`.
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
| `stale_token` | Login expired or rejected (401, most 403) | Show `error_hint` (open the tool once on that profile) |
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
| Login expired, missing, wrong scope | `on_unknown` (default `stop`): this is real "unknown" |
