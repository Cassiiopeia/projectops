# Finish an issue: details

The one-call recipe and its rules are in `../SKILL.md` §Finish an issue.

## Report and evidence checks

- With `--outcome done` it checks whether the issue has a report comment (the `<!-- projectops:report -->` marker, or the headings `## 개요` + `## 변경 사항`) and adds a `warnings` entry if not. It does not block closing. If you get the warning, check whether the report was missed.
- With `--outcome done` it also looks for **result evidence** in the issue comments (the issue body describes the problem and does not count) and returns the kinds in `evidence_found` (`image`, `video`, `run_link`, `log_excerpt`, `test_table`, `no_evidence_reason`). What happens when none is found depends on the repo's `version.yml` `metadata.template.options.evidence.level`: `warn` (default) adds a `warnings` entry and closes; `block` changes nothing and returns `code: evidence_missing` with `next`; `off` skips the check. `--evidence-level warn|block|off` overrides it for one run. `cancelled` and `in-progress` never check. Acceptable evidence per change type: `../../references/common-rules.md` §Issue state rules.
- On `evidence_missing`: attach the result (capture via `upload-image`, run link, log excerpt or test table) as a comment, or add `Evidence: none — <reason>` to the report when there is truly nothing to show, then run `finish-issue` again.
- **UI issues get a recommendation, never a refusal.** An issue that looks like a visible change (a label or title tag `ui`, `ux`, `design`, `frontend`, a screens/widgets/pages file or `.tsx` `.vue` `.css` file named in the issue or a comment, or a "Done when" line with `(proof: screenshot)` or `gif`) and has no image, GIF or video link in its comments adds a `warnings` entry `visual_evidence_recommended` and a `visual` block (`reasons`, `is_missing`, `hint`). It applies at levels `warn` and `block` and still closes; `off` skips it; `Evidence: none` does not clear it. Attach before and after captures, and a GIF or mp4 for motion (`images.md`).
- A "Done when" section is checked line by line (`done_when.lines` with comment links and `state`, `missing_proof`, `lines.proven|missing|deferred|moved`); lines naming a proof need it in a result comment, lines naming none need a tick there (and, in a UI issue, a picture or video). A missing line refuses with `lines_missing` at `warn` and `block`; a deferred line keeps the issue open (`kept_open_deferred`, `status: in progress`); proven and moved lines close. Format and markers (`— Deferred: <reason>`, `— Moved to #N`): `../../references/issue-driven-work.md` §Line states and the close gate.
- On `lines_missing`: prove the named lines in a result comment, or mark a line that cannot be proven now `— Deferred: <reason>` there, or move it with `defer-line {owner} {repo} {number} --line N --dry-run` (then without `--dry-run`), then run `finish-issue` again.
- `evidence-gaps` lists closed done issues without evidence (same kinds as the repo setting) so they can be backfilled. It reads the comments and, in the body, the sections headed results, verification or evidence (English or Korean); the rest of the body is the problem. It never changes anything. `visual_gaps` also lists UI issues with no image, GIF or video (info only: not counted in `count`, not in `gaps`).

## Fallback without finish-issue

**Fallback (only when finish-issue cannot be used):** `set-labels` replaces **all labels** on the issue. If you pass only a status label, all `type:`, `area:` and `priority:` labels are removed. First read `labels` from `get-issue`, then pass the full csv with only the status label changed. Check the removed labels in the response's `removed` and `warning`.

```bash
# 1) Read current labels → build the full list with only the status label changed
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" get-issue {owner} {repo} {issue_number} --field labels
# 2) Replace with the full list (example: keep the existing type: bug)
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" set-labels {owner} {repo} {issue_number} "type: bug,status: done"
# 3) Close as completed
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" close-issue {owner} {repo} {issue_number} --reason completed
```

- Even if the repo has only Korean labels, pass the English standard name; the CLI maps it to the form the repo has (#776).

## Project knowledge on issue completion

When finishing an issue in a repository with `knowledge.capture_events`, route the `issue-done` event through
`/pro-gbrain` after confirming the completion transition. Use `event issue-done --issue N`; if it requests a note,
update the same issue record from verified facts and deliver with `--note FILE --apply --yes` under the configured
capture authorization. Disabled events return `skipped`. Knowledge delivery failures remain explicit follow-up work;
do not reopen or close an issue merely to retry capture. The event never closes an issue itself.
`/pro-gbrain` is a projectops-extras skill, not a `projectops_cli.py` skill: load it and run its
`{SCRIPTS}/gbrain_cli.py event ...` (its SKILL.md finds `{SCRIPTS}`).
