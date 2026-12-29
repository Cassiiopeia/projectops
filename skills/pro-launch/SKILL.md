---
name: pro-launch
description: "Capability skill that launches and drives apps, web, desktop windows and servers: emulator/simulator and browser capture, OS dialogs, API mocking for empty/error states, HTTP/DB/log access. Use when asked to launch, screenshot or drive one; pro-agent-test, pro-ui-design and pro-figma call it."
---

# pro-launch — launch, drive, capture

A capability skill: it documents what each call does and returns. The calling task skill (pro-agent-test · pro-ui-design · pro-figma · pro-report) decides what to capture and why, and calls this as a script, not as a Skill call. The script only executes and records; it does not scan routes or screen lists to guess the project structure.
End-to-end QA that hunts bugs is pro-agent-test. On Google and Apple login screens this skill hides automation markers to reduce blocking.

The absolute rules in `../references/common-rules.md` apply (no Git commits, protect sensitive data). Arguments: $ARGUMENTS
Reply to the user in their language (or the configured `language` preference).

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py launch <subcommand> [args]` (Windows: `python`). If that file is missing or answers `scripts_not_found`, use the fallback block in `../references/script-invocation.md` §Fallback lookup block (`SKILL=pro-launch`) and call `launch_cli.py` directly.
Fixed entry point `~/.projectops/bin/launch_cli.py` (#897; appears after the first run) finds the newest install (checkout > highest plugin-cache version > Cursor) on every call; `PROJECTOPS_LAUNCH_SCRIPTS` forces a folder. Do not paste a cache path with a version in it.

- `"{PYTHON}" "{SCRIPTS}/launch_cli.py" <command>` in these docs stands for either call. The Bash tool resets its state on every call, so write the actual path literally. In zsh do not store the command in a variable (`L="python3 …"; $L web …` fails with `no such file`); call it directly or wrap it: `launch() { python3 "$HOME/.projectops/bin/launch_cli.py" "$@"; }`.
- `newer_installed` in a response: switch to the `use` command it suggests. If `docs_dir` from `doctor` differs from this SKILL.md's folder, your docs are an old version.
- From outside the repo add `--root <project>`; without it the root is `$PROJECT_ROOT` > working directory (git) > most recently used root, and a failed lookup returns `root_candidates` and `retry` (#885), unless a browser is attached to that root.

## Output location — get it first. Never invent a path

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/launch_cli.py" get-output-path --title "{what you are capturing}"
#   --skill ui-design   # when the calling task skill wants the output in its own folder (evidence skills only — otherwise not_evidence_skill)
#   --package {package}    # written to env.sh as PKG
```

Source the returned `env_file` on the first line of every later block. It provides `LAUNCH_RUN` (per skill: `{SKILL}_RUN`) · `$RUN_DIR` · `$SHOT_DIR` · `$DEV` (with bound roles: `DEVn` · `ROLEn`; filled only when exactly one device is free of other sessions, otherwise use `device acquire`) · `$PKG`.
`--skill` accepts only `EVIDENCE_SKILLS` from `scripts/common/paths.py`; captures stored in a document skill's folder have no git exclusion and get committed.

## What you want to do → command → read when

| Group | Commands | Read when |
|---|---|---|
| Tools · launchable things · attached devices · host memory | `doctor [--resources]` · `detect --path .` · `devices` | Always fine; `--resources` before booting more virtual devices |
| **Devices**: borrow and return (start and end of every app task), prepared state, capacity, locale, appearance (a physical iPhone: borrow and return only, via `--device`) | `device acquire\|release\|shutdown\|claim\|mark\|unmark\|adopt\|records\|create\|clone\|erase\|delete\|gc\|benchmark\|list\|bind\|unbind\|show\|boot\|reboot\|locale\|appearance\|text-size` | [`references/devices.md`](references/devices.md) before the first app task, when `acquire` answers `wait` · `ask` · `no_match`, before creating, erasing or cleaning up |
| **App**: install, launch, capture, tap, type, flows, permissions, deep links (a physical iPhone: only install · launch · terminate · shot · pull) | `app install\|launch\|wake\|send\|pull\|shot\|tree\|tap\|swipe\|back\|type\|run\|flow\|session\|wait\|record\|terminate\|relaunch\|location\|permission\|push\|openurl` | [`references/app.md`](references/app.md) before driving an app, on iOS, when a tap misses or a code is not in `next` |
| **Web**: open, read, find, click, type, capture, width, response staging, tabs, profiles, `web script` | `web setup\|open\|goto\|text\|find\|inspect\|click\|type\|select\|check\|press\|hover\|dialog\|download\|shot\|assert\|console\|viewport\|route\|wait\|scroll\|upload\|value\|clipboard\|script\|tab\|profile\|login\|close` | [`references/web-quick.md`](references/web-quick.md): read before the first web drive (safety contract, common commands); [`references/web.md`](references/web.md) for what the quick guide sends you there for |
| **Web sign-in**: Google · Apple · Naver · Kakao · GitHub, interstitial screens | `web signin --cred` (engine) · `web open --need login:<provider>` · `web type --cred` · `cred policy get\|set\|unset` | [`references/web-sign-in.md`](references/web-sign-in.md) before any sign-in; interstitials: `references/web.md` "Interstitial login screens" |
| **Desktop**: installer wizards, OS dialogs, desktop apps, macOS notifications (not web pages, not emulators) | `desktop setup\|doctor\|session\|windows\|tree\|find\|click\|type\|press\|focus\|shot\|wait` | [`references/desktop.md`](references/desktop.md), the single source for the `desktop` contract; the procedure is the `pro-desktop-control` skill |
| **Render**: draw a hard-to-reach state in code and capture it | `render snapshot` → `render scaffold` (Flutter) → `render run` | [`references/render.md`](references/render.md) before writing temporary render code; on `render_failed` read `first_error` |
| **Server**: one HTTP request, how to connect, SQL, logs | `http` · `access show\|set\|unset` · `db` · `logs` | [`references/server.md`](references/server.md) before touching a server or DB (read the code to decide how to connect, then `access set`) |
| **Credentials**: store, remote commands, sudo on this Mac | `cred list\|show\|set\|unset\|import-ssh\|check\|migrate-github-pat` · `ssh` · `local sudo` | [`references/credentials.md`](references/credentials.md) before a server, DB or login screen, and before saying "the user has to log in themselves" |
| **Evidence**: shrink captures, cover image areas, replace secrets in a log | `shrink` · `mask` · `redact` | [`references/evidence.md`](references/evidence.md) before attaching captures or logs anywhere |
| **Memory**: recall, save, tidy, work journal, official troubleshooting, trimming a response | `recall` · `learn` · `forget` · `tidy [--buckets]` · `session-check` · `journal` · `kb search\|show\|list\|propose` | [`references/memory.md`](references/memory.md) on first use; [`references/troubleshooting.md`](references/troubleshooting.md) holds the entries `known_fix` summarizes |
| **Launch folder too big**: browser caches, components, old captures (sign-ins are never touched) | `clean` (list) · `clean --apply --yes --list F` | Show the user the list first; `--yes` only after they read it and said yes in this conversation |
| **Harness**: a guide folder for a site, app or window you repeat | `harness list\|show\|match --url\|new <name> --description "..." --url "<pattern>"` (`--app` · `--window`) | [`references/harness.md`](references/harness.md) when a response carries `harness`, or a workflow repeats |
| Add a platform or action (contributors) | — | [`references/extending.md`](references/extending.md) |

Options per command: `<command> --help` (for `web` · `app` · `desktop`: `<group> <action> --help`).

## Common rules

- **Borrow devices; do not pick them by name (#953).** Start every app task with `device acquire --platform <ios|android> --purpose "#issue"`, use the returned `device` as `$DEV`, and always finish with `device release --device "$DEV"` (it shuts the device down if this borrow booted it). Sessions share one computer's devices: do not create simulators or AVDs with `simctl create` or `avdmanager`, and do not take a running device with no ledger record (a person may be using it; if it must be that one, ask the user and pass `--device`). Control commands take `--device`; without it the command uses `$DEV`, then the only attached device, and with several and no choice stops with `no_device`.
  Per `verdict`: `reuse` · `reclaim` → proceed · `wait` (`device_busy`) → call again with `--wait 90` or do other work first · `ask` (`needs_user`) → show the `reasons` as is and ask · `no_match` → check `devices` and widen the conditions.
- **Memory risk is the user's call.** On `is_memory_risk` in `needs_user`, `host_memory_pressure`, `device_budget_exceeded` or `pressure: critical` (from `doctor --resources` or `devices`), ask before booting a new virtual device, and call again with `--user-approved` only after they answer (`acquire` · `boot`); `--yes` does not pass this gate. Never shut down another session's emulators, simulators or processes, and do not poll `doctor --resources` waiting for pressure to drop: show `non_device_consumers` and ask what to close. Budget (`device benchmark`) and boot order: `references/devices.md`.
- **When a person finishes login, 2FA or data setup, run `device mark --device "$DEV" --kind login --name <provider>`** (#954), or in the browser `web profile mark --kind login --name <provider>` (#956); the next session gets that state with `--need login:<provider>`. On a marked device `erase` and `delete` refuse without `--yes`. In Claude Code a hook blocks raw `simctl create|delete|erase` · `avdmanager create|delete` · `-wipe-data` · `emu kill`.
- **Each command returns one JSON object**: `ok`, `code` (decide by code, not message text), `next` (candidate next commands). An element not found comes with `candidates` (what is on screen) and `locale`: pick from them, do not keep guessing. On `bad_args` read `unknown` · `did_you_mean` · `valid_options` · `example` and fix the call (`empty_values`: an option's value was empty, `$VAR` unset). Do not trim output with `head`, `cut` or python (it cuts `next`, `memory`, `known_fix`); use `--brief` or `--fields a,b` (`references/memory.md`).
- **Use what a response gives you.** `known_fix`: try it first (`kb show <id>`; with none, `kb search "<error text>" --code <code>`). `memory`: try that approach first, then `learn --key <that key> --result ok|fail`. `harness`: open its `readme` before repeating work on that site, app or window. After solving a stuck point with a workaround (`learn_hint`), `learn` it before finishing, and run `session-check` when the task ends (`references/memory.md`).
- **A web or app command stops at an OS dialog or permission prompt** ("wants to control ...", a file picker, a browser menu): do not hand it to the user. Run `desktop doctor` and `desktop find` yourself (`../pro-desktop-control/SKILL.md`), say what failed, and only then ask, and only for a password, biometrics or a missing Accessibility grant.
- Captures are WebP, 1200 px long edge (`--keep-format` only for pixel comparison). If text is enough to confirm (`web assert` · `app tree` · logs), do not read the image: images are the most expensive thing to read.
- **No coordinate clicks with raw host-mouse tools** (`cliclick` · AppleScript · CGEvent): they steal the user's cursor and you cannot tell what was pressed. Use `app tap` for apps, `web find` → `web click --ref` for the web, and for other programs on screen only `desktop` inside a `desktop session start` (accessibility presses without moving the mouse when possible; it stops if the user moves the mouse or types).
- **Never handle credentials as plain text.** Instead of `--text` on the command line use `--cred` (saved) · `--text-env` (one-off), and `$CRED_*` environment variables in command strings. Never copy values into results, reports, issues or commits, never write secrets into `access`, never read credentials straight from config files.
- **Mutating actions (submit · delete · pay · send) run without asking only locally.** Anywhere else stop and ask (`references/web-quick.md` safety contract). For admin consoles (Play Console · App Store Connect · billing) use `web open --readonly`; `--confirm-mutating` only when approved. `desktop` blocks install · agree · finish · delete · save buttons by default (`mutating_blocked`): tell the user what the click changes, then `--confirm-mutating` on that one click.
- **When stuck, in this order** (#934): the action's `--help` > `kb search` > `web script` (web) · `app flow` (app). Do not write new raw Playwright or CDP scripts, direct `adb` · `simctl` · `maestro` calls or wait loops (they bypass the shared connection, time limits and secret masking), and tell any agent you delegate to use this skill instead. Ask first before workarounds that write to the user's account (creating Apps Script projects, calling APIs directly).
- Do not call AI generation APIs to produce captures. While waiting for a one-time code (OTP) do not submit the login form again: a new code is sent and the previous one becomes invalid. `--timeout` is in seconds (max 300); 3000 is rejected with `timeout_too_large`.

Failure codes and their next action are in each group's reference (section "Failure code → next action"). Read `../references/agent-conduct.md` when a tool is missing or you are about to say it cannot be done, `../references/sensitive-info.md` right before saving an artifact or posting to GitHub, and `../references/evidence-attach.md` when attaching captures or logs to an issue or comment.

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-launch`.
Keys for this skill: the common `language`, `tone`, `rules` only.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.
