# Physical guards (hooks) and handoff

> When to read: when the user asks to enforce the rules by hook, when a hook blocked something, or when a worker hit its cap and its work must move.

Two layers: the orchestrator procedure in SKILL.md (the agent checks and picks by itself) and these optional guards.

- **Claude Code / Paseo hook** (`hooks/usage_guard_hook.py` in `projectops-extras`):
  - `PreToolUse` on `Agent` and `mcp__paseo__create_agent`: enforces both usage rules and `model_rules` (using `model` from tool input when present). Never bypassed by `[handoff]`.
  - `PreToolUse` on `mcp__paseo__send_agent_prompt`: never gated by usage, so stop/handoff messages get through; caps at 6 sends per 10 minutes per sender/receiver to stop wake loops. A stop order pro-orchestra returned passes once per target session.
  - `PreToolUse` on every other tool: denied when this session's own profile answers `stop`, so a running turn or a `/goal` loop ends at its next tool call (usage that cannot be read never blocks here). A config folder that is not a listed profile (for example an Orca-managed Claude home) uses the listed profile signed in to the same account.
  - `UserPromptSubmit` (when `enforce_hook` and `enforce_prompt_hook` are both on): blocks new prompts on capped/disallowed sessions. For usage-only blocks, a prompt starting with `handoff_prefix` (default `[handoff]`) is allowed once to summarize state for handoff (subagents stay blocked; model `only`/`deny` is never bypassed).
- **omp / Orca(omp) extension** (`omp-hook install --config-dir <dir> --profile <alias>`):
  - `tool_call` on `task`: hard-blocks subagent spawns when `enforce_hook` is on (never bypassed by `[handoff]`).
  - `input` (when `enforce_hook` and `enforce_prompt_hook` are both on): blocks main prompts with the same `[handoff]` 1-turn wrap-up escape for usage-only blocks. Reads options live from `config.json`.

Off by default: `rules options --enforce-hook on` (and optionally `--enforce-prompt-hook on`) only after the user agrees. An in-flight API response cannot be aborted mid-turn, so when strict ceilings matter set a safety buffer cap (for example `cap: 75` for an 80% hard line) and `on_lookup_error: stop`.

## Handoff without draining a blocked profile

When a worker hits its usage cap, recover its state with 0 tokens first (`git diff`, terminal screen, session logs) and dispatch the rest to the next `pick` candidate; use `[handoff]` only if screen/diff context is not enough.
