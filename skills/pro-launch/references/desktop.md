# Desktop — drive programs on this computer's screen

> When to read: before the first `desktop` command in a session, and when a `desktop` result surprises you.
> This is the single source for the `desktop` command contract. The step-by-step procedure (tell the user, approval gates, finish) is the `pro-desktop-control` skill.

`desktop` covers windows that are **neither a web page nor an emulator**: installer wizards, OS dialogs (file open, permission prompts),
desktop app settings. Pages inside a browser stay with `web` (it reads the DOM, which is more exact). Emulators and simulators stay with `app`.

**Platforms**: Windows (UI Automation) and macOS (Accessibility API, `AXPress` · `AXValue`). Same commands and JSON on both; macOS specifics are in [macOS](#macos).

## Contents

- [Commands](#commands)
- [How a press works](#how-a-press-works)
- [The input session](#the-input-session)
- [What is blocked until the user approves](#what-is-blocked-until-the-user-approves)
- [What only a person can do](#what-only-a-person-can-do)
- [Picking the window](#picking-the-window)
- [Reading cheaply](#reading-cheaply)
- [Setup](#setup)
- [macOS](#macos) — permissions, system windows (`overlay`), permission prompts and `osascript`, hidden buttons, banners, keys, browsers
- [Opening a terminal for the user](#opening-a-terminal-for-the-user)
- [Failure code → next action](#failure-code--next-action)
- [Common pitfalls](#common-pitfalls)

## Commands

```bash
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop doctor                      # packages · permissions · permission prompts · agent environment · input session
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop session start --purpose "#985 installer"   # tell the user: keyboard and mouse in use
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop windows                     # titles for --window, window_id for --window-id
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop find --window "Setup" --text "Next"   # candidates with ref · mutating
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop click --ref 3 --shot after_next      # transport: invoke (no mouse) or mouse
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop type --ref 2 --cred <name>           # password fields only via --cred / --text-env
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop wait --text "Completed" --timeout 120
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop wait --window overlay --text "Apple" --timeout 60   # macOS notification / system dialog → matches with ref
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop click --ref 1 --action "<name>"      # a banner's hidden button, name from named_actions (UI language)
PW=... "{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop type --ref 1 --text-env PW --allow-keychain-prompt   # macOS keychain prompt, only after the user said yes (#1226)
"{PYTHON}" "{SCRIPTS}/launch_cli.py" desktop session stop                # always, when done
```

Other actions: `setup` · `tree` · `press` · `focus` · `shot`. Options per action: `desktop <action> --help`.

## How a press works

```
desktop click --ref N
  1) the window comes to the front if it is not
  2) the element supports an action pattern (Invoke · Toggle · SelectionItem · ExpandCollapse)
       → pressed through UI Automation, the mouse does not move        transport: "invoke"
  3) otherwise → mouse click at the element's center, after checking
       that the user has not moved the mouse since our last click     transport: "mouse"
  4) before/after capture of the window → screen_changed, wait until it stops changing, then --shot
```

`desktop type` puts the value through the Value pattern when the field has one (no keys, no mouse). Otherwise it presses the field and
types the characters as Unicode, so Korean and emoji go in regardless of the keyboard layout. `--keys` forces key-by-key typing for fields
that ignore a direct value.

Refs come from the last `tree` or `find` **of this session**, stored per session. A CLI call is a new process, so the element is found again by
its path in the window's tree and checked by kind and name before it is pressed. If they differ, the result is `ref_stale` instead of a wrong press.

**Refs never repeat within a session.** Each `find` or `tree` continues after the last number it handed out, so a ref kept from an earlier
`find` is answered with `ref_stale` instead of pressing or typing into another element. Use the refs of the latest result only, and `find`
again right before you press if you looked something else up in between.

**The accessible name can differ from the visible label** (a button shown as "Set up connection" may be named "Set up new trusted publisher
connection"). When a text search finds nothing, search a shorter word, add `--role button`, or read `tree` and look at `desc`.

## The input session

| Rule | Why |
|---|---|
| Reads (`windows` · `tree` · `find` · `shot` · `wait`) need no session | Looking does not disturb the user |
| `click` · `type` · `press` · `focus` need **this session's** `desktop session start` | The user must know the keyboard and mouse are in use. Relay `tell_user` from the start result |
| One input session per computer (`desktop_busy`) | Two agents on one mouse fight each other |
| Expires after 10 minutes without input; the session-end hook runs `desktop session stop` | A session that left without stopping must not hold the mouse |
| The user moved the mouse or typed → `user_interrupted` (`input_detected`: `mouse` · `keyboard` · `keyboard_or_mouse`), session paused | Never type into what the user is doing. Ask, then `desktop session resume` |
| Input that never pauses while the cursor stays still → `user_interrupted` with `input_detected: continuous` | Usually a device (a drifting gamepad, a stuck key), not a person. Ask; after a yes, `desktop session resume --ignore-user-input` |
| The user says to go on while they (or a device) keep sending input → `desktop session resume --ignore-user-input` (or `session start --ignore-user-input`) | Their word is the override. The session then stops pausing on user input until it stops or expires. Never set it without their yes |
| Keys typed into the terminal or app running this agent are not a takeover | Answering "yes" to an approval question must not pause the session |

**How typing is detected.** Before every `click` · `type` · `press` · `focus`, the OS clock of the last user input is compared with this
session's last input. Windows reads `GetLastInputInfo` (keyboard and mouse together); macOS reads
`CGEventSourceSecondsSinceLastEventType` for key presses (no extra permission). If the OS cannot answer, input is not blocked and
`desktop doctor` / `session start` report `keyboard_check.is_available: false` (only mouse movement is checked then).

## What is blocked until the user approves

| Target | Result | Approve with |
|---|---|---|
| Buttons whose text installs, agrees, finishes, formats, resets, deletes, saves, sends, pays… | `mutating_blocked` + `ask_user` | `--confirm-mutating` on that click |
| `--at` ratio clicks | `mutating_blocked` (`reason: unknown_target`) | `--confirm-mutating` |
| `alt+f4` · `ctrl+w` · `ctrl+s` · `shift+delete` | `mutating_blocked` | `--confirm-mutating` |
| Allow · Trust in either UI language (sign-in approvals, permission prompts, certificates) | `mutating_blocked` | `--confirm-mutating` — say what is being allowed (which sign-in, which app) |
| A named hidden action (`click --action`) whose name is one of the above | `mutating_blocked` | `--confirm-mutating` |

"Next" and "Cancel" are not blocked — a wizard would be impossible otherwise. "Don't save" contains "save" and **is** blocked; that is on purpose,
because it throws work away.

## What only a person can do

| Situation | code | What to say |
|---|---|---|
| UAC consent, sign-in, Ctrl+Alt+Del (the secure desktop) | `needs_user` | relay `ask_user`, wait for "done", then `desktop windows` |
| macOS **Force Quit Applications** window (confirmed by its structure, no password field) | `mutating_blocked` (`reason: close_button_only`) on anything but its close button, on keys and on mouse clicks over it | It does not lock the desktop. Close it with `click --ref` on the element with `mutating: false`; Force Quit and Resume are for the person |
| macOS prompts owned by `SecurityAgent` (keychain access, administrator password) and the login window | `needs_user` | same. `find` can still read the prompt, but click, type, press and focus are refused. Exception below for keychain access only |
| macOS **keychain-access** prompt (an app asks to use an item in the user's keychain) and the user cannot reach the computer | `needs_user` (with `keychain_hint`) | Ask: "<app> asks for your keychain password to use <item>. Shall I enter it?" Only after a yes **in this conversation for this prompt**, repeat the call with `--allow-keychain-prompt` (#1226). Text only through `--cred` or `--text-env`; buttons (Allow, Always Allow, Deny) by `click --ref` on the prompt need no `--confirm-mutating` too. The result says `secure_prompt: "keychain"`, `approved_by_flag: true`. Never set the flag on your own, from an earlier yes, or for another prompt |
| Anything the flag cannot positively classify as keychain access: administrator authentication ("wants to make changes", installs, the System keychain), the login window, the lock screen, Windows UAC or secure desktop, an unreadable prompt | `secure_prompt_not_keychain` (`secure_prompt`, `reason`) | Person only — relay `ask_user`. Do not retry with other options |
| Locked screen | `screen_locked` | ask the user to unlock |
| The window runs as administrator and this session does not (Windows blocks the input) | `elevated_window` | ask the user to press it |
| A password field | `secret_requires_cred` for plain `--text` | use `--cred <name>` or `--text-env VAR`; never paste the value into the command |

## Picking the window

`--window <text>` is matched in tiers, strongest first: handle, pid, **exact title**, **exact app name**, then part of a title.
The first tier with a hit decides. One hit is used; **several hits return `ambiguous_window`** with `candidates`
(`title`, `app`, `window_id`) and nothing is read or pressed. Repeat the command with `--window-id <window_id>`.
`--window-id` is the exact handle from `desktop windows` (`window_id`) and wins over `--window`.

Every result that picked a window carries `window_id`. Before keys go into a terminal or chat window, check it is the one you meant —
two windows of the same app often share a word in their titles (a session name, a folder).

## Reading cheaply

- Start with `find --text "<what you want>"`. `tree` lists everything up to 150 elements and says `truncated` when there is more.
- `tree` reads the window in front unless `--window` names one (part of a title, pid or handle from `desktop windows`).
- Read a `shot` image only when the window has no readable elements (`tree_unavailable`, canvases, some games).
- macOS `shot` of a window captures the window itself, so windows on top stay out (`captured: "window"`). `captured: "region"` is a screen crop and may show what covers it.
- Measured on Windows 11 (2026-10-22): window list 0.004 s, a Chrome window's 227 elements 0.23 s, Explorer's 219 elements 0.39 s.
- Measured on macOS 15.1 (2026-10-22): `windows` 0.85 s per call (process start included), an Electron app's 196 elements 0.16 s, a banner 0.02 s.

## Setup

`desktop setup` installs into the shared venv (ask the user first):

| OS | Packages (all MIT) | Input |
|---|---|---|
| Windows | `mss` · `comtypes` | standard library `ctypes` → `SendInput` |
| macOS | `mss` · `pyobjc-framework-ApplicationServices` · `pyobjc-framework-Quartz` (about 45 MB) | `CGEvent` |

## macOS

**Permissions belong to the host app** that runs the agent (Terminal, iTerm, Paseo, Cursor, VS Code, Orca…), not to Python:
System Settings → Privacy & Security → Accessibility **and** Screen & System Audio Recording → turn it on, then quit and reopen it.
`desktop doctor` names the host app (`host_app`) and the panes (`grant`, `open_settings`).
- `click` · `type` · `press` · `focus` need **both**: with Accessibility only, `session start` works and `click` returns `permission_missing`.
- **Only a person can grant them.** The agent cannot switch them on for its own host app; relay `ask_user` and wait.

**System windows (`overlay`)**: notification banners and system dialogs belong to background processes, so they are never "the window in front".
`desktop windows` lists them with `overlay: true` and `overlay_kind: "dialog" | "notification"`. Name them with `--window overlay`:
`find` and `wait` search every overlay (dialogs first, then Notification Center); `tree` and `shot` take the first one.

**Permission prompts and `osascript`**: the first `osascript` that controls another app (`tell application "Terminal"`) opens a system
prompt "<host app> wants to control <app>" and **`osascript` waits until someone answers it** (minutes, then error -1712).
- Always wrap it: `timeout 20 osascript -e '...'`. On a timeout, run `desktop doctor`.
- Error **-1743** is a different failure: Automation of that app is denied for the host app (-1712 is an unanswered prompt). It is not the Accessibility grant
  `desktop` uses, so do not retry the same `osascript` or send keystrokes through System Events: press by element instead (`desktop find` > `click`, `type --keys`).
  Only the user can change Automation (System Settings > Privacy & Security > Automation).
- `desktop doctor` lists such prompts in `checks` → `permission_prompts` (`prompts`: `window_id`, `app`, `text`) with `next`.
  Allowing gives the host app lasting control of that app: **ask the user before Allow**, and never press Don't Allow on your own either
  (macOS remembers it). While the prompt is up, other windows cannot come to the front (`focus_failed`).

**Hidden buttons**: a banner's Close · Show · Allow · Don't Allow appear in `named_actions` without hovering. Press one with
`click --ref N --action "<name>"`. The decision uses the action name only — the banner body is content, and opening a banner is not blocked.

**Banners leave after about 5 seconds.** `wait --text` returns `matches` with refs, so go straight to `click`:

```
desktop wait --window overlay --text "<banner text>" --timeout 30   # → matches[0].ref, named_actions
desktop click --ref <ref> --action "<Close in the UI language>"     # names come from named_actions
```

**Keys need the window in front.** macOS 14+ ignores a background process asking to activate another app; `desktop` uses `AXFrontmost`
and checks the result. Keys are refused (`focus_failed`) for a system window that cannot take focus — press its buttons instead.
`type --keys` focuses the field through accessibility before typing (no click), and sends one character per key event, so per-digit code boxes work.

**Browsers and Electron**: Chrome and Electron build the page tree only for an assistive client. When the page area is empty, `desktop`
turns it on (`AXEnhancedUserInterface` / `AXManualAccessibility`) and reads again. Pages are deep — pass `--max-nodes 1500 --depth 60`.
If the page belongs to a `pro-launch web` session, use `web` instead.

**App menus (macOS)**: the menu bar of the app that owns the window (File, View, Window...) is read together with the window and its
top-level items come back as `menuitem`. Their sub-items exist only while the menu is open, and pressing a menu with `invoke` shows it for
a moment only, so a deep item (Chrome: View > Developer > Allow JavaScript from Apple Events) is **not reliably reachable**. Say so plainly
and ask the user for that one step, or use the app's own switch when it has one; do not guess a way around it.

**Captures** come out at point resolution (half the pixels on Retina); text stays readable.

### Apple Account two-factor on this Mac

The full recipe (web sign-in, the alert in old and new wording, Allow, the code window, split code boxes, failure branches) is in
[`web-sign-in.md` → Apple](web-sign-in.md#apple). Ask the user before Allow; approve only the sign-in this session just started.

## Opening a terminal for the user

A terminal the agent opens inherits the agent's environment. `CLAUDE_CONFIG_DIR` selects the agent's account profile, so a `/login`
there signs in the wrong profile, and `CLAUDE_CODE_CHILD_SESSION` turns off transcript saving. Strip the agent's variables and let the
user's shell set its own again:

```bash
env -u CLAUDE_CONFIG_DIR -u CLAUDE_CODE_CHILD_SESSION -u CLAUDECODE -u PASEO_HOME ... zsh -ic '<command or alias>'
timeout 20 osascript -e 'tell application "Terminal" to do script "env -u CLAUDE_CONFIG_DIR ... zsh -ic <alias>"'
```

- The names to strip are every variable starting with one of `AGENT_ENV_PREFIXES` (`CLAUDE_`, `CLAUDECODE`, `PASEO_`, `CODEX_`) in
  `scripts/pro_launch/runtime/agent_env.py` — that list is the single source.
- `desktop doctor` warns (`checks` → `agent_environment`) when `CLAUDE_CONFIG_DIR` or `CLAUDE_CODE_CHILD_SESSION` is set, and its `recipe`
  is the full command with this environment's names filled in. Use it before any account or sign-in work in a terminal.

## Failure code → next action

| code | Next action |
|---|---|
| `desktop_deps_missing` | Ask the user, then `desktop setup` (Windows: mss · comtypes, macOS: mss · pyobjc — into the shared venv) |
| `permission_missing` (macOS) | The host app (`host_app` in `desktop doctor`: Terminal, Paseo, Cursor…) needs **both** Accessibility and Screen Recording — `click` fails without Screen Recording. Only a person can grant it: relay `ask_user`, then reopen that app |
| `desktop_session_required` · `desktop_busy` | `desktop session start` · another session holds the keyboard and mouse — wait or ask |
| `user_interrupted` | The user moved the mouse or typed (`input_detected`). Stop, ask, and `desktop session resume` only after they agree. `continuous`: input never paused (a gamepad or stuck key); after their yes, `desktop session resume --ignore-user-input` |
| `needs_user` · `screen_locked` · `elevated_window` | UAC / sign-in prompt · locked screen · an administrator window. Only a person can answer — relay `ask_user` |
| `secure_prompt_not_keychain` | `--allow-keychain-prompt` was set but the prompt is not a keychain-access prompt (`secure_prompt`: `admin_auth` · `login_window` · `lock_screen` · `unknown`, plus `reason`). Person only — relay `ask_user` |
| `mutating_blocked` | Relay `ask_user`; after approval, the `next` command |
| `ambiguous_window` | Several windows match `--window`; nothing was done. Pick the intended one from `candidates` and repeat with `--window-id <window_id>` |
| `not_found` · `window_not_found` · `ref_stale` | Pick from `candidates` · the screen changed since `find` — `find` again |
| `secret_requires_cred` | Password field, or any text for an approved keychain prompt: `--cred <name>` or `--text-env VAR` |
| `tree_unavailable` | `desktop shot`, read it, `click --at x,y --confirm-mutating` after asking |
| `focus_failed` | See [Common pitfalls](#common-pitfalls) |

## Common pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| `windows` shows a title but `tree` finds almost nothing | Some dialogs (Open With, UWP flyouts) draw their content in another window, or close when they lose focus | `desktop windows` again and pick the window that holds the content |
| `click` returns `screen_changed: false` | The press went to a container, or the app ignores the pattern | `find` again with `--role button`, or try the next candidate |
| `focus_failed` | Windows refuses to let another process take the front | ask the user to click the window once |
| A UAC prompt from an installer that asks for administrator rights | It is on the secure desktop; nothing can read or press it | `needs_user` is expected, not a bug — relay `ask_user` |
