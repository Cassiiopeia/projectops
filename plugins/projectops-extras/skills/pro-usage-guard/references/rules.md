# Rules and the check answer

## Settings shape (`usage-guard` in `~/.projectops/config/config.json`)

```json
{
  "timezone": "Asia/Seoul",
  "on_unknown": "stop",
  "reset_soon_minutes": 30,
  "profiles": [{ "alias": "b", "provider": "claude", "path": "/Users/me/.claude-b" }],
  "extra_paths": { "claude": ["/Users/me/work/.claude-team"] },
  "agent_map": { "orca": { "Claude B": "b" } },
  "rules": [
    { "target": "b", "days": ["mon", "tue", "wed", "thu", "fri"], "from": "09:00", "to": "18:00", "window": "five_hour", "cap": 80 },
    { "target": "provider:claude", "window": "seven_day", "cap": 90 },
    { "target": "b", "window": "weekly:fable", "cap": 70 },
    { "target": "b", "window": "seven_day", "pace": true, "margin": 10 }
  ],
  "ask_on_orchestration": true,
  "enforce_hook": false,
  "on_lookup_error": "go",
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
- `timezone` (IANA name) decides weekdays and clock times; unset = this computer's zone.
- Unset `on_unknown` = `stop`, unset `reset_soon_minutes` = 30.

## Order of `check`

1. Read the profile's usage now.
2. The usage endpoint failed (429, 5xx, network): with an earlier reading, an estimate replaces it (SKILL.md
   "When usage cannot be read right now") and the steps below run on it; with none, `verdict: unknown`,
   `action` = `on_lookup_error` (default go). Any other non-`ok` status (login expired, missing, no source) >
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
5. Per rule: the window resets within `reset_soon_minutes` > ignored (listed in `ignored`, pace rules too); else
   used >= cap > `stop`, or for a pace rule used > allowed-by-now > `stop` (`cap` in the answer = allowed-by-now).
   A rule naming a window this provider does not report > `verdict: unknown` (`reason: window_missing`).
6. Nothing blocks > `go` with `headroom_percent` (smallest cap - used, or 100 - used).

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
| `usage` | The snapshot behind the answer (status, plan, windows, hint) |
| `resolved_by` | For `--agent`: `agent_map` or `paseo_config` |

## `wait`

`wait --profile A | --agent T:N [--max 8h] [--model M]`: check; on `stop` sleep until `free_at` + 30 s (10 minutes when
`free_at` is unknown) and check again; on `unknown` retry once after 10 minutes. Ends with one JSON line: `code` `go`,
`unknown` or `timeout` (the next wake would pass `--max`; it ends at once instead of sleeping past it), plus
`waited_minutes` and `checks`. It never polls on a short interval.
