"""`desktop focus` — bring a window to front (restore it if minimized)."""
from __future__ import annotations

from pro_launch.commands.desktop.common import pick_window, public_window
from pro_launch.commands.desktop.input_ops import ensure_front
from pro_launch.registry import Action
from pro_launch.runtime import desktop_state
from pro_launch.runtime.output import out


def execute(args) -> int:
    be = args.backend
    if not args.window and args.window_id is None:
        return out({"ok": False, "code": "target_required", "error": "Needs --window or --window-id",
                    "next": "desktop windows"})
    window, failure = pick_window(be, args.window, args.window_id)
    if failure:
        return out(failure)
    failure = ensure_front(be, window)
    if failure:
        return out(failure)
    desktop_state.touch_session()
    return out({"ok": True, "code": "ok", "window": public_window(window),
                "summary": f"{window['title'][:50]} is in front", "next": "desktop tree"})


ACTION = Action(name="focus", needs="nothing", run=execute, options=("window", "keychain"), device_use="mutate",
                help="Bring a window to the front", example="desktop focus --window \"Setup\"")
