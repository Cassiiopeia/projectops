"""iOS actions refuse to run when another simulator's Maestro driver holds the shared driver port."""
import argparse
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "pro-launch" / "scripts"))

import maestro_drivers  # noqa: E402
from pro_launch.commands.app import gestures  # noqa: E402

OWN_DEVICE = "FF773CF3-0B16-4030-A86A-69618CFDE6C6"
OTHER_DEVICE = "7E66DCFF-F510-476E-A69D-2DCC55C35A28"
RUNNER_COMMAND = (f"/Users/x/Library/Developer/CoreSimulator/Devices/{OTHER_DEVICE}/data/Containers/Bundle/"
                  "Application/A/maestro-driver-iosUITests-Runner.app/maestro-driver-iosUITests-Runner")


@pytest.mark.parametrize("device, holder, is_foreign", [
    (OWN_DEVICE, {"pid": 1, "udid": OTHER_DEVICE}, True),
    (OWN_DEVICE.lower(), {"pid": 1, "udid": OWN_DEVICE}, False),
    (OWN_DEVICE, None, False),                         # port free
    (OWN_DEVICE, {"pid": 1, "udid": None}, False),     # holder is not a simulator Runner
    ("booted", {"pid": 1, "udid": OTHER_DEVICE}, False),
])
def test_foreign_driver_holder(device, holder, is_foreign):
    assert (maestro_drivers.foreign_driver_holder(device, holder) is not None) is is_foreign


def test_udid_is_read_from_runner_path():
    assert maestro_drivers.udid_of(RUNNER_COMMAND) == OTHER_DEVICE


class _FakeIOSBackend:
    name = "ios"

    def available(self):
        return True


@pytest.mark.parametrize("holder_udid, should_check, expected_code", [
    (OTHER_DEVICE, True, "driver_device_mismatch"),
    (OWN_DEVICE, True, None),
    (OTHER_DEVICE, False, None),                       # session stop / status still allowed
])
def test_backend_on_refuses_foreign_driver(monkeypatch, capsys, holder_udid, should_check, expected_code):
    monkeypatch.setattr(gestures.app_input, "get_backend", lambda platform, app_id=None: _FakeIOSBackend())
    monkeypatch.setattr(maestro_drivers, "clean_auto", lambda device: [])
    monkeypatch.setattr(maestro_drivers, "driver_port_holder", lambda: {"pid": 78099, "udid": holder_udid})
    monkeypatch.setattr(gestures.device_claims, "check_device_owner", lambda device: {"session": "other"})
    backend, error = gestures.backend_on("ios", argparse.Namespace(pkg=None), OWN_DEVICE, should_check)
    if expected_code is None:
        assert backend is not None and error is None
        return
    assert backend is None and error is not None
    response = json.loads(capsys.readouterr().out)
    assert response["code"] == expected_code
    assert response["driver_device"] == OTHER_DEVICE and response["driver_device_owner"] == {"session": "other"}
