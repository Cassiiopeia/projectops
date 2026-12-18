"""Groups: the same check on several machines, one task per machine on one commit
Everything is computed from the task records (task.group holds the id and the required platforms no machine covers), nothing is stored twice
"""
from __future__ import annotations

import re
from typing import Optional

from . import replies, statuses

GROUP_ID_PATTERN = re.compile(r"g(\d+)")
# --depends-on g1 waits until the group passed, g1:finished until every machine answered (a fix task needs only the answers)
DEPENDENCY_PATTERN = re.compile(r"(g\d+)(:finished)?")

STATE_PASSED = "passed"
STATE_FAILED = "failed"
STATE_INCOMPLETE = "incomplete"
STATE_NOT_COMPARABLE = "not_comparable"
# State of one check over all machines
CHECK_PASSED = "passed_everywhere"
CHECK_FAILED_ALL = "failed_everywhere"
CHECK_FAILED_SOME = "failed_on_some"
CHECK_INCOMPLETE = "incomplete"
# Cell of a check whose machine has not answered
NO_ANSWER = "no answer"
UNREACHABLE = "unreachable"


# Membership

def group_id_of(task: dict) -> Optional[str]:
    group = task.get("group")
    return group.get("id") if isinstance(group, dict) else None


def members_of(tasks: list, group_id: str) -> list:
    return [task for task in tasks if group_id_of(task) == group_id]


def next_group_id(tasks: list) -> str:
    numbers = [int(match.group(1)) for match in (GROUP_ID_PATTERN.fullmatch(str(group_id_of(task))) for task in tasks) if match]
    return f"g{max(numbers, default=0) + 1}"


def is_blocked(task: dict) -> bool:
    """The worker answered that it could not do the job"""
    return (_reply_of(task) or {}).get("outcome") == replies.OUTCOME_BLOCKED


# Dependencies

def is_known_dependency(dependency: str, tasks: list) -> bool:
    matched = DEPENDENCY_PATTERN.fullmatch(dependency)
    return bool(matched and members_of(tasks, matched.group(1))) or any(task.get("id") == dependency for task in tasks)


def is_dependency_met(dependency: str, tasks: list, is_review: bool = False) -> bool:
    """A task id: verified, or for a review also reported (the review comes before verify). A group: passed, or finished
    with the :finished suffix"""
    matched = DEPENDENCY_PATTERN.fullmatch(dependency)
    if not matched:
        found = next((task for task in tasks if task["id"] == dependency), None)
        if found is not None and found["status"] == statuses.STATUS_SPLIT:
            return all(is_dependency_met(part, tasks, is_review) for part in found.get("split_into") or [])
        met = (statuses.STATUS_VERIFIED, statuses.STATUS_REPORTED) if is_review else (statuses.STATUS_VERIFIED,)
        return found is not None and found["status"] in met
    members = members_of(tasks, matched.group(1))
    return _is_finished(members) if matched.group(2) else _state_of(members) == STATE_PASSED


# Comparison

def compare(tasks: list, group_id: str) -> Optional[dict]:
    """Every check per machine, what the pattern suggests, and whether the group may be called passed; None for an unknown group"""
    members = members_of(tasks, group_id)
    if not members:
        return None
    names = list(dict.fromkeys(name for member in members for name in (*_ordered_names(member), *_answered(member))))
    return {"group": group_id, "commit": members[0].get("commit"), "state": _state_of(members), "is_finished": _is_finished(members),
            "is_passed": _state_of(members) == STATE_PASSED, "missing_platforms": _missing_platforms(members),
            "members": [_member_row(member) for member in members],
            "rows": [_check_row(name, members) for name in names],
            "findings": [{"machine": machine_name(member), "task_id": member["id"], **finding}
                         for member in members for finding in (_reply_of(member) or {}).get("findings", [])]}


def machine_name(task: dict) -> str:
    return task.get("machine") or "here"


def _state_of(members: list) -> str:
    """passed only when every machine answered, every ordered check passed and every required platform has a machine"""
    answered = [_reply_of(member) for member in members if _reply_of(member)]
    if len({reply.get("commit") for reply in answered if reply["outcome"] in replies.DONE_OUTCOMES}) > 1:
        return STATE_NOT_COMPARABLE
    if not _is_finished(members) or _missing_platforms(members):
        return STATE_INCOMPLETE
    if any(reply["outcome"] == replies.OUTCOME_FAILED for reply in answered):
        return STATE_FAILED
    results = [_answered(member).get(name) for member in members for name in _ordered_names(member)]
    return STATE_PASSED if all(result == replies.OUTCOME_PASSED for result in results) else STATE_INCOMPLETE


def _is_finished(members: list) -> bool:
    return bool(members) and all(member["status"] == statuses.STATUS_VERIFIED
                                 and (_reply_of(member) or {}).get("outcome") in replies.DONE_OUTCOMES for member in members)


def _missing_platforms(members: list) -> list:
    return list(members[0]["group"].get("missing_platforms") or [])


def _check_row(name: str, members: list) -> dict:
    results = {machine_name(member): _answered(member).get(name) or _silence_of(member) for member in members}
    values = list(results.values())
    failed_count = values.count(replies.OUTCOME_FAILED)
    if failed_count == len(values) and len(values) > 1:
        state = CHECK_FAILED_ALL
    elif failed_count:
        state = CHECK_FAILED_SOME
    else:
        state = CHECK_PASSED if all(value == replies.OUTCOME_PASSED for value in values) else CHECK_INCOMPLETE
    return {"check": name, "results": results, "state": state}


def _member_row(member: dict) -> dict:
    reply = _reply_of(member) or {}
    return {"task_id": member["id"], "machine": machine_name(member), "status": member["status"], "outcome": reply.get("outcome"),
            "os": reply.get("os"), "arch": reply.get("arch"), "not_done": reply.get("not_done") or [],
            "cleaned_up": reply.get("cleaned_up"), "unreachable_since": member.get("unreachable_since")}


def _silence_of(member: dict) -> str:
    """Why a machine has no result for a check"""
    reply = _reply_of(member)
    if reply:
        return replies.OUTCOME_BLOCKED if reply["outcome"] == replies.OUTCOME_BLOCKED else NO_ANSWER
    return UNREACHABLE if member.get("unreachable_since") else NO_ANSWER


def _ordered_names(member: dict) -> list:
    return [check["name"] for check in member.get("checks") or []]


def _answered(member: dict) -> dict:
    return {check["name"]: check["result"] for check in (_reply_of(member) or {}).get("checks", [])}


def _reply_of(member: dict) -> Optional[dict]:
    """The recorded reply block; none after a failure or while the task is held again"""
    if member["status"] not in (statuses.STATUS_REPORTED, statuses.STATUS_VERIFIED):
        return None
    reply = (member.get("result") or {}).get("reply")
    return reply if isinstance(reply, dict) else None
