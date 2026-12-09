"""Self-tests for send / inbox / relay. Fake tmux, fake transcripts; no model is called."""
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_shepherd import Base  # noqa: E402
from shepherd import config, dispatch, registry  # noqa: E402

FAST = {"send": {"verify_seconds": 0.3, "poll_seconds": 0.05, "enter_delay": 0},
        "inbox": {"interval": 0.1}}


class D(Base):
    def setUp(self):
        super().setUp()
        self.write_config(dict(FAST))

    def cfg(self, **over):
        c = dict(FAST)
        c.update(over)
        self.write_config(c)
        return config.load()

    def reg(self, name, tool="claude", state="running", window=None, log=True):
        """Register a session with a fake window and an empty transcript."""
        cfg = config.load()
        sess, win = "agents", name
        window = window if window is not None else "%s:%s" % (sess, win)
        logp = os.path.join(self.t, "logs", name + ".md")
        os.makedirs(os.path.dirname(logp), exist_ok=True)
        if log:
            open(logp, "a").close()
        sid = "sid-" + name
        if tool == "claude":
            d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, sid + ".jsonl")
            open(path, "a").close()
        else:
            path = os.environ["SHEPHERD_OPENCODE_DB"]
            c = sqlite3.connect(path)
            c.execute("create table if not exists part (id text, message_id text, session_id text, time_created int, time_updated int, data text)")
            c.commit()
            c.close()
        st_p = os.environ["FAKE_TMUX_STATE"]
        st = json.load(open(st_p)) if os.path.exists(st_p) else {}
        if ":" in window:
            st.setdefault(sess, []).append(win)
            st.setdefault("_transcripts", {})[window] = {"kind": tool, "path": path, "sid": sid}
        json.dump(st, open(st_p, "w"))
        with registry.locked(cfg) as rows:
            rows.append({"name": name, "role": "x", "tool": tool, "model": "", "effort": "", "window": window,
                         "native_id": sid, "cwd": self.work, "prompt_path": "", "prompt_sha256": "",
                         "log_path": logp, "state": state, "started": "", "ended": "", "note": ""})
        return logp

    def deliveries(self):
        return dispatch.read_deliveries(config.load())

    def inbox(self):
        p = config.load()["inbox"]["file"]
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

    def write(self, log, text):
        with open(log, "a", encoding="utf-8") as f:
            f.write(text)


class TestSend(D):
    def test_verified_claude(self):
        self.reg("b1")
        msg = os.path.join(self.t, "m.txt")
        open(msg, "w", encoding="utf-8").write("hello there\nsecond line\n")
        self.assertEqual(self.sh("send", "b1", "--file", msg, "--from", "a1"), 0, self.err)
        self.assertIn("verified", self.out)
        d = self.deliveries()[-1]
        self.assertEqual((d["sender"], d["to"], d["result"], d["via"]), ("a1", "b1", "verified", "direct"))
        self.assertGreater(int(d["bytes"]), 20)
        tr = open(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work), "sid-b1.jsonl")).read()
        self.assertIn("a1 -> b1", tr)

    def test_verified_opencode(self):
        self.reg("o1", tool="opencode")
        self.assertEqual(self.sh("send", "o1", "--text", "hi opencode"), 0, self.err)
        self.assertEqual(self.deliveries()[-1]["result"], "verified")

    def test_second_enter(self):
        os.environ["FAKE_TMUX_SUBMIT"] = "second"
        self.reg("b2")
        self.assertEqual(self.sh("send", "b2", "--text", "x" * 30), 0, self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "verified")
        self.assertIn("second Enter", d["note"])
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(st["_enters"]["agents:b2"], 2)

    def test_not_delivered_stops_after_one_retry(self):
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.reg("b3")
        self.assertEqual(self.sh("send", "b3", "--text", "never arrives"), 3)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "not-delivered")
        self.assertIn("another channel", self.out)
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(st["_enters"]["agents:b3"], 2)   # one Enter + exactly one more

    def test_refusals(self):
        self.reg("closed1", state="closed")
        self.reg("hl", window="headless")
        self.assertEqual(self.sh("send", "nobody", "--text", "hi"), 2)
        self.assertEqual(self.sh("send", "closed1", "--text", "hi"), 2)
        self.assertEqual(self.sh("send", "hl", "--text", "hi"), 2)
        self.reg("big")
        self.cfg(send=dict(FAST["send"], spill=False))     # spill off: too long is refused
        self.assertEqual(self.sh("send", "big", "--text", "y" * 9000), 2)
        self.assertEqual([d["result"] for d in self.deliveries()], ["refused"] * 4)


class TestInbox(D):
    def test_baseline_then_new_lines(self):
        log = self.reg("w1")
        self.write(log, "[status 10:00] running · old\n")
        self.assertEqual(self.sh("inbox", "--once"), 0)
        self.assertIn("w1: [status 10:00] running · old", self.inbox())   # a new log is read from the top
        self.write(log, "plain line\nplease decide: A or B\n[status 10:05] stuck · need key\n")
        self.sh("inbox", "--once")
        ib = self.inbox()
        self.assertIn("w1: please decide: A or B", ib)
        self.assertIn("w1: [status 10:05] stuck", ib)
        self.assertNotIn("plain line", ib)
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox(), ib)            # nothing twice

    def test_new_name_is_not_missed(self):
        """No globs: any name in the registry is scanned, including a new naming scheme."""
        self.reg("w1")
        self.sh("inbox", "--once")
        log = self.reg("zz-totally-new-prefix-42")
        self.sh("inbox", "--once")
        self.write(log, "[status 11:00] done · ok\n")
        self.sh("inbox", "--once")
        self.assertIn("zz-totally-new-prefix-42: [status 11:00] done", self.inbox())

    def test_lines_written_before_first_pass_are_not_lost(self):
        """a session that writes its status before inbox first sees its log."""
        log = self.reg("w-a")
        self.write(log, "[status 18:55] stuck · please decide X\n")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox().count("w-a: [status 18:55] stuck · please decide X"), 1)
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox().count("[status 18:55]"), 1)          # read once, offset kept

    def test_log_that_appears_later_is_read_from_the_top(self):
        log = self.reg("late", log=False)
        self.sh("inbox", "--once")
        self.write(log, "please review: first line\n[status 09:00] waiting · for lead\n")
        self.sh("inbox", "--once")
        ib = self.inbox()
        self.assertIn("late: please review: first line", ib)
        self.assertIn("late: [status 09:00] waiting", ib)

    def test_reconcile_missing_log(self):
        self.reg("ghost", log=False)
        self.sh("inbox", "--once")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox().count("ghost is registered as live but its log was not found"), 1)

    def test_closed_not_scanned_and_zh_keywords(self):
        self.cfg(inbox={"keywords": ["受阻", "请转"]},
                 status={"line_re": "^【状态[^】]*?(?P<time>\\d{1,2}:\\d{2})】\\s*(?P<word>[^·]+?)\\s*·\\s*\\S"})
        a = self.reg("甲-1")
        c = self.reg("丙-1", state="closed")
        self.sh("inbox", "--once")
        self.write(a, "- 请转：给负责人\n【状态 12:00】完成 · 任务-1\n")
        self.write(c, "- 请转：不该出现\n")
        self.sh("inbox", "--once")
        ib = self.inbox()
        self.assertIn("甲-1: - 请转：给负责人", ib)
        self.assertIn("甲-1: 【状态 12:00】完成", ib)
        self.assertNotIn("不该出现", ib)

    def test_partial_line_waits(self):
        log = self.reg("w2")
        self.sh("inbox", "--once")
        self.write(log, "please review th")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox(), "")
        self.write(log, "is\n")
        self.sh("inbox", "--once")
        self.assertIn("w2: please review this", self.inbox())


class TestRelay(D):
    def setUp(self):
        super().setUp()
        self.cfg(relay={"enabled": True, "max_per_window": 2, "window_seconds": 600, "max_bytes": 200})
        self.a = self.reg("ca", tool="claude")
        self.b = self.reg("ob", tool="opencode")
        self.sh("inbox", "--once")

    def test_cross_tool_delivery_and_dedup(self):
        block = "RELAY -> ob\nplease run step 2\nthen report\n\n"
        self.write(self.a, block)
        self.sh("inbox", "--once")
        d = [x for x in self.deliveries() if x["via"] == "relay"]
        self.assertEqual(len(d), 1)
        self.assertEqual((d[0]["sender"], d[0]["to"], d[0]["result"]), ("ca", "ob", "verified"))
        c = sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"])
        texts = [json.loads(x)["text"] for (x,) in c.execute("select data from part where session_id='sid-ob'")]
        self.assertTrue(any("ca -> ob (via shepherd)" in t and "please run step 2" in t for t in texts))
        self.write(self.a, block)                     # same block again: once only
        self.sh("inbox", "--once")
        self.assertEqual(len([x for x in self.deliveries() if x["via"] == "relay"]), 1)
        self.assertNotIn("please run step 2", self.inbox())   # body lines are not inbox noise

    def test_unterminated_block_waits(self):
        self.write(self.a, "RELAY -> ob\nhalf written\n")
        self.sh("inbox", "--once")
        self.assertEqual(self.deliveries(), [])
        self.write(self.a, "END RELAY\n")
        self.sh("inbox", "--once")
        self.assertEqual(self.deliveries()[-1]["result"], "verified")

    def test_rate_limit_between_pair(self):
        for i in range(2):
            self.write(self.a, "RELAY -> ob\nmsg %d\n\n" % i)
        self.write(self.b, "RELAY -> ca\nback 1\n\n")      # other direction counts for the same pair
        self.sh("inbox", "--once")
        ok = [x for x in self.deliveries() if x["via"] == "relay" and x["result"] == "verified"]
        self.assertEqual(len(ok), 2)
        self.assertIn("held: 2 deliveries", self.inbox())

    def test_recipient_not_live_or_unknown(self):
        self.reg("gone", state="closed")
        self.write(self.a, "RELAY -> gone\nhello\n\nRELAY -> nobody\nhello\n\n")
        self.sh("inbox", "--once")
        ib = self.inbox()
        self.assertIn("relay -> gone not delivered (refused · state is closed)", ib)
        self.assertIn("relay -> nobody not delivered (refused · not in the registry)", ib)

    def test_too_big(self):
        self.write(self.a, "RELAY -> ob\n" + "z" * 300 + "\n\n")
        self.sh("inbox", "--once")
        self.assertIn("held: 300 bytes", self.inbox())
        self.assertEqual(self.deliveries(), [])

    def test_off_by_default_goes_to_inbox(self):
        self.cfg()   # relay.enabled default False
        self.write(self.a, "RELAY -> ob\nhand me over\n\n")
        self.sh("inbox", "--once")
        self.assertEqual(self.deliveries(), [])
        self.assertIn("relay off, forward by hand", self.inbox())


if __name__ == "__main__":
    import unittest
    unittest.main()
