# Turning the user's words into rules

> When to read: when the user states a usage rule, model policy or option in words and you need the exact command.

Turn the user's words into `rules add`, `model-rules add` or `rules options`, then show `rules list` afterwards.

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
| "block prompts too on capped sessions (allow `[handoff]` wrap-up)" | `rules options --enforce-hook on --enforce-prompt-hook on` (only after the user agrees, see `references/hooks.md`) |

A pace rule compares used percent with the share of the window already gone (`1 - time left / window length`): 3.5 days
into the week with margin 10 allows 60%; more than that stops until time catches up. Cap rules and pace rules on the
same window both apply.
