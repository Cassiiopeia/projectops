# Onboarding, destinations, tokens, connections, guided install

Read before asking the onboarding questions, applying `setup`, storing a token, running `connect`, `connect --team` or `install`.

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" setup
```

It reads the repo and returns `questions` (each with `recommended`), `target_options`, `block`, `block_diff` and
`version_yml_diff`. `needs_version_yml`: the repo has no `version.yml`; ask, run `npx projectops@latest --mode version`,
then run the same setup again (a `version.yml` without `metadata.template.options` gets those levels added). Ask only the questions it returns, in the user's language, recommended answer first, so pressing yes is
enough (AskUserQuestion when available, all questions in one dialog):

0. **Team model** (`team_model`, first, only when a team brain is involved): "Do members write notes directly to the team
   brain, or through the repo and a sync host?" Recommended `direct` for small teams: `--team-model direct` = `--to team`
   + `write: direct` + no repo notes (members need read+write keys). `sync` = repo notes + the brain reads the folder.
1. **Capture mode**: show `recommended_capture.reason` in one line.
2. **Rule block**: "May I add the knowledge rule to the project CLAUDE.md? (recommended)". Show `block_diff`. The block tells
   any agent in the repo when to run `/pro-brain`, and to search the team brain MCP (`brain_mcp`) first for design and
   decision questions, falling back to the knowledge folder.
3. **Destinations** (always asked; `multi_select`, at least one): "Where should notes be written?" Show `current` and
   `why`, recommended (from detection) first. Any mix is fine.

| Answer | What it means | Stored in | Then |
|---|---|---|---|
| `repo` (default) | `knowledge/*.md`, committed with the work | switch `repo_notes` (shared) | nothing else |
| `local` | This machine's gbrain (PGLite, local Postgres or Supabase), written with `gbrain put` | your config (personal) | `doctor --to local` |
| `remote:NAME` | Your own `gbrain serve` elsewhere over HTTP MCP (any number) | your config: name, URL, token name | store the token (§Tokens), `doctor` |
| `team` | The team's shared remote gbrain, written directly (`write: direct`) | switch `team_brain` (name, URL optional) | each member stores a write token, `doctor`. No team brain yet? `/pro-gbrain` creates one end to end |
| `install-guide` | No gbrain yet | nothing | §Guided install; behaves like `repo` meanwhile |

A team brain that only syncs the repo folder (`write: sync`, the legacy `brain_mcp`) is read, not written: leave `team` out
of `--to` and members connect it for reading (§Team brain connection). Without `repo`, notes live only in brains: the rule
block stops telling agents to commit notes, and `write`/`doctor` print a `gbrain export` backup line to schedule.

When the project CLAUDE.md is **gitignored** (`files.claude_md_state: ignored`), worktrees and teammates never see it.
Explain in one line and offer `target_options` in order: a tracked `.claude/rules/pro-brain.md` (recommended: Claude Code
loads `.claude/rules/*.md` at launch like `.claude/CLAUDE.md`), else the local `CLAUDE.md` registered in the
`pro-init-worktree` copy set (this machine's new worktrees only). Never edit anything before the answer.

Then apply what the user chose:

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" setup --apply --yes [--enable] --capture MODE \
  --claude-md add|decline [--target PATH] [--agents-md] [--to repo,local,team,remote:NAME] \
  [--remote-name NAME --remote-url https://<host>/mcp --remote-token-cred CRED] [--team-write sync|direct] \
  [--sync-branch BRANCH] [--team-model direct|sync] [--team-server https://<host> --team-key KEY] \
  [--team-brain-name gbrain-<project> --team-brain-url https://<host>/mcp --team-brain-contact WHO | --team-brain-off]
```

- **Existing team server** (an admin-managed server, one brain per project): `--team-server https://<host> --team-key KEY`
  derives `https://<host>/team/<KEY>/mcp` and `gbrain-<KEY>` and probes it; explicit `--team-brain-*` flags win. The
  project key of note slugs then follows the team brain key (`team_brain_project_key`), the same key pro-gbrain uses.
- Without repo notes the switch drops `path` (it would be unused).

- `--to` replaces the set of write destinations; re-run to add or remove one. Removing `team` never deletes the team
  brain, it only switches it to read via sync (`--team-brain-off` removes it). `--sync-branch` fixes the branch the rule
  block names when a sync job reads another branch than the default one.
- `decline` is stored as `claude_md: "declined"`, so nobody is asked again. `--agents-md` also writes a tracked
  `AGENTS.md` (Codex) when `files.agents_md_needs_block` is true and the user agreed to it in the same answer.
- Run what `next` says (the worktree copy-set command for the local option), and commit `version.yml` and a tracked rule
  file together with the work via `pro-commit`.
- Team brain: the name must not be `gbrain` (that is the personal entry) and the URL must not carry a token. A new
  `--team-brain-url` is probed (`team_brain_probe`; `--no-probe` offline): `brain_answers` is good; `unknown_brain` (404)
  usually means a mistyped brain key, so show it before applying. Then each member follows §Team brain connection. The
  rule block gains "search the team brain first" only in this mode.

## Tokens (remote and team destinations)

The user stores each token once in their own terminal, hidden input, never through the chat:
`python3 ~/.projectops/bin/projectops_cli.py launch cred set --name <CRED> --secret-field token --prompt`. `--prompt` needs a
real terminal (TTY); the Claude Code `!` prefix has none. Without one: the user saves the token to a file (e.g. the admin
page's download), and you run `... cred set --name <CRED> --secret-field token --from-file <file> --delete-after`
(`store_token_without_tty` in the output). A brain you write to needs a write-scoped token; `doctor` proves it (§Doctor).

## Repo folder as a source of your local GBrain (optional, with `repo`)

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" connect [--source-id ID] [--source-root PATH] [--remote]
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" connect --apply --yes [--source-id ID] [--source-root PATH] [--no-sync]
```

| `code` | Do |
|---|---|
| `ready` | Show source id, path and checked-out branch; apply after a yes |
| `already_connected` | Nothing to add; apply only re-syncs |
| `source_id_taken` | Stop and report the existing source. Never overwrite; offer `--source-id <other>` |
| `folder_already_connected` | Stop and report: another source already reads this folder or the repo around it |
| `no_notes_yet` | Run `connect` again right after the first note is committed (gbrain imports committed files only) |
| `remote_brain` | Give `commands` to run on the brain's host (where its database is reachable); no MCP change |
| `brain_not_initialized` / `gbrain_missing` | The user creates a brain (`gbrain init`) or installs it (`usage.install_url`); keep repo-only meanwhile |

## Team brain connection (reading the team brain from agents, every member, every machine)

```bash
# 1. once, by the user in a terminal (Claude Code: ! prefix); hidden input, never through the chat
python3 ~/.projectops/bin/projectops_cli.py launch cred set --name gbrain-<project> --secret-field token --prompt
# 2. plan, then apply after a yes
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" connect --team [--token-cred NAME] [--project-mcp-json] [--no-probe]
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" connect --team --apply --yes [--rotate] [--project-mcp-json]
```

It reads `team_brain` from `version.yml` and the token from the credential entry (`--token-cred` > the registry's
`infra.brains.<name>.token_cred` > the MCP name), then runs `claude mcp add --scope user --transport http <name> <url>
--header "Authorization: Bearer ..."` with the token passed to that process only. Output shows `<token>` instead.
Several Claude Code profiles on one machine (`CLAUDE_CONFIG_DIR` folders): add `--all-profiles` (`~/.claude` and every
`~/.claude-*`) or `--config-dir DIR` (repeatable) to plan or apply once per profile; `profiles[]` has one result each.

| `code` | Do |
|---|---|
| `token_missing` | Show `store_token_command` (own terminal) or `store_token_without_tty` (token saved to a file); then `connect --team` again |
| `ready` | Show `command` (placeholder) and `team_brain_probe.verdict`; apply after a yes; tell the user to restart the session, then run `after_restart` (`doctor --to team`) in the new session |
| `already_registered` | Nothing to do. After a new token: store it under the same name, then `connect --team --rotate --apply --yes` |
| `claude_cli_missing` | Give `command`; the user types it with their token in their own terminal |
| `no_team_brain` / `bad_team_brain` | Back to step 2 (setup with `--team-brain-*`) |

`--project-mcp-json` also writes (merges) a committed `.mcp.json` entry whose header is `Bearer ${GBRAIN_<PROJECT>_TOKEN}`,
so teammates get the server just by opening the repo once they set that variable. Say in one line that a project entry
overrides a user entry of the same name, so offer it only when the team wants env-var setup; commit it with `pro-commit`.

## Guided install (`install-guide`)

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" install                  # detects gbrain, returns one question
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" install --choice CHOICE  # local | postgres | supabase | thin-client | team-server | existing-team-server
```

Ask the one question (recommended first), then show `requires`, `commands` and `verify`. It never runs them: commands that
carry a password or key are typed by the user in a terminal (`secret_note`). `postgres` needs the database and role to
exist first. `existing-team-server` (the team already runs a managed server) needs no local gbrain, only the server URL,
the project's brain key and a personal key. After the user ran them, run `install` again (`brain_ready`) and continue with `connect` or `connect --team`.

Notes enter the brain from **whatever branch is checked out** at the source path. Say so in one line and offer
`default_branch_recipe`: a dedicated clone of the default branch (`connect --source-root <clone>`) plus its hourly
`schedule` line, so only merged notes reach the brain.
