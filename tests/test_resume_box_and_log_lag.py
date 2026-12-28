"""Claude Code's "resume from summary" choice box on resume (answered, or reported, never called resumed);
`op` saying whom it waits for while a predecessor hands over; a session that replied after its log
(ls / status / inbox unread hint, close refuses without --force). Fakes only."""
import datetime
import json
import os
import re
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_resume_batch import BaseResume  # noqa: E402
from test_shepherd import Base  # noqa: E402
from shepherd import adapters, cli, config, dispatch, registry  # noqa: E402

REAL_BOX = """✻ Crunched for 5m 44s · done Tuesday 11:01 PM

────────────────────────────────────────────────────────────────────────────────
  This session is 10h 20m old and 350k tokens.

  Resuming the full session uses a lot of your usage limits. Resuming from a
  summary uses less.

  ❯ 1. Resume from summary (instant, recommended)
    2. Resume full session as-is
    3. Don't ask again

  enter to confirm · esc to cancel"""


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace("+00:00", "Z")


class ResumeBox(BaseResume):
    def tearDown(self):
        os.environ.pop("FAKE_TMUX_RESUME_BOX", None)

    def st(self):
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            return json.load(f)

    def window(self, n):
        sess, win = cli.tmux_names(config.load(), n)
        return "%s:%s" % (sess, win)

    def test_real_screen_is_recognised_and_input_line_is_not_a_box(self):
        cfg = config.load()
        box = dispatch.resume_choice(cfg, screen=REAL_BOX)
        self.assertEqual([n for n, _ in box["options"]], [1, 2, 3])
        self.assertEqual(box["cursor"], 0)
        moved = REAL_BOX.replace("  ❯ 1.", "    1.").replace("    2. Resume full", "  ❯ 2. Resume full")
        self.assertEqual(dispatch.resume_choice(cfg, screen=moved)["cursor"], 1)
        # answered: the input box is drawn below it
        self.assertIsNone(dispatch.resume_choice(cfg, screen=REAL_BOX + "\n\n> "))
        self.assertIsNone(dispatch.resume_choice(cfg, screen="some output\n> "))
        # the old reading: the box's marked line looks like a non-empty input box (why send refused)
        self.assertTrue(dispatch.re.match(cfg["send"]["input_re"], "  ❯ 1. Resume from summary (instant, recommended)"))

    def test_full_session_is_picked_then_resumed(self):
        self.reg("big1")
        self.reboot()
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        self.assertEqual(self.sh("resume", "big1"), 0, self.out + self.err)
        w = self.window("big1")
        self.assertEqual(self.st()["_boxpick"][w], 2)
        self.assertEqual(self.st()["_boxkeys"][w], ["Down", "Enter"])
        self.assertIn("resumed big1", self.out)
        self.assertIn("picked 'Resume full session as-is'", self.out)
        self.assertEqual(self.row("big1")["window"], w)

    def test_summary_when_configured(self):
        self.reg("big2")
        self.reboot()
        self.cfg(resume={"summary_box": {"choose": "summary"}})
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        self.assertEqual(self.sh("resume", "big2"), 0, self.out + self.err)
        self.assertEqual(self.st()["_boxpick"][self.window("big2")], 1)
        self.assertEqual(self.st()["_boxkeys"][self.window("big2")], ["Enter"])

    def test_ask_leaves_the_box_and_says_so(self):
        self.reg("big3")
        self.reboot()
        self.cfg(resume={"summary_box": {"choose": "ask"}})
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        self.assertEqual(self.sh("resume", "big3"), 3)
        self.assertNotIn("resumed big3", self.out)
        self.assertIn("big3 not resumed: stopped at the 'resume from summary' choice box", self.err)
        self.assertNotIn("_boxkeys", self.st())
        r = self.row("big3")
        self.assertEqual(r["window"], self.window("big3"))
        self.assertIn("resume stopped at the choice box", r["note"])

    def test_box_that_takes_no_keys_is_reported_not_resumed(self):
        self.reg("big4")
        self.reboot()
        self.cfg(resume={"verify_seconds": 4})
        os.environ["FAKE_TMUX_RESUME_BOX"] = "stuck"
        self.assertEqual(self.sh("resume", "big4"), 3)
        self.assertIn("box is still there", self.err)
        self.assertNotIn("resumed big4", self.out)
        self.assertEqual(self.st()["_boxkeys"][self.window("big4")], ["Down", "Enter", "Down", "Enter"])

    def test_box_drawn_late_is_still_answered(self):
        self.reg("big5")
        self.reboot()
        os.environ["FAKE_TMUX_RESUME_BOX"] = "late"
        self.assertEqual(self.sh("resume", "big5"), 0, self.out + self.err)
        self.assertEqual(self.st()["_boxpick"][self.window("big5")], 2)

    def test_resume_send_goes_out_after_the_box(self):
        self.reg("big6")
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        code = self._resume_send_one("big6")
        self.assertEqual(code, 0, self.out + self.err)
        self.assertIn("send big6 · verified", self.out)
        self.assertEqual(self.st()["_boxpick"][self.window("big6")], 2)

    def test_resume_send_with_box_left_sends_nothing(self):
        self.reg("big7")
        self.cfg(resume={"summary_box": {"choose": "ask"}})
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        self.assertEqual(self._resume_send_one("big7"), 3)
        self.assertIn("nothing sent", self.err)
        self.assertEqual(self.deliveries(), [])

    def test_send_into_a_window_at_the_box_says_why(self):
        self.reg("big8")
        os.environ["FAKE_TMUX_RESUME_BOX"] = "1"
        self.assertNotEqual(self.sh("send", "big8", "--text", "hello"), 0)
        self.assertIn("resume from summary", self.out + self.err)
        self.assertNotIn("input box not empty", self.out + self.err)

    def _resume_send_one(self, n):
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            st0 = json.load(f)
        self.reboot()
        with open(os.environ["FAKE_TMUX_STATE"], "w") as f:
            json.dump({"_transcripts": {self.window(n): st0["_transcripts"]["agents:" + n]}}, f)
        msg = os.path.join(self.t, "msg.md")
        with open(msg, "w", encoding="utf-8") as f:
            f.write("one line after the resume\n")
        return self.sh("resume", n, "--send", msg)


class LogLag(BaseResume):
    """A session that answered someone after it last wrote its log."""
    def transcript(self, name, entries):
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        with open(os.path.join(d, "sid-%s.jsonl" % name), "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")

    def talk(self, name, asked, answered, log_at):
        log = self.reg(name)
        self.transcript(name, [
            {"type": "user", "timestamp": iso(asked - 600), "message": {"role": "user", "content": "the card"}},
            {"type": "assistant", "timestamp": iso(asked - 500), "message": {"role": "assistant", "content": [
                {"type": "text", "text": "done, see the log"}]}},
            {"type": "user", "timestamp": iso(asked), "message": {"role": "user", "content": "and one more thing?"}},
            {"type": "assistant", "timestamp": iso(asked + 5), "message": {"role": "assistant", "content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}},
            {"type": "user", "timestamp": iso(asked + 6), "message": {"role": "user", "content": [
                {"type": "tool_result", "content": "x"}]}},
            {"type": "user", "timestamp": iso(answered - 1), "message": {"role": "user", "content":
                "<task-notification>background job ended</task-notification>"}},
            {"type": "assistant", "timestamp": iso(answered), "message": {"role": "assistant", "content": [
                {"type": "text", "text": "we change the plan: two seats, not eight"}]}},
        ])
        os.utime(log, (log_at, log_at))
        return log

    def test_claude_last_turn(self):
        now = time.time()
        self.talk("t1", now - 1200, now - 900, now - 1500)
        turn = adapters.get(config.load(), "claude").last_turn(self.work, "sid-t1")
        self.assertAlmostEqual(turn["human"], now - 1200, delta=1)
        self.assertAlmostEqual(turn["reply"], now - 900, delta=1)
        self.assertIn("two seats", turn["what"])

    def test_late_reply_shows_in_ls_status_unread_and_blocks_close(self):
        now = time.time()
        self.talk("t2", now - 1200, now - 900, now - 1500)
        self.cfg(**{"operator": {"role": "operator"}})
        self.assertEqual(self.sh("status"), 0)
        self.assertRegex(self.out, r"t2 .*· t2 replied (\d\d-\d\d )?\d\d:\d\d, log last written (\d\d-\d\d )?\d\d:\d\d")   # the day only when not today
        self.assertEqual(self.sh("inbox", "unread"), 0)
        self.assertIn("REPLIED AFTER ITS LOG: t2 replied", self.out)
        self.assertEqual(self.sh("close", "t2"), 3)
        self.assertIn("not closed", self.err)
        self.assertEqual(self.row("t2")["state"], "running")
        self.assertEqual(self.sh("close", "t2", "--force"), 0, self.err)
        self.assertEqual(self.row("t2")["state"], "closed")

    def test_ls_banner(self):
        now = time.time()
        self.talk("t3", now - 1200, now - 900, now - 1500)
        # ls prints the banner only with a config file in place (it is): see _run
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("REPLIED AFTER ITS LOG: t3 replied", self.out)

    def test_written_after_the_reply_or_within_the_grace_is_quiet(self):
        now = time.time()
        self.talk("t4", now - 1200, now - 900, now - 800)        # log written after the reply
        self.talk("t5", now - 1200, now - 900, now - 1000)       # reply 100 s after the log: within 5 min
        self.assertEqual(self.sh("status"), 0)
        self.assertNotIn("replied", self.out)
        self.assertEqual(self.sh("close", "t4"), 0, self.err)

    def test_off_with_zero(self):
        now = time.time()
        self.talk("t6", now - 1200, now - 900, now - 1500)
        self.cfg(inbox={"reply_after_log_minutes": 0})
        self.assertEqual(self.sh("close", "t6"), 0, self.err)

    def test_unknown_is_said_and_does_not_block(self):
        self.reg("t7")
        os.remove(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"],
                               re.sub(r"[^A-Za-z0-9]", "-", self.work), "sid-t7.jsonl"))
        self.assertEqual(self.sh("status"), 0)
        self.assertIn("t7: reply time unknown (claude transcript not readable)", self.out)
        self.assertEqual(self.sh("close", "t7"), 0, self.err)
        self.assertIn("reply time unknown", self.out)

    def test_stamped_into_another_log_is_compared_with_that_one(self):
        now = time.time()
        log = self.talk("t8", now - 1200, now - 900, now - 1500)
        other = os.path.join(self.t, "t8-batch.md")
        open(other, "w").write("x\n")
        os.utime(other, (now - 800, now - 800))
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        with open(os.path.join(d, "sid-t8.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": iso(now - 850), "message": {
                "role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "input": {
                    "command": "shepherd stamp 已交 · x --log '%s'" % other}}]}}) + "\n")
        turn = adapters.get(config.load(), "claude").last_turn(self.work, "sid-t8")
        self.assertEqual(turn["log_seen"], other)
        res = dispatch.reply_after_log(config.load(), self.row("t8"))
        self.assertEqual(res["state"], "ok")
        self.assertEqual(res["other_log"], other)
        self.assertEqual(self.sh("status"), 0)
        self.assertNotIn("REPLIED AFTER", self.out)
        self.assertIn("t8 last stamped log %s, not the registered %s" % (other, log), self.out)
        self.assertIn("shepherd relog t8 %s" % other, self.out)
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("· t8 last stamped log %s, not the registered %s" % (other, log), self.out)
        self.assertEqual(self.sh("close", "t8"), 0, self.err)

    def test_relog(self):
        self.reg("t9")
        other = os.path.join(self.t, "t9-new.md")
        self.assertEqual(self.sh("relog", "t9", other), 2)
        open(other, "w").write("x\n")
        self.assertEqual(self.sh("relog", "t9", other), 0, self.err)
        self.assertEqual(self.row("t9")["log_path"], other)
        self.assertEqual(self.sh("relog", "nobody", other), 2)

    def test_stamped_log_gone_and_registered_gone_is_unknown(self):
        now = time.time()
        log = self.talk("t10", now - 1200, now - 900, now - 1500)
        os.remove(log)
        res = dispatch.reply_after_log(config.load(), self.row("t10"))
        self.assertEqual(res["state"], "unknown")
        self.assertEqual(res["why"], "log not readable")

    def test_opencode_v2_last_turn(self):
        db = os.environ["SHEPHERD_OPENCODE_DB"]
        c = sqlite3.connect(db)
        c.execute("create table session_message (id text, session_id text, type text, seq int, "
                  "time_created int, time_updated int, data text)")
        t = int(time.time() * 1000)
        c.executemany("insert into session_message values (?,?,?,?,?,?,?)", [
            ("m1", "ses_a", "user", 1, t - 60000, t - 60000, json.dumps({"text": "hi"})),
            ("m2", "ses_a", "assistant", 2, t - 59000, t - 30000, json.dumps({"text": "answer"})),
        ])
        c.commit()
        c.close()
        turn = adapters.get(config.load(), "opencode").last_turn(self.work, "ses_a")
        self.assertAlmostEqual(turn["human"], (t - 60000) / 1000.0, delta=0.01)
        self.assertAlmostEqual(turn["reply"], (t - 30000) / 1000.0, delta=0.01)
        self.assertIsNone(adapters.get(config.load(), "opencode").last_turn(self.work, "ses_none"))

    def test_codex_rollout_last_turn(self):
        home = os.path.join(self.t, "codex")
        os.environ["CODEX_HOME"] = home
        d = os.path.join(home, "sessions", "2026", "12", "16")
        os.makedirs(d)
        now = time.time()
        with open(os.path.join(d, "rollout-2026-12-16T10-00-00-th123.jsonl"), "w") as f:
            for typ, role, text, t in (("response_item", "user", "<environment_context>x</environment_context>", now - 100),
                                       ("response_item", "user", "please check", now - 90),
                                       ("response_item", "assistant", "checked", now - 80)):
                f.write(json.dumps({"timestamp": iso(t), "type": typ, "payload": {
                    "type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}) + "\n")
        turn = adapters.get(config.load(), "codex").last_turn(self.work, "th123")
        self.assertAlmostEqual(turn["human"], now - 90, delta=1)
        self.assertAlmostEqual(turn["reply"], now - 80, delta=1)
        self.assertIsNone(adapters.get(config.load(), "codex").last_turn(self.work, "nope"))


class HandoverProgress(Base):
    """The set-up of test_up.TestHandover (not inherited: its tests would run twice)."""
    def setUp(self):
        super().setUp()
        self.hdir = os.path.join(self.t, "handover")
        self.tpl = os.path.join(self.t, "launch.tpl.md")
        with open(self.tpl, "w", encoding="utf-8") as f:
            f.write("You are {name}, new. Taking over from {prev} (id {prev_id}).\nRead {handover}.\nLog: {log}\n")
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "name": "op-{mmdd}-{seq:03d}", "handover_dir": self.hdir,
                                        "prompt_template": self.tpl, "handover_timeout": 3, "handover_poll": 0.2}})
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"

    def ops(self):
        return [r for r in self.rows() if r["role"] == "operator"]

    def first_op(self, sid="sid-old-1"):
        self.sh("op")
        r = self.ops()[0]
        registry.update(config.load(), r["name"], native_id=sid, started="2000-01-01T09:00:00")
        os.environ["FAKE_LOG"] = r["log_path"]
        return r["name"], r["log_path"]

    def test_op_says_whom_it_waits_for_and_what_next(self):
        name, _ = self.first_op()
        cfg = config.load()
        cfg_raw = json.load(open(os.environ["SHEPHERD_CONFIG"]))
        cfg_raw["operator"]["handover_progress_seconds"] = 1
        json.dump(cfg_raw, open(os.environ["SHEPHERD_CONFIG"], "w"))
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "sid-old-1.jsonl"), "a") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": iso(time.time()), "message": {
                "role": "assistant", "content": [{"type": "tool_use", "name": "Bash",
                                                  "input": {"command": "dingo-pack watch guard"}}]}}) + "\n")
        os.environ["FAKE_MODE"] = "hang"
        self.assertEqual(self.sh("op"), 1)
        self.assertRegex(self.out, r"waiting for %s to hand over · 0 of 0 min · its last step \(\d\d:\d\d, 0m0\ds ago\): "
                                   r"tool Bash dingo-pack watch guard" % re.escape(name))
        self.assertIn("did not hand over (timeout", self.err)
        self.assertIn("Its last step", self.err)
        self.assertIn("tool Bash dingo-pack watch guard", self.err)
        self.assertIn("--resume sid-old-1", self.err)
        self.assertIn("shepherd op", self.err)
        self.assertEqual(len(self.ops()), 1)
        del cfg
