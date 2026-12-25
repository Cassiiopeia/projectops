"""ssh failure classification: tells connection·auth failures apart from a connected remote command that exited non-zero (#946)."""
from __future__ import annotations

SSH_CONNECTION_ERROR_EXIT = 255  # ssh's own errors (connection failure, auth failure, etc.)

# sshpass own exit codes (a remote command can return the same numbers, so each rule also needs its stderr text)
SSHPASS_WRONG_PASSWORD_EXIT = 5
SSHPASS_UNKNOWN_HOST_KEY_EXIT = 6
SSHPASS_CHANGED_HOST_KEY_EXIT = 7

# (text found in stderr, exit codes it counts on, code, next action) — first match from the top wins.
# A remote command prints the same words (grep on a root-only file, curl timing out), so text alone never decides.
_SSH_STDERR_RULES = (
    ("REMOTE HOST IDENTIFICATION HAS CHANGED",
     (SSH_CONNECTION_ERROR_EXIT, SSHPASS_UNKNOWN_HOST_KEY_EXIT, SSHPASS_CHANGED_HOST_KEY_EXIT),
     "host_key_changed", "The server may have changed. Tell the user; do not delete known_hosts on your own"),
    ("Permission denied", (SSH_CONNECTION_ERROR_EXIT, SSHPASS_WRONG_PASSWORD_EXIT), "auth_failed",
     "Do not retry guessing the account, password or key — ask the user whether they changed"),
    ("Host key verification failed", (SSH_CONNECTION_ERROR_EXIT, SSHPASS_UNKNOWN_HOST_KEY_EXIT), "host_key_unknown",
     "Unknown server. Have the user confirm the fingerprint"),
    ("Connection refused", (SSH_CONNECTION_ERROR_EXIT,), "connect_failed", "Check the port, firewall and sshd status"),
    ("timed out", (SSH_CONNECTION_ERROR_EXIT,), "connect_failed", "Check the host address, port and network (VPN)"),
    ("Could not resolve hostname", (SSH_CONNECTION_ERROR_EXIT,), "connect_failed", "Check the host name spelling"),
    ("No route to host", (SSH_CONNECTION_ERROR_EXIT,), "connect_failed", "Check the host address and network"),
)


def classify_ssh_failure(returncode: int, stderr_text: str) -> tuple[str, str]:
    """(code, next). Connection·auth failure only on an exit code of ssh or sshpass itself; anything else is the remote command's result."""
    for needle, exit_codes, code, advice in _SSH_STDERR_RULES:
        if returncode in exit_codes and needle in stderr_text:
            return code, advice
    if returncode == SSH_CONNECTION_ERROR_EXIT:
        return "connect_failed", "Read stderr and fix the connection details (cred show --name)"
    return "remote_exit_nonzero", ("Connected; the remote command exited with code %d. "
                                  "That can be normal (e.g. grep with no match) — judge by stdout and stderr" % returncode)
