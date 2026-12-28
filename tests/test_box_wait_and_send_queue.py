"""send pastes only into an input box it sees (it waits for one, then refuses; a shell is refused at once), and
two sends to one session go one after the other."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D, FAST  # noqa: E402
from shepherd import config, dispatch, registry  # noqa: E402

TMUX = shutil.which("tmux")


class BoxWait(D):
    def setUp(self):
        super().setUp()
        self.short()
        self.reg("b1")

    def short(self, **send):
        return self.cfg(send=dict(FAST["send"], **dict({"box_wait_seconds": 0.4, "box_wait_by_tool": {}}, **send)),
                        relay={"enabled": True})

    def pane(self, text, cursor=None):
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            st = json.load(f)
        st.setdefault("_pane", {})["agents:b1"] = text
        if cursor:
            st.setdefault("_cursor", {})["agents:b1"] = cursor
        with open(os.environ["FAKE_TMUX_STATE"], "w") as f:
            json.dump(st, f)

    def touched(self):
        if not os.path.exists(os.environ["FAKE_TMUX_CALLS"]):
            return []
        with open(os.environ["FAKE_TMUX_CALLS"]) as f:
            return [c[0] for c in map(json.loads, f) if c[0] in ("paste-buffer", "send-keys")]

    def refused(self):
        self.assertEqual(self.sh("send", "b1", "--text", "hello"), 2, self.out + self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "refused")
        self.assertIn("no input box seen in 0.4s, nothing pasted", d["note"])
        self.assertEqual(self.touched(), [])
        return d["note"]

    def test_empty_window(self):
        self.pane("\n\n\n")
        self.refused()

    def test_still_loading(self):
        self.pane("loading session...", [18, 0])
        self.assertIn('the cursor is on the line "loading session..."', self.refused())

    def test_box_that_comes_late_gets_the_message(self):
        os.environ["FAKE_TMUX_BOX_LATE"] = "4"
        self.short(box_wait_seconds=20)
        self.assertEqual(self.sh("send", "b1", "--text", "hello"), 0, self.out + self.err)
        self.assertEqual(self.deliveries()[-1]["result"], "verified")
        self.assertEqual(self.touched().count("paste-buffer"), 1)
        with open(os.environ["FAKE_TMUX_CALLS"]) as f:
            calls = [json.loads(l)[0] for l in f]
        self.assertGreater(calls[:calls.index("paste-buffer")].count("capture-pane"), 4)      # not before it was there

    def test_relay_too_and_the_inbox_says_so(self):
        self.pane("\n\n\n")
        log = self.reg("b2")
        self.pane("\n\n\n")
        self.sh("inbox", "--once")
        self.write(log, "RELAY -> b1\nplease run step 2\n\n")
        self.sh("inbox", "--once")
        self.assertIn("relay -> b1 not delivered (refused · no input box seen", self.inbox())
        self.assertEqual(self.touched(), [])

    def test_how_long(self):
        cfg = config.load()
        cfg["send"].update(box_wait_seconds=30, box_wait_by_tool={"hermes": 120})
        self.assertEqual([dispatch.box_wait(cfg, t) for t in ("claude", "opencode", "hermes")], [30, 30, 120])
        self.assertEqual(dispatch.box_wait(cfg, "hermes", via="relay"), cfg["relay"]["wait_seconds"])

    def test_box_reading_switched_off(self):
        self.short(input_re="")
        self.pane("\n\n\n")
        self.sh("send", "b1", "--text", "hello")
        self.assertIn("paste-buffer", self.touched())

    def test_nudge_waits_for_the_box_as_well(self):
        self.short()
        self.cfg(send=dict(FAST["send"], box_wait_seconds=0.3), resume={"verify_seconds": 0.2, "gap_seconds": 0})
        self.reboot()
        os.environ["FAKE_TMUX_BOX_LATE"] = "100000"
        self.assertEqual(self.sh("resume", "b1", "--nudge", "--nudge-wait", "0"), 3, self.out + self.err)
        self.assertIn("nudge b1 · not sent: no input box seen", self.out)
        self.assertEqual(self.touched(), [])

    def reboot(self):
        os.remove(os.environ["FAKE_TMUX_STATE"])


class Queue(D):
    def setUp(self):
        super().setUp()
        self.cfg(send=dict(FAST["send"], enter_delay=0.4, lock_wait_seconds=60))
        self.reg("q1")

    def typed(self):
        p = json.load(open(os.environ["FAKE_TMUX_STATE"]))["_transcripts"]["agents:q1"]["path"]
        with open(p, encoding="utf-8") as f:
            return [json.loads(l)["message"]["content"] for l in f]

    def test_two_at_once_both_arrive_apart(self):
        res = {}

        def one(k, wait):
            time.sleep(wait)
            res[k] = dispatch.send(config.load(), "q1", "message " + k, sender=k)
        ts = [threading.Thread(target=one, args=a) for a in (("a", 0), ("b", 0.2))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual({k: r.result for k, r in res.items()}, {"a": "verified", "b": "verified"}, res)
        self.assertEqual([t.count("message ") for t in self.typed()], [1, 1])
        self.assertEqual({r.note for r in res.values()}, {""})                 # no Enter on the other's text

    def test_names_the_other_when_proc_locks_does_not_answer(self):
        cfg = self.cfg(send=dict(FAST["send"], lock_wait_seconds=0.2))
        with dispatch.send_lock(cfg, "q1", 1), mock.patch.object(registry, "_read_text", return_value=""):
            r = dispatch.send(cfg, "q1", "hello")
        self.assertIn("still running (pid %d" % os.getpid(), r.note)

    def test_refused_when_the_other_does_not_end(self):
        cfg = self.cfg(send=dict(FAST["send"], lock_wait_seconds=0.2))
        self.reg("q2")
        with dispatch.send_lock(cfg, "q1", 1):
            r = dispatch.send(cfg, "q1", "hello")
            self.assertEqual((r.ok, r.result), (False, "refused"))
            self.assertIn("another send to it is still running (pid %d" % os.getpid(), r.note)
            self.assertEqual(self.deliveries()[-1]["result"], "refused")
            self.assertEqual(dispatch.send(cfg, "q2", "hello").result, "verified")        # only that session waits
        self.assertEqual(dispatch.send(cfg, "q1", "hello").result, "verified")


@unittest.skipUnless(TMUX and shutil.which("ps") and not os.environ.get("SHEPHERD_SKIP_TMUX"), "real tmux not available")
class Shell(D):
    def setUp(self):
        super().setUp()
        self.sock = "shepherd-shell-%d" % os.getpid()
        with open(os.path.join(self.t, "bin", "tmux"), "w") as f:
            f.write('#!/bin/sh\nexec %s -L %s "$@"\n' % (TMUX, self.sock))
        self.addCleanup(self.tm, "kill-server")
        os.environ.pop("TMUX", None)

    def tm(self, *a):
        return subprocess.run([TMUX, "-L", self.sock] + list(a), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True).stdout

    def window(self, name, command, until):
        cfg = config.load()
        self.tm("new-session", "-d", "-s", name, "-n", "w", "-c", self.t, "env", "ENV=", "PS1=> ", "sh", "-c", command)
        with registry.locked(cfg) as rows:
            rows.append(dict({k: "" for k in registry.FIELDS}, name=name, tool="claude", window=name + ":w",
                             native_id="sid", cwd=self.work, state="running"))
        for _ in range(100):
            if until in self.tm("capture-pane", "-p", "-t", name + ":w"):
                return cfg
            time.sleep(0.1)
        self.fail("the window never showed %r" % until)

    def test_a_shell_whose_prompt_looks_like_a_box(self):
        cfg = self.window("s1", 'echo "[s1 exited: 0]"; exec sh', "\n>")
        t0 = time.time()
        r = dispatch.send(cfg, "s1", "touch pasted")
        self.assertEqual(r.result, "refused", r)
        self.assertIn("a shell is in the window; nothing pasted", r.note)
        self.assertLess(time.time() - t0, 5)             # it does not wait for a box
        self.assertNotIn("touch", self.tm("capture-pane", "-p", "-t", "s1:w"))
        self.assertIn("shepherd resume s1", dispatch.send_plan(cfg, "s1", "hello")["refused"])

    def test_a_tool_under_a_shell_is_no_shell(self):
        cfg = self.window("s2", 'printf "> "; cat; exec sh', ">")
        self.assertFalse(dispatch._shell_there(cfg, "s2:w"))
        self.assertTrue(dispatch.box_seen(cfg, "s2:w", "claude"))


if __name__ == "__main__":
    unittest.main()
