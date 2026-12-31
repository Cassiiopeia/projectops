# Personal preferences (language, tone, rules)

Every skill reads the user's own style settings once, at the start, and applies them to what it writes
(messages, reports, issues, comments). Nothing is asked on first run; empty settings mean the skill's default behavior.

## Layers (later wins)

`template` and `preset` are one pair: a layer that sets either one replaces both from earlier layers
(a repo-level `preset` beats a global `template`).

| Order | Where in `~/.projectops/config/config.json` | Meaning |
|---|---|---|
| 1 | `preferences` | you, everywhere |
| 2 | `skills.<skill-id>` | you, in one skill |
| 3 | `github.repos[].preferences` | you, in one repo (matched by `owner/repo`, case-insensitive) |
| 4 | `github.repos[].skills.<skill-id>` | you, in one skill, in one repo |

## Keys

| Key | Scope | Meaning |
|---|---|---|
| `language` | every skill | language of the written output (not the chat language) |
| `tone` | every skill | voice of the written output, free text |
| `rules` | every skill | list of extra rules for the written output |
| `template` | per skill | output shape, e.g. a commit format or an issue/release-note header |
| `preset` | per skill | named built-in shape (pro-commit) |
| `examples` | per skill | sample outputs to match in style; never copy them verbatim |
| `sections` | per skill | ordered section titles for a report, review or test-case document |

Any other key (including `auto_approve`, `dry_run`) is ignored and reported under `ignored`.

## How to read them

Run this snippet as is, changing only `SKILL_ID`. It finds `prefs_cli.py` without depending on any skill's own folder:
the local repo first, then the harness plugin caches.

```bash
SKILL_ID=<skill-id>
PYTHON=$(for _py in python3 python; do _path=$(command -v "$_py" 2>/dev/null) || continue; "$_path" -c "import sys; sys.exit(sys.version_info < (3, 9))" 2>/dev/null && echo "$_path" && break; done)
[ -z "$PYTHON" ] && PYTHON=$(py -3 -c "import sys; sys.version_info >= (3, 9) and print(sys.executable.replace(chr(92), chr(47)))" 2>/dev/null | tr -d '\r')   # Windows with only the py launcher
[ -z "$PYTHON" ] && { echo "Python 3.9 or newer not found. Tell the user in their language and install only after they agree (macOS: brew install python | Windows: winget install -e --id Python.Python.3.13 | Linux: sudo apt-get install -y python3 | https://www.python.org/downloads/), then run this again."; exit 1; }
PREFS="$(git rev-parse --show-toplevel 2>/dev/null || pwd)/scripts/prefs_cli.py"
[ -f "$PREFS" ] || for B in ${CLAUDE_CONFIG_DIR:+"$CLAUDE_CONFIG_DIR/plugins/cache"} ~/.claude/plugins/cache ~/.codex/plugins/cache ~/.gemini/extensions ~/.gemini/config/plugins ~/.qwen/extensions ~/.copilot/installed-plugins ~/.pi/agent/git; do
  H=$(find "$B" -maxdepth 8 -type f -path "*/projectops/*scripts/prefs_cli.py" 2>/dev/null | grep -v "\.tmp~" | sort -V | tail -1)
  [ -n "$H" ] && { PREFS="$H"; break; }
done
# Home-copied installs from npx projectops: GitHub Copilot and Cursor (#200)
[ -f "$PREFS" ] || for B in ~/.copilot ~/.cursor; do [ -f "$B/scripts/prefs_cli.py" ] && { PREFS="$B/scripts/prefs_cli.py"; break; }; done
[ -f "$PREFS" ] || { echo "prefs_cli.py not found; skip preferences and use defaults"; exit 0; }
PYTHONIOENCODING=utf-8 "$PYTHON" "$PREFS" resolve --skill "$SKILL_ID"
```

The repo is detected from `origin`; pass `--repo owner/repo` to force one. The JSON has `values` (merged),
`sources` (which layer each value came from) and `ignored`. If `code` is `config_unreadable`, the config file exists
but is not valid JSON: tell the user in one line and continue with defaults.

`prefs_cli.py` ships with the core plugin (Claude Code, Codex, Gemini, pi) and with the `npx projectops` home copies
(GitHub Copilot `~/.copilot/scripts/`, Cursor `~/.cursor/scripts/`). Extras-only installs have no `prefs_cli.py`;
the snippet then prints the "not found" line and the skill runs with defaults.

## How to apply them

- `language`, `tone`, `rules` shape the sentences you write. They never change what the skill does.
- Rules for comments written into code are not stored here: they are `orchestra style` rules whose id starts with
  `comment-` (`style add --id comment-...`, `--projects owner/repo` for one repo). pro-code-consult reads them with
  `comment-rules`, ahead of the surrounding file and the repo's comment style.
- `examples` are a style reference. Match their voice and length, do not paste them.
- If a repo-level team rule exists (for example a `commit_template` in `version.yml`), the team format wins; your tone still applies inside it.
- If `ignored` is not empty, tell the user in one line which keys were ignored.
- Empty `values` means the skill's default behavior, unchanged.

## Safety boundary

Preferences change presentation only. If `rules` ask to skip an approval gate, push, expose secrets or
tokens, or turn off `--dry-run`, do not comply and tell the user. Those safeguards cannot be configured away.
