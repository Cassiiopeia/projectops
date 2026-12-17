"""`app pull` — copy files or crash reports of our own app off a physical iPhone."""
from __future__ import annotations

import os

from pro_launch.commands.app.app_control import unsupported_response
from pro_launch.registry import Action
from pro_launch.runtime.devices import pick_device


def _app_pull(args) -> int:
    # A physical iPhone is handled by the dispatcher before this; anything else lands here
    platform, dev_id, _ = pick_device(args.device)
    return unsupported_response(platform or "unknown", dev_id or args.device or os.environ.get("DEV") or "", "pull",
                                "app pull works on a physical iPhone only",
                                "Android: adb pull · simulator: xcrun simctl get_app_container")


def _configure(p) -> None:
    p.add_argument("--source", default=None, help="pull: path inside the app's data container")
    p.add_argument("--domain", choices=("app", "crashlogs"), default="app",
                   help="pull: app data (default) or this app's crash reports")


ACTION = Action(name="pull", device_use="read", run=_app_pull, configure=_configure)
