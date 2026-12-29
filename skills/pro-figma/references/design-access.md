# Phase 0 details: link kinds, fetch, ingest, freshness, token

Read at Phase 0, before the first `screens`, `fetch`, `ingest`, `check-fresh` or `token` call, and whenever `figma_token_missing` appears.

**When a Figma token is saved, start every link with `screens`** (link `node-id=238-1846` → `--node 238:1846`; omit for the whole file).
People link at different levels, so read `link_kind` and follow `next`:
`file` · `page` · `section` → show the groups and screen names and let the user pick · `screen` → fetch it now, do not ask · `element` (a part inside a screen) → fetch that part; ask for the screen link only if the user meant the whole screen.

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/figma_cli.py" screens --file-key {fileKey} --node {node id}
```

**Then fetch the chosen screen with `fetch`.** It calls the Figma REST API directly, so the Figma MCP is not needed:

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/figma_cli.py" fetch --file-key {fileKey} --node {node id} --dump-dir {dump path} --design-dir {design path} --scale {device scale}
```

It saves the dump and its meta like `ingest`, and with `--design-dir` also the design export PNG for `diff`. Use the returned `path` for `coverage`.
`figma_token_missing` → ask the user as below.

**Without a token, save the MCP result with `ingest`, not by retyping it.** When the harness saved the `get_figma_data` result to a file, pass that file:

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/figma_cli.py" ingest --source {saved result file} --file-key {fileKey} --node {node id} --dump-dir {dump path from get-output-path}
```

It writes the dump and `<dump>.meta.json` (file key, node id, `lastModified`, `version`). Use the returned `path` for `coverage` and `next` as is.
It knows JSON, text-block wrappers and YAML. Anything else comes back as `unknown_wrapper`; do not retype the dump, tell the user.

**Check that the design has not changed** before you start building and again before comparing (Phase 4):

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/figma_cli.py" check-fresh --dump {dump file}
```

`verdict: design_changed` → `fetch` (or fetch and `ingest`) again, then recount. A dump saved by `fetch` is checked per screen:
when only other screens changed, the verdict is `fresh` with `file_changed: true`.
To see what an earlier design looked like, `fetch --version {id}` (ids from the file's version history) saves it in its own folder. `unknown` → say so in the report; do not call the design current.
If it returns `figma_token_missing` (or `figma_token_rejected`), **ask the user** which of the returned `options` to take:
register a token (`token --prompt` in their own terminal, or put it in an environment variable and use `--from-env NAME`), skip the check, or have them confirm the design is unchanged.
Never paste, read or print a token yourself, and never ask for one in the chat. The token is stored once in the same place `pro-launch cred` uses (`provider: figma`).
