"""A rate limit is waited out once, shared with other processes, and told apart from a permission 403."""
import io
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import gh_client  # noqa: E402
from common.github_rest import rate_limit, transport  # noqa: E402


def refusal(status, message, headers):
    return urllib.error.HTTPError("u", status, "no", headers, io.BytesIO(f'{{"message": "{message}"}}'.encode()))


class RateLimitTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patch = mock.patch.dict(os.environ, {"PROJECTOPS_HOME": home.name})
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, *answers):
        with mock.patch.object(gh_client, "_opener") as opener, mock.patch.object(gh_client, "_sleep") as sleep:
            opener.open.side_effect = answers
            try:
                transport._open(mock.Mock(), "token").close()
                code = "ok"
            except transport.GitHubAPIError as error:
                code = error.answer_code
        return code, [c.args[0] for c in sleep.call_args_list], opener.open.call_count

    def test_retry_after_is_waited_and_sent_once_more(self):
        limited = refusal(403, "You have exceeded a secondary rate limit", {"Retry-After": "30"})
        self.assertEqual(self.call(limited, io.BytesIO()), ("ok", [30], 2))
        self.assertGreater(rate_limit.pause_seconds_left("token"), 0)

    def test_long_pause_is_answered_at_once_and_shared(self):
        limited = refusal(403, "API rate limit exceeded", {"Retry-After": "600"})
        self.assertEqual(self.call(limited), ("github_rate_limited", [], 1))
        self.assertEqual(self.call(io.BytesIO()), ("github_rate_limited", [], 0))

    def test_permission_403_is_neither_waited_nor_shared(self):
        self.assertEqual(self.call(refusal(403, "Resource not accessible", {})), ("github_api_403", [], 1))
        self.assertEqual(rate_limit.pause_seconds_left("token"), 0)


if __name__ == "__main__":
    unittest.main()
