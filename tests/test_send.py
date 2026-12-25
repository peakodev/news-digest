"""Delivery to Telegram: a repeated send goes on where the last one stopped."""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nd  # noqa: E402


class Send(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "run").mkdir()
        (root / "run" / "telegram.json").write_text(json.dumps(
            {"digest_id": "d1", "run_id": "20261201T0600Z", "messages": ["one", "two", "three"]}))
        self.arrived, self.limit, self.waited = [], 99, []
        self.args = argparse.Namespace(wait=5)
        for p in (mock.patch.multiple(nd, DATA=root / "data", RUN=root / "run", tg_send_all=self.telegram,
                                      wait_for_site=self.site),
                  mock.patch.dict(os.environ, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="c")):
            p.start()
            self.addCleanup(p.stop)

    def telegram(self, token, chat, messages, silent=False):
        sent = messages[:self.limit]
        self.arrived += sent
        self.silent = silent
        return [str(i) for i in range(len(sent))], None if len(sent) == len(messages) else "reset"

    def site(self, digest_id, seconds):
        self.waited.append((digest_id, seconds, list(self.arrived)))
        return False

    def test_send_waits_for_the_site_once_and_sends_even_if_it_is_late(self):
        self.limit = 1
        nd.cmd_send(self.args)
        self.limit = 99
        self.assertEqual(nd.cmd_send(self.args), 0)
        self.assertEqual(self.waited, [("d1", 5, [])])

    def test_send_resumes_after_a_break(self):
        self.limit = 2
        self.assertEqual(nd.cmd_send(self.args), 1)
        self.limit = 99
        self.assertEqual(nd.cmd_send(self.args), 0)
        self.assertEqual(self.arrived, ["one", "two", "three"])
        self.assertTrue(self.silent)

    def test_complete_issue_is_not_sent_again(self):
        self.assertEqual(nd.cmd_send(self.args), 0)
        self.assertEqual(nd.cmd_send(self.args), 0)
        self.assertEqual(self.arrived, ["one", "two", "three"])

    def test_missing_token_does_not_block_a_later_send(self):
        with mock.patch.dict(os.environ, TELEGRAM_BOT_TOKEN=""):
            self.assertEqual(nd.cmd_send(self.args), 3)
        self.assertEqual(nd.cmd_send(self.args), 0)
        self.assertEqual(self.arrived, ["one", "two", "three"])


if __name__ == "__main__":
    unittest.main()
