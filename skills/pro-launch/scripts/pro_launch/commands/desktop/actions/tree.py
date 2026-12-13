"""`desktop tree` / `desktop find` — read a window's elements with numbers (ref). Use those numbers to press."""
from __future__ import annotations

import time

import desktop_input
import node_match

from pro_launch.commands.desktop.common import (OVERLAY_QUERY, listed_nodes, pick_window, public_window,
                                                target_window, windows_to_search)
from pro_launch.registry import Action
from pro_launch.runtime import desktop_state
from pro_launch.runtime.output import out

# Cap on elements in the result — beyond it, suggest narrowing with find
MAX_LISTED = 150


def read_nodes(args, window: dict | None = None) -> tuple[dict | None, list[dict] | None, dict | None, float]:
    """(window, nodes to show, failure result, seconds read). Reads the given window if window is set."""
    be = args.backend
    if window is None:
        window, failure = pick_window(be, args.window, args.window_id)
        if failure:
            return None, None, failure, 0.0
    else:
        target_window(window)
    started = time.monotonic()
    nodes = be.nodes(window, max(1, args.max_nodes), max(1, args.depth))
    elapsed = round(time.monotonic() - started, 3)
    if nodes is None:
        return window, None, {"ok": False, "code": "tree_unavailable", "window": public_window(window),
                              "error": "Could not read this window's structure",
                              "next": "desktop shot --window <same>  # then click --at with a 0-1 ratio"}, elapsed
    return window, listed_nodes(nodes), None, elapsed


def remember(window: dict, nodes: list[dict]) -> list[dict]:
    """Number the nodes, write them to the state file, and return the result shape.

    Numbers continue after the previous result's last ref, so a ref kept from an earlier find is ref_stale, not another element."""
    previous_refs = [node.get("ref") or 0 for node in (desktop_state.load_snapshot().get("nodes") or [])]
    numbered = desktop_input.assign_refs(nodes, first_ref=max(previous_refs, default=0) + 1)
    desktop_state.save_snapshot(public_window(window), numbered)
    return [desktop_input.public_node(n) for n in numbered]


def tree(args) -> int:
    window, nodes, failure, elapsed = read_nodes(args)
    if failure:
        return out(failure)
    elements = remember(window, nodes)
    cut = len(elements) > MAX_LISTED
    return out({"ok": True, "code": "ok", "platform": args.backend.name, "window": public_window(window),
                "count": len(elements), "elements": elements[:MAX_LISTED], "truncated": cut,
                "elapsed_seconds": elapsed,
                "summary": f"{len(elements)} elements in {window['title'][:50]}" + (" (cut — use find)" if cut else ""),
                "next": "desktop click --ref <n>" if not cut else "desktop find --text \"<text>\""})


def _filter(nodes: list[dict], args, field: str | None, value: str | None) -> list[dict]:
    if args.role:
        nodes = [n for n in nodes if n["role"] == args.role.lower()]
    return node_match.find_nodes(nodes, field, value)[0] if field else nodes


def _search(args, field, value):
    """(window, nodes, matches, failure, seconds). overlay means the first window with a match — so banners are found even with a dialog open."""
    if args.window != OVERLAY_QUERY or args.window_id is not None:
        window, nodes, failure, elapsed = read_nodes(args)
        return window, nodes, (_filter(nodes, args, field, value) if nodes is not None else []), failure, elapsed
    windows, failure = windows_to_search(args.backend, args.window, args.window_id)
    if failure:
        return None, None, [], failure, 0.0
    first = None
    for window in windows:
        current = read_nodes(args, window)
        if current[2] is None:
            hits = _filter(current[1], args, field, value)
            if hits:
                return current[0], current[1], hits, None, current[3]
        first = first or current
    window, nodes, failure, elapsed = first
    return window, nodes, [], failure, elapsed


def find(args) -> int:
    field, value = next(((f, getattr(args, f"sel_{f}")) for f in ("text", "id", "desc")
                         if getattr(args, f"sel_{f}", None)), (None, None))
    if not field and not args.role:
        return out({"ok": False, "code": "target_required", "error": "Needs one of --text · --id · --desc · --role",
                    "next": "desktop tree  # see every element"})
    window, nodes, found, failure, elapsed = _search(args, field, value)
    if failure:
        return out(failure)
    if not found:
        return out({"ok": False, "code": "not_found", "window": public_window(window),
                    "candidates": node_match.candidate_values(nodes, field or "text"),
                    "error": f"No element matches {field}={value!r}" if field else f"No {args.role} elements",
                    "next": "desktop find --text \"<one of candidates>\""})
    elements = remember(window, found)
    return out({"ok": True, "code": "ok", "platform": args.backend.name, "window": public_window(window),
                "count": len(elements), "items": elements[:MAX_LISTED], "elapsed_seconds": elapsed,
                "summary": f"{len(elements)} candidates", "next": "desktop click --ref <n>  # pick by number"})


ACTION = Action(name="tree", needs="nothing", run=tree, options=("window", "limits"), device_use="read",
                help="Read a window's elements with ref numbers", example="desktop tree --window \"Setup\"")
