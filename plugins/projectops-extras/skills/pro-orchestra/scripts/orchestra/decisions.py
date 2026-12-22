"""Decisions for the user: questions the lead cannot settle, who waits for them, the answers
decisions.json is the source of truth; decisions.md (for people) is rendered from it on every change
Every change and every read runs under the decisions.json lock
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Callable, Optional, Union

from . import metrics, store
from .leases import now_text
from .refusal import Refusal

JSON_FILE_NAME = "decisions.json"
MARKDOWN_FILE_NAME = "decisions.md"
STATUS_OPEN = "open"
STATUS_ANSWERED = "answered"
# Decision ids are d1, d2, ...; the number never repeats
DECISION_ID_PATTERN = re.compile(r"d(\d+)")
# Section title in decisions.md for a decision that belongs to no task
NO_TASK_LABEL = "run"
# Indent of a value's continuation lines: a heading allows at most 3 spaces before its #, so 4 never makes one
CONTINUATION_INDENT = "    "
MARKDOWN_HEADER = (
    "# Decisions\n\n"
    "Questions for the user, oldest first. Generated from decisions.json on every change: do not edit by hand.\n"
)


# Changing decisions

def add(run: Path, task_id: Optional[str], question: str, context: str, dedupe_key: Optional[str] = None) -> str:
    """New open decision d<N> (task_id None: about the whole run); an open one with the same task, question and dedupe_key is reused
    dedupe_key tells apart decisions that share task and question (the loop guard passes the pair); blank question: ValueError
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("a decision needs a question")

    is_new_decision = False

    def append_decision(decisions: list) -> str:
        nonlocal is_new_decision
        same_open_question = next((entry for entry in decisions if entry.get("status") == STATUS_OPEN
                                   and entry.get("task_id") == task_id and entry.get("question") == question
                                   and entry.get("dedupe_key") == dedupe_key), None)
        if same_open_question is not None:
            return same_open_question["id"]
        decision_id = _next_decision_id(decisions)
        decisions.append({"id": decision_id, "task_id": task_id, "dedupe_key": dedupe_key, "question": question,
                          "needs": "owner", "context": context or "", "status": STATUS_OPEN, "answer": None, "created_at": now_text(), "answered_at": None})
        is_new_decision = True
        return decision_id

    decision_id = _change_decisions(run, append_decision)
    # After the decisions lock is released; a reused open decision is not asked again
    if is_new_decision:
        metrics.record_run_event(run, metrics.EVENT_DECISION_ASKED, {"id": task_id}, decision=decision_id)
    return decision_id


def record_lead(run: Path, task_id, decision: str, reason: str) -> str:
    # 소유자 질문으로 잠시라도 노출되지 않도록 한 번에 기록한다.
    def append(rows):
        key = _next_decision_id(rows)
        now = now_text()
        rows.append({"id": key, "task_id": task_id, "question": decision, "context": reason,
                     "decided_by": "lead", "reason": reason, "answer": decision,
                     "status": STATUS_ANSWERED, "created_at": now, "answered_at": now})
        return key

    return _change_decisions(run, append)


def answer(run: Path, decision_id: str, text: str) -> Union[dict, Refusal]:
    """Open > answered with the user's text; the decision is returned. An answered decision stays as it was"""
    if not isinstance(text, str) or not text.strip():
        return Refusal("bad_decision_text")

    def record_answer(decisions: list) -> Union[dict, Refusal]:
        decision = next((entry for entry in decisions if entry.get("id") == decision_id), None)
        if decision is None:
            return Refusal("unknown_decision", {"decision_id": decision_id})
        if decision.get("status") == STATUS_ANSWERED:
            return Refusal("decision_answered", {"decision_id": decision_id})
        decision.pop("needs", None)
        decision.update({"decided_by": "owner", "status": STATUS_ANSWERED, "answer": text.strip(), "answered_at": now_text()})
        return copy.deepcopy(decision)

    return _change_decisions(run, record_answer)


# Reading

def find(run: Path, decision_id: str) -> Optional[dict]:
    """A copy of the decision, or None"""
    return next((entry for entry in list_all_decisions(run) if entry.get("id") == decision_id), None)


def list_open_decisions(run: Path) -> list:
    """Decisions still waiting for the user, oldest first (copies)"""
    return [entry for entry in list_all_decisions(run) if entry.get("status") == STATUS_OPEN]


def list_all_decisions(run: Path) -> list:
    """Every decision, oldest first (copies); read under the lock"""
    return copy.deepcopy(_read_decisions(run))


# Rendering decisions.md

def _render_markdown(decisions: list) -> str:
    open_entries = [entry for entry in decisions if entry.get("status") == STATUS_OPEN]
    answered_entries = [entry for entry in decisions if entry.get("status") == STATUS_ANSWERED]
    sections = [MARKDOWN_HEADER, "## Open\n", *_render_entries(open_entries), "## Answered\n", *_render_entries(answered_entries)]
    return "\n".join(sections).rstrip("\n") + "\n"


def _render_entries(entries: list) -> list:
    if not entries:
        return ["None.\n"]
    return [_render_entry(entry) for entry in entries]


def _render_entry(entry: dict) -> str:
    lines = [f"### {entry['id']} - {' '.join(str(entry.get('task_id') or NO_TASK_LABEL).split())}",
             f"Question: {_indented(entry.get('question'))}",
             f"Asked: {entry.get('created_at')}"]
    if entry.get("decided_by"):
        lines.append(f"Decided by: {entry['decided_by']}")
    if entry.get("context"):
        lines.append(f"Context: {_indented(entry['context'])}")
    if entry.get("status") == STATUS_ANSWERED:
        lines += [f"Answer: {_indented(entry.get('answer'))}", f"Answered: {entry.get('answered_at')}"]
    return "\n".join(lines) + "\n"


def _indented(text) -> str:
    """Continuation lines are indented, so text from a caller can never start a heading of its own
    Splits like str.splitlines: a lone carriage return, CRLF, U+2028 and the other separators break a line as well as a line feed
    """
    return f"\n{CONTINUATION_INDENT}".join(str(text or "").strip().splitlines())


# File access under the lock

def _change_decisions(run: Path, change: Callable[[list], object]) -> object:
    """Lock > read > change(decisions) > write json and md; a Refusal from change leaves both files untouched"""
    json_path = Path(run) / JSON_FILE_NAME
    with store.locked(json_path):
        saved = store.read_json(json_path, {})
        decisions = _decisions_of(saved, json_path)
        outcome = change(decisions)
        if not isinstance(outcome, Refusal):
            store.write_json(json_path, saved)
            store.write_text(Path(run) / MARKDOWN_FILE_NAME, _render_markdown(decisions))
        return outcome


def _read_decisions(run: Path) -> list:
    json_path = Path(run) / JSON_FILE_NAME
    return _decisions_of(store.read_json_locked(json_path, {}), json_path)


def _decisions_of(saved: dict, json_path: Path) -> list:
    decisions = saved.setdefault("decisions", [])
    if not isinstance(decisions, list) or not all(isinstance(entry, dict) for entry in decisions):
        raise store.StoreError(f"{json_path} does not hold a list of decision objects under 'decisions'")
    return decisions


def _next_decision_id(decisions: list) -> str:
    highest_number = 0
    for entry in decisions:
        match = DECISION_ID_PATTERN.fullmatch(str(entry.get("id", "")))
        if match:
            highest_number = max(highest_number, int(match.group(1)))
    return f"d{highest_number + 1}"
