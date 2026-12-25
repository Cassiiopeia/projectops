"""An idle command under a lock is noticed; a busy one is not."""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "projectops-extras" / "skills"
                       / "pro-orchestra" / "scripts"))

from orchestra import idle_command  # noqa: E402


class IdleCommandTest(unittest.TestCase):
    def test_idle_grows_only_without_processor_use(self):
        watch = idle_command.IdleWatch()
        self.assertEqual(watch.idle_seconds(10.0, now=0), 0)
        self.assertEqual(watch.idle_seconds(11.0, now=600), 600)
        self.assertEqual(watch.idle_seconds(30.0, now=660), 0)

    @unittest.skipIf(sys.platform == "win32", "no ps")
    def test_tree_time_is_readable(self):
        self.assertEqual(idle_command.cpu_seconds_of("1-02:03:04"), 93784)
        child = subprocess.Popen(["sleep", "5"])
        try:
            self.assertLess(idle_command.tree_cpu_seconds(child.pid), 1)
        finally:
            child.kill()
            child.wait()


if __name__ == "__main__":
    unittest.main()
