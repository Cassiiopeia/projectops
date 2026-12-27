"""`app tap` — tap a screen element."""
from __future__ import annotations


import app_input
import node_match

from pro_launch.commands.app.gestures import (backend_for, before_shot, gesture_result, not_found_response,
                                              device_failure_response)
from pro_launch.registry import Action
from pro_launch.runtime import front_guard
from pro_launch.runtime.output import out

# Longest part of the matched element's label echoed back in a refusal
ECHOED_LABEL_MAX_CHARS = 80


def _app_tap(args) -> int:
    """Tap a screen element. Find it by --text / --id / --desc; use --at ratios only for screens without elements (canvas, map)."""
    sel = next(((f, getattr(args, f"sel_{f}")) for f in app_input.SELECTOR_FIELDS
                if getattr(args, f"sel_{f}", None)), None)
    at = app_input.parse_ratio(getattr(args, "at", None))
    if getattr(args, "at", None) and not at:
        return out({"ok": False, "code": "bad_ratio",
                    "error": "--at is a 0–1 ratio (e.g. 0.5,0.8). Pixels are not accepted — captures are scaled down, so they miss"})
    if not sel and not at:
        return out({"ok": False, "code": "target_required",
                    "error": "Needs one of --text · --id · --desc, or an --at ratio coordinate",
                    "next": "app tree  # see tappable elements and the screen language"})
    be, dev_id, err = backend_for(args)
    if err is not None:
        return err
    if (refused := front_guard.refuse(args, be.name, dev_id)) is not None:
        return refused
    before = before_shot(args, be, dev_id)
    label = f"{sel[0]}={sel[1]!r}" if sel else f"at {args.at}"

    if not sel:
        ok, detail = be.tap_ratio(dev_id, *at)
        return gesture_result(args, be, dev_id, before, ok, detail, "tap_failed", f"Tap ({label})")

    field, value = sel
    nodes = be.nodes(dev_id) or []
    if not nodes and be.selects_itself:
        # Could not read the iOS tree: pass the value straight to the Maestro selector as before (fast path)
        ok, detail = be.tap_selector(dev_id, field, value)
        if not ok and "not found" in (detail or "").lower():
            return not_found_response(be, dev_id, field, value, None, args)
        return gesture_result(args, be, dev_id, before, ok, detail, "tap_failed", f"Tap ({label})")
    if not nodes:
        return device_failure_response(be, dev_id, args)
    # Cross-platform matcher: exact > normalized (overlapping labels, per line) > contains, text <-> desc fallback
    found, matched_by, match_kind = node_match.find_nodes(nodes, field, value)
    if not found:
        return not_found_response(be, dev_id, field, value, nodes, args)
    idx = getattr(args, "index", 0) or 0
    if idx >= len(found):
        return out({"ok": False, "code": "index_out_of_range", "device": dev_id, "matches": len(found),
                    "error": f"{len(found)} elements match {field}={value!r} (--index {idx} is out of range)",
                    "next": f"app tap --{field} {value!r} --index <0..{len(found) - 1}>"})
    target = found[idx]
    if match_kind == "partial" and not be.selects_itself and not target["clickable"]:
        covering = node_match.covering_clickable_nodes(nodes, target)
        if covering:
            return _partial_match_covered_response(dev_id, field, value, target[matched_by], covering)
    if be.selects_itself:
        # iOS: tap the stored value as is; if the selector cannot find it, use the center coordinates
        ok, detail = be.tap_selector(dev_id, "id" if matched_by == "id" else "text", target[matched_by])
        if not ok and "not found" in (detail or "").lower():
            ok, detail = be.tap_xy(dev_id, *target["center"])
    else:
        ok, detail = be.tap_xy(dev_id, *target["center"])
    return gesture_result(args, be, dev_id, before, ok, detail, "tap_failed",
                           f"Tap {target['center']} ({label})",
                           element={k: v for k, v in target.items() if v not in ("", None)},
                           matches=len(found), matched_by=matched_by, match_kind=match_kind)


def _partial_match_covered_response(dev_id: str, field: str, value: str, matched_label: str, covering: list[dict]) -> int:
    """A partial match on a non-clickable container whose center sits on another element: tapping the center would press that one."""
    covered_by = list(dict.fromkeys(node_match.normalize_label(n["text"] or n["desc"]) for n in covering))[:3]
    label = node_match.normalize_label(matched_label)[:ECHOED_LABEL_MAX_CHARS]
    return out({"ok": False, "code": "partial_match_covered", "device": dev_id, "covered_by": covered_by,
                "error": f"{field}={value!r} only partly matches the larger element {label!r}; its center is covered by "
                         f"{covered_by}, so a tap would press that instead",
                "next": "app tap with the exact label of the element you want (app tree), or --at with ratios read off app shot"})


def configure(p) -> None:
    p.add_argument("--text", dest="sel_text", default=None, help="tap: find by visible text")
    p.add_argument("--id", dest="sel_id", default=None, help="tap: resource-id(Android) · accessibilityIdentifier(iOS)")
    p.add_argument("--desc", dest="sel_desc", default=None, help="tap: find by accessibility description (content-desc)")
    p.add_argument("--index", type=int, default=0, help="tap: which match when several match (from 0)")
    p.add_argument("--at", default=None, help="tap: only when no element can be found — 0–1 ratio coordinate (e.g. 0.5,0.8)")


ACTION = Action(name="tap", device_use="mutate", run=_app_tap, configure=configure)
