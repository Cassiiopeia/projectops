# Doctor and gap check

Read when the user asks why notes do not arrive, to check a connection, or which merged work has no note.

## Doctor

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" doctor [--to all|repo|local|team|remote:NAME] [--quick] [--no-write-probe]
```

Checks every destination with the same resolver `write` uses: gbrain CLI (PATH, `~/.bun/bin`), engine (PGLite file and
lock; Postgres or Supabase reachability, a local port means a tunnel; connection, pgvector, schema, embeddings from
`gbrain doctor`), remote MCP (401 without a token, proxy refusal such as Cloudflare 1010, stored token, `initialize`,
exposed write and search tools, read or write scope). For a remote or team brain you write to, the full doctor proves
write access with a reversible probe: put `pro-brain/<project>/_doctor`, read it back, delete it (`write_probe` check;
without a delete tool that one page stays and the next probe overwrites it; `--no-write-probe` skips it, `--quick`
too). `read_only_token` there means the key cannot write. Each failure has `code` and `fix`; URLs are shown with userinfo
masked, tokens as `<token>`. The last run is saved to `~/.projectops/pro-brain/doctor/<repo>.json` (`status` shows it).

## Gap check

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/brain_cli.py" gaps [--since YYYY-MM-DD|REF] [--ref origin/main] [--format text]
```

Lists work merged into the default branch since the last note commit (brain only: since `--since`, notes read from the
brain by id; `unknown` when it cannot be reached) that has no note: issues in `issue-end`, PR merges,
merges and direct commits otherwise. Git and note files only (no network, no LLM), so team-brain sync scripts can run it
every hour (`references/note-format.md` §Gap check). For each gap, write a note (step 3 onward) or skip it with a reason.
