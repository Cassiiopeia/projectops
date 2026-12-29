# Repo exploration (explore)

> When to read: for requests such as "show my repos", "explore the repo list", "fetch the README", "show {repo name} info", "explore org repos" (Korean: "내 레포 보여줘", "레포 목록 탐색해줘", "README 가져와줘", "{레포명} 정보 봐줘", "Org 레포 탐색해줘").

Commands have the form `PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore <sub> ...` (SKILL.md "Find the scripts"). Parse the output JSON as is and decide from it.

## Phase 0: Decide the owner

1. "My repos" or no owner given → use the owner of the default repo in the config or of the current git remote. If the user wants the repo list of the actual PAT owner, ask them to name the owner.
2. Owner given ("acme-org", "acme-user", etc.) → use that owner. The default `--type auto` detects user vs org automatically.

## Phase 1: Repo list

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore list-repos {owner} --type auto
# If you know it is a user or an org: --type user or --type org
```

**Filtering**: if the user asks for "exclude forks", "Java only", "highest stars first" and so on, filter the result above yourself without another API call.

## Phase 2: Single repo details

When a specific repo is named, collect the four items below in order. Each call is independent; if one fails, continue with the rest.

```bash
# 2-1. Basic metadata (visibility: repo.private · repo.visibility)
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore repo-detail {owner} {repo}
# 2-2. README
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore readme {owner} {repo}
# 2-3. Languages
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore languages {owner} {repo}
# 2-4. Last 10 commits
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" explore commits {owner} {repo} --limit 10
```

If there is a `next` value, run it as is to continue the exploration.

## Create a repository (create-repo)

Creates a new repository only when the user asks for one. `owner` is the PAT user (`POST /user/repos`) or an organization (`POST /orgs/{owner}/repos`). The `api` command refuses these paths on purpose; use this command instead.

```bash
# Check first: returns repo_exists if the name is taken, otherwise the plan
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" create-repo {owner} {name} --private --dry-run
# Create (public by default; --auto-init adds an initial README commit)
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" create-repo {owner} {name} --private --description "..." --auto-init
```

| code | Meaning | Next action |
|---|---|---|
| `repo_exists` | The name is already taken | Nothing was created. Ask for another name |
| `github_api_403` / `github_api_404` | The PAT cannot create repos for this owner | Tell the user the PAT needs repo-creation rights for that owner |


## Change visibility or the About text (update-repo) · delete a repository (delete-repo)

The `api` command keeps refusing repo settings and deletion (`repo_admin_blocked`); these two narrow commands are the only way.
**Pass `--confirm` only after the user explicitly asked for this exact change in this conversation.** A request for something else, an earlier session or your own judgment does not count. Always run `--dry-run` first and show the user what it returned.

```bash
# Visibility: dry run shows current vs target and warnings (going public: history becomes public, Actions secrets count, tracked credential-like files)
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" update-repo {owner} {repo} --visibility public --dry-run
# Apply (only the private field changes; description, settings and permissions are untouched)
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" update-repo {owner} {repo} --visibility public --confirm
# About text (description, website, topics): dry run shows before and after of each named field only
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" update-repo {owner} {repo} --description "..." --homepage https://... --topics a,b --dry-run
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" update-repo {owner} {repo} --description "..." --homepage https://... --topics a,b --confirm
```

About text: give only the fields to change; `""` clears one. `--topics` replaces the whole list (lowercased). Visibility and the About text go in separate calls (`bad_args` otherwise); every other repository setting stays blocked.

**Deletion is destructive and irreversible** (code, issues, PRs, releases, wiki and Actions history are gone). The dry run shows visibility, default branch, size, last push and open issues; read them back to the user before deleting. `--confirm` takes the exact `owner/repo` typed back, so a wrong target is refused.

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" delete-repo {owner} {repo} --dry-run
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" delete-repo {owner} {repo} --confirm {owner}/{repo}
```

| code | Meaning | Next action |
|---|---|---|
| `unchanged` | update-repo: already at the target visibility, or the About fields already read that | Nothing to do |
| `confirm_required` | No `--confirm` (and not a dry run); nothing changed | Ask the user; run the `next` command only if they asked for this change |
| `confirm_mismatch` | delete-repo: `--confirm` is not exactly `owner/repo`; nothing deleted | Check the target with the user |
| `repo_not_found` | The repo does not exist or the PAT cannot see it | Check the name with `explore list-repos` |
| `github_api_403` | The PAT lacks admin rights (`hint` names the scope) | update-repo: classic `repo` scope; delete-repo: classic `delete_repo` scope; fine-grained: Administration write |
