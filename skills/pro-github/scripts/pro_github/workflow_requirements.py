"""What one workflow file needs: secret groups (required or optional) and repo files it refuses to run without.

Static reading of the YAML text; no values are involved. Optional signals:
header line `# NAME (optional)`, use inside an `if:` condition, a `-z`/`-n` guard on the env variable it fills,
or a fallback (`secrets.A || secrets.B || vars.C`: any one satisfies the group).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Provided by GitHub itself, never registered by hand
BUILT_IN_SECRETS = frozenset({"GITHUB_TOKEN"})

_EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
_SECRET_NAME = re.compile(r"\bsecrets\.([A-Za-z_][A-Za-z0-9_]*)")
_VARIABLE_NAME = re.compile(r"\bvars\.([A-Za-z_][A-Za-z0-9_]*)")
_ENV_ASSIGNMENT = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\$\{\{\s*secrets\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", re.MULTILINE)
_IF_LINE = re.compile(r"^\s*(?:-\s*)?if\s*:(.*)$", re.MULTILINE)
_ENVIRONMENT_LINE = re.compile(r"^\s+environment\s*:\s*[\"']?([A-Za-z0-9_.-]+)", re.MULTILINE)
# `if [ ! -f "path" ]` / `[[ ! -f path ]]` / `test ! -f path`; refusal = ::error or exit 1 within the next lines
_FILE_GUARD = re.compile(r"""(?:\[\[?|\btest)\s+!\s+-f\s+["']?([^"'\s\]]+)["']?""")
_GUARD_REFUSAL = re.compile(r"::error|exit\s+1")
_GUARD_LOOKAHEAD_LINES = 3
_SEPARATOR = re.compile(r"^\s*#\s*={5,}\s*$")
# Leading variables a guarded path may carry (the app folder); the rest is relative to the app root
_PATH_VARIABLE_PREFIX = re.compile(r"^\$\{?[A-Za-z_][A-Za-z0-9_]*\}?/")


@dataclass
class SecretGroup:
    """Secrets that satisfy one need (any one of them, or one of the variables)"""

    secrets: tuple[str, ...]
    variables: tuple[str, ...] = ()
    is_optional: bool = False
    optional_reason: str | None = None


@dataclass
class WorkflowRequirements:
    groups: list[SecretGroup] = field(default_factory=list)
    required_files: list[str] = field(default_factory=list)
    environments: list[str] = field(default_factory=list)
    # Names the header lists as required (None = the header has no required-secrets section)
    header_required: set[str] | None = None


def _comment_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if re.match(r"^\s*#", line)]


def _code_text(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not re.match(r"^\s*#", line))


def _optional_by_header(text: str) -> set[str]:
    """Names documented as `# NAME (optional): ...` in the header"""
    optional = set()
    for line in _comment_lines(text):
        match = re.match(r"^\s*#\s*([A-Z][A-Z0-9_]+)\b[^:\n]*\(optional\)", line, re.IGNORECASE)
        if match:
            optional.add(match.group(1))
    return optional


def header_required_names(text: str) -> set[str] | None:
    """Names listed under the header's `Required ... Secrets` section (None when the header has no such section)

    The section runs to the next `# ====` line after its own underline; items under a sub-heading or
    on a line marked `(optional)` are left out.
    """
    lines = _comment_lines(text)
    start = next((index for index, line in enumerate(lines) if re.search(r"required\b.*\bsecrets", line, re.IGNORECASE)), None)
    if start is None:
        return None
    names: set[str] = set()
    is_optional_block = False
    body = lines[start + 1:]
    if body and _SEPARATOR.match(body[0]):
        body = body[1:]
    for line in body:
        if _SEPARATOR.match(line):
            break
        content = line.lstrip("# ").rstrip()
        if not content:
            is_optional_block = False
            continue
        item = re.match(r"^([A-Z][A-Z0-9_]+(?:\s*(?:or|/|,)\s*[A-Z][A-Z0-9_]+)*)\b", content)
        if not item:
            is_optional_block = "(optional)" in content.lower()
            continue
        if not is_optional_block and "(optional)" not in content.lower():
            names.update(re.findall(r"[A-Z][A-Z0-9_]+", item.group(1)))
    return names


def _is_guarded_use(line: str, code: str) -> bool:
    """One line using a secret: inside an `if:` condition, or an env variable the run script tests for emptiness"""
    if _IF_LINE.match(line):
        return True
    assignment = _ENV_ASSIGNMENT.match(line)
    return bool(assignment) and bool(re.search(rf"""-[zn]\s+["']?\$\{{?{assignment.group(1)}\b""", code))


def _optional_by_condition(code: str) -> set[str]:
    """Secrets whose every single-secret use is guarded (a step that needs it unguarded makes it required)"""
    guarded: set[str] = set()
    unguarded: set[str] = set()
    for line in code.splitlines():
        names = set(_SECRET_NAME.findall(line))
        if not names or "||" in line:
            continue
        (guarded if _is_guarded_use(line, code) else unguarded).update(names)
    return guarded - unguarded


def _collect_groups(code: str) -> list[SecretGroup]:
    """One group per distinct expression; groups that contain a single-secret group are redundant"""
    seen: dict[tuple, SecretGroup] = {}
    for expression in _EXPRESSION.findall(code):
        secrets = tuple(dict.fromkeys(name for name in _SECRET_NAME.findall(expression) if name not in BUILT_IN_SECRETS))
        if not secrets:
            continue
        variables = tuple(dict.fromkeys(_VARIABLE_NAME.findall(expression))) if "||" in expression else ()
        key = (secrets, variables)
        seen.setdefault(key, SecretGroup(secrets=secrets, variables=variables))
    groups = list(seen.values())
    singles = {group.secrets[0] for group in groups if len(group.secrets) == 1 and not group.variables}
    return [group for group in groups
            if (len(group.secrets) == 1 and not group.variables) or not singles.intersection(group.secrets)]


def _required_files(code: str) -> list[str]:
    lines = code.splitlines()
    found: list[str] = []
    for index, line in enumerate(lines):
        match = _FILE_GUARD.search(line)
        if not match:
            continue
        following = "\n".join(lines[index + 1:index + 1 + _GUARD_LOOKAHEAD_LINES])
        if not _GUARD_REFUSAL.search(following):
            continue
        path = _PATH_VARIABLE_PREFIX.sub("", match.group(1))
        if "$" not in path and path not in found:
            found.append(path)
    return found


def read_workflow_requirements(text: str) -> WorkflowRequirements:
    """Workflow YAML text > secret groups with optional flags, guarded files, job environments, header required names"""
    code = _code_text(text)
    by_header = _optional_by_header(text)
    by_condition = _optional_by_condition(code)
    groups = _collect_groups(code)
    for group in groups:
        if all(name in by_header for name in group.secrets):
            group.is_optional, group.optional_reason = True, "documented as optional in the workflow header"
        elif all(name in by_condition for name in group.secrets):
            group.is_optional, group.optional_reason = True, "the workflow skips the step when it is empty"
    return WorkflowRequirements(
        groups=groups,
        required_files=_required_files(code),
        environments=sorted(set(_ENVIRONMENT_LINE.findall(code))),
        header_required=header_required_names(text),
    )
