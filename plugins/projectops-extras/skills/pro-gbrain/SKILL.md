---
name: pro-gbrain
version: 2.1
description: "Manage GBrain installation, harness connections, credentials, capture triggers, ingestion, search, embeddings and publication through one entry point. Attach repos, diagnose and repair connections, share access and detach safely."
---

# Manage GBrain

## When to use

- Install or configure GBrain, connect Claude Code or Codex, save or summarize project knowledge, configure ingestion triggers, search, embeddings, or publish a document: follow `references/unified-management.md` and stay in this skill.
- "Attach gbrain to this project", "connect this repo to a brain", "make a team brain for this repo": **add**. "How are our brains doing?", "is the team brain syncing?": **status**. "The team brain is broken": **repair**. "Give <name> access to the team brain": **share**. "Detach this project from the brain": **remove**.
- "Our team already runs a brain server", "register the brain server on this machine": **registry add-provisioner** or **registry import**.
- Knowledge note writing delegates to `pro-brain`. Preserve unrelated personal memory.

## Which skill owns what

- `pro-brain` owns notes, the repo switch (`version.yml` knowledge block), the rule block, a member's own MCP connection and `doctor` (`brain_cli.py setup`, `connect --team`, `doctor --to team`).
- `pro-gbrain` (this one) owns brains, brain servers, the private registry, member keys and sync machines (`gbrain_cli.py add`, `share`, `registry`, `status`).

"Connect this repo to the team brain" starts here (`detect` > `add`, which runs pro-brain setup for the repo part). "Give my teammate access" is `share`; the teammate's own connection is pro-brain `connect --team`.

Reply in the user's language. The user needs to know nothing about GBrain: ask at most three questions (the mode, the
team write model when the answer is team, then one "go ahead?" over the plan), each with the recommended answer first.
Non-technical explanation: `references/how-it-works.md`.

## Secrets pasted into the chat

When a token-shaped value, an admin key or a `postgresql://user:pass@` string appears in the conversation (for example an
admin page's "copy the whole guide" text), say once, plainly, that it is now exposed and should be replaced. Never repeat
it, never store it from the chat, and never use it. Rotate steps: issue a new key (brain server admin page, or
`share --project KEY --member NAME --apply --yes`), revoke the old one there, store the new one with `launch cred set`
(`--prompt` in a separate terminal or `--from-file FILE --delete-after`), then `brain_cli.py connect --team --rotate`.
A leaked database password is rotated by the brain admin on the server.

## What it never does

- Deletes nothing: no database, role, source, clone, file or registry key. `remove` only disables this machine's sync
  script and flags the registry entry, after the user typed the project key.
- Prints no secret: the admin key, writer password and tokens stay in memory, the credential store or 600 files. `share`
  writes the teammate message to a private file (and the clipboard), never to the chat.
- Changes personal MCP entries or hooks only for an explicitly selected harness through the unified management flow; preserves unrelated entries, mounts and sources. Never pushes to
  a protected branch, never puts owner hosts or accounts in a repo. Owner-specific values live only in the private
  registry (`~/.projectops/config/config.json`, `project-blueprint` section).

## Calling the CLI

`PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py gbrain <command> [args]` (Windows: `python`). Later blocks write `"{PYTHON}" "{SCRIPTS}/gbrain_cli.py"` for this entry point.
If that file is missing or answers `scripts_not_found` or `bad_args`, find the scripts with the block in `../references/script-invocation.md` §Fallback lookup block (extras) (`SKILL=pro-gbrain`) and call `gbrain_cli.py` directly.

Output is always JSON (`ok`, `code`, `summary`, `next`). Decide by `code`, follow `next`.

## Commands

For installation, harness wiring, ingestion, search, embeddings, publication and event policy, use the `manage`, `triggers` and `event` commands in `references/management-cli.md`. Start an unspecified management request with `manage doctor`, then `triggers`; do not make users choose a second skill.

| Intent | Command | Writes |
|---|---|---|
| Look at the situation | `detect [--repo PATH] [--project KEY]` | no |
| Show the steps for a mode | `plan --mode team\|own\|repo-only [flow options]` | no |
| Attach (resumable) | `add --mode M --apply --yes [flow options]` | yes |
| Re-run every step (idempotent) | `repair --project KEY --apply --yes [--mode M] [--steps a,b]` | yes |
| All team brains at a glance | `status [--project KEY]` | no |
| End-to-end check only | `verify --project KEY` | throwaway token, revoked |
| Teammate access + kit | `share --project KEY --member NAME [--scope read_only\|read_write] [--repo PATH] [--apply --yes]` | private message file |
| Register a brain server | `registry add-provisioner --name N --base-url URL --credential CRED [--apply --yes]` | private registry |
| Copy brains from another machine | `registry export --out FILE` there, `registry import --file FILE [--apply --yes]` here | private registry |
| Detach | `remove --project KEY [--apply --confirm KEY]` | renames sync.sh, flags registry |
| Wire a harness: every Claude Code profile, or the omp bridge | `manage doctor` (`claude_profiles`), `manage harness --harness claude-code\|omp [--all-profiles] [--config-dir DIR] [--remove] [--apply --yes]` | profile settings or omp `mcp.json` (backed up) |

Flow options: `--capture MODE`, `--claude-md add|decline`, `--contact WHO`, `--write direct|sync` (team),
`--mcp-url URL --mcp-name NAME` (team brain without a provisioner), `--no-first-sync`, `--steps a,b`.

## add

1. `detect`: show the project key (and where it came from), default branch, own GBrain and brain server in one or two lines. If `provisioner` is null and the team runs a brain server, show `provisioner_hint` (register or import).
2. Ask **the one question** from `question` ("alone or with your team?"), `recommended` first with its `why`. For team also ask `team_write_question` (members write `direct`, or through the repo with `sync`).
3. `plan --mode <answer> [--write direct|sync]`: show the steps, `repo_preview.version_yml_diff` / `block_diff` and `server_preview` when present. Ask "go ahead? (recommended)" once.
4. `add --mode <answer> --apply --yes`. On failure show `summary` and `next` in plain words; after the fix run `add` again (finished steps are skipped) or `repair` to redo everything.
5. Commit the repo changes (`version.yml`, rule block) with `pro-commit` on an issue branch and open a PR per the repo's rules. Never push to a protected branch.
6. Report briefly: what was set up, where the sync runs, and for a team brain the `share` line per teammate.

Project key priority, the steps of each mode (`repo-only`, `own`, `team --write sync|direct`) and which machine may run the `local` step: `references/add-flow.md`.

### Codes

| `code` | Do |
|---|---|
| `manual_server_steps` | No brain server configured: show `server_steps` to the brain admin; continue with `--mcp-url --mcp-name` |
| `provisioner_credential_missing` | The user stores the admin key in a terminal with the shown command (never in chat) |
| `provisioner_unreachable` / `provisioner_auth_failed` | Network or VPN, or a wrong admin key; nothing changed |
| `team_database_not_empty_unknown` | The server refused to adopt a database with unknown data; the brain admin checks it. Nothing was dropped |
| `writer_secret_missing` | The writer role existed before; get its password from the brain admin into the shown 600 file, then `repair` |
| `sync_database_unreachable` | Start the database tunnel to the brain server, then `repair` |
| `sync_clone_mismatch` / `sync_folder_not_empty` / `source_id_taken` | Something else already lives there; nothing was changed. Report it |
| `verify_failed` | Read `verification.checks`. Sync: `write_refused.passed: false` is serious (a read-only token can write): report `probe_slug`. Direct: `write_allowed.passed: false` means members cannot write (`write_allowed.detail` is the server's reason); check the server's scope for read_write keys |
| `invalid_scope_preset` | The brain server cannot issue read_write keys: the brain admin issues the member key in its admin page |
| `needs_consent` / `confirmation_mismatch` | Ask, then re-run with `--apply --yes` (remove: `--confirm <project>` typed by the user) |

## status, repair, share, remove

- **status**: every team brain from the registry and the brain server. A brain on the server but not in the registry shows `in_registry: false`: report it, do not adopt it silently.
- **repair**: re-runs all steps of the recorded mode; safe on a working brain.
- **share**: one key per teammate and one teammate kit written to a private 600 file (and the clipboard), never to the chat. Tell the user to send it one to one and delete the file. If `rule_branch.branch` is null, the rule is not on a shared branch yet: say so and merge it first.
- **remove**: show what stays (server brain, data, clone, notes) and what changes, ask the user to type the project key, then `remove --apply --confirm <key>`. Server-side removal is the brain admin's manual job.

Scopes, kit contents and `status` fields: `references/add-flow.md`.

## Brain server (provisioner)

Team mode automates the server only when the private registry declares a provisioner; otherwise the user gets manual
steps. Register one with `registry add-provisioner` (a credential name for the admin key, never the key) or `registry
import --file` from a machine that has it; do not edit config.json by hand. Registry shape and HTTP contract:
`references/provisioner-contract.md`.

## Also read

- `../pro-brain/SKILL.md`: the repo side (switch, rule block, notes) and a member's team brain connection.
- `../references/config-rules.md`: reading or editing the private registry by hand (§7 `project-blueprint`, §9 credentials).
- `references/management-cli.md` (exact management signatures, results, recovery) and `references/unified-management.md` (installation, harness wiring, credentials, triggers, ingestion, search, embeddings, summaries, publication): the management requests above.

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-gbrain`.
Keys for this skill: the common `language`, `tone`, `rules` only. Preferences change presentation only; the no-delete,
no-secret-output and consent rules stay in force.
