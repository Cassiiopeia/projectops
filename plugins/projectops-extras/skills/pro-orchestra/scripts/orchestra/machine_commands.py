"""Machine commands of orchestra_cli: add (a checklist that continues where it stopped), list, check, stop, remove
add answers one open step at a time: a question for the user, or calls for the lead. It registers a machine itself instead of
returning that call, because the call would put the pairing link into the chat
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional, Union

from . import clipboard, config, ledger, machine_seats, machines, project, runtimes, seat, store, strings
from .refusal import Refusal
from .run_context import REFUSAL_NEXT_STEPS, RunContext, in_run, refusal_answer, run_option_parser, text_params
from .runtimes.base import IDENTIFIER_PATTERN, Runtime

LINK_FROM_CLIPBOARD = "clipboard"
LINK_FROM_STDIN = "stdin"
LINK_SOURCES = (LINK_FROM_CLIPBOARD, LINK_FROM_STDIN)
LINK_MAX_CHARACTERS = 4000
# Open steps of add, in order
STEP_RUNTIME = "runtime"
STEP_PICK = "pick"
STEP_PAIRING_LINK = "pairing_link"
STEP_CONFIRM = "confirm"
STEP_ONLINE = "online"
STEP_DETAILS = "details"
STEP_DONE = "done"
# A machine just registered needs a moment before it shows as online
ONLINE_WAIT_SECONDS = 15
ONLINE_POLL_SECONDS = 1.5

# Open step > what the lead does with the answer ({name} is the machine's name)
NEXT_BY_STEP = {
    STEP_RUNTIME: "ask the user to install one of apps and sign in, then run orchestra_cli.py machine add {name} again",
    STEP_PICK: "ask which one it is, then orchestra_cli.py machine add {name} --ref <its ref> (none of them: --new)",
    STEP_PAIRING_LINK: "ask the question; the user copies the link on THIS computer and never pastes it into the chat, then "
                       "orchestra_cli.py machine add {name} --os <os> --link-from clipboard",
    STEP_CONFIRM: "ask the user; after a yes run the same command with --yes",
    STEP_ONLINE: "tell the user what to check, then run orchestra_cli.py machine add {name} again",
    STEP_DETAILS: "make calls.agents and calls.starts; propose the agent, model and effort that machine used last (its mode too when it is not a Claude agent) and confirm them once "
                  "with the user; the folder paths show the system; then orchestra_cli.py machine add {name} --os <os> --agent <agent> "
                  "--model <model id> [--effort <id>] [--mode <id>] --start <id from calls.starts> [--repo <path of this project there>]",
    STEP_DONE: "orchestra_cli.py add --machine {name} ... for one task there, or add --on {name},here ... for the same check on both",
}


# add

def cmd_add(args) -> dict:
    """The first open step for this machine, after doing everything that needs nobody"""
    texts = _texts(args)
    refusal = _arguments_refusal(args)
    if refusal:
        return _refusal_answer(texts, refusal)
    saved = machines.find(args.name)
    runtime = _runtime_for(args.runtime or (saved.runtime if saved else None))
    if isinstance(runtime, Refusal):
        return _refusal_answer(texts, runtime)
    if runtime is None:
        apps = [candidate.connect_steps(machines.this_os()) for candidate in runtimes.reaching_machines()]
        labels = ", ".join(f"{app['app']} ({app['install_url']})" for app in apps)
        return _step_answer(texts, args.name, STEP_RUNTIME, apps=apps, params={"apps": labels})
    known = runtime.machines()
    if isinstance(known, str):
        return _refusal_answer(texts, Refusal("machines_unreadable", {"runtime": runtime.name, "problem": known}))
    ref = args.ref or (saved.ref if saved and not args.is_new else None) or _ref_labelled(known, args)
    if ref is None or args.link_from:
        connected = _connect(args, texts, runtime, known)
        if isinstance(connected, dict):
            return connected
        ref = connected
        refreshed = runtime.machines()
        known = refreshed if isinstance(refreshed, list) else []
    answer = _saved_answer(args, texts, runtime, ref, known)
    if getattr(args, "is_link_left", False):
        answer["warnings"] = [texts.text("machine.link_left")]
    return answer


def _arguments_refusal(args) -> Optional[Refusal]:
    if not machines.is_valid_name(args.name):
        return Refusal("bad_machine_name", {"name": str(args.name)[:40]})
    for flag in ("ref", "agent", "model", "effort", "mode", "start"):
        value = getattr(args, flag)
        if value is not None and IDENTIFIER_PATTERN.fullmatch(value) is None:
            return Refusal("bad_machine_value", {"flag": f"--{flag}"})
    return None


def _runtime_for(wanted_name: Optional[str]) -> Union[Runtime, Refusal, None]:
    """The named runtime, else the one the lead runs in, else the first usable one that reaches other machines (None: none usable)"""
    usable = [runtime for runtime in runtimes.detected() if runtime.can_reach_machines]
    if wanted_name:
        runtime = runtimes.get(wanted_name)
        if runtime is None:
            return Refusal("unknown_runtime", {"runtime": wanted_name, "runtimes": runtimes.names()})
        if not runtime.can_reach_machines:
            return Refusal("runtime_cannot_reach", {"runtime": wanted_name,
                                                    "runtimes": [other.name for other in runtimes.reaching_machines()]})
        return runtime if runtime in usable else None
    caller = runtimes.caller_runtime()
    return caller if caller in usable else next(iter(usable), None)


def _ref_labelled(known: list, args) -> Optional[str]:
    """The one connected machine that carries this name as its label"""
    if args.is_new:
        return None
    refs = [row["ref"] for row in known if str(row.get("label") or "").casefold() == args.name.casefold()]
    return refs[0] if len(refs) == 1 else None


def _connect(args, texts: strings.Strings, runtime: Runtime, known: list) -> Union[str, dict]:
    """The id of a machine that was registered just now (or before), or the step that is open before that"""
    if not args.link_from:
        saved_refs = {machine.ref for machine in machines.saved().values()}
        candidates = [{"ref": row["ref"], "label": row["label"], "is_online": row["is_online"]}
                      for row in known if row["ref"] not in saved_refs]
        if candidates and not args.is_new:
            labels = ", ".join(str(row["label"] or row["ref"]) for row in candidates)
            return _step_answer(texts, args.name, STEP_PICK, candidates=candidates, params={"labels": labels})
        steps = runtime.connect_steps(args.os)
        return _step_answer(texts, args.name, STEP_PAIRING_LINK, connect=steps, params=steps)
    if not args.is_confirmed:
        return _step_answer(texts, args.name, STEP_CONFIRM)
    link = _read_link(args.link_from)
    if link is None:
        return _refusal_answer(texts, Refusal("no_clipboard", {"name": args.name, "os": args.os or "<os>"}))
    ref = runtime.link_ref(link)
    if ref is None:
        return _refusal_answer(texts, Refusal("no_pairing_link", {"source": args.link_from}))
    args.is_link_left = args.link_from == LINK_FROM_CLIPBOARD and not clipboard.clear()
    if ref == runtime.own_machine_ref():
        return _refusal_answer(texts, Refusal("own_pairing_link", {"source": args.link_from}))
    is_registered = any(row["ref"] == ref for row in known)
    problem = None if is_registered else runtime.register_machine(link, args.name)
    if problem:
        return _refusal_answer(texts, Refusal("machine_not_registered", {"runtime": runtime.name, "problem": problem}))
    _wait_until_online(runtime, ref)
    return ref


def _read_link(source: str) -> Optional[str]:
    """None when the clipboard cannot be read here; one line of standard input, so Enter ends it"""
    text = clipboard.read() if source == LINK_FROM_CLIPBOARD else sys.stdin.readline(LINK_MAX_CHARACTERS)
    return None if text is None else text.strip()


def _wait_until_online(runtime: Runtime, ref: str) -> None:
    deadline = time.monotonic() + ONLINE_WAIT_SECONDS
    while time.monotonic() < deadline:
        known = runtime.machines()
        if isinstance(known, list) and any(row["ref"] == ref and row["is_online"] for row in known):
            return
        time.sleep(ONLINE_POLL_SECONDS)


def _saved_answer(args, texts: strings.Strings, runtime: Runtime, ref: str, known: list) -> dict:
    """Keep what is known so far > the next open step (online, then the details), or done"""
    row = next((row for row in known if row["ref"] == ref), None)
    if row is None:
        return _refusal_answer(texts, Refusal("unknown_machine_ref", {"ref": ref, "name": args.name}))
    other = next((machine.name for machine in machines.saved().values() if machine.ref == ref and machine.name != args.name), None)
    if other:
        return _refusal_answer(texts, Refusal("machine_already_saved", {"ref": ref, "name": other}))
    worker = {key: getattr(args, key) for key in machines.WORKER_KEYS if getattr(args, key)}
    repos = {project.detect(Path.cwd()).key: args.repo} if args.repo else {}
    machine = machines.save(args.name, {"os": args.os, "runtime": runtime.name, "ref": ref, "worker": worker,
                                        "start": args.start, "repos": repos, "can": args.can})
    if not row["is_online"]:
        steps = runtime.connect_steps(machine.os)
        return _step_answer(texts, args.name, STEP_ONLINE, machine=machine, connect=steps, problem=row["problem"], params=steps)
    missing = [flag for flag, value in (("os", machine.os), ("agent", machine.worker.get("agent")),
                                        ("model", machine.worker.get("model")), ("start", machine.start or runtime.finds_machine_start)) if not value]
    if missing:
        return _step_answer(texts, args.name, STEP_DETAILS, machine=machine, missing=missing,
                            calls=runtime.discovery_calls(ref), params={"missing": ", ".join(missing)})
    return _step_answer(texts, args.name, STEP_DONE, machine=machine,
                        params={"agent": machine.worker["agent"], "model": machine.worker["model"]})


# list, check, stop, remove

def cmd_list(args) -> dict:
    texts = _texts(args)
    rows = [machines.live_row(machine) for machine in machines.saved().values()]
    here = {"name": machines.HERE, "os": machines.this_os(), "is_online": True, "is_ready": True}
    return {"ok": True, "code": "ok", "machines": [here, *rows],
            "summary": texts.text("machine.listed", count=len(rows)) if rows else texts.text("machine.none"),
            "next": None if rows else "orchestra_cli.py machine add <name>"}


def cmd_check(args) -> dict:
    """Is the machine connected now, and is everything known that a worker needs"""
    texts = _texts(args)
    machine = machines.find(args.name)
    if machine is None:
        return _refusal_answer(texts, machines.unknown_refusal(args.name))
    row = machines.live_row(machine)
    if not row["is_online"]:
        state = "offline"
    else:
        state = "ready" if row["is_ready"] else "unfinished"
    is_usable = state == "ready"
    return {"ok": is_usable, "code": "ok" if is_usable else f"machine_{state}", "machine": row,
            "summary": texts.text(f"machine.{state}", name=machine.name, problem=row["problem"] or "-"),
            "next": None if is_usable else f"orchestra_cli.py machine add {machine.name}"}


def cmd_remove(args) -> dict:
    """Forget the saved entry; disconnecting it in the runtime is a call the lead makes when the user wants that too"""
    texts = _texts(args)
    machine = machines.find(args.name)
    if machine is None:
        return _refusal_answer(texts, machines.unknown_refusal(args.name))
    open_task_ids = _held_task_ids_on(machine.name)
    if open_task_ids and not args.is_forced:
        return _refusal_answer(texts, Refusal("machine_in_use", {"name": machine.name, "task_ids": open_task_ids}))
    runtime = runtimes.get(machine.runtime) if machine.runtime else None
    call = runtime.forget_call(machine.ref) if runtime and runtime.can_reach_machines and machine.ref else None
    machines.remove(machine.name)
    return {"ok": True, "code": "ok", "call": call, "summary": texts.text("machine.removed", name=machine.name),
            "next": "make the call only when the user also wants to disconnect it: other work may use the connection" if call else None}


def cmd_stop(args) -> dict:
    """The call that asks the worker of a task on another machine to stop: it cleans up and answers blocked"""
    def execute(context: RunContext) -> dict:
        task = ledger.get_task(context.run, args.task_id)
        if isinstance(task, Refusal):
            return refusal_answer(context, task)
        arguments = machines.call_arguments(task)
        if arguments is None:
            return refusal_answer(context, machines.unknown_refusal(task["machine"]))
        runtime = runtimes.get(task["runtime"]) if task.get("runtime") else None
        if not arguments or runtime is None or task["status"] not in ledger.HELD_STATUSES:
            return refusal_answer(context, Refusal("no_machine_worker", {"task_id": task["id"], "status": task["status"]}))
        return {"ok": True, "code": "ok", "task_id": task["id"], "call": runtime.stop_call(task["agent_id"], **arguments),
                "summary": context.texts.text("machine.stop", task_id=task["id"], name=task["machine"]),
                "next": f"make the call; then report its reply block as usual, or orchestra_cli.py fail {task['id']} when none comes"}

    return in_run(args, execute)


def _held_task_ids_on(name: str) -> list:
    """Tasks of this project's current run that a worker on the machine still holds"""
    key = project.detect(Path.cwd()).key
    run_id = store.current_run_id(key)
    if run_id is None:
        return []
    return [task["id"] for task in ledger.list_tasks(store.run_dir(key, run_id))
            if task.get("machine") == name and task["status"] in ledger.HELD_STATUSES]


# Answers

def _texts(args) -> strings.Strings:
    return strings.Strings(strings.language(args.lang))


def _refusal_answer(texts: strings.Strings, refusal: Refusal) -> dict:
    return {"ok": False, "code": refusal.code, "details": refusal.details,
            "summary": texts.text(f"refusal.{refusal.code}", **text_params(refusal.details)),
            "next": REFUSAL_NEXT_STEPS.get(refusal.code)}


def _step_answer(texts: strings.Strings, name: str, step: str, params: Optional[dict] = None,
                 machine: Optional[machines.Machine] = None, **extra) -> dict:
    """One step: is_done false asks for something (summary is the question, calls are the lead's), done says the machine is ready"""
    is_done = step == STEP_DONE
    answer = {"ok": True, "code": "ok" if is_done else "needs_step", "step": step, "is_done": is_done,
              "summary": texts.text(f"machine.step.{step}", name=name, **text_params(params or {}))}
    if machine is not None:
        answer["machine"] = machine.to_dict()
    answer.update(extra)
    answer["next"] = NEXT_BY_STEP[step].format(name=name)
    return answer


def cmd_seat_take(args) -> dict:
    """Run on the computer that serves the model, for a worker another computer is about to send"""
    return machine_seats.take(config.Effective(config.user_settings(), {}), args.model, args.holder)


def cmd_seat_give(args) -> dict:
    return machine_seats.give(args.holder)


# Parser

def register(commands_parser, common: argparse.ArgumentParser) -> None:
    """Add machine add|list|check|stop|remove to the CLI parser (common holds --lang and --brief)"""
    machine = commands_parser.add_parser("machine", help="other machines that may take work: connect, list, check, remove")
    commands = machine.add_subparsers(dest="machine_command", required=True, parser_class=type(machine))

    add = commands.add_parser("add", parents=[common], help="connect a machine: answers the next open step until it is ready")
    add.add_argument("name", help="the user's word for it, e.g. mac, win, build-box")
    add.add_argument("--os", choices=machines.OS_NAMES)
    add.add_argument("--runtime", help="runtime that reaches it (default: the one the lead runs in)")
    add.add_argument("--ref", help="the runtime's id of an already connected machine (from the pick step)")
    add.add_argument("--new", dest="is_new", action="store_true", help="none of the connected machines is meant")
    add.add_argument("--link-from", choices=LINK_SOURCES, help="read the pairing link from there; it is never printed")
    add.add_argument("--yes", dest="is_confirmed", action="store_true",
                     help="the user agreed that agents here may run commands there")
    add.add_argument("--agent", help="agent (account) name on that machine")
    add.add_argument("--model", help="model id on that machine")
    add.add_argument("--effort", help="thinking effort id")
    add.add_argument("--mode", help="session mode id (default: follows workers.permissions)")
    add.add_argument("--start", help="the runtime's id of the place a worker session opens in")
    add.add_argument("--repo", help="path of this project on that machine (information only: workers use a fresh clone)")
    add.add_argument("--can", action="append", help="something only that machine has, e.g. ios-simulator (repeat for several)")
    add.set_defaults(handler=cmd_add)

    listing = commands.add_parser("list", parents=[common], help="saved machines and whether each is connected now")
    listing.set_defaults(handler=cmd_list)

    check = commands.add_parser("check", parents=[common], help="can this machine take work now")
    check.add_argument("name")
    check.set_defaults(handler=cmd_check)

    stop = commands.add_parser("stop", parents=[common, run_option_parser()], help="ask the worker of a task on another machine to stop")
    stop.add_argument("task_id")
    stop.set_defaults(handler=cmd_stop, lead_only=seat.always)

    seats = commands.add_parser("seat", help="a seat of a capped model on this computer, asked for by a lead elsewhere")
    seat_commands = seats.add_subparsers(dest="seat_command", required=True, parser_class=type(machine))
    for name, handler, text in (("take", cmd_seat_take, "take a seat, or say the model has none free"),
                                ("give", cmd_seat_give, "give the seat back")):
        command = seat_commands.add_parser(name, parents=[common], help=text)
        command.add_argument("--holder", required=True, help="<run>:<task> of the lead that sends")
        if name == "take":
            command.add_argument("--model", required=True, help="<agent>/<model id>")
        command.set_defaults(handler=handler)

    remove = commands.add_parser("remove", parents=[common], help="forget a machine (returns the call that also disconnects it)")
    remove.add_argument("name")
    remove.add_argument("--force", dest="is_forced", action="store_true", help="also while one of its workers holds a task")
    remove.set_defaults(handler=cmd_remove)
