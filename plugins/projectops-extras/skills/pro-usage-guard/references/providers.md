# Providers

One file per provider in `scripts/usage_guard/providers/`, all with the same contract: `ID`, `LABEL`, `discover()`,
`profile_for_path(path)`, `locate_credential(ref)` (where the login is, never its value) and `fetch(ref, alias)`
(reads the token, calls the source, returns a `UsageSnapshot`). Add a provider: one file plus one entry in
`providers/__init__.py`. A tool with no source stays a row in `providers/unsupported.py`.

The logic is ported from the two open-source apps that already show these numbers. Each file names its origin;
copyright, licenses (Paseo Apache-2.0, Orca MIT) and the changes made are in `THIRD_PARTY_NOTICES.md`.

| Provider | Profiles (default alias) | Login read from | Source | Windows | Ported from |
|---|---|---|---|---|---|
| `claude` | `~/.claude`, `~/.claude-*`, `CLAUDE_CONFIG_DIR`, added folders (`claude:<folder>`) | macOS keychain `Claude Code-credentials` (`~/.claude`) or `Claude Code-credentials-<sha256(folder) first 8>`, else `<folder>/.credentials.json` | `GET api.anthropic.com/api/oauth/usage` (`anthropic-beta: oauth-2025-04-20`) | `five_hour`, `seven_day`, `weekly:<model>` (`limits[]` `weekly_scoped`), extra usage | Paseo `plugins/claude-usage-source/server/usage.ts` (Apache-2.0); errors from Orca `src/main/rate-limits/providers/claude/claude-usage-error-classification.ts` (MIT) |
| `codex` | `~/.codex`, `CODEX_HOME`, added folders | `<folder>/auth.json` (`tokens.access_token`, `account_id`) | `GET chatgpt.com/backend-api/wham/usage` | `five_hour` / `seven_day` by reported length, `limit:<name>:...`, `code_review:...`, `individual_limit` | Paseo `plugins/codex-usage-source/server/usage.ts` |
| `antigravity` | `~/.gemini/antigravity-cli` or `ANTIGRAVITY_HOME` | agy's own login (keychain `gemini`/`antigravity` or `antigravity-oauth-token`), checked before running so agy never opens a browser | `agy -p /usage --output-format json` (agy 1.1.11+) | `five_hour` / `seven_day` = most used pool of that length, `bucket:<id>` | Orca `src/main/rate-limits/providers/antigravity/*` and `src/main/antigravity/agy-credential-presence.ts` |
| `cursor` | desktop app login, cursor-agent login (one profile per distinct login) | `state.vscdb` (`cursorAuth/accessToken`), `auth.json`, keychain `cursor-access-token` | `POST api2.cursor.sh/.../GetCurrentPeriodUsage` | `plan_usage`, `cursor_usage`, `third_party_usage` (billing cycle) | Paseo `plugins/cursor-usage-source/server/usage.ts` |
| `copilot` | GitHub CLI login or `COPILOT_TOKEN` / `GITHUB_TOKEN` / `GITHUB_PAT` | `~/.config/gh/hosts.yml` `oauth_token` (gh keeping it in the keyring = not found) | `GET api.github.com/copilot_internal/user` | `premium_requests` (monthly) | Paseo `plugins/copilot-usage-source/server/usage.ts` |
| `grok` | `~/.grok/auth.json`, `GROK_API_KEY` / `GROK_TOKEN` | auth.json `access_token` or the auth.x.ai entry's `key` | `GET cli-chat-proxy.grok.com/v1/billing?format=credits` | `seven_day` or `monthly` credits | Paseo `plugins/grok-usage-source/server/usage.ts` |
| `kimi` | `KIMI_CODE_HOME`, `~/.kimi-code`, `~/.kimi`, `KIMI_TOKEN` | `credentials/kimi-code*.json` (latest expiry) | `GET <deployment>/usages` | `coding_usage`, `limit:<n><unit>` | Paseo `plugins/kimi-usage-source/server/usage.ts` |
| `minimax` | `~/.mmx/credentials.json`, `~/.mmx/config.json`, `MINIMAX_API_KEY` | same | `GET <region>/v1/token_plan/remains` | `interval:<model>`, `weekly:<model>` | Paseo `plugins/minimax-usage-source/server/usage.ts` |
| `zai` | `~/.config/glm-acp-agent/credentials.json`, `Z_AI_API_KEY` | same | `GET api.z.ai/api/biz/subscription/list` | plan name only (no percent) | Paseo `plugins/zai-usage-source/server/usage.ts` |

Listed as `unsupported` when found (folder or `~/.orca/agent-hooks/<name>-hook.sh`): Gemini CLI (Orca reads Antigravity
pools through agy, not a Gemini CLI quota), Factory Droid, OpenClaude, Devin, Command Code (no usage source in either
app), OpenCode Go and Muse Code (Paseo reads them through OpenCode's database and console session, not ported yet).

## Plans

Claude: `subscriptionType` + `rateLimitTier` from the stored login (`max` + `default_claude_max_20x` = `Max 20x`), else
`/api/oauth/profile` `organization_type`. Codex: `plan_type` in the usage answer, else the token's `chatgpt_plan_type`.
Copilot: `copilot_plan`. Z.ai: `productName`. Others report no plan; `status` shows it as unknown.

## Failure mapping

Claude (Orca): 401 > `stale_token`; 403 whose message names `user:profile` > `missing_scope`, other 403 > `stale_token`;
429 > `rate_limited` (with `Retry-After`); 5xx and other answers > `server`; no answer > `network`; an expired stored
token > `renews_on_start` while the refresh token holds, else `stale_token`, without calling. Bearer-token providers: 401/403 > `stale_token`, 429 > `rate_limited`, else
`server`. Antigravity (Orca): `AGY_ERROR` `UNAUTHENTICATED` > `no_credential`, `PERMISSION_DENIED` > `unsupported`,
`RESOURCE_EXHAUSTED` > `rate_limited`, 5xx > `server`, signed-out wording or a browser sign-in prompt > `no_credential`,
a billed model turn > `unsupported` (update agy).
