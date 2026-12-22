# Flows: follow-up steps that nobody waits for

A flow is a task plus its follow-up steps as linked tasks, each waiting for the one before.

```
orchestra_cli.py add --title "fix the button" --kind implement --scope lib --flow deploy-first --issue 12
```

| Flow | Follow-up steps |
|---|---|
| `deploy-first` | `merge`, `release`, `test-build`, `e2e`, `proof` |
| `hackathon` | `merge`, `release` (many small parallel tasks, light review, deploy after each merge) |

A step with a command in `flow_commands` takes no worker. Once the step before it is verified, the CLI runs the command as
a job: exit 0 verifies the step and starts the next command step, so the lead takes no turn in between. It wakes the lead
once when a step fails (with the log path) or when the next step needs a worker. A step without a command is dispatched
like any task. `dispatch <task>` runs a failed command step again.

- The command must end only when the step is over (for a store build: wait for the build, exit non-zero if it failed).
  After 90 minutes the lead is told it is still running; it is not killed.
- One run of a step at a time per run: two releases never overlap.
- With `--issue` (repeat it for several), only the last step needs the proof, on every issue; `{issue}` in a command becomes the first one's number.

## Settings

Commands are per project, so put them in the personal layer of `config.json`. They are never read from `version.yml`
(a cloned repo must not name commands this computer runs), and they are kept on the task, so write no secrets in them.

```json
"orchestra": {
  "flow": {"app": "deploy-first"},
  "projects": {
    "owner-repo": {
      "flow_commands": {"release": "./scripts/release.sh", "test-build": "./scripts/test_build.sh {issue}"}
    }
  }
}
```

- `flow.app` (a `pubspec.yaml` at the root or one folder below) and `flow.other`: the flow `add --kind implement` starts
  without `--flow`. `--flow none` adds a plain task. `setup` asks `flow.app` once in an app project.
- `flows.<name>`: your own flow as a list of step names; `e2e` is a `verify` task, every other step `ops`.
