# GitHub Actions secret management

> When to read: for requests such as "is store deploy ready?", "which secrets are missing?", "update the BACKEND_ENV_FILE secret", "change the secret", "upload the env file as a secret", "register an Actions secret" (Korean: "secret 업데이트해줘", "secret 바꿔줘", "환경변수 secret 올려줘", "Actions secret 등록해줘").

Commands have the form `PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" secrets <list|set> ...` (SKILL.md "Find the scripts").

## Automatic lookup

Even if the user does not name the secret or give a value, the skill looks first.

**Step 1: decide the secret name**

- Name given in `$ARGUMENTS` → use it
- Not given → list the current repo's secrets and offer numbered choices

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" secrets list {owner} {repo}
```

**Step 2: decide the secret value**

- Value given in `$ARGUMENTS` → use it
- Not given → search for `.env` files in the project root and subdirectories:

  ```bash
  find "{PROJECT_ROOT}" -maxdepth 3 -name ".env" -not -path "*/node_modules/*" -not -path "*/.git/*" 2>/dev/null
  ```

  - `.env` found → show its content and confirm "Update with this content?"
  - No `.env` → ask the user to enter the value

> **Note**: `.env` content can contain sensitive data, so always show it to the user and get confirmation before proceeding.

## Update the secret

Pass the value through the `SECRET_VALUE` environment variable. A multi-line `.env` is preserved without argument escaping. `secrets set` encrypts it with the GitHub public key via PyNaCl, then PUTs it. If PyNaCl is not installed, it tries to install it; if that fails, it returns JSON with `code:"pynacl_missing"`.

```bash
SECRET_VALUE="{secret_value}" PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" secrets set {owner} {repo} {secret_name}
```

## Store and deploy readiness (read-only)

Answers "can these workflows deploy?" without reading any value: it reads the local checkout's installed workflows and compares them with the repo's registered secret and variable names (plus organization secret names when GitHub shares them).

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" secrets check {owner} {repo} --project-root "{PROJECT_ROOT}"
```

Output (shortened): `{"ok": true, "verdict": "missing", "summary": "owner/repo: 3 of 9 workflow(s) are missing secrets or files; wizards to run: iOS TestFlight wizard", "workflows": [{"file": "PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml", "status": "missing", "trigger": {"push_branches": ["deploy"]}, "missing_required": [{"secrets": ["APPLE_CERTIFICATE_BASE64"], "wizards": ["flutter-testflight"]}], "missing_files": [{"path": "ios/ExportOptions.plist"}]}], "wizards": [{"id": "flutter-testflight", "web_page": "...", "guide": "https://...", "missing_secrets": [...], "missing_files": [...]}], "project_findings": [...]}`

- `verdict`: `ready` (every workflow has what it needs) · `missing` · `no_workflows` (nothing installed uses secrets).
- Per workflow: `missing_required` blocks a run; `missing_optional` carries the `reason` it is not required (header says optional, the step skips when empty, a committed file replaces it, or not documented as required). A group with several `secrets`/`variables` is satisfied by any one of them.
- `wizards`: what to tell the user. Each has the page to open in a browser (`web_page`, repo-relative) and the guide URL, with the secrets and committed files it produces. `unmapped_missing_secrets` are required secrets no wizard produces: ask the user for those values.
- `project_findings`: repo problems a wizard fixes (for example the Android release build still signed with the debug key, or `FIREBASE_APP_ID` still a template value in a Firebase workflow while the Firebase service account secret is registered).
- `advice` never changes the verdict. `app_settings_only_in_secret`: the store workflows merge `.github/config/public.env` but the repo keeps every setting in the env secret, which cannot be read back. Run `store_build_guard.py split <local .env>`, commit `public.env`, register the `.secret-only` file as `ENV_FILE`. The build then fails on an address that does not open, or on a key that differs between the two (`.github/config/store-guard.json` adds `health_urls`, `blocked_domains`, `skip_hosts`, `require_issue_commits`).
- `registered` holds counts only. `null` means GitHub refused that list (personal repos have no organization secrets), not zero.
- Wizards come from the project type registry (`setup_wizards` in `src/core/project-types.json`); a new wizard is one entry there.

After the user runs a wizard, register its secrets with `secrets set` (never paste values into the chat), commit the files, then run `secrets check` again.

## Errors

| Error | Cause | Action |
|------|------|------|
| `403` on secrets API | PAT lacks the `repo` scope | Tell the user to check the full `repo` scope when reissuing the PAT |
| `404` on secrets list | No permission on a private repo | Tell the user to check permissions |
| `pynacl_missing` / `nacl` import error | PyNaCl install failed | Tell the user to run `pip install PyNaCl --user` manually |
| Special characters in `.env` content | Argument escaping issue | Pass it through the `SECRET_VALUE` environment variable |

## After a server or domain move

`moved-check {owner} {repo} --old api.old-example.com --moved-on 2026-01-31 --project-root "{PROJECT_ROOT}"` (read-only).
A secret cannot be read back, so every secret not changed since the move is listed as suspect: open the source of the env
secrets (`ENV_FILE`, `ENV`) and register them again. `check_by_hand` names what no command can read; go through it with the user.
