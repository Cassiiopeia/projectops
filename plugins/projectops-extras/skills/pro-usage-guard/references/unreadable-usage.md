# When usage cannot be read right now

> When to read: when a `check` or `status` answer carries `estimated: true`, `shared: true`, `stale_error`, or a lookup error.

Paseo, Orca and this skill read the same accounts, so the usage endpoint answers 429 now and then. That must not stop
work. Every session and the hook share one state folder, `~/.projectops/work/usage-guard/<profile>.json` (600; latest
percents, reset times, recent readings, last error, Retry-After; no tokens), separate from the policy in config.json.

| Situation | Answer |
|---|---|
| Read fine | Rules decide (`stale: false`) |
| Another session read this profile in the last 60 s | That reading is reused, no call (`shared: true`); not when one of its windows has reset since, then usage is read again |
| 429 / 5xx / network, an earlier reading exists | Estimated: last percent + time since x burn rate (from recent readings in the same reset period, else 25 points/h for 5-hour and 3 points/h for weekly windows; `estimate_rate_five_hour`, `estimate_rate_weekly`). A window whose reset passed restarts at 0. Rules decide on the estimate (`estimated: true`, `age`, `stale_error`); an estimated `stop` says to check again after `retry_after_local` |
| 429 inside `Retry-After` | No call at all; the estimate above |
| 429 / 5xx / network, no reading ever | `on_lookup_error` (default `go`), with a warning in `summary` |
| A hook check does not answer within `check_timeout_seconds` (default 10) or crashes | `on_lookup_error`; the block message gives the unlock command |
| Login expired, missing, wrong scope | `on_unknown` (default `stop`): this is real "unknown" |
