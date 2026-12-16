"""One smoke test on a real tmux (its own socket), with a fake agent that stays up.

Skipped when tmux is not installed (e.g. CI without it) or SHEPHERD_SKIP_TMUX is set.
Covers what the fake-tmux tests cannot: start -> inbox (lines written before the first pass) -> send
verified -> tmux server gone -> up (operator + resume) -> send verified again -> up again exits 0.
"""
import os
import shutil
import subprocess
import sys
import time
import unittest

from test_shepherd import Base, FAKES, cli, config, registry

TMUX = shutil.which("tmux")


@unittest.skipUnless(TMUX and not os.environ.get("SHEPHERD_SKIP_TMUX"), "real tmux not available")
class TestRealTmux(Base):
    def setUp(self):
        super().setUp()
        sock = "shepherd-test-%d" % os.getpid()
        wrap = os.path.join(self.t, "bin", "tmux")
        with open(wrap, "w") as f:
            f.write('#!/bin/sh\nexec %s -L %s "$@"\n' % (TMUX, sock))
        self.addCleanup(subprocess.call, [TMUX, "-L", sock, "kill-server"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        claude = os.path.join(self.t, "bin", "claude")
        with open(claude, "w") as f:
            f.write('#!/bin/sh\nexec %s %s "$@"\n' % (sys.executable, os.path.join(FAKES, "repl_agent.py")))
        os.environ.pop("TMUX", None)
        self.sock = sock
        self.write_config({"start": {"wait_seconds": 15, "poll_seconds": 0.3},
                           "send": {"verify_seconds": 8, "poll_seconds": 0.3, "enter_delay": 0.3},
                           "resume": {"gap_seconds": 0},
                           "operator": {"cwd": self.work, "in_tmux": True}})

    def test_start_inbox_send_reboot_up_send(self):
        p, log = self.prompt("w-a")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w-a", "--prompt", p, "--cwd", self.work), 0, self.err)
        self.sh("inbox", "--once")
        with open(config.load()["inbox"]["file"], encoding="utf-8") as f:
            ib = f.read()
        self.assertIn("w-a: [status 00:01] stuck · please decide", ib)
        self.assertEqual(self.sh("send", "w-a", "--text", "LOG please review: from the smoke test"), 0, self.err + self.out)
        self.assertIn("verified", self.out)
        subprocess.call([TMUX, "-L", self.sock, "kill-server"])      # a reboot
        time.sleep(0.5)
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("resumed w-a", self.out)
        time.sleep(1.5)
        self.assertEqual(self.sh("send", "w-a", "--text", "after resume"), 0, self.err + self.out)
        self.assertIn("verified", self.out)
        self.assertEqual(self.sh("up"), 0, self.err)                  # all up: not an error
        name = cli.operator_fields(config.load())["name"]
        rows = registry.load(config.load())
        self.assertEqual(len([r for r in rows if r["name"] == name and r["state"] not in ("closed", "failed")]), 1)

    def test_resume_answers_the_summary_box_then_send(self):
        p, log = self.prompt("w-b")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w-b", "--prompt", p, "--cwd", self.work), 0, self.err)
        subprocess.call([TMUX, "-L", self.sock, "kill-server"])      # a reboot
        time.sleep(0.5)
        pick = os.path.join(self.t, "pick.txt")
        os.environ["REPL_RESUME_BOX"] = pick
        try:
            self.assertEqual(self.sh("resume", "w-b"), 0, self.err + self.out)
        finally:
            del os.environ["REPL_RESUME_BOX"]
        self.assertIn("picked 'Resume full session as-is'", self.out)
        with open(pick) as f:
            self.assertEqual(f.read(), "2")
        time.sleep(0.5)
        self.assertEqual(self.sh("send", "w-b", "--text", "after the box"), 0, self.err + self.out)
        self.assertIn("verified", self.out)


if __name__ == "__main__":
    unittest.main()
