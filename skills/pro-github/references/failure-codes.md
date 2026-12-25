# Failure code → next action

The rows for the `set-labels` `warning` and a refused `merge-pr` are in `../SKILL.md` §Failure code → next action.

| code / verdict | Meaning | Next action |
|---|---|---|
| `missing_pat` | No PAT set | Guide the user to register it in config with §2–5 of `../../references/config-rules.md` |
| `github_api_401` | PAT authentication failed | Tell the user to renew the PAT |
| `github_api_403` | No permission (private repo, etc.) | Report no access, continue with the rest |
| `github_api_404` | Issue/PR/repo/README not found | Mark that item "none", continue with the rest |
| `github_api_422` | PR already exists, etc. | Relay the API error message as is |
| `label_not_present` | The label to remove was not there | Report no change |
| `release_asset_limit` | The evidence release and its carry-over releases all hit the asset limit (1000) | Follow `next`: delete old evidence or use a new `--tag` |
| `run_id_given` | A run id was passed to `joblog` | Get the job id with `show-run` from `next` |
| `argument_order` | `create-pr` head/base contains a space (title in the branch slot) | Call again with the `--head` and `--base` flags |
| `label_warning` · `assignee_warning` | Label not in the repo · assignee not applied | The action succeeded. Relay only the warning in plain language |
| `pynacl_missing` | Failed to install the secret encryption module | Tell the user to run `pip install PyNaCl --user` (`secrets.md`) |
| `get-pr` `computing` | mergeable_state not computed yet | Query again shortly |
| `github_rate_limited` | The token's rate limit, shared by every agent using it (403 or 429) | A wait of up to 90 s is already made and retried once by the CLI, and other sessions on this computer pause too. Follow `next`: run the same command at the time it gives. Never call the API with a script of your own |
| Network error | Connection failed | Check the exit code, retry once, report if it fails again |
