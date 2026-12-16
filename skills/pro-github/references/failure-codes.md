# Failure code → next action

| code / verdict | Meaning | Next action |
|---|---|---|
| `missing_pat` | No PAT set | Guide the user to register it in config with §2–5 of `../../references/config-rules.md` |
| `github_api_401` | PAT authentication failed | Tell the user to renew the PAT |
| `github_api_403` | No permission (private repo, etc.) | Report no access, continue with the rest |
| `github_api_404` | Issue/PR/repo/README not found | Mark that item "none", continue with the rest |
| `github_api_422` | PR already exists, etc. | Relay the API error message as is |
| `label_not_present` | The label to remove was not there | Report no change |
| `set-labels` `warning` | Non-status labels (`removed`) were removed too | If unintended, restore them with `add-labels` from `next` |
| `release_asset_limit` | The evidence release and its carry-over releases all hit the asset limit (1000) | Follow `next`: delete old evidence or use a new `--tag` |
| `run_id_given` | A run id was passed to `joblog` | Get the job id with `show-run` from `next` |
| `argument_order` | `create-pr` head/base contains a space (title in the branch slot) | Call again with the `--head` and `--base` flags |
| `label_warning` · `assignee_warning` | Label not in the repo · assignee not applied | The action succeeded. Relay only the warning in plain language |
| `pynacl_missing` | Failed to install the secret encryption module | Tell the user to run `pip install PyNaCl --user` (`secrets.md`) |
| `get-pr` `computing` | mergeable_state not computed yet | Query again shortly |
| `merge-pr` `not_mergeable` · `sha_mismatch` · `method_not_allowed` | 405 conflict / failed checks / draft · 409 · 422 rebase not allowed | Tell the user the cause and wait for instructions |
| API rate limit | `X-RateLimit-Remaining: 0` | Tell the user the limit was hit |
| Network error | Connection failed | Check the exit code, retry once, report if it fails again |
