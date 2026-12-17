"""Numbered points a lead sends back and the answer each one gets in the next report"""
from __future__ import annotations

import re
from typing import Optional, Union

from .refusal import Refusal

POINT_LINE = re.compile(r"^\s*(\d+)\s*[:.)]\s*(\S.*)$")
ANSWER_LINE = re.compile(r"^\s*(\d+)\s*[:.)]\s*(done|not done)\b\s*[-:]?\s*(.*)$", re.IGNORECASE)


def parse(text: str) -> Union[list, Refusal]:
    """Lines '1: what to change' with different numbers"""
    matches = [POINT_LINE.match(line) for line in text.splitlines() if line.strip()]
    if not matches or not all(matches) or len({match.group(1) for match in matches}) != len(matches):
        return Refusal("bad_points")
    return [{"n": int(match.group(1)), "text": match.group(2).strip()} for match in matches]


def add(task: dict, parsed: list) -> None:
    """A new round replaces what was still waiting for an answer"""
    earlier = [{**point, "pending": False} for point in task.get("points") or []]
    task["rounds"] = task.get("rounds", 0) + 1
    task["points"] = earlier + [{**point, "round": task["rounds"], "answer": None, "pending": True} for point in parsed]


def answer(task: dict, text: Optional[str]) -> Optional[Refusal]:
    """Every waiting point needs '<n>: done' or '<n>: not done - why'; None when nothing waits or all are answered"""
    waiting = [point for point in task.get("points") or [] if point.get("pending")]
    if not waiting:
        return None
    answers = {}
    for line in (text or "").splitlines():
        match = ANSWER_LINE.match(line)
        if match and (match.group(2).lower() == "done" or match.group(3).strip()):
            answers[int(match.group(1))] = " - ".join(part for part in (match.group(2).lower(), match.group(3).strip()) if part)
    missing = [point["n"] for point in waiting if point["n"] not in answers]
    if missing:
        return Refusal("answers_required", {"task_id": task["id"], "unanswered": missing})
    for point in waiting:
        point.update({"answer": answers[point["n"]], "pending": False})
    return None


def open_points(task: dict) -> list:
    """What the lead has not accepted: the newest round and every point not done"""
    every = task.get("points") or []
    newest = every[-1]["round"] if every else None
    return [point for point in every
            if point.get("round") == newest or not str(point.get("answer") or "").startswith("done")]
