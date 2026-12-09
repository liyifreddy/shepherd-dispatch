"""no --cwd -> the configured project directory; a "trust this folder" box is reported at once."""
import json
import os
import time
import unittest

from test_shepherd import Base, cli


class ProjectCwd(Base):
    def cfg(self, **start):
        c = {"start": dict({"wait_seconds": 5, "poll_seconds": 0.2}, **start)}
        return c

    def started_in(self, name):
        return self.row(name)["cwd"]

    def test_no_cwd_uses_start_cwd_not_caller_dir(self):
        self.write_config(self.cfg(cwd=self.work))
        p, _ = self.prompt("c1")
        old = os.getcwd()
        os.chdir(self.t)
        self.addCleanup(os.chdir, old)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c1", "--prompt", p), 0, self.err)
        self.assertEqual(self.started_in("c1"), self.work)

    def test_role_cwd_wins_over_start_cwd(self):
        other = os.path.join(self.t, "other")
        os.makedirs(other)
        c = self.cfg(cwd=self.work)
        c["roles"] = {"lead": {"tool": "claude", "model": "opus", "cwd": other}}
        self.write_config(c)
        p, _ = self.prompt("c2")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c2", "--prompt", p), 0, self.err)
        self.assertEqual(self.started_in("c2"), other)

    def test_operator_cwd_is_the_project_dir_when_set(self):
        c = self.cfg()
        c["operator"] = {"cwd": self.work}
        self.write_config(c)
        p, _ = self.prompt("c3")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c3", "--prompt", p), 0, self.err)
        self.assertEqual(self.started_in("c3"), self.work)

    def test_explicit_cwd_still_wins(self):
        other = os.path.join(self.t, "other")
        os.makedirs(other)
        self.write_config(self.cfg(cwd=self.work))
        p, _ = self.prompt("c4")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c4", "--prompt", p, "--cwd", other), 0, self.err)
        self.assertEqual(self.started_in("c4"), other)

    def test_nothing_configured_falls_back_with_a_note(self):
        p, _ = self.prompt("c5")
        old = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, old)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c5", "--prompt", p), 0, self.err)
        self.assertEqual(self.started_in("c5"), self.work)
        self.assertIn("no project directory configured", self.err)

    def test_trust_box_reported_at_once(self):
        self.write_config(self.cfg(cwd=self.work, wait_seconds=30))
        os.environ["FAKE_MODE"] = "nofile"
        os.environ["FAKE_TMUX_PANE"] = ("Do you trust the files in this folder?\n\n %s\n\n"
                                        "> 1. Yes, proceed\n  2. No, exit\n" % self.t)
        p, _ = self.prompt("c6")
        old = os.getcwd()
        os.chdir(self.t)
        self.addCleanup(os.chdir, old)
        t0 = time.time()
        code = self.sh("start", "--role", "lead", "--name", "c6", "--prompt", p, "--cwd", self.t)
        self.assertEqual(code, 4, self.err)
        self.assertLess(time.time() - t0, 10)
        self.assertIn("asking whether to trust %s" % self.t, self.err)
        self.assertIn("--cwd %s" % self.work, self.err)
        self.assertEqual(self.row("c6")["state"], "unverified")
        # nothing typed into the window
        with open(os.environ["FAKE_TMUX_CALLS"]) as f:
            calls = [json.loads(l) for l in f if l.strip()]
        self.assertFalse([c for c in calls if "send-keys" in json.dumps(c)])

    def test_no_box_unchanged(self):
        self.write_config(self.cfg(cwd=self.work))
        os.environ["FAKE_MODE"] = "nofile"
        p, _ = self.prompt("c7")
        self.write_config(self.cfg(cwd=self.work, wait_seconds=1))
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "c7", "--prompt", p), 3)
        self.assertNotIn("trust", self.err)


if __name__ == "__main__":
    unittest.main()
