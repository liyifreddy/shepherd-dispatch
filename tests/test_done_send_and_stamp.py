"""done sessions with a live window take sends; status / ls show it; inbox dedups by fingerprint;
stamp needs no quotes and finds its log; a lost Enter is pressed once more before verifying."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D  # noqa: E402
from shepherd import config, registry  # noqa: E402


class TestDoneSend(D):
    def row(self, n):
        return registry.find(registry.load(config.load()), n)

    def test_done_with_window_is_sent_and_reopened(self):
        self.reg("d1", state="done")
        self.assertEqual(self.sh("send", "d1", "--text", "second step please", "--from", "op"), 0, self.err)
        r = self.row("d1")
        self.assertEqual(r["state"], "running")
        self.assertIn("done -> running (op reopened)", r["note"])
        self.assertIn("done -> running", self.deliveries()[-1]["note"])

    def test_done_window_gone_is_refused_with_resume_hint(self):
        self.reg("d2", state="done")
        st_p = os.environ["FAKE_TMUX_STATE"]
        st = json.load(open(st_p)); st["agents"].remove("d2"); json.dump(st, open(st_p, "w"))
        self.assertEqual(self.sh("send", "d2", "--text", "hello there"), 2)
        self.assertIn("shepherd resume d2", self.deliveries()[-1]["note"])
        self.assertEqual(self.row("d2")["state"], "done")

    def test_dead_pane_counts_as_gone(self):
        self.reg("d3", state="done")
        st_p = os.environ["FAKE_TMUX_STATE"]
        st = json.load(open(st_p)); st["_dead"] = ["agents:d3"]; json.dump(st, open(st_p, "w"))
        self.assertEqual(self.sh("send", "d3", "--text", "hello there"), 2)

    def test_closed_still_refused(self):
        self.reg("c1", state="closed")
        self.assertEqual(self.sh("send", "c1", "--text", "hello there"), 2)
        self.assertIn("state is closed", self.deliveries()[-1]["note"])

    def test_reopen_only_registry(self):
        self.reg("d4", state="done")
        self.assertEqual(self.sh("reopen", "d4", "--from", "ops"), 0, self.err)
        self.assertEqual(self.row("d4")["state"], "running")
        self.assertEqual(self.deliveries(), [])
        self.assertEqual(self.sh("reopen", "d4"), 2)       # not done any more

    def test_status_and_ls_show_window_open(self):
        log = self.reg("d5")
        self.write(log, "[status 10:00] done · step 1\n")
        self.sh("status")
        self.assertIn("done · window open", self.out)
        self.assertEqual(self.row("d5")["note"], "done by the log's last line")
        self.sh("ls")
        self.assertIn("done · window open", self.out)

    def test_lost_enter_pressed_before_verify(self):
        os.environ["FAKE_TMUX_SUBMIT"] = "second"
        self.reg("e1")
        self.assertEqual(self.sh("send", "e1", "--text", "x" * 30), 0, self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "verified")
        self.assertIn("second Enter", d["note"])


class TestInboxDedup(D):
    def test_delete_a_duplicate_line(self):
        log = self.reg("w1")
        self.write(log, "[status 10:00] running · a\n[status 10:05] stuck · b\n[status 10:05] stuck · b\n"
                        "[status 10:10] waiting · c\nplease decide: x\n")
        self.sh("inbox", "--once")
        before = self.inbox()
        text = open(log, encoding="utf-8").read().replace("[status 10:05] stuck · b\n", "", 1)
        open(log, "w", encoding="utf-8").write(text)      # shorter than the offset: read again from 0
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox(), before)
        self.write(log, "[status 10:20] done · d\n")
        self.sh("inbox", "--once")
        new = self.inbox()[len(before):]
        self.assertEqual(new.count("\n"), 1, new)
        self.assertIn("done · d", new)


class TestStamp(D):
    def test_unquoted_with_dashes_and_log_from_registry(self):
        log = self.reg("s1")
        os.environ["SHEPHERD_NAME"] = "s1"
        try:
            self.assertEqual(self.sh("stamp", "done", "·", "resume", "with", "claude", "--resume", "X1"), 0, self.err)
        finally:
            del os.environ["SHEPHERD_NAME"]
        body = open(log, encoding="utf-8").read()
        self.assertIn("resume with claude --resume X1", body)
        self.assertEqual(body.count("\n"), 1)

    def test_log_option_still_works(self):
        p = os.path.join(self.t, "other.md")
        self.assertEqual(self.sh("stamp", "done", "·", "a", "b", "--log", p, "--name", "zz"), 0, self.err)
        self.assertIn("a b", open(p, encoding="utf-8").read())
