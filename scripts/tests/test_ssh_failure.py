"""Remote command output must not be read as a login or connection failure."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-launch" / "scripts"))

from pro_launch.commands.local import _classify_sudo_failure  # noqa: E402
from pro_launch.runtime.ssh_failure import classify_ssh_failure  # noqa: E402


class SshFailureTest(unittest.TestCase):
    def test_remote_command_output_is_not_a_login_failure(self):
        for exit_code, stderr_text in ((1, "cat: /root/x: Permission denied"),
                                       (128, "git@github.com: Permission denied (publickey)."),
                                       (28, "curl: (28) Operation timed out"),
                                       (7, "curl: (7) Connection refused")):
            self.assertEqual(classify_ssh_failure(exit_code, stderr_text)[0], "remote_exit_nonzero", stderr_text)

    def test_ssh_and_sshpass_failures(self):
        self.assertEqual(classify_ssh_failure(255, "a@h: Permission denied (publickey,password).")[0], "auth_failed")
        self.assertEqual(classify_ssh_failure(5, "Permission denied, please try again.")[0], "auth_failed")
        self.assertEqual(classify_ssh_failure(255, "ssh: connect to host h: Connection refused")[0], "connect_failed")

    def test_sudo_refusal_and_command_failure(self):
        self.assertEqual(_classify_sudo_failure(1, "sudo: 1 incorrect password attempt")[0], "sudo_failed")
        self.assertEqual(_classify_sudo_failure(1, "cat: /x: No such file")[0], "command_exit_nonzero")


if __name__ == "__main__":
    unittest.main()
