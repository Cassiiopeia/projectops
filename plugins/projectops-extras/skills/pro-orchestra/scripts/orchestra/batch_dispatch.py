"""`dispatch t1 t2 ...`: several workers at once, and the tasks no worker ever claimed"""
from __future__ import annotations

from . import ledger, priority
from .dispatch_commands import dispatch_one
from .run_context import in_run


def cmd_dispatch(args) -> dict:
    """One task id, or several at once: each gets its own call, and the refused ones are listed with why"""
    task_ids = list(dict.fromkeys(args.task_ids or ([args.task_option] if args.task_option else [])))
    if len(task_ids) < 2:
        args.task_id = task_ids[0] if task_ids else None
        return dispatch_one(args)
    if args.session:
        return {"ok": False, "code": "bad_args", "summary": "--session takes one task at a time",
                "next": "orchestra_cli.py dispatch <task id> --session <agent id>"}
    dispatched, refused = [], []
    levels = in_run(args, lambda context: {"ranks": {task["id"]: priority.rank(task)
                                                    for task in ledger.list_tasks(context.run)}}).get("ranks") or {}
    task_ids.sort(key=lambda task_id: levels.get(task_id, priority.LEVELS.index(priority.DEFAULT_LEVEL)))
    for task_id in task_ids:
        args.task_id = task_id
        answer = dispatch_one(args)
        (dispatched if answer.get("ok") else refused).append({"task_id": task_id, **answer})
    return _batch_answer(args, dispatched, refused)


def _batch_answer(args, dispatched: list, refused: list) -> dict:
    kept = ("task_id", "agent_id", "runtime", "profile", "model", "call", "job", "next", "warnings")
    calls = [{key: row[key] for key in kept if row.get(key) is not None} for row in dispatched]
    types = sorted({row["call"]["tool"] for row in calls if row.get("call", {}).get("tool")})
    lines = [f"{len(calls)} of {len(calls) + len(refused)} tasks ready to start."]
    if types:
        lines.append(f"Call type: {', '.join(types)}. Make every call, then agent register where next says so.")
    lines += [f"{row['task_id']} not dispatched: {row.get('summary')}" for row in refused]
    stale = in_run(args, lambda context: {"rows": ledger.unstarted_tasks(context.run)}).get("rows") or []
    if stale:
        lines.append(unstarted_line(stale))
    return {"ok": not refused, "code": "ok" if not refused else "partly_dispatched", "dispatched": calls,
            "refused": [{key: row.get(key) for key in ("task_id", "code", "summary", "next")} for row in refused],
            "call_types": types, "unstarted": stale, "summary": "\n".join(lines),
            "next": "make each call of dispatched; orchestra_cli.py status later names the tasks no worker claimed"}


def unstarted_line(task_ids: list) -> str:
    return (f"Not started (dispatched over {ledger.UNSTARTED_MINUTES} min ago, never claimed): {', '.join(task_ids)}. "
            "Check the call was made, then dispatch again.")
