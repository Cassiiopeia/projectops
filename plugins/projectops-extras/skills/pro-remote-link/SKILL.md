---
name: pro-remote-link
description: "Give one link to open a desktop agent app (Orca, Paseo) on this computer from outside: Orca through a cloudflared quick tunnel and its saved pairing link, Paseo through its relay pairing link. Use for 'Orca link', 'Orca URL', 'Orca tunnel', 'Paseo link', 'remote link', 'open from outside'."
---

# Remote link

## When to use

- "Give me the Orca URL / Orca link", "Paseo link", "remote link", "I want to open Orca / Paseo from outside", "make the link again"
- The user is away from the computer (Claude remote control, another account or device) and wants a desktop app in a browser.
- Not this skill: exposing a service on a domain for good is `pro-synology-expose`; letting agents here work on another computer is `pro-orchestra` (`machine add`).

**Goal: answer with one link the user can open.** Say nothing about tunnels, relays, logs or retries unless something failed.
Reply in the user's language. If the user names no app, run `apps` and use the one that is running (ask only if both are).

## Supported apps

| App | Connection | Needs | Harness |
|---|---|---|---|
| `orca` | tunnel: cloudflared quick tunnel (`*.trycloudflare.com`) + a pairing code from `orca pair`, rewritten for the tunnel | Orca desktop running; cloudflared (downloaded by `open` only after the user agreed); no Cloudflare account | `harness/orca.md` |
| `paseo` | relay: the Paseo CLI makes a fresh `https://app.paseo.sh/#offer=...` link; no tunnel, nothing saved | Paseo desktop running, relay on | `harness/paseo.md` |

Each app has a harness with its facts (port, CLI location, link shape, what to do when it is not running).
A local copy `~/.projectops/work/remote-link/harness/<app>.md` wins over the bundled one. Read the harness first (`apps` shows
which file is in effect). If a fact there turns out wrong, fix the local copy and add a line to its change log.

**Adding an app:** write `harness/<app>.md` and `scripts/remote_apps/<app>.py` (`NAME`, `CONNECTION`, `inspect()`;
relay apps add `fresh_link()`; tunnel apps may add `tunnel_link(host, should_pair_again)` to build their own link), then register it in `scripts/remote_apps/__init__.py`.

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py remote-link <command> [args]` (Windows: `python`). Later blocks write `"{PYTHON}" "{SCRIPTS}/remote_link_cli.py"` for this entry point.
If that file is missing or answers `scripts_not_found` or `bad_args`, find the scripts with the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-remote-link`) and call `remote_link_cli.py` directly.
Output is JSON (`ok`, `code`, `summary`, `next`).

| Command | Does |
|---|---|
| `apps` | Supported apps, how each connects, whether each is running and reachable from outside now, harness in effect |
| `status` | Quick tunnels running on this machine, which one this skill manages, whether it answers |
| `ports --process NAME` | TCP ports a process (name contains NAME) listens on: macOS, Windows, Linux |
| `local --port N [--path P]` | Status code and `<title>` of a local page (use it instead of curl, so it works the same on Windows) |
| `open --port N [--path P] [--fresh] [--install yes\|no]` | Reuse the live tunnel for the port, or stop stale ones for that port and start a new detached one. Waits until it answers. Without cloudflared it downloads nothing until the user agreed: `install_needs_consent` returns `ask_user` (what, why, where); rerun with `--install yes` or `no`. The answer is remembered and shared with `pro-ui-design` |
| `stop --port N` · `stop --all` | Stop quick tunnels |
| `link save --app orca` | Save the pairing code or link in `TUNNEL_LINK` (owner-only file under `~/.projectops/work/remote-link/`). Tunnel apps only |
| `link get --app orca --url URL [--pair-again]` | Orca: the web link for that tunnel, built from the saved pairing code; with none saved (or `--pair-again`) it makes one with `orca pair` and saves it |
| `link get --app paseo [--enable-relay]` | Relay apps: a fresh pairing link from the app's CLI. `--enable-relay` only after the user agreed |

## Flow: Orca (tunnel)

1. Read the harness. Check the port it names with `local`; if it is not Orca Web, use `ports` and the harness "not running" steps.
2. `open --port <port> --path web-index.html` → `url`. A reused tunnel is normal and fast. Write `--path` without the
   leading slash: Git Bash on Windows rewrites `/page` into a file path (the CLI restores it when it can).
3. `link get --app orca --url <url>` → `link`. Send the user only that link. The first time it pairs through the Orca
   CLI by itself (`source: orca_cli`); later calls reuse that pairing (`source: saved`).
4. The user says the link is refused (they removed the device in Orca): `link get ... --pair-again`.
5. `no_saved_link` or `pair_failed` (no Orca CLI, or it gave no code): ask the user once for a pairing code by hand
   (harness "Getting a pairing code by hand"), then `TUNNEL_LINK='<code>' ... link save --app orca` and repeat step 3.
   `host_not_found`: try `--pair-again` first, then the same, and note in the harness that the link format changed.
6. `local_dns_ready: false` only means this computer's resolver has not seen the new name yet. Other devices are fine; do not retry for that.

## Flow: Paseo (relay)

1. Read the harness. `link get --app paseo` → `link` (`https://app.paseo.sh/#offer=...`). It is new on every call.
2. Send the user only that link. If the reply has `warning` (no daemon password), add it in one line with `warning_fix`.
3. `relay_off`: ask the user whether to turn on the Paseo relay. Only if they agree, run `link get --app paseo --enable-relay`.
4. `app_not_running` or `tool_missing`: follow the harness ("If Paseo is not running", "Where the CLI is").

## Rules

- **The link is a key** to this computer's agents and terminals. Send it only to the user in this chat.
  Never put it in issues, commits, logs, reports or other services.
- Never restart or stop an app's daemon, change its listen address or turn on its web UI. A restart can cut off the
  session that asked. Turning on the Paseo relay or setting a password happens only when the user asks.
- Stop only quick tunnels for the port you are opening, or all of them when the user asks.
- Tunnels started by `open` are detached, so they outlive the agent session. They still die when the computer sleeps or the
  network changes; the next request opens a new one.

## Codes

| `code` | Do |
|---|---|
| `install_needs_consent` | Ask the user with `ask_user`, then `open ... --install yes` or `--install no` |
| `install_declined` | Do not ask again and give no link; `--install yes` only if the user now asks for it |
| `tool_missing` | Orca: cloudflared is missing and its download failed; `next` has the manual ways (winget waits on an admin prompt, so only with the user at the screen). Paseo: the CLI was not found, see the harness |
| `local_not_listening` | Orca Web is not on that port: follow the harness |
| `rate_limited` | Cloudflare refused a new quick tunnel (HTTP 429). Wait a few minutes, then `open` once more; never retry in a loop |
| `no_tunnel_url` · `not_answering` | Read the log path in the reply; retry `open` once |
| `no_saved_link` · `host_not_found` | Orca steps 4 and 5 |
| `url_required` | Tunnel app without `--url`: run `open` first |
| `relay_off` | Ask the user before `--enable-relay` (Paseo step 3) |
| `app_not_running` | Start the app as the harness says, then `apps` again |
| `pair_failed` | The app's CLI gave no link: read `summary` (or `stderr`) and the harness; the output shape may have changed. Orca: step 5 |
| `not_needed` | Relay apps have nothing to save; use `link get` |
