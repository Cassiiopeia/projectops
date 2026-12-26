"""Source of truth for projectops tool anomaly rules (#997·#1000): one Bash call > classification, session state + classification > rules to fire
No I/O (judgment only). Thresholds tuned on a scan of 1,941 sessions across all accounts.
"""
from __future__ import annotations

import re
import time

# projectops CLI call: {tool}_cli.py {word1} [{word2}] [{word3}] on one line (a newline ends the call)
PROJECTOPS_CLI_PATTERN = re.compile(
    r"\b(launch_cli|projectops_cli|github_cli|commit_cli|changelog_cli|report_cli|e2e_cli|figma_cli|worktree_cli"
    r"|ui_design_cli|oss_cli|review_cli|testcase_cli)\.py[\"']?[ \t]+([a-z][\w-]*)(?:[ \t]+([a-z][\w-]*))?"
    r"(?:[ \t]+([a-z][\w-]*))?")
# Shell variable holding a CLI path (L=~/.projectops/bin/launch_cli.py) > "$L web ..." is read as the path itself
CLI_PATH_VARIABLE_PATTERN = re.compile(r"\b([A-Za-z_]\w*)=[\"']?([^\s\"';|&]*_cli\.py)\b")
# Shell function wrapping a CLI (L(){ ... projectops_cli.py launch "$@"; }) > "L learn ..." is read as "<body> learn ..."
CLI_FUNCTION_WRAPPER_PATTERN = re.compile(r"""\b([A-Za-z_]\w*)\s*\(\)\s*\{([^{}]*?_cli\.py[^{}]*?)\s*["']?\$@["']?\s*;?\s*\}""")
# Calls made by the report itself (prevents recursion)
REPORT_CALL_MARKERS = ("bug_cli.py", "projectops_cli.py skill-bug", "Cassiiopeia projectops", "pro-skill-bug")
# Failure codes that are normal by design (waiting for user confirmation, etc.)
# pr_exists: the release PR is already open and gets reused
# field_not_found: the caller asked for a wrong --field name · proof_missing: a state of the issue, not of the tool
BY_DESIGN_CODES = {"ok", "needs_user", "needs_user_approval", "needs_confirmation", "pr_exists",
                   "field_not_found", "proof_missing"}
# `orchestra lock run` answer when the wrapped command itself exits non-zero (the lock tool worked)
WRAPPED_COMMAND_FAILURE_PATTERN = re.compile(r'^\{"ok": false,"code":"command_failed",[^\n]*"command_exit":', re.MULTILINE)
# Results that tell the agent to wait and try again (another agent holds the lock): polling them is the intended use
WAIT_CODES = {"lock_held"}
# Calls the user rejected or the harness blocked
NOT_A_TOOL_FAILURE_MARKERS = ("doesn't want to proceed", "Blocked:", "was rejected")

# Failure: JSON ok:false, a usage error, or an exception inside a projectops file (Traceback text inside CI logs excluded)
FAILURE_PATTERN = re.compile(r'"ok":\s*false')
USAGE_ERROR_PATTERN = re.compile(r"usage: \w+_cli|error: (argument|unrecognized arguments|the following arguments)"
                                 r"|invalid choice")
CODE_PATTERN = re.compile(r'"code":\s*"([\w-]+)"')
# Help request (-h/--help): normal when argparse prints usage: without an error line
HELP_FLAG_PATTERN = re.compile(r"(?:^|\s)(?:-h|--help)(?=[\s;|&)]|$)")
ARGPARSE_ERROR_LINE_PATTERN = re.compile(r"^\S*: error: |\berror: ", re.MULTILINE)
# --field NAME: print one value of the result instead of the JSON line
_FIELD_FLAG_PATTERN = re.compile(r"(?<!\S)--field(?=[\s=])")
# One JSON result line printed by a projectops CLI
RESULT_LINE_PATTERN = re.compile(r'^\{"ok":\s*(true|false)', re.MULTILINE)
_CALL_END_PATTERN = re.compile(r"&&|\|\||[;|\n]")
# argparse usage inside a bad_args answer: "usage: <program> <subcommand> ..."
_USAGE_SUBCOMMAND_PATTERN = re.compile(r"usage: [\w.]+ ([a-z][\w-]*)")
# stdout of one call sent to /dev/null (">/dev/null", "1>", "&>", ">>"; "2>/dev/null" drops only stderr)
_STDOUT_DISCARDED_PATTERN = re.compile(r"(?:(?<!\S)(?:&|1)?|(?<=[^\s\d&]))>>?\s*/dev/null")
# Exceptions raised inside projectops files (pipe parsers the agent added, <stdin>/<string>, excluded)
CLI_CRASH_PATTERN = re.compile(r'File "[^"]*(?:_cli\.py|/pro_[a-z_]+/|/scripts/common/|/git_worktree/|/figma_tools/|/oss_consult/)[^"]*", line')
# Codes where the tool itself says "not available": report on 1st hit / subcommand missing in argparse: classify only (often name typos, so 1 hit does not fire)
# Other unknown_* codes (unknown_run, unknown_task) are a wrong argument value, not a missing feature
MISSING_FEATURE_CODES = {"not_supported", "unknown_subcommand", "unknown_action", "unknown_command", "unknown_option"}
MISSING_FEATURE_CODE_PREFIXES = ("unsupported_",)
INVALID_CHOICE_MARKER = "invalid choice"

# Tool > skill name (title [<skill>] · dedup key). For projectops_cli the first word is the skill
SKILL_BY_TOOL = {"launch_cli": "launch", "e2e_cli": "agent-test", "github_cli": "github",
                 "changelog_cli": "changelog-deploy", "commit_cli": "commit", "report_cli": "report",
                 "figma_cli": "figma", "worktree_cli": "init-worktree", "ui_design_cli": "ui-design",
                 "oss_cli": "oss-consult", "review_cli": "review", "testcase_cli": "testcase"}
# Subcommand groups read as two words (launch web click · github actions joblog). Otherwise the second word is an argument
NESTED_SUBCOMMAND_GROUPS = {"web", "app", "device", "desktop", "db", "logs", "cred", "ssh", "local", "kb", "access",
                            "http", "render", "actions", "explore", "secrets"}
# Skill > workaround group (for workaround table lookup only). Skills not listed are caught only by the repeat-failure, exception and missing-feature rules
WORKAROUND_GROUP_BY_SKILL = {"launch": "launch", "agent-test": "launch", "github": "github",
                             "changelog-deploy": "github", "report": "github", "oss-consult": "github",
                             "commit": "commit", "init-worktree": "worktree", "figma": "figma"}
# 4 checks per workaround group: first-word tool, git subcommand (+next word), executed-piece pattern, whole-command pattern (including heredoc code)
WORKAROUND_RULES_BY_GROUP = {
    "launch": {"tools": ("adb", "xcrun", "idb", "maestro", "osascript"),
               "command_pattern": re.compile(r"remote-debugging-port|playwright\.sync_api|connect_over_cdp")},
    "github": {"tools": ("gh",), "segment_pattern": re.compile(r"^curl\b.*api\.github\.com"),
               "command_pattern": re.compile(r"(?s)(?=.*api\.github\.com)(?=.*\b(?:urllib|requests)\b)")},
    "commit": {"git": (("commit",),)},
    "worktree": {"git": (("worktree", "add"),)},
    "figma": {"segment_pattern": re.compile(r"^curl\b.*api\.figma\.com"),
              "command_pattern": re.compile(r"(?s)(?=.*api\.figma\.com)(?=.*\b(?:urllib|requests)\b)")},
}
# Subcommands a raw tool can stand in for, per skill (first word); a failure elsewhere (learn, recall, cred...) sets no pending
# workaround. Skills not listed: every subcommand
WORKAROUND_SUBCOMMANDS_BY_SKILL = {"launch": ("detect", "devices", "device", "app", "web", "desktop")}
# Subcommands whose success clears the group's pending workaround: a new device leased via the skill > later raw tool calls target that device
FRESH_START_SUBCOMMANDS_BY_GROUP = {"launch": ("device acquire",)}
_SEGMENT_SEPARATOR_PATTERN =re.compile(r"&&|\|\||[;|\n()]")
# Heredoc opener (<<EOF, <<-'EOF'; not the here-string <<<): group 1 quote, group 2 the closing word
_HEREDOC_OPENER_PATTERN = re.compile(r"(?<!<)<<(?!<)[-~]?[ \t]*([\"']?)([A-Za-z_]\w*)\1")
# A heredoc fed to a shell is run, so its body stays
_SHELL_HEREDOC_PATTERN = re.compile(r"(?:^|[;&|(]\s*)(?:\S*/)?(?:ba|z|da)?sh(?:\s+-\S+)*\s*<<")
# Raw commands that only read: they cannot stand in for a failed command that writes
_READ_ONLY_RAW_PATTERNS = (
    re.compile(r"^gh\s+(?:issue|pr|repo|run|release|workflow)\s+(?:view|list|status|diff|checks)\b"),
    re.compile(r"^(?:gh\s+api|curl)\b(?!.*(?:\s(?:-X|--method|--request)\s*(?!GET\b)\S|\s(?:-d|-f|-F|--data\S*|--form\S*|--field|--raw-field)[\s=]))"),
)
# Failed subcommands that read: a raw read stands in for these
_READ_SUBCOMMAND_PREFIXES = ("get-", "list-", "search-", "explore", "resume", "actions", "api", "deploy-status")
_ENV_ASSIGNMENT_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
_COMMAND_PREFIX_WORDS = ("sudo", "env", "exec", "time", "timeout")

# Thresholds: Bash calls watched for a workaround after a failure (including projectops calls), same usage-error count, same-code failure count, reports per session cap
WORKAROUND_WINDOW_CALLS = 7
USAGE_ERROR_REPEAT_COUNT = 2
SAME_FAILURE_REPEAT_COUNT = 3
MAX_REPORTS_PER_SESSION = 3
# Length of the result head the hook keeps (bug_cli reads the full text from the transcript)
EXCERPT_CHARS = 2000


def classify_call(command: str, output: str, tool_use_id: str | None = None) -> dict | None:
    """One Bash call > {kind: projectops|other, skill, subcommand, group, is_failure, failure_kind, code, ...} (None for report calls)"""
    if any(marker in command for marker in REPORT_CALL_MARKERS):
        return None
    command = _expand_cli_function_wrappers(_expand_cli_path_variables(_without_heredoc_bodies(command)))
    if not PROJECTOPS_CLI_PATTERN.search(command):
        return {"kind": "other"}
    match, result_line = _reporting_call(command, output)
    tool = match.group(1)
    skill, subcommand = _skill_and_subcommand(tool, [word for word in match.groups()[1:] if word])
    # A help text is the whole result of this call; anything after it is other output read back (a saved log, a file)
    is_help_output = output.lstrip().startswith("usage:") and bool(HELP_FLAG_PATTERN.search(_call_text(command, match)))
    head = "" if is_help_output else output[:6000]
    code_match = CODE_PATTERN.search(result_line or head)
    code = code_match.group(1) if code_match else None
    is_help_request = bool(HELP_FLAG_PATTERN.search(command)) and not ARGPARSE_ERROR_LINE_PATTERN.search(head)
    is_usage_error = bool(USAGE_ERROR_PATTERN.search(head)) and not is_help_request
    is_crash = bool(CLI_CRASH_PATTERN.search(head))
    is_failure = ((bool(FAILURE_PATTERN.search(head)) or is_usage_error or is_crash)
                  and code not in BY_DESIGN_CODES and code not in WAIT_CODES
                  and not any(marker in head for marker in NOT_A_TOOL_FAILURE_MARKERS)
                  and not _is_retried_successfully(command, output))
    # The wrapped command's own failure (test run) is not a tool failure; a crash of the tool still counts
    if is_failure and not is_crash and skill == "orchestra" and WRAPPED_COMMAND_FAILURE_PATTERN.search(output):
        is_failure, is_usage_error = False, False
    return {"kind": "projectops", "tool": tool, "skill": skill, "subcommand": subcommand,
            "group": WORKAROUND_GROUP_BY_SKILL.get(skill), "is_failure": is_failure,
            "failure_kind": _failure_kind(head, code, is_usage_error, is_crash) if is_failure else None,
            "code": code, "is_usage_error": is_failure and is_usage_error, "is_crash": is_failure and is_crash,
            "tool_use_id": tool_use_id, "excerpt": head[:EXCERPT_CHARS]}


def _reporting_call(command: str, output: str) -> tuple[re.Match, str | None]:
    """The CLI call a result belongs to, and its JSON result line (None when results cannot be paired with calls)
    Calls whose stdout goes to /dev/null print nothing; the rest pair with the result lines in order, and the first
    failing result (else the first) names the call. Without a clean pairing, the first call and the whole output are used
    """
    matches = list(PROJECTOPS_CLI_PATTERN.finditer(command))
    printing = [found for found in matches if not _STDOUT_DISCARDED_PATTERN.search(_call_text(command, found))]
    lines = [line for line in output.splitlines() if RESULT_LINE_PATTERN.match(line)]
    if len(printing) > len(lines):
        printing = _without_silent_field_calls(command, printing, len(lines))
    if len(matches) < 2 or not lines or len(printing) != len(lines):
        return _call_named_in_usage(matches, lines) or (matches[0], None)
    index = next((position for position, line in enumerate(lines) if FAILURE_PATTERN.search(line)), 0)
    return printing[index], lines[index]


def _without_silent_field_calls(command: str, calls: list, line_count: int) -> list:
    """A --field call that succeeds prints the bare value, no result line. Results are given out from the last call back,
    and a --field call takes one only while enough lines stay for the calls before it that always print one"""
    is_field_call = [bool(_FIELD_FLAG_PATTERN.search(_call_text(command, call))) for call in calls]
    paired, remaining = [], line_count
    for index in range(len(calls) - 1, -1, -1):
        always_printing_before = is_field_call[:index].count(False)
        if remaining and (not is_field_call[index] or remaining > always_printing_before):
            paired.append(calls[index])
            remaining -= 1
    return paired[::-1]


def _call_named_in_usage(matches: list, lines: list[str]) -> tuple[re.Match, str] | None:
    """A failing result whose `usage:` text names its subcommand > (that call, that line), else None"""
    for line in filter(FAILURE_PATTERN.search, lines):
        named = _USAGE_SUBCOMMAND_PATTERN.search(line)
        for found in matches if named else []:
            _, subcommand = _skill_and_subcommand(found.group(1), [word for word in found.groups()[1:] if word])
            if subcommand.split(" ", 1)[0] == named.group(1):
                return found, line
    return None


def _call_text(command: str, match: re.Match) -> str:
    """One CLI call: from its match up to the next pipe, separator or newline"""
    end = _CALL_END_PATTERN.search(command, match.end())
    return command[match.start():end.start() if end else len(command)]


def _is_retried_successfully(command: str, output: str) -> bool:
    """Whether the first call failed and a later call of the same subcommand in this command succeeded
    Only when every CLI call printed exactly one result line, so results can be paired with calls in order
    """
    calls = [_skill_and_subcommand(found.group(1), [word for word in found.groups()[1:] if word])
             for found in PROJECTOPS_CLI_PATTERN.finditer(command)]
    results = RESULT_LINE_PATTERN.findall(output)
    if len(calls) < 2 or len(calls) != len(results) or results[0] != "false":
        return False
    return any(call == calls[0] and result == "true" for call, result in zip(calls[1:], results[1:]))


def _without_heredoc_bodies(command: str) -> str:
    """Command > the same without heredoc bodies (text being written, not run); the lines after each body stay"""
    kept, waiting = [], []
    for line in command.split("\n"):
        if waiting:
            if line.strip() == waiting[0]:
                waiting.pop(0)
            continue
        kept.append(line)
        if not _SHELL_HEREDOC_PATTERN.search(line):
            waiting = [found.group(2) for found in _HEREDOC_OPENER_PATTERN.finditer(line)]
    return "\n".join(kept)


def _expand_cli_path_variables(command: str) -> str:
    """$NAME / ${NAME} > the CLI path assigned to NAME in the same command (other variables untouched)"""
    for name, path in CLI_PATH_VARIABLE_PATTERN.findall(command):
        command = re.sub(r"\$(?:\{" + name + r"\}|" + name + r"\b)", lambda _match: path, command)
    return command


def _expand_cli_function_wrappers(command: str) -> str:
    """NAME(){ ... _cli.py ... "$@"; } NAME args > definition dropped, each NAME call replaced by the wrapped CLI call"""
    for match in list(CLI_FUNCTION_WRAPPER_PATTERN.finditer(command)):
        name, body = match.group(1), match.group(2).strip()
        command = command.replace(match.group(0), "", 1)
        command = re.sub(r"(^|[;&|\n(]\s*)" + re.escape(name) + r"(?=\s)", lambda found: found.group(1) + body, command)
    return command


def _skill_and_subcommand(tool: str, words: list[str]) -> tuple[str, str]:
    """Tool + following words > (skill, subcommand). For projectops_cli, take the first word as the skill and apply the same rule to the rest"""
    if tool == "projectops_cli":
        skill, words = (words[0], words[1:]) if words else ("unknown", [])
    else:
        skill = SKILL_BY_TOOL.get(tool, tool)
    if not words:
        return skill, ""
    if words[0] in NESTED_SUBCOMMAND_GROUPS and len(words) > 1:
        return skill, f"{words[0]} {words[1]}"
    return skill, words[0]


def _failure_kind(head: str, code: str | None, is_usage_error: bool, is_crash: bool) -> str:
    """One failure kind (priority: crash > missing_feature > usage > failure)"""
    if is_crash:
        return "crash"
    if is_missing_feature_code(code) or INVALID_CHOICE_MARKER in head:
        return "missing_feature"
    if is_usage_error:
        return "usage"
    return "failure"


def is_missing_feature_code(code: str | None) -> bool:
    return bool(code) and (code in MISSING_FEATURE_CODES or code.startswith(MISSING_FEATURE_CODE_PREFIXES))


def evaluate(state: dict, call: dict, command: str, agent_id: str = "") -> list[dict]:
    """Update session state + rules fired by this call > [alarm] (after cap and dedup)
    agent_id: hook input's subagent id ("" for the main agent); pending workarounds are tracked per agent"""
    state.setdefault("counts", {})
    state.setdefault("reported_keys", [])
    state.setdefault("report_count", 0)
    if call["kind"] == "other":
        fired = _check_workaround(state, command, agent_id)
    else:
        fired = _check_projectops_call(state, {**call, "agent_id": agent_id}, agent_id)
    accepted = []
    for alarm in fired:
        if state["report_count"] >= MAX_REPORTS_PER_SESSION or alarm["key"] in state["reported_keys"]:
            continue
        state["reported_keys"].append(alarm["key"])
        state["report_count"] += 1
        accepted.append(alarm)
    return accepted


def _pending_failures(state: dict) -> dict:
    """Pending failure per agent: parallel subagents share one session id, so one agent's raw command never pairs with another agent's failure"""
    return state.setdefault("pending_failures", {})


def _check_projectops_call(state: dict, call: dict, agent_id: str) -> list[dict]:
    """projectops call: check exception, missing feature, repeated usage error, repeated same failure; register a pending workaround on failure"""
    name = f"{call['skill']}:{call['subcommand']}"
    _advance_workaround_window(state, call, agent_id)
    if not call["is_failure"]:
        state["counts"].pop(f"same:{name}", None)
        return []
    # Same-failure count (restarts when the code changes)
    same_key = f"same:{name}"
    if state.get("last_failure_code_by_name", {}).get(name) != call["code"]:
        state["counts"][same_key] = 0
    state.setdefault("last_failure_code_by_name", {})[name] = call["code"]
    same_count = _increment(state, same_key)

    alarms = []
    if call["is_crash"]:
        alarms.append(_alarm("cli_crash", call, same_count))
    if is_missing_feature_code(call["code"]):
        alarms.append(_alarm("missing_feature_reported", call, same_count))
    # Calls with an unreadable subcommand (shell function wrappers "$@" etc.) lump different calls under one key and look repeated > not counted
    # The alarm's failure_count is the usage-error count this rule tracked (writing same_count reads as "2-hit rule fired after 1 hit")
    if call["is_usage_error"] and call["subcommand"]:
        usage_error_count = _increment(state, f"usage:{name}")
        if usage_error_count >= USAGE_ERROR_REPEAT_COUNT:
            alarms.append(_alarm("usage_error_repeated", call, usage_error_count))
    if same_count >= SAME_FAILURE_REPEAT_COUNT:
        alarms.append(_alarm("same_failure_repeated", call, same_count))
    # Pending workaround: only skills with a workaround group, and only subcommands a raw tool can stand in for
    if call["group"] and _can_raw_tool_replace(call["skill"], call["subcommand"]):
        pending = {key: call[key] for key in
                   ("skill", "subcommand", "group", "code", "failure_kind", "tool_use_id", "excerpt", "agent_id")}
        pending.update({"failure_count": same_count, "calls_seen": 0})
        _pending_failures(state)[agent_id] = pending
    return alarms


def _can_raw_tool_replace(skill: str, subcommand: str) -> bool:
    allowed = WORKAROUND_SUBCOMMANDS_BY_SKILL.get(skill)
    return allowed is None or subcommand.split(" ", 1)[0] in allowed


def _advance_workaround_window(state: dict, call: dict, agent_id: str) -> None:
    """projectops calls also count toward the same agent's workaround window (window used up, same command succeeds, or new device lease succeeds > clear pending, #1022·#1128)"""
    pending = _pending_failures(state).get(agent_id)
    if not pending:
        return
    pending["calls_seen"] = pending.get("calls_seen", 0) + 1
    # For commit, checking usage then succeeding with another subcommand is normal: success in the same skill resolves it
    is_same_skill_recovered = (not call["is_failure"] and call["skill"] == pending.get("skill")
                               and (call["subcommand"] == pending.get("subcommand") or pending.get("group") == "commit"))
    is_fresh_start = (not call["is_failure"] and call["group"] == pending.get("group")
                      and call["subcommand"] in FRESH_START_SUBCOMMANDS_BY_GROUP.get(call["group"], ()))
    if is_same_skill_recovered or is_fresh_start or pending["calls_seen"] >= WORKAROUND_WINDOW_CALLS:
        _pending_failures(state).pop(agent_id, None)


def _check_workaround(state: dict, command: str, agent_id: str) -> list[dict]:
    """Non-projectops call: if this agent has a recent pending failure, check whether it is a raw command of the same group"""
    pending_failures = _pending_failures(state)
    pending = pending_failures.get(agent_id)
    if not pending or not pending.get("group"):
        pending_failures.pop(agent_id, None)
        return []
    pending["calls_seen"] = pending.get("calls_seen", 0) + 1
    if is_workaround_command(command, pending["group"], pending.get("subcommand") or ""):
        pending_failures.pop(agent_id, None)
        return [_alarm("workaround_after_failure", pending, pending.get("failure_count", 1),
                       workaround=command[:1000], calls_between=pending["calls_seen"] - 1)]
    if pending["calls_seen"] >= WORKAROUND_WINDOW_CALLS:
        pending_failures.pop(agent_id, None)
    return []


def is_workaround_command(command: str, group: str, failed_subcommand: str = "") -> bool:
    """Command > whether it is a raw workaround of the same group (non-executed text like heredoc bodies is not a first word, so excluded)"""
    rules = WORKAROUND_RULES_BY_GROUP.get(group) or {}
    command_pattern = rules.get("command_pattern")
    if command_pattern and command_pattern.search(command):
        return True
    is_failed_write = bool(failed_subcommand) and not failed_subcommand.startswith(_READ_SUBCOMMAND_PREFIXES)
    for segment in _SEGMENT_SEPARATOR_PATTERN.split(_without_heredoc_bodies(command)):
        words = _strip_command_prefix(segment.split())
        if not words:
            continue
        if is_failed_write and any(pattern.search(" ".join(words)) for pattern in _READ_ONLY_RAW_PATTERNS):
            continue
        if words[0].strip("\"'").rsplit("/", 1)[-1] in rules.get("tools", ()):
            return True
        # git commit --no-edit: finishes a merge, which pro-commit cannot do
        if words[0] == "git" and "--no-edit" not in words and _is_git_subcommand(words, rules.get("git", ())):
            return True
        segment_pattern = rules.get("segment_pattern")
        if segment_pattern and segment_pattern.search(" ".join(words)):
            return True
    return False


def _strip_command_prefix(words: list[str]) -> list[str]:
    """Strip leading env assignments and prefix words like sudo/env/timeout"""
    while words and (_ENV_ASSIGNMENT_PATTERN.match(words[0]) or words[0] in _COMMAND_PREFIX_WORDS):
        words.pop(0)
        if words and words[0].isdigit():
            words.pop(0)
    return words


def _is_git_subcommand(words: list[str], expected: tuple) -> bool:
    """Whether git [-C path] subcommand [next word] matches one of expected"""
    rest = words[1:]
    while rest[:1] in (["-C"], ["-c"]):
        rest = rest[2:]
    return any(tuple(rest[:len(parts)]) == parts for parts in expected)


def _increment(state: dict, key: str) -> int:
    state["counts"][key] = state["counts"].get(key, 0) + 1
    return state["counts"][key]


def _alarm(rule: str, source: dict, failure_count: int, workaround: str | None = None,
           calls_between: int | None = None) -> dict:
    """One alarm (key: <rule>|<skill>:<subcommand>|<code or none>) + evidence"""
    code = source.get("code") or "none"
    alarm = {"rule": rule, "key": f"{rule}|{source['skill']}:{source['subcommand']}|{code}",
             "skill": source["skill"], "subcommand": source["subcommand"], "code": source.get("code"),
             "kind": source.get("failure_kind"), "tool_use_id": source.get("tool_use_id"),
             "excerpt": source.get("excerpt", ""), "failure_count": failure_count, "at": int(time.time())}
    # Subagent that made the failed call: bug_cli excerpt reads <session>/subagents/agent-<id>.jsonl
    if source.get("agent_id"):
        alarm["agent_id"] = source["agent_id"]
    if workaround:
        alarm["workaround"] = workaround
        alarm["calls_between"] = calls_between
    return alarm
