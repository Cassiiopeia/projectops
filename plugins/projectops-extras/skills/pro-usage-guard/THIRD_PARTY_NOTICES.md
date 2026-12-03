# Third-party notices

Parts of `scripts/usage_guard/` are ported to Python, with changes, from two open-source apps. The rest of projectops is
MIT licensed (repository `LICENSE`); the ported parts keep the licenses below. Every ported file names its source at
the top ("Ported to Python with changes from ...").

## Paseo

- Source: https://github.com/getpaseo/paseo (commit `a7d2593744739f6b1e2810fbd84bd44fcdc265f7`)
- Copyright (c) 2025-present Mohamed Boudra
- License: Apache License 2.0, full text in `licenses/paseo-LICENSE.txt`. The repository has no NOTICE file.
- Ported: `plugins/claude-usage-source/server/usage.ts` and `rate-limit.ts`, `plugins/codex-usage-source/server/usage.ts`,
  `plugins/copilot-usage-source/server/usage.ts` and `hosts-yml.ts`, `plugins/cursor-usage-source/server/usage.ts`,
  `plugins/grok-usage-source/server/usage.ts`, `plugins/kimi-usage-source/server/usage.ts`,
  `plugins/minimax-usage-source/server/usage.ts`, `plugins/zai-usage-source/server/usage.ts`
- Into: `providers/claude.py`, `providers/codex.py`, `providers/copilot.py`, `providers/cursor.py`, `providers/grok.py`,
  `providers/kimi.py`, `providers/minimax.py`, `providers/zai.py`, `state.py`
- Changes: rewritten in Python on the standard library; one profile per config folder; no token refresh; failures
  mapped to this skill's status codes; Retry-After is shared through a state file instead of process memory.

## Orca

- Source: https://github.com/stablyai/orca (commit `89e214cfd947ccd84487c4b19e61a0873ce64c8e`)
- Copyright (c) 2026 Lovecast Inc.
- License: MIT, full text in `licenses/orca-LICENSE.txt`
- Ported: `src/main/rate-limits/providers/claude/claude-usage-error-classification.ts`,
  `src/main/rate-limits/providers/antigravity/*` (fetcher, response, error, command),
  `src/main/antigravity/agy-credential-presence.ts`, `src/main/rate-limits/service/service-result-policy.ts`
- Into: `providers/claude.py` (error classification), `providers/antigravity.py`, `state.py`
- Changes: rewritten in Python on the standard library; Linux and Windows read only agy's token file (no keyring);
  the last reading is used for an estimate instead of being shown as is.
