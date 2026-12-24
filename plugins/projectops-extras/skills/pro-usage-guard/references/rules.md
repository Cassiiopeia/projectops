# Rules and the check answer

## Settings shape (`usage-guard` in `~/.projectops/config/config.json`)

```json
{
  "timezone": "Asia/Seoul",
  "on_unknown": "stop",
  "reset_soon_minutes": 30,
  "reset_soon_minutes_by_window": {"seven_day": 1440},
  "profiles": [{ "alias": "b", "provider": "claude", "path": "/Users/me/.claude-b" }],
  "extra_paths": { "claude": ["/Users/me/work/.claude-team"] },
  "agent_map": { "orca": { "Claude B": "b" } },
  "rules": [
    { "target": "b", "days": ["mon", "tue", "wed", "thu", "fri"], "from": "09:00", "to": "18:00", "window": "five_hour", "cap": 80 },
    { "target": "provider:claude", "window": "seven_day", "cap": 90 },
    { "target": "b", "window": "weekly:fable", "cap": 70 },
    { "target": "b", "window": "seven_day", "pace": true, "margin": 10 }
  ],
  "model_rules": [
    { "action": "only", "model": "opus*", "profiles": ["main"] },
    { "action": "deny", "model": "opus*", "profiles": ["b"], "days": ["mon", "tue", "wed", "thu", "fri"], "from": "09:00", "to": "18:00" },
    { "action": "prefer", "model": "sonnet*", "profiles": ["b", "main"] }
  ],
  "ask_on_orchestration": true,
  "enforce_hook": false,
  "enforce_prompt_hook": false,
  "handoff_prefix": "[handoff]",
  "on_lookup_error": "go",
  "check_timeout_seconds": 10,
  "estimate_rate_five_hour": 25,
  "estimate_rate_weekly": 3
}
```

- `profiles`: only profiles the user named. Discovered ones are found every run under `<provider>:<folder>`.
- `target`: an alias, a default alias, `provider:<id>` or `*`.
- `window`: `five_hour`, `seven_day`, `weekly:<model>` or a provider window from `status` (`bucket:<id>`, ...).
- Pace rule (`pace: true`, `margin` in percent points, default 10): stop when used > share of the window gone x 100 +
  margin, where share gone = 1 - time left / window length (5 h or 7 days). Free again when time catches up.
- `ask_on_orchestration` (default true): ask once per conversation before orchestration whether to apply the rules.
- No `days` = every day. No `from`/`to` = all day. `to` earlier than `from` = past midnight (the day is the start day).
- `until` (`YYYY-MM-DD`, `rules add --until`): the last local day the rule applies, in the `timezone` option. From the
  midnight that ends that day the rule is expired: `check` and `pick` skip it (even mid-span for an overnight span), and
  `rules list` marks it `expired: true` with "(expired <date>)" in its text. Expired rules stay in the config until
  `rules remove --index N`. While in force, a block's `free_at` is never later than that midnight. `rules add` refuses a
  date already past. No `until` = no end.
- `until_at` (`rules add --until-reset`, `--target` one profile): the rule ends at that window's current reset time.
- `keep_near_reset` (`rules add --keep-near-reset`): the rule is not ignored in the reset-soon minutes; for an account
  shared with someone else.
- `timezone` (IANA name) decides weekdays and clock times; unset = this computer's zone.
- Unset `on_unknown` = `stop`, unset `reset_soon_minutes` = 30. `reset_soon_minutes_by_window` overrides it per window (a window not listed keeps the default).
- `model_rules[]`: `{action: "only"|"deny"|"prefer", model, profiles[], days?, from?, to?}`. Uses the same weekday/clock window semantics as `rules`.
  - Glob patterns (`*`, `?`) match normalized or squashed model names; bare patterns match squashed substrings (`opus` matches `opus5.5` and `claude-opus-4-6`).
  - Precedence: active `deny` blocks first (`kind: model_deny`), then highest-specificity active `only` blocks non-listed profiles (`kind: model_only`). `check` and `pick` short-circuit before fetching usage when a model rule blocks.
  - `prefer` ranks allowed `go` profiles in `pick` by list order, then remaining allowed `go` profiles by `headroom_percent` descending.
- `enforce_prompt_hook` (default `false`): enables `UserPromptSubmit` (Claude Code) and `input` (omp) prompt blocking when `enforce_hook` is also `true`.
- `check_timeout_seconds` (default 10, 1 to 15): how long the hooks wait for a check. A check that does not answer
  (timeout, crash, bad output) is a lookup error and follows `on_lookup_error`; a session that matches no profile
  follows `on_unknown`.
- `handoff_prefix` (default `"[handoff]"`): lets one wrap-up prompt pass when blocked solely by usage cap/pace; never bypasses subagent creation (`Agent`, `create_agent`, `task`) or `model_only`/`model_deny`.
## Order of `check`

0. If `--model` is given, evaluate active `model_rules` (`deny`, then `only`). When blocked, stop immediately with `kind` `model_deny` or `model_only` and zero usage API calls.
1. Read the profile's usage now.
   "When usage cannot be read right now") and the steps below run on it; with none, `verdict: unknown`,
   `action` = `on_lookup_error` (default go). `renews_on_start` with no earlier reading > `unknown` with `action` = go. Any other non-`ok` status (login expired, missing, no source) >
   `verdict: unknown`, `action` = `on_unknown`, with the status and `error_hint`.
3. A profile-wide window (`scope: account`: `five_hour`, `seven_day`, Codex primary/secondary, Cursor plan total, ...)
   at 100% or more > `stop`, free when it resets (no reset-soon exception: it is the real limit). Claude extra usage
   being on does not change this (no paid overage); the answer only says `extra_usage_enabled`.
   A model or pool window (`weekly:<model>`, Codex feature limits, Antigravity pools, MiniMax models) at 100% is a
   `warnings` entry, unless `--model <name>` names it (then `stop`, kind `model_limit`) or the provider has no
   profile-wide window and every window is spent (kind `all_pools_spent`). A rule whose `window` is a model window
   applies as written.
4. Rules in force now for this profile. Per window and kind (cap, pace) keep the most specific (alias > `provider:` > `*`),
   then the lowest cap or margin.
5. Per rule: the window resets within its reset-soon minutes (`reset_soon_minutes_by_window[window]`, else `reset_soon_minutes`), or the rule has `exempt_on_reset_day` and the window resets later on the same local calendar day (timezone option) > ignored (listed in `ignored` with `why`: `reset_soon` or `reset_day`, pace rules too); else
   used >= cap > `stop`, or for a pace rule used > allowed-by-now > `stop` (`cap` in the answer = allowed-by-now).
   A rule naming a window this provider does not report > `verdict: unknown` (`reason: window_missing`). Claude Code is the one exception: a successful answer with `seven_day` but no `five_hour` value counts `five_hour` as 0% used.
6. Nothing blocks > `go` with `headroom_percent` (smallest cap - used, or 100 - used) and `headroom_window` (which window it is).

`free_at`: per block the window's reset, or the end of the rule's time span when that comes first; overall the latest one.

## Answer fields

| Field | Meaning |
|---|---|
| `verdict` | `go`, `stop` or `unknown` (also `code`) |
| `action` | `go` or `stop`: what to do (`unknown` resolved through `on_unknown`) |
| `summary` | One line for the user, in `--lang` |
| `blocking[]` | `kind` (`rule` / `real_limit`), `window`, `used_percent`, `cap`, `resets_at_local`, `resets_in`, `rule_text`, `free_at_local` |
| `ignored[]` | Rules skipped because the window resets soon |
| `warnings[]` | Model or pool windows at 100% that do not stop this profile |
| `extra_usage_enabled` | Claude paid extra usage is on (shown, never used to keep going) |
| `free_at_local` / `free_at` | When the profile is free again (local text / UTC) |
| `headroom_percent` | For `go`: smallest room left |
| `headroom_window` | For `go`: the window that has that smallest room (the summary names it too, for example "1% (weekly)") |
| `usage` | The snapshot behind the answer (status, plan, windows, hint) |
| `resolved_by` | For `--agent`: `agent_map` or `paseo_config` |

## `pick`

`pick [--model M] [--profiles P1,P2] [--provider P] [--at ISO]`: filters candidate profiles by `model_rules` first (no usage API call for disallowed profiles), fetches usage in parallel for allowed candidates, ranks `go` profiles by active `prefer` order then `headroom_percent`, and returns `selected`, `selected_agents` (reverse-mapped Paseo/Orca names), `candidates[]`, `rejected[]`, and earliest `free_at` / `free_at_local` when `verdict` is `stop`.

## `wait`

`wait --profile A | --agent T:N [--max 8h] [--model M]`: check; on `stop` sleep until `free_at` + 30 s (10 minutes when
`free_at` is unknown) and check again; on `unknown` retry once after 10 minutes. Ends with one JSON line: `code` `go`,
`unknown` or `timeout` (the next wake would pass `--max`; it ends at once instead of sleeping past it), plus
`waited_minutes` and `checks`. It never polls on a short interval.
