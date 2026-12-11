---
type: issue-knowledge
id: "issue-1399"
title: "The resolver reads OMP's flat plugin cache and omp hooks call the stable entry point"
created: 2026-12-11
topics: ["usage-guard", "cli", "entry-point", "hooks"]
status: active
related: ["[[issue-1374]]", "[[issue-1381]]"]
supersedes: []
source: "https://github.com/Cassiiopeia/projectops/issues/1399"
capture_mode: "issue-end"
captured_at: "2026-12-11T22:03:09+09:00"
captured_by: "pro-brain"
project: "projectops"
stacks: ["basic"]
app_version: "4.135.1"
build_number: 682
issue: 1399
issue_url: "https://github.com/Cassiiopeia/projectops/issues/1399"
commit_base: "9f2304ef39f9b08e207454d29e93272b02efbb0c"
commit_head: "a22cb9442e4adb6000a85a7e55b9ba8390b0d036"
commit_count: 1
changed_modules: ["plugins", "scripts"]
main_files: ["scripts/projectops_cli.py", "plugins/projectops-extras/skills/pro-usage-guard/scripts/usage_guard/omp_hook.py"]
lines_added: 35
lines_deleted: 9
---

# The resolver reads OMP's flat plugin cache and omp hooks call the stable entry point

## Decision
- `scripts/projectops_cli.py` (RESOLVER_REVISION 12): `versioned_cache_roots()` adds `~/.omp/plugins/cache/plugins`; `find_versioned_scripts()`, `find_newer_resolver()` and `_cached_script_version()` also match OMP bundles named `projectops-marketplace___<plugin>___<version>`.
- `omp_hook.py > _usage_cli_args()`: the generated `usage-guard.ts` calls `~/.projectops/bin/projectops_cli.py usage-guard` when that file exists, else the direct `usage_cli.py` path.
- External contribution, PR #1417 (squash).

## Why
- A versioned path baked into the hook broke on the first omp plugin auto-update (old folder deleted > ENOENT > `on_unknown = stop` blocked the session).
- OMP keeps plugin and version in one folder name, so the Claude/Codex glob `*/<plugin>/<version>` never matched and an older Claude-cache copy ran instead.

## Cautions
- Hooks generated before this fix keep the old path: OMP users rerun `omp-hook install` once.
- A new cache layout for another harness needs both the glob in `find_versioned_scripts()` and the version parser in `_cached_script_version()`, plus a RESOLVER_REVISION bump.

## Verification
- Fake HOME with Claude 4.132.6 and OMP 4.133.2/4.133.3: resolver picked 4.133.3, `newer_installed_info` reported 4.133.2 > 4.133.3, rendered hook holds the stable entry point. Watch tests passed.
