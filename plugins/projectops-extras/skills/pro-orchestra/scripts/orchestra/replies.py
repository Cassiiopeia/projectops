"""Reply block of a worker that cannot write to the ledger: the JSON object at the end of its final reply
The text comes from another agent, so it is data: its shape, its commit and its check names are verified before anything is kept
"""
from __future__ import annotations

import json
import re
from typing import Optional, Union

from .brief import one_line
from .refusal import Refusal

OUTCOME_PASSED = "passed"
OUTCOME_FAILED = "failed"
OUTCOME_BLOCKED = "blocked"
OUTCOMES = (OUTCOME_PASSED, OUTCOME_FAILED, OUTCOME_BLOCKED)
# The worker ran what it was asked to run, whatever came out
DONE_OUTCOMES = (OUTCOME_PASSED, OUTCOME_FAILED)
RESULT_SKIPPED = "skipped"
CHECK_RESULTS = (OUTCOME_PASSED, OUTCOME_FAILED, RESULT_SKIPPED, OUTCOME_BLOCKED)
CODE_KINDS = ("shared", "platform", "docs", "unknown")
CODE_UNKNOWN = "unknown"
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# A shortened commit still names the one that was ordered
SHORT_COMMIT_MIN_CHARACTERS = 7
DETAIL_MAX_CHARACTERS = 500
EVIDENCE_MAX_CHARACTERS = 1000
ROWS_MAX = 100
PROBLEM_MAX_CHARACTERS = 200


class _BadReply(Exception):
    pass


def parse(text: str, task: dict) -> Union[dict, Refusal]:
    """The checked block of a final reply for this task, or bad_reply with what is wrong"""
    try:
        return _checked(_last_block(text), task)
    except _BadReply as error:
        return Refusal("bad_reply", {"task_id": task["id"], "problem": one_line(error, PROBLEM_MAX_CHARACTERS)})


def summary_of(reply: dict) -> str:
    checks = ", ".join(f"{check['name']} {check['result']}" for check in reply["checks"])
    return one_line(f"{reply['outcome']} on {reply['os'] or 'unknown system'} {reply['arch'] or ''}: {checks or 'no checks'}", DETAIL_MAX_CHARACTERS)


def _last_block(text: str) -> dict:
    """The last JSON object with an outcome, fenced or not"""
    decoder = json.JSONDecoder()
    found = None
    position = text.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(text, position)
        except (ValueError, RecursionError):
            end = position + 1
        else:
            if isinstance(value, dict) and "outcome" in value:
                found = value
        position = text.find("{", end)
    if found is None:
        raise _BadReply("no JSON object with an outcome in the reply")
    return found


def _checked(block: dict, task: dict) -> dict:
    outcome = block.get("outcome")
    if outcome not in OUTCOMES:
        raise _BadReply(f"outcome must be one of {', '.join(OUTCOMES)}")
    reply = {"outcome": outcome, "os": _line(block.get("os")), "arch": _line(block.get("arch")),
             "checks": [_check_row(row) for row in _rows(block, "checks")],
             "findings": [_finding_row(row) for row in _rows(block, "findings")],
             "not_done": [one_line(item, DETAIL_MAX_CHARACTERS) for item in _list(block, "not_done")],
             "cleaned_up": block.get("cleaned_up") is True}
    if outcome in DONE_OUTCOMES:
        _require_ordered_checks(reply, task)
    reply.update(_change_fields(block, task, outcome) if task.get("branch") else
                 {"commit": _ordered_commit(block.get("commit"), task, outcome, "commit")})
    return reply


def _require_ordered_checks(reply: dict, task: dict) -> None:
    names = [check["name"] for check in reply["checks"]]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise _BadReply(f"checks listed twice: {', '.join(repeated)}")
    absent = [check["name"] for check in task.get("checks") or [] if check["name"] not in names]
    if absent:
        raise _BadReply(f"checks without a result: {', '.join(absent)}")
    contradicting = [check["name"] for check in reply["checks"] if check["result"] in (OUTCOME_FAILED, OUTCOME_BLOCKED)]
    if reply["outcome"] == OUTCOME_PASSED and contradicting:
        raise _BadReply(f"outcome is passed, but these checks did not pass: {', '.join(contradicting)}")


def _change_fields(block: dict, task: dict, outcome: str) -> dict:
    """A worker that changed code names the commit it started from and the pushed result"""
    fields = {"base_commit": _ordered_commit(block.get("base_commit"), task, outcome, "base_commit"), "branch": task["branch"],
              "commit": None, "files": [one_line(item, DETAIL_MAX_CHARACTERS) for item in _list(block, "files")]}
    if outcome == OUTCOME_BLOCKED:
        return fields
    if block.get("branch") != task["branch"]:
        raise _BadReply(f"branch must be {task['branch']}")
    commit = block.get("commit")
    if not isinstance(commit, str) or COMMIT_PATTERN.fullmatch(commit) is None or commit == task.get("commit"):
        raise _BadReply("commit must be the full id of the pushed result")
    return {**fields, "commit": commit}


def _ordered_commit(value, task: dict, outcome: str, key: str) -> Optional[str]:
    """The ordered commit, once the worker names the same one (a blocked worker may have had none)"""
    ordered = task.get("commit")
    if value in (None, "") and outcome == OUTCOME_BLOCKED:
        return None
    if not isinstance(value, str) or (ordered and not (len(value) >= SHORT_COMMIT_MIN_CHARACTERS and ordered.startswith(value.lower()))):
        raise _BadReply(f"{key} must be {ordered or 'the commit that was used'}")
    return ordered or value


def _check_row(row: dict) -> dict:
    name, result = row.get("name"), row.get("result")
    if not isinstance(name, str) or not name.strip():
        raise _BadReply("a check has no name")
    if result not in CHECK_RESULTS:
        raise _BadReply(f"result of {name} must be one of {', '.join(CHECK_RESULTS)}")
    return {"name": one_line(name), "result": result, "detail": _line(row.get("detail"))}


def _finding_row(row: dict) -> dict:
    title = _line(row.get("title"))
    if not title:
        raise _BadReply("a finding has no title")
    code = row.get("code")
    return {"title": title, "where": _line(row.get("where")), "evidence": _line(row.get("evidence"), EVIDENCE_MAX_CHARACTERS),
            "code": code if code in CODE_KINDS else CODE_UNKNOWN}


def _rows(block: dict, key: str) -> list:
    rows = _list(block, key)
    if not all(isinstance(row, dict) for row in rows):
        raise _BadReply(f"{key} must be a list of objects")
    return rows


def _list(block: dict, key: str) -> list:
    value = block.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > ROWS_MAX:
        raise _BadReply(f"{key} must be a list of at most {ROWS_MAX} entries")
    return value


def _line(value, limit: int = DETAIL_MAX_CHARACTERS) -> Optional[str]:
    return one_line(value, limit) if value not in (None, "") else None
