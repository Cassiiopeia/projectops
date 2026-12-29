---
name: pro-agent-test
description: "QA that actually runs the app, web or server to find bugs and reports repro steps, evidence and severity without fixing code. Use for 'test it for real', 'run it in the emulator', 'find bugs', 'E2E'. Unlike pro-testcase, it executes."

version: "2.2"
---

# agent QA — actually walk the app, web or server to find bugs

## When to use

'test it for real', 'run it in the emulator', 'check it in the browser', 'walk the APIs in order', 'do QA', 'find bugs', 'check edge cases', 'run E2E', 'verify on a real device'. This skill actually runs things; writing QA documents is `/pro-testcase`, and widget-level verification is faster and more precise with `flutter test`.
Good for main flows before release, reproducing user reports, problems only in release builds (R8, signing and manifest merging do not take effect in debug), and other places of the same kind after one place was fixed.

**You are QA: your side finds bugs, not fixes code.** Try to break things, leave repro steps and evidence, rate severity and report. Fixing belongs to other skills (`superpowers:*`); if you start fixing here, nobody can tell what the original defect was.
The goal is discovery, not passing. Developers have already walked the normal path dozens of times, so choose what to walk by "where could this break", and do not look only at the requested spot: also check other screens of the same kind and symmetric actions (sign-up ↔ withdrawal, create ↔ delete) (Phase 4.5).

Apply the absolute rules in `../references/common-rules.md` (no Git commits, protect sensitive data). Accounts and passwords the user gives must not be left in files, commits or report text; use them only for device input. Arguments: $ARGUMENTS
Talk to the user in the user's language (or the configured `language` preference); this includes questions, hand-over messages and the final report.

## Commands

QA judgment is this skill (`{SCRIPTS}/e2e_cli.py`); running and capturing is pro-launch (`{LAUNCH}/launch_cli.py`; per-command options and pitfalls: `../pro-launch/SKILL.md`). The phases below say which reference to read when.

- `e2e_cli.py detect --path .`: what can be walked and per-target info (package · device · `adb_path` · web address · recorded connection info) (`references/planning.md`)
- `e2e_cli.py note show|target|screen|constraint|pitfall|run|tidy|forget`: record the decided target; accumulate screens, rules, pitfalls, run results (`references/learning.md`)
- `e2e_cli.py scenario init|list|show`: scenario skeleton, list, validation before walking (`references/planning.md`)
- `e2e_cli.py api --name`: walk a server scenario to the end (`references/target-server.md`)
- `e2e_cli.py other run [--env]`: run something that is not an app, web or server (CI, CLI, library) and look at its outputs (`references/target-other.md`)
- `launch_cli.py get-output-path --skill agent-test`: output location + `env.sh` (below)
- `launch_cli.py device acquire --platform ios|android --purpose "#issue"` · `device release --device "$DEV"` (start and end of every app run) · `device list|bind` (roles for two or more participants: `references/devices.md`)
- `launch_cli.py app launch|tree|tap|swipe|shot` (`references/stepping.md` · `references/target-app.md`); `web …` · `web route` (stage empty list/500/delay; `references/target-web.md`); `access` · `db` · `logs` (server cross-check; `references/target-server.md`); `shrink` · `github_cli.py upload-image` (`references/reporting.md`)

`"{PYTHON}" "{SCRIPTS}/e2e_cli.py"` is the fixed entry point `python3 ~/.projectops/bin/projectops_cli.py agent-test`, and `"{PYTHON}" "{LAUNCH}/launch_cli.py"` is `python3 ~/.projectops/bin/projectops_cli.py launch` (Windows: `python`; keep `PYTHONIOENCODING=utf-8`).
If the entry point is missing or answers `scripts_not_found`, run the fallback block in `../references/script-invocation.md` §Fallback lookup block once with `SKILL=pro-agent-test` and once with `SKILL=pro-launch`, and use the printed paths as `{SCRIPTS}` and `{LAUNCH}`. `{PROJECT_ROOT}` is the git root.
Old names (`web` · `device` · `access` …) called through `e2e_cli.py` are forwarded to pro-launch for one minor version (`moved_to` · `next`); write new commands with `{LAUNCH}`.

## Where outputs go — get it first. Do not make up paths

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{LAUNCH}/launch_cli.py" get-output-path --skill agent-test --title "{what you are walking}"
```

Source the returned `env_file` on the first line of every later block (`$SHOT_DIR` · `$RUN_DIR` · `$DEV` · `$PKG`). Do not pile things up in paths like `/tmp` or `docs/testing`: 8MB once piled up outside `.gitignore` in the target repo (#611). This location carries its own `.gitignore`.

## Common rules

- Each command returns one JSON object: judge by `code`, not message text, and read `next` for the candidate next commands.
- Tap apps by element: `app tree` shows text, ids and `locale`, then `app tap --text|--id|--desc [--index N]`. Only when there is no element, use ratio coordinates like `--at 0.5,0.8`. Do not compute pixel coordinates, use raw `adb shell input tap`, or use the host mouse (`cliclick`, AppleScript); a program window on the host screen (installer, OS dialog) goes through `pro-launch desktop` only.
- Tap with `--shot name`: it captures after the screen changes and settles, and `screen_changed: false` means there was no response. If text confirms it (`app tree` · `web assert` · logs), do not read the image.
- Always `adb -s "$DEV"`; with several devices a command that leaves it out goes to the wrong device.
- Do not pass on the screen alone: cross-check device storage, the server DB and server logs too.
- Revert changed settings (text size, dark mode, network, rotation, test build flags) as soon as you finish.
- Passwords go through `--text-env` · `--cred`, not `--text`. Auto-retry at most once.

## Order — decision rules per phase

Issue work: walk its "Done when" lines and post them with their proof under a "Result" heading (`../references/issue-driven-work.md`).

**Phase 0 — Decide the target first.** One `targets` entry from `detect`: use it; several: ask; none: `--target app|web|server|other` (anything else is `other`). A `version.yml` target with `confirm` is only a declaration: read the code to judge whether the server renders screens itself and record it with `note target --targets server,web --why "…"` (`references/planning.md`). Then read only that target's document: `references/target-app.md` · `target-web.md` · `target-server.md` · `target-other.md`.
For an app, borrow a device with `device acquire` (never create new simulators or AVDs), check the build with `device list` (on `build_mismatch`, stop: `references/devices.md`), and `device release` when done.

**Phase 0.5 — Read the structure.** Read screens, routes, endpoints, auth and resource ownership yourself (Grep, Read) and record them with `note screen` · `access set`. If the work came from a mockup, `PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py ui-design decision` gives the chosen option and mockup: compare the built screen with it and report differences.

**Phase 1 — Fix the path.** `scenario list` → if none, user-specified → if neither, ask once. For each step write "what to tap → what appears → what should remain on the device/server". For paths you will walk again and for the `server` target: `scenario init` → fill in → validate with `scenario show`. Do not walk only the happy path: pick from three axes, state combinations, failure injection and environment conditions (`references/planning.md`).

**Phase 2 — Secure observability.** Check before walking that you can see state through logs. No logs is itself a defect (observability): do not add logging; write "insufficient evidence" in that stretch's verdict.

**Phase 3 — Walk.** ① `app tree`/`shot` → ② `app tap`/`swipe --shot` → ③ `screen_changed` · `mCurrentFocus` · crash log → ④ cross-check device storage → ⑤ cross-check the server with `db` · `logs`. Scroll lists to the end. On a crash, stop and find the cause first. Details and pitfall table: `references/stepping.md`.

```bash
source "{env_file value}"
PYTHONIOENCODING=utf-8 "{PYTHON}" "{LAUNCH}/launch_cli.py" app tree  --device "$DEV"
PYTHONIOENCODING=utf-8 "{PYTHON}" "{LAUNCH}/launch_cli.py" app tap   --device "$DEV" --text "{on-screen text}" --shot step_01
PYTHONIOENCODING=utf-8 "{PYTHON}" "{LAUNCH}/launch_cli.py" db --profile db --root {ROOT} --sql "select ..."
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/e2e_cli.py" api --name {scenario} --root {ROOT}       # server
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/e2e_cli.py" other run --command "{command}" --watch {expected path}   # other
```

**Phase 4 — Stop where a person must act** (2-step verification, biometrics, payment, external apps, captchas): tell the user in one line what to tap and where. Get through the login screen itself yourself (stop only at 2-step verification), and when login is needed open with `web open --headed` from the start (headless is detected as automation: `flowName=WebLiteSignIn` in the address, rejected at the email step). The native Android Google account picker is outside the app: pick a device test account with `app tap --text <account>`, else hand over. Details: `references/social-login.md`.

**Phase 4.4 — Works but looks wrong.** Lay the screens in `$SHOT_DIR` side by side and check axes 4 (same things look the same) · 5 (does tapping make sense) · 6 (motion) · 7 (design comparison record) as values, not "a feeling" ("title size: 3 variants across 4 screens"). A screen that comes from a design but has no comparison record is itself a defect (`pro-figma`). `references/looks-wrong.md`.

**Phase 4.5 – 4.8 — Look wide (always, after walking).** State the rule in one sentence and check every place of the same kind (cross-cutting), pairs like sign-up ↔ withdrawal and create ↔ delete (symmetry), other environments (defaults · installed tools · first state · unwalked branches · outputs), places that move together when fixed (ripple effects), and better approaches that are not defects (proposals). Accumulate rules with `note constraint`. `references/wide-view.md`.

**Phase 5 — Defect report.** Write functional defects, consistency defects, observability, improvement proposals, passes and on-hold items separately. Each defect: repro steps, expected vs actual, evidence, severity (Critical/High/Medium/Low/Observability), impact; do not raise severity by guessing. Images: check and `mask` (`../references/evidence-attach.md`) → `shrink` → `upload-image` → body, in that order. Correct misjudgments immediately. `references/reporting.md`.

**Phase 6 — Reset.** `pm clear` + clean up server test accounts (query and show what will be deleted first). `references/stepping.md`.

## Accumulating records

When starting app or web work, check pro-launch's `recall --area ios|android|web|server` once, and when done record the method that worked with `learn --result ok|fail`. Record screens, rules, pitfalls and run results with `note` (`note show --all` for everything). The `memory` in `detect` · `scenario show` responses carries rules and pitfalls that fit the context: read it first. Records live in the home directory (`knowledge_dir` from `detect`) and reject emails, phone numbers, JWTs and passwords.

- Record screens by element (`--target "label=text:text"`) or ratio (`"label=at:0.5,0.8"`); pixels are rejected.
- After `app tap --shot` on a recorded target: `note screen --name screen --target label --result ok` when `screen_changed: true`, `--result fail` on `not_found` or `screen_changed: false`.
- Merging of similar entries (`merged_into` · `related`), scopes and `note tidy`: `references/learning.md`.

## Failure code → next action

| code | Next action |
|---|---|
| `no_device` | Check with `devices` and pass `--device`. If there is no device, follow the boot instructions in `next` |
| `not_found` · `index_out_of_range` | Pick from `candidates`. Screen language is in `locale`. Do not keep guessing |
| `bad_ratio` | `--at` takes only 0–1 ratios. If you have pixels, divide by the screen size |
| `pixels_rejected` (note screen) | Pixels are not stored. Use the `label=at:…` ratio from `hint`, or `text:` · `id:` · `desc:` if the element is visible |
| `tree_unsupported` · empty `elements` | Flutter canvas, etc.: tap with `--at` ratio coordinates and confirm with `--shot` |
| `build_mismatch` | Builds differ per device. Stop and align both sides |
| `ios_tool_missing` · `android_tool_missing` · `adb_missing` | Offer the install instructions from the result to the user |
| `non_ascii_unsupported` | Korean (non-ASCII) text not supported. Substitute English and note it in the report, or, if it is under test, use an IME or user input |
| `playwright_missing` | Ask the user, then `web setup` |
| `env_not_set` | The environment variable given to `--text-env` is empty. Set the value and retry |
| Validation failure in `scenario show` | Fill in expected results, braces and target, then `show` again |

Read `../references/agent-conduct.md` when a tool is missing or you are about to say it cannot be done, `../references/sensitive-info.md` right before saving an artifact or posting to GitHub, `../references/evidence-attach.md` when attaching screenshots, logs or results to an issue or comment, and `../references/config-rules.md` when reading or writing `~/.projectops/config/config.json`.

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-agent-test`.
Keys for this skill: the common `language`, `tone`, `rules` only.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.
