"""Physical iPhone backend (devicectl): borrow and return only. Never chosen unless named with --device."""
from __future__ import annotations

from pro_launch.runtime.device_backends.base import FORM_PHONE, Capabilities, DeviceFacts, RawCommandPattern
from pro_launch.runtime.iphone import devicectl, guards

_NOT_SUPPORTED = "physical iPhones are only borrowed and returned"


class PhysicalIosBackend:
    name = guards.BACKEND_NAME
    platform = "ios"
    capabilities = Capabilities(is_physical=True, is_explicit_only=True)

    def list_devices(self) -> list[DeviceFacts]:
        return [DeviceFacts(key=phone["udid"], platform=self.platform, backend=self.name, name=phone["name"],
                            form=FORM_PHONE, os_version=phone["os_version"], is_booted=True, instance=phone["udid"])
                for phone in devicectl.physical_iphones()]

    def boot(self, key: str, window: str, scale: float | None) -> dict:
        return {"is_ok": False, "instance": key, "already_booted": True, "detail": _NOT_SUPPORTED}

    def shutdown(self, key: str, instance: str | None) -> dict:
        return {"is_ok": False, "detail": _NOT_SUPPORTED}

    def key_of_instance(self, instance: str) -> str | None:
        return instance if devicectl.is_iphone(instance) else None

    def create(self, name: str, form: str, os_minimum: str | None) -> dict:
        return {"is_ok": False, "key": None, "detail": _NOT_SUPPORTED}

    def clone(self, key: str, name: str) -> dict:
        return {"is_ok": False, "key": None, "detail": _NOT_SUPPORTED}

    def erase(self, key: str) -> dict:
        return {"is_ok": False, "detail": _NOT_SUPPORTED}

    def delete(self, key: str) -> dict:
        return {"is_ok": False, "detail": _NOT_SUPPORTED}

    def raw_command_patterns(self) -> tuple[RawCommandPattern, ...]:
        return ()

    def disk_bytes(self, key: str) -> int:
        return 0
