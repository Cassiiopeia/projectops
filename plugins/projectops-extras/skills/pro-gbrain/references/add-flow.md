# add, status, repair, share, remove in detail

> When to read: when running `add` (modes, key priority, the machine that runs the `local` step) or when you need the details of `status`, `repair`, `share` or `remove`.

## add, step by step

1. `detect`. Show in one or two lines: project key (and where it came from), default branch, own GBrain, brain server.
   Key priority: `--project` > the repo's `knowledge.team_brain` (URL `/team/<key>/` or name `gbrain-<key>`) >
   registry > folder name. If `project_from` is `folder name` and that looks wrong, ask for the key in the same question.
   When `provisioner` is null and the team already runs a brain server, show `provisioner_hint` (register or import).
2. Ask **the one question** from `question` ("alone or with your team?"), `recommended` first with its `why`. For team,
   also ask `team_write_question` ("do members write directly, or through the repo?"); `direct` is recommended for small
   teams unless the repo switch already says otherwise.
3. `plan --mode <answer> [--write direct|sync]`. Show the steps, `repo_preview.version_yml_diff` / `block_diff`, and `server_preview` when
   present (what the server would create, adopt or re-grant). Ask "go ahead? (recommended)" once.
4. `add --mode <answer> --apply --yes`. On failure, show `summary` and `next` in plain words; after the fix run `add`
   again (finished steps are skipped) or `repair` to redo everything.
5. Commit the repo changes (`version.yml`, rule block) with `pro-commit` on an issue branch and open a PR per the repo's
   rules. Never push to a protected branch.
6. Report briefly: what was set up, where the sync runs, and for a team brain the `share` line for each teammate.

| Mode | Steps |
|---|---|
| `repo-only` | `repo`: pro-brain setup (capture on, rule block) |
| `own` | `repo`, then `connect`: one source `<project>-knowledge` in your own GBrain |
| `team --write sync` | `server` (provisioner creates or adopts the brain) > `repo` (switch + team brain name/URL) > `local` (sync folder, writer config 600, source, `sync.sh` 700, first sync) > `registry` (backup, add missing keys) > `verify` (read-only token, write refused) |
| `team --write direct` | `server` > `repo` (team brain only, `repo_notes: false`, `write: direct`) > `local` skipped (no sync machine) > `registry` > `verify` (read+write token, write allowed, probe page removed) |

Without `--write`, the mode recorded for the project (state file) or the repo switch is used, else `sync`, so existing
team setups behave as before.

The `local` step runs on the machine that writes the team brain (macOS or Linux: the sync script is bash). On other
machines run `add --steps server,repo,registry,verify` and let the writer machine run `repair --steps local`.

## status, repair, share, remove

- **status** lists every team brain from the registry and the brain server: registry switch, server health, this
  machine's sync folder, `last_sync` and the last gaps lines. A brain on the server but not in the registry shows
  `in_registry: false`: report it, do not adopt it silently.
- **repair** re-runs all steps of the recorded mode. Safe on a working brain: the server re-applies grants, existing
  files are kept, a hand-edited `sync.sh` is kept as `sync.sh.bak-<time>` before the generated one is written.
- **share** issues one key per teammate (name = token label; `read_write` for a direct team brain, `read_only` for sync,
  `--scope` overrides) and writes one teammate kit to `~/.projectops/work/gbrain/share/<project>-<member>-<time>.txt` (600) and
  the clipboard: the key, how to store it (`--prompt` in a terminal or `--from-file`), which branch holds the pro-brain
  rule (`rule_branch`: default branch first, else the development branch), the `/pro-brain` connect line, what
  `/pro-brain` will do, and `/pro-brain doctor --to team` after restart. Tell the user to send it one to one and delete
  the file. If `rule_branch.branch` is null, the rule is not on a shared branch yet: say so and merge it first.
- **remove** shows what stays (server brain, data, clone, notes) and what changes, asks the user to type the project key,
  then `remove --apply --confirm <key>`. Server-side removal is the brain admin's manual job.
