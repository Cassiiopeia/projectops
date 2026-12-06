// pro-orchestra lineage hook for omp: omp loads hooks/pre/*.ts from Claude plugins (it does not read hooks.json)
// bash tool call > the same input orchestra_hook.py takes from Claude Code and Codex > block on its deny answer
import { spawnSync } from 'node:child_process'
import path from 'node:path'
import type { HookAPI } from '@oh-my-pi/pi-coding-agent/extensibility/hooks'

const HOOKS_FOLDER = path.dirname(import.meta.dir)
const PYTHON_RUNNER = path.join(HOOKS_FOLDER, 'run_python.sh')
const LINEAGE_HOOK = path.join(HOOKS_FOLDER, 'orchestra_hook.py')
// Same budget as the Claude Code and Codex hook entry (5 seconds)
const HOOK_TIMEOUT_MILLISECONDS = 5000
const DENY_DECISION = 'deny'

export default function (pi: HookAPI) {
  pi.on('tool_call', async (event, ctx) => {
    const command = event.input?.command
    if (event.toolName !== 'bash' || typeof command !== 'string') return undefined
    // session_id: the id omp puts in $PI_SESSION_ID for the command, which the worker's claim binds
    const payload = {
      tool_name: 'Bash',
      tool_input: { command },
      session_id: ctx.sessionManager.getSessionId(),
      cwd: ctx.cwd,
      hook_event_name: 'PreToolUse',
    }
    try {
      const ran = spawnSync('sh', [PYTHON_RUNNER, LINEAGE_HOOK], {
        input: JSON.stringify(payload), encoding: 'utf-8', timeout: HOOK_TIMEOUT_MILLISECONDS,
      })
      const answer = JSON.parse(ran.stdout?.trim() || '{}')
      const decision = answer?.hookSpecificOutput
      if (decision?.permissionDecision === DENY_DECISION) {
        return { block: true, reason: decision.permissionDecisionReason }
      }
    } catch {
      // A hook failure must not block the user's work
    }
    return undefined
  })
}
