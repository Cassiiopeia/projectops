"""`app wake` — turn on an Android screen that went to sleep (cannot unlock a password lock)."""
from __future__ import annotations

from pro_launch.commands.app.app_control import adb_command, control_result, resolve_target, run_tool, unsupported_response
from pro_launch.registry import Action
from pro_launch.runtime.foreground import is_android_screen_off


def _app_wake(args) -> int:
    platform, dev_id, _, err = resolve_target(args, is_package_required=False)
    if err is not None:
        return err
    if platform != "android":
        return unsupported_response(platform, dev_id, "wake", "app wake works on Android only",
                                    "Wake the device by hand, or open the simulator window")
    ok, detail = run_tool(adb_command(dev_id, "shell", "input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard"))
    if ok and is_android_screen_off(dev_id):
        ok, detail = False, "the screen is still off"
    return control_result("wake", platform, dev_id, ok, detail, "wake_failed", "wake the screen",
                          "app shot  # a locked screen still needs its password from the user",
                          "Press the power button on the device")


ACTION = Action(name="wake", device_use="mutate", run=_app_wake)
