"""Messages between sessions: kind and direction rules, reply and acknowledgement checks, loop guard, message log
prepare checks and counts a message under the messages.json lock, then returns the runtime's send call (nothing is sent here)
Lock order: ledger and roster (each released first), then messages, inside it a short ledger read and decisions
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from . import decisions, inbox, lead_state, ledger, machines, roster, runtimes, stops, store
from .brief import one_line
from .defaults import DEFAULTS, LEAD_ROLE_NAME
from .leases import now_text
from .projectops_paths import prepare_log_dir
from .refusal import Refusal
from .roster import role_name_refusal

KIND_ORDER = "order"
KIND_REPORT = "report"
KIND_QUESTION = "question"
KIND_ANSWER = "answer"
KIND_HANDOFF = "handoff"
MESSAGE_KINDS = (KIND_ORDER, KIND_REPORT, KIND_QUESTION, KIND_ANSWER, KIND_HANDOFF)
# Kind > who sends it: True = the lead (to a worker or a successor), False = a worker (to the lead)
IS_SENT_BY_LEAD = {KIND_ORDER: True, KIND_REPORT: False, KIND_QUESTION: False, KIND_ANSWER: True, KIND_HANDOFF: True}
# Kind > the reply rule written into the message header (the worker brief states the same rules)
REPLY_RULES = {
    KIND_ORDER: "reply with one report or one question",
    KIND_REPORT: "no reply needed",
    KIND_QUESTION: "answer it once",
    KIND_ANSWER: "no reply needed",
    KIND_HANDOFF: "run lead take, send nothing back",
}
# Nobody replies to these: the receiver acts instead (verify, next order, lead take)
NO_REPLY_KINDS = (KIND_REPORT, KIND_ANSWER, KIND_HANDOFF)
# A shorter text with no status change since the last message on the task is an acknowledgement ("got it")
MIN_TEXT_CHARACTERS_WITHOUT_STATUS_CHANGE = 20
# Longest message body kept in the log and in a decision
BODY_MAX_CHARACTERS = 200
# Messages of a pair kept for the decision text when the loop guard stops them
RECENT_MESSAGES_KEPT = 2
LOOP_GUARD_QUESTION = "stuck in back-and-forth"
STATE_FILE_NAME = "messages.json"
LOG_FILE_NAME = "messages.jsonl"
# A pair is unordered: lead and worker talking to each other count together
PAIR_SEPARATOR = "|"


@dataclass(frozen=True)
class _Message:
    sender_role: str
    receiver_role: str
    kind: str
    task_id: Optional[str]
    text: str


@dataclass(frozen=True)
class _Receiver:
    """Who a message goes to: orchestra agent id, the runtime that runs it, the runtime's own id when recorded"""
    agent_id: str
    runtime_name: Optional[str]
    runtime_ref: Optional[str]


def prepare(run: Path, sender_role: str, receiver_role: str, kind: Optional[str], task_id: Optional[str], text: str,
            max_messages_without_status_change: int = DEFAULTS["loop_guard"]["max_messages_without_status_change"]
            ) -> Union[dict, Refusal]:
    """Check a message > count and log it > the runtime's send call
    Answer: call, kind, task_id, receiver_agent_id, runtime, the two runtime_ref flags, messages_since_status_change, log_problem
    A refusal sends and counts nothing, except loop_guard, which opens a decision
    A message to the lead is kept in the inbox; while the lead changes there is no call (is_held), the next lead reads it
    """
    run = Path(run)
    refusal = _request_refusal(sender_role, receiver_role, kind, task_id, text)
    is_to_lead = receiver_role == LEAD_ROLE_NAME
    if refusal is None and is_to_lead:
        refusal = inbox.text_refusal(text)
    if refusal:
        return refusal
    message = _Message(sender_role, receiver_role, kind, task_id, text)
    task = None
    if task_id is not None:
        task = ledger.get_task(run, task_id)
        if isinstance(task, Refusal):
            return task
    receiver = _resolve_receiver(run, receiver_role, task)
    if isinstance(receiver, Refusal):
        return receiver
    runtime = runtimes.get(receiver.runtime_name) if receiver.runtime_name else None
    if runtime is None:
        return _runtime_refusal(receiver)
    # Only the task's own worker runs on the task's machine; the lead and other roles are here
    is_task_worker = task is not None and receiver.agent_id == task.get("agent_id")
    call_arguments = machines.call_arguments(task) if is_task_worker else {}
    if call_arguments is None:
        return machines.unknown_refusal(task["machine"])
    admitted = _admit(run, message, task, max_messages_without_status_change)
    if isinstance(admitted, Refusal):
        return admitted
    target = receiver.runtime_ref or receiver.agent_id
    inbox_id = inbox.add(run, sender_role, kind, task_id, text) if is_to_lead else None
    state = lead_state.read_state(run) if is_to_lead else None
    # Held, not lost: nothing is delivered while the lead changes, and nothing wakes a stopped agent
    is_held = bool(state) and state["state"] == lead_state.STATE_AWAITING_LEAD or (
        stops.is_stopped(run, task_id=task_id, agent_id=receiver.agent_id) and not is_to_lead)
    call = None if is_held else runtime.send_call(target, _with_header(message), **call_arguments)
    if call and is_to_lead:
        call = runtime.without_finish_notice(call)
    return {"call": call, "inbox_id": inbox_id, "is_held": is_held, "kind": kind, "task_id": task_id,
            "receiver_agent_id": receiver.agent_id, "runtime": runtime.name,
            "is_runtime_ref_used": bool(receiver.runtime_ref),
            "is_runtime_ref_hint_needed": not receiver.runtime_ref and not runtime.is_agent_id_runtime_ref,
            "messages_since_status_change": admitted["count"], "log_problem": admitted["log_problem"]}


# Request checks

def _request_refusal(sender_role, receiver_role, kind, task_id, text) -> Optional[Refusal]:
    """Kind, text, roles and direction: lead > worker orders and answers, worker > lead reports and questions"""
    if not isinstance(kind, str) or not kind.strip():
        return Refusal("ack_not_sent", {"problem": "no kind given"})
    if kind not in MESSAGE_KINDS:
        return Refusal("bad_message_kind", {"kind": kind, "kinds": list(MESSAGE_KINDS)})
    if not isinstance(text, str) or not text.strip():
        return Refusal("bad_text")
    for role in (sender_role, receiver_role):
        role_refusal = role_name_refusal(role)
        if role_refusal:
            return role_refusal
    if sender_role == receiver_role:
        return Refusal("send_to_self", {"role": sender_role})
    is_sender_lead = sender_role == LEAD_ROLE_NAME
    if not is_sender_lead and receiver_role != LEAD_ROLE_NAME:
        return Refusal("worker_to_worker", {"sender": sender_role, "receiver": receiver_role})
    if IS_SENT_BY_LEAD[kind] != is_sender_lead:
        return Refusal("wrong_direction", {"kind": kind, "sender": sender_role, "receiver": receiver_role})
    if task_id is None and kind != KIND_HANDOFF:
        return Refusal("task_required", {"kind": kind})
    return None


def _resolve_receiver(run: Path, receiver_role: str, task: Optional[dict]) -> Union[_Receiver, Refusal]:
    """The task's own agent when the receiver is its owner (it may never have been bound to a role), else the role's holder"""
    if task is not None and task.get("owner_role") == receiver_role and task.get("agent_id"):
        entry = roster.agent_by_id(run, task["agent_id"])
        runtime_name = (entry.runtime if entry else None) or task.get("runtime")
        return _Receiver(task["agent_id"], runtime_name, entry.runtime_ref if entry else None)
    holder = roster.who(run, receiver_role)
    if holder is None:
        return Refusal("unknown_role", {"role": receiver_role})
    return _Receiver(holder.agent_id, holder.runtime, holder.runtime_ref)


def _runtime_refusal(receiver: _Receiver) -> Refusal:
    if not receiver.runtime_name:
        return Refusal("receiver_has_no_runtime", {"agent_id": receiver.agent_id})
    return Refusal("unknown_runtime", {"runtime": receiver.runtime_name, "runtimes": runtimes.names()})


# Counting under the lock

def _admit(run: Path, message: _Message, task: Optional[dict], max_messages: int) -> Union[dict, Refusal]:
    """Reply rule, acknowledgement check and loop guard against the counters > count the message and log it
    A handoff without a task has no counters: it is only logged
    """
    if task is None:
        return {"count": None, "log_problem": _append_to_log(run, message)}
    state_path = run / STATE_FILE_NAME
    with store.locked(state_path):
        # The status is read again here (ledger lock taken and released inside): the one read before this lock may be stale
        current_task = ledger.get_task(run, message.task_id)
        if isinstance(current_task, Refusal):
            return current_task
        state = store.read_json(state_path, {})
        task_state = _object_at(_object_at(state, "tasks", state_path), message.task_id, state_path)
        pair = _object_at(task_state, _pair_key(message), state_path)
        signature = _status_signature(current_task)
        recent = _list_at(pair, "recent", state_path)
        has_earlier_message = bool(recent)
        has_status_changed = has_earlier_message and pair.get("signature") != signature
        if has_status_changed or _is_guard_decision_answered(run, pair):
            pair["count"] = 0
            pair["guard_decision_id"] = None
        refusal = (_reply_refusal(message, recent, has_status_changed)
                   or _acknowledgement_refusal(message, has_earlier_message, has_status_changed))
        if refusal:
            return refusal
        count = pair.get("count", 0)
        if count >= max_messages:
            return _stop_for_loop(run, state, state_path, pair, message, current_task.get("status"), count)
        entry = {"sender": message.sender_role, "receiver": message.receiver_role, "kind": message.kind,
                 "body": _body_of(message.text)}
        pair.update({"signature": signature, "count": count + 1, "recent": (recent + [entry])[-RECENT_MESSAGES_KEPT:]})
        store.write_json(state_path, state)
        # Inside the lock so the log keeps the order of the counters
        return {"count": count + 1, "log_problem": _append_to_log(run, message)}


def _reply_refusal(message: _Message, recent: list, has_status_changed: bool) -> Optional[Refusal]:
    """A report or an answer gets no reply, unless the task's status changed since (then it is new work)
    An order is never a reply: the lead instructs a worker that keeps running after its report (short ones stay acknowledgements)
    """
    if message.kind == KIND_ORDER:
        return None
    last = recent[-1] if recent else None
    if (last and not has_status_changed and last.get("kind") in NO_REPLY_KINDS
            and last.get("receiver") == message.sender_role):
        return Refusal("no_reply_expected", {"task_id": message.task_id, "answering_kind": last["kind"]})
    return None


def _acknowledgement_refusal(message: _Message, has_earlier_message: bool, has_status_changed: bool) -> Optional[Refusal]:
    """A short follow-up with no status change since the last message is an acknowledgement; a first message never is"""
    length = len(message.text.strip())
    if has_earlier_message and not has_status_changed and length < MIN_TEXT_CHARACTERS_WITHOUT_STATUS_CHANGE:
        return Refusal("ack_not_sent", {"problem": f"{length} characters and no status change",
                                        "min_characters": MIN_TEXT_CHARACTERS_WITHOUT_STATUS_CHANGE})
    return None


def _stop_for_loop(run: Path, state: dict, state_path: Path, pair: dict, message: _Message, status: Optional[str],
                   count: int) -> Refusal:
    """Open (or reuse) the decision "stuck in back-and-forth" with the last two messages, remember it, refuse"""
    context = _loop_context(message, status, count, pair["recent"])
    # An open decision of the same task, question and pair is reused, so repeated attempts open no second one
    decision_id = decisions.add(run, message.task_id, LOOP_GUARD_QUESTION, context, _pair_key(message))
    pair["guard_decision_id"] = decision_id
    store.write_json(state_path, state)
    return Refusal("loop_guard", {"task_id": message.task_id, "decision_id": decision_id, "messages": count})


def _loop_context(message: _Message, status: Optional[str], count: int, recent: list) -> str:
    lines = [f"{count} messages between {message.sender_role} and {message.receiver_role} on {message.task_id} "
             f"without a status change (still {status}). Last {len(recent)}:"]
    lines += [f"- {entry['sender']} > {entry['receiver']} ({entry['kind']}): {entry['body']}" for entry in recent]
    return "\n".join(lines)


def _is_guard_decision_answered(run: Path, pair: dict) -> bool:
    """The user answered the loop-guard decision: messages on this task flow again"""
    decision_id = pair.get("guard_decision_id")
    decision = decisions.find(run, decision_id) if decision_id else None
    return decision is not None and decision.get("status") == decisions.STATUS_ANSWERED


def _status_signature(task: dict) -> str:
    """What counts as a status change: the status itself, or another attempt (failed > claimed > failed shows only here)"""
    return f"{task.get('status')}:{task.get('attempts', 0)}"


def _pair_key(message: _Message) -> str:
    return PAIR_SEPARATOR.join(sorted((message.sender_role, message.receiver_role)))


def _object_at(parent: dict, key: str, state_path: Path) -> dict:
    """parent[key] as an object (created when missing)"""
    child = parent.setdefault(key, {})
    if not isinstance(child, dict):
        raise store.StoreError(f"{state_path} does not hold an object under '{key}'")
    return child


def _list_at(parent: dict, key: str, state_path: Path) -> list:
    value = parent.setdefault(key, [])
    if not isinstance(value, list) or not all(isinstance(entry, dict) for entry in value):
        raise store.StoreError(f"{state_path} does not hold a list of objects under '{key}'")
    return value


# Message text and log

def _with_header(message: _Message) -> str:
    """One header line with the kind, the task and the reply rule, then the text as it was given"""
    task_part = f" {message.task_id}" if message.task_id else ""
    return f"[{message.kind}{task_part}] {REPLY_RULES[message.kind]}.\n\n{message.text}"


def _body_of(text: str) -> str:
    """One line of at most BODY_MAX_CHARACTERS for the log and a decision"""
    return one_line(text, BODY_MAX_CHARACTERS)


def log_notice(run: Path, sender_role: str, receiver_role: str, kind: str, text: str) -> Optional[str]:
    """Log a notice that is not sent between sessions (the lead change notice for the user); the problem text when it could not be written"""
    return _append_to_log(Path(run), _Message(sender_role, receiver_role, kind, None, text))


def _append_to_log(run: Path, message: _Message) -> Optional[str]:
    """One jsonl line per accepted message in log/orchestra/<project> (audit trail only); the problem text when it could not be written"""
    line = {"time": now_text(), "run": run.name, "sender": message.sender_role, "receiver": message.receiver_role,
            "kind": message.kind, "task": message.task_id, "chars": len(message.text), "body": _body_of(message.text)}
    try:
        folder = prepare_log_dir(store.SKILL_FOLDER_NAME) / store.project_key_of(run)
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / LOG_FILE_NAME, "a", encoding="utf-8", newline="\n") as log_file:
            log_file.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as error:
        return error.strerror or type(error).__name__
    return None
