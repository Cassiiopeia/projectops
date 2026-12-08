# Orca facts (harness)

> Orca is open source and changes often. Everything here can go stale. When a step below fails, find the new fact,
> write it into the local copy `~/.projectops/work/remote-link/harness/orca.md` (create it from this file), add a line under
> "Change log", and tell the user. The local copy wins over this file.

Last checked: Orca 1.4.253 on macOS, 2026-11-11; Orca 1.4.292 on Windows 11, 2026-12-06. Lines marked "not checked yet"
are best guesses.

## Where Orca Web listens

- Port **6768** (the desktop app's built-in web server, bound to all interfaces).
- Check: `local --port 6768` returns `title: "Orca Web"`.
- If 6768 does not answer: `ports --process orca` lists the ports the Orca process listens on (works on macOS, Windows
  and Linux); run `local --port N` on each and take the one titled `Orca Web`.
- `apps` uses the same port and title (`scripts/remote_apps/orca.py`). If they change, its `ports` fallback still
  finds Orca Web, but update both.
- Not Orca Web: the second, loopback-only port (for example `127.0.0.1:61115`) answers 404 at `/`.

## If Orca is not running

- macOS: `open -a Orca`.
- Any OS with the Orca CLI (see "Where the CLI is"): `orca open` starts Orca and waits until it answers.
- Windows (PowerShell, checked on 1.4.292): `Start-Process "$env:LOCALAPPDATA\Programs\Orca\Orca.exe"`;
  if that path is missing, find `Orca.exe` under `$env:LOCALAPPDATA\Programs` or the Start menu shortcut.
- Linux (not checked yet): start the `orca` desktop entry or AppImage the user installed.
- Wait up to 30 seconds and check again. Still nothing: tell the user Orca desktop is not running on that computer and stop.
- When you confirm a Windows or Linux path, replace "not checked yet" with the version and date.

## The link the user opens

- Shape: `https://<tunnel>/web-index.html#pairing=<percent-encoded orca://pair?code=...>`
- The `code` is base64 of a JSON object (`v`, `endpoint`, `deviceToken`, `publicKeyB64`, `pairedDeviceId`, `scope`;
  older codes also had `hostDescriptor`). The rest binds the browser to this computer.
- `link get` builds this link itself (`scripts/remote_apps/orca.py`): it takes the pairing code (bare or inside an
  earlier web link), sets `endpoint` to `wss://<tunnel host>` whatever address it had, and wraps it as above.
  Through the tunnel the browser dials the tunnel host over TLS on 443, so a LAN address such as `ws://192.168.x.x:6768`
  or `ws://<host>:6768` never works from outside.
- If the code cannot be decoded, `link get` falls back to swapping every `*.trycloudflare.com` inside the saved link.
- The page to check through the tunnel: `/web-index.html`. The WebSocket upgrade on `/` answers 101 through the tunnel.

## Where the CLI is

- PATH (`orca`), or inside the app: Windows `%LOCALAPPDATA%\Programs\Orca\resources\bin\orca.exe` (checked on 1.4.292),
  macOS `/Applications/Orca.app/Contents/Resources/bin/orca` (not checked yet), Linux `/opt/Orca/resources/bin/orca`
  (not checked yet). On Linux `orca` on PATH is usually the GNOME screen reader, so the adapter does not use PATH there.
- Another folder: set `PROJECTOPS_ORCA_CLI` to the full path.

## Getting a pairing code

- Automatic: with no saved pairing (or `link get --pair-again`), `link get` runs
  `orca pair --mobile --address <tunnel host> --json` against the running Orca and saves `result.pairingUrl`
  (`orca://pair?code=...`, endpoint `ws://<host>:6768`, rewritten as above). Orca reuses an unused offer until
  `--rotate`; nothing restarts and paired devices stay connected. `orca pair devices` lists paired devices and
  `orca pair revoke <id>` removes one.
- A saved code keeps working while that paired device is still listed in Orca. If the user removed the device,
  the old link is refused: run `link get --pair-again`.

## Getting a pairing code by hand

Only when the CLI is missing or `orca pair` fails (`no_saved_link`, `pair_failed`):

- Windows (checked on 1.4.292): Orca desktop > Orca Mobile > "Pair another device" > "Copy pairing code" copies
  `orca://pair?code=...` with a LAN endpoint. Those two buttons are not in the UI Automation tree; when driving the
  screen, click them by position.
- macOS: the mobile / web pairing entry in the sidebar gives a link for a browser or phone.
- The user pastes it in chat. Save it with `TUNNEL_LINK='<code or link>' ... link save --app orca` (never on the
  command line). Either form works; `link get` rewrites the endpoint.

## Troubleshooting

Facts from one Windows session (Orca 1.4.292, Korean UI, 2026-12-06). "Suspected" rows are not confirmed.

| Symptom | Cause | Fix | Confidence |
|---|---|---|---|
| Page says the code grants limited (mobile) access, the user cannot connect | The code came from "Orca Mobile > Pair another device" (`scope: mobile`); `link get` now prints a `warning` for such codes | Settings > Remote Orca servers > This computer > Share > Custom address `wss://<tunnel host>` > Create link, and use the **browser link** (`scope: runtime`) | verified |
| "Unauthorized. This pairing link may have expired or already been used." | The link was already opened in a browser; an unused link also expires in about 1 hour | Create a new link for each browser. Never open the link yourself before handing it over | observed |
| "Orca refused this browser", desktop toast "a device tried to connect but is not paired" | Not confirmed; likely an old link or a stale pairing saved in the browser | New link in a private tab, or "Clear saved server" in the page | suspected |
| Link stops working after a while | The quick tunnel was replaced and its host changed | Open the tunnel again and create a new link | verified |
| `no_tunnel_url`, the log shows HTTP 429 | Cloudflare quick tunnel rate limit | Wait a few minutes and try again | verified |
| `winget install cloudflared` never ends | It waits for a UAC prompt | Use the portable cloudflared exe | verified |
| `--path /web-index.html` ends with `internal_error` | Git Bash (MSYS) rewrites the path | Run with `MSYS_NO_PATHCONV=1` | verified |

- Every link is for one browser. Say so in the answer and make a new link when the user asks again instead of reusing a saved one.
- Driving the Orca UI: `pro-launch desktop find` can miss elements of the share dialog and pauses with `user_interrupted` while
  the user is at the PC. `orca computer get-app-state / set-value / click --element-index --app Orca` worked without taking the
  pointer; some buttons answer `background_unavailable`. The share dialog shows the new browser link as text, the active
  links with their last-used time, and a revoke button for each.

## Change log

- 2026-11-11: first version.
- 2026-11-15: skill renamed to pro-remote-link (CLI `remote_link_cli.py`); the local copy lives at `~/.projectops/work/remote-link/harness/orca.md`.
- 2026-12-06: checked on Windows (Orca 1.4.292). `link get` makes the pairing code with `orca pair` and rewrites its
  endpoint to the tunnel host; the desktop "Copy pairing code" (LAN endpoint) also works. Added the CLI location.
- 2026-12-08: added the Troubleshooting table and the `scope: mobile` warning of `link get`.
