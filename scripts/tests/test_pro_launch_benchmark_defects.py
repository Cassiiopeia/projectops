"""Regressions for the defects the browser benchmark raised: version probe, close, learn.

No browser and no Playwright: each test stands in for the one thing it needs.
"""
import base64
import hashlib
import json
import socket
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

import knowledge  # noqa: E402
import stealth  # noqa: E402


# ── the user agent version ───────────────────────────────────────

def test_windows_user_agent_does_not_start_the_browser_to_read_its_version(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("the browser was started to read its version")

    monkeypatch.setattr(stealth.sys, "platform", "win32")
    monkeypatch.setattr(stealth.subprocess, "run", forbidden)
    monkeypatch.setattr(stealth, "_windows_file_version", lambda _path: "153.0.8010.12")

    assert "Chrome/153.0.8010.12 " in stealth.user_agent("chrome.exe")


@pytest.mark.skipif(sys.platform != "win32", reason="reads a Windows version resource")
def test_windows_file_version_reads_a_real_executable():
    version = stealth._windows_file_version(sys.executable)

    assert version and version.split(".")[0] == str(sys.version_info.major)


# ── closing the browser ──────────────────────────────────────────

class FakeDevTools:
    """The two things Chrome does here: answer /json/version, then accept one websocket message."""

    def __init__(self):
        self.received = []
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(2)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        connection, _ = self.listener.accept()
        connection.recv(4096)
        body = json.dumps({"webSocketDebuggerUrl": f"ws://127.0.0.1:{self.port}/devtools/browser/x"}).encode()
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(body), body))
        connection.close()
        connection, _ = self.listener.accept()
        request = connection.recv(4096).decode()
        key = next(line.split(":", 1)[1].strip() for line in request.split("\r\n")
                   if line.lower().startswith("sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        frame = connection.recv(4096)
        mask, payload = frame[2:6], frame[6:6 + (frame[1] & 0x7F)]
        self.received.append(json.loads(bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))))
        connection.sendall(b"\x81\x02{}")
        connection.close()


def test_close_request_asks_the_browser_to_close_over_cdp():
    from pro_launch.runtime.cdp_close import request_browser_close
    server = FakeDevTools()

    assert request_browser_close(f"http://127.0.0.1:{server.port}") is True
    assert server.received == [{"id": 1, "method": "Browser.close"}]


def test_close_request_gives_up_on_a_browser_that_is_not_there():
    from pro_launch.runtime.cdp_close import request_browser_close
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]

    assert request_browser_close(f"http://127.0.0.1:{port}", timeout=0.5) is False


def test_web_close_asks_the_browser_before_killing_it(monkeypatch, tmp_path):
    from pro_launch.commands.web.actions import close
    order = []
    monkeypatch.setattr(close, "request_browser_close", lambda cdp: order.append(("cdp", cdp)) or True)
    monkeypatch.setattr(close, "kill_browser", lambda pid: order.append(("kill", pid)) or False)
    monkeypatch.setattr(close, "out", lambda payload: 0)

    close._web_close({"pid": 42, "cdp": "http://127.0.0.1:1"}, tmp_path / "browser.json")

    assert order == [("cdp", "http://127.0.0.1:1"), ("kill", 42)]


# ── a lesson slightly over the cap ───────────────────────────────

FIRST_SENTENCE = "Click '+ Add media' first, then upload through 'Upload a photo'; wait until 'Uploading' is gone."
SECOND_SENTENCE = "Refs go stale after month and year picks, so inspect again or use selectors before the next step."


def test_learn_keeps_a_lesson_whose_first_sentences_fit(tmp_path):
    text = f"{FIRST_SENTENCE} {SECOND_SENTENCE} Then check the saved record once."
    assert len(text) > knowledge.MAX_HOW

    result = knowledge.learn(tmp_path / "memory.yml", "web", "award-upload", text, "ok")

    assert "error" not in result
    assert result["entry"]["how"] == f"{FIRST_SENTENCE} {SECOND_SENTENCE}"
    note = knowledge.note_path(tmp_path / "memory.yml", "award-upload").read_text(encoding="utf-8")
    assert text in note
    assert result["shortened_from"] == len(text)


def test_learn_still_rejects_one_sentence_over_the_cap(tmp_path):
    result = knowledge.learn(tmp_path / "memory.yml", "web", "long", "a " * 150, "ok")

    assert result["error"] == "too_long"


# ── reading the result of an upload or a check ───────────────────

class VanishingControl:
    """A locator whose selector stops matching once the control has been used. Its handle stays on the node."""

    def __init__(self, before, after):
        self.before, self.after = before, after
        self.is_used = False

    def _read(self):
        return self.after if self.is_used else self.before

    def evaluate(self, *_args, **_kwargs):
        if self.is_used:
            raise TimeoutError("Locator.evaluate: Timeout 30000ms exceeded.")
        return self.before

    def element_handle(self, timeout=None):
        control = self

        class Node:
            def evaluate(self, *_args):
                return control._read()

        return Node()

    def set_input_files(self, _files, timeout=None):
        self.is_used = True

    def set_checked(self, _checked, timeout=None):
        self.is_used = True


def test_upload_succeeds_when_the_page_removes_the_file_input(monkeypatch, tmp_path):
    from pro_launch.commands.web.actions import upload
    picture = tmp_path / "picture.png"
    picture.write_bytes(b"png")
    state = {"is_file_input": True, "accept": "", "multiple": False, "files": ["picture.png"]}
    control = VanishingControl(state, state)
    monkeypatch.setattr(upload, "locate_target", lambda *_a, **_k: (control, {}, None))
    args = SimpleNamespace(selector=None, ref=None, target_timeout=None)

    payload = upload._upload_into_input(SimpleNamespace(url="http://fixture/"), args, {}, [picture])

    assert payload["input_files"] == ["picture.png"]


def test_check_reads_the_new_value_from_the_node_it_pressed(monkeypatch):
    from pro_launch.commands.web.actions import check
    control = VanishingControl(False, True)
    monkeypatch.setattr(check, "locate_target", lambda *_a, **_k: (control, {"tag": "input"}, None))
    monkeypatch.setattr(check, "done_payload", lambda action, page: {"action": action})
    args = SimpleNamespace(off=False, target_timeout=None)

    payload = check.execute(None, args, {})

    assert (payload["checked_before"], payload["checked"]) == (False, True)


# ── one override for both entry points ───────────────────────────

def test_generic_launcher_honors_the_launch_scripts_override(tmp_path):
    import importlib.util
    repository = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("projectops_cli_under_test", repository / "scripts" / "projectops_cli.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    checkout = repository / "skills" / "pro-launch" / "scripts"

    found = launcher.resolve_scripts_dir("launch", cwd=tmp_path, home=tmp_path,
                                         environment={"PROJECTOPS_LAUNCH_SCRIPTS": str(checkout)})

    assert found == checkout
