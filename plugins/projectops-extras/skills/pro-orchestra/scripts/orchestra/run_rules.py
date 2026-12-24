"""Run-wide instructions and worker-only dispatch limits."""
from __future__ import annotations

import re

from . import ledger, messages, seat, store
from .run_context import in_run, refusal_answer, run_option_parser
from .refusal import Refusal
from .text_input import add_text_source, text_or_file


def model_limit(effective, model):
    cap = effective.get("workers.max_model")
    if cap is None:
        return None
    # 공급자가 다르면 가격 순서를 추측하지 않고 명시적으로 허용한 모델만 쓴다.
    def rank(value):
        match = re.fullmatch(r"(?:claude:)?(?:claude-)?(haiku|sonnet|opus)(?:-[0-9.-]+)?", value)
        return ("haiku", "sonnet", "opus").index(match[1]) if match else None

    if isinstance(model, str) and model and isinstance(cap, str):
        if model == cap or (rank(model) is not None and rank(cap) is not None and rank(model) <= rank(cap)):
            return None
    return {"ok": False, "code": "worker_model_limit", "model": model, "max_model": cap,
            "summary": f"Cannot verify {model or 'default model'} within workers.max_model={cap}",
            "next": "choose a worker with a known model within the cap"}


def rules_of(run):
    return store.read_json_locked(run / "rules.json", {"rules": []})["rules"]


def augment(context, task, text):
    rules = rules_of(context.run)
    if rules:
        text += "\n\nRun rules:\n" + "\n".join(rules)
    if task.get("last_step"):
        text += "\n\nResume from this ledger step after checking current state: " + task["last_step"]
    return text


def cmd_rules(args):
    def execute(context):
        if args.action == "caught":
            points = [{"task_id": task["id"], **point} for task in ledger.list_tasks(context.run)
                      for point in task.get("points") or []]
            return {"ok": True, "code": "ok", "points": points, "summary": f"{len(points)} review points"}
        if args.action == "add":
            value = text_or_file(args.text, args.text_file)
            if isinstance(value, Refusal):
                return refusal_answer(context, value)
            if not value or not value.strip():
                return {"ok": False, "code": "empty_rule", "summary": "A rule cannot be blank"}
            path = context.run / "rules.json"
            with store.locked(path):
                data = store.read_json(path, {"rules": []})
                if value.strip() not in data["rules"]:
                    data["rules"].append(value.strip())
                    store.write_json(path, data)
        rules = rules_of(context.run)
        result = {"ok": True, "code": "ok", "rules": rules, "summary": f"{len(rules)} run rules"}
        if args.action != "resend" or not rules:
            return result
        calls, skipped, seen = [], [], set()
        for task in ledger.list_tasks(context.run):
            agent = task.get("agent_id")
            if not agent or agent in seen or task["status"] not in ledger.ACTIVE_STATUSES:
                continue
            role = task.get("owner_role")
            if not role or role == "lead":
                continue
            # 기존 전송 경로를 거쳐 중지 상태와 반복 전송 제한을 지킨다.
            sent = messages.prepare(context.run, "lead", role, "order", task["id"],
                                    "Apply these run rules to your current work:\n" + "\n".join(rules),
                                    context.effective.get("loop_guard.max_messages_without_status_change"))
            if isinstance(sent, Refusal) or not sent["call"]:
                skipped.append({"task_id": task["id"], "reason": sent.code if isinstance(sent, Refusal) else "held"})
            else:
                calls.append(sent["call"])
            seen.add(agent)
        result["summary"] = f"{len(calls)} calls prepared, {len(skipped)} skipped"
        return dict(result, calls=calls, skipped=skipped, next="make each returned call and check skipped tasks")

    return in_run(args, execute)


def register(commands, common):
    rules = commands.add_parser("rules", help="shared worker instructions")
    sub = rules.add_subparsers(dest="action", required=True, parser_class=type(rules))
    for name in ("add", "list", "resend", "caught"):
        parser = sub.add_parser(name, parents=[common, run_option_parser()])
        if name == "add":
            add_text_source(parser, "text", "instruction for every worker", is_required=True)
        parser.set_defaults(handler=cmd_rules, lead_only=seat.always)
