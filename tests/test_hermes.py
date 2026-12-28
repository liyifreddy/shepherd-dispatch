"""Self-tests for Hermes Agent: its input box, its session store through its own command, start / name /
resume / one-shot, and what a paste into a Windows program loses. Hermes is a fake (tests/fakes/fake_hermes.py);
the screens are the ones Hermes 1.1 draws."""
import json
import os
import re
import sys
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D  # noqa: E402
from test_shepherd import FAKES  # noqa: E402
from shepherd import adapters, config, dispatch, registry, usage  # noqa: E402

E = "\x1b"
GOLD, GREY = "38;2;184;134;11", "38;2;139;134;130"
IDLE = E + "[38;2;255;248;220m❯ "
BUSY = E + "[3m" + E + "[" + GOLD + "m☤ ❯ "


def hint(text, colour=GOLD):
    return E + "[3m" + E + "[" + colour + "m" + text + E + "[0m"


def screen(rows, x, row=0, above=("  output",), icon="☤", working="", rule=None):
    """Output, the box between two rules (the upper one carries the session's name), the status line."""
    head = list(above) + [E + "[" + GREY + "m──" + working + "─" * 20 + " " + E + "[38;2;218;165;32mname " + E + "["
                          + GREY + "m─" if rule is None else rule]
    foot = [E + "[" + GREY + "m" + "─" * 60 + E + "[39m",
            E + "[38;2;192;192;192m " + icon + " " + E + "[1mmodel" + E + "[0m · 17K/1M · 2%"]
    return "\n".join(head + list(rows) + foot), (x, len(head) + row)


# what Hermes 1.1 draws over its box, 80 columns wide, while a long command runs: no more dashes than these two
LONG = (E + "[" + GREY + "m── " + E + "[1m" + E + "[38;2;255;191;0m⠴ " + E + "[0m💻 wsl.exe -e bash -lc \"echo 'one two three "
        "four five six seven eight n...")
NAMED = E + "[" + GREY + "m─── a name that is as long as the window is wide ─"
STEER = BUSY + "输入以改变本轮方向 · Tab 排到之后" + E + "[0m"

EMPTY = {
    "working, a long command": screen([STEER], 4, rule=LONG),
    "a long name": screen([IDLE + hint("Ask")], 2, rule=NAMED),
    "placeholder": screen([IDLE + hint("解释这个错误以及如何修复")], 2),
    "placeholder in another skin": screen([IDLE + hint("Ask me anything", "38;2;90;120;200")], 2),
    "suggestion": screen([IDLE + hint("Now say three.  Tab")], 2),
    "nothing drawn": screen([IDLE], 2),
    "working": screen([BUSY + "type to steer this turn · Tab to queue" + E + "[0m"], 4, working=" ⠦ thinking... "),
    "a profile's name": screen([E + "[39mcoder ❯ " + hint("Ask me anything")], 8),
    "an earlier message above": screen([IDLE + hint("Ask")], 2, above=["─" * 40, "❯ an older message", "─" * 40]),
}
TYPED = {
    "typed under a long command": (screen([BUSY + E + "[0mwait"], 8, rule=LONG), "wait"),
    "sign scrolled away under a long command": (screen(["row %d" % i for i in range(8)], 5, 7, rule=LONG), "row 0 row 1"),
    "typed": (screen([IDLE + E + "[39mhello 你好"], 12), "hello"),
    "cursor moved back": (screen([IDLE + E + "[39mhello 你好"], 2), "hello"),
    "second line": (screen([IDLE + E + "[39mfirst", "second line"], 11, 1), "first second line"),
    "only the second line": (screen([IDLE, "second line"], 2), "second line"),
    "typed while it works": (screen([BUSY + E + "[0mwait"], 8, working=" ⠦ sleep 12 "), "wait"),
    "italic in two colours": (screen([IDLE + hint("some ") + hint("words", "38;2;1;2;3")], 2), "some words"),
    "italic in no colour": (screen([IDLE + E + "[39m" + E + "[3mwords" + E + "[0m"], 2), "words"),
    "a typed rule": (screen([IDLE + E + "[39ma", "─" * 12, "b"], 1, 2), "a ──"),
    "sign scrolled away": (screen(["row %d" % i for i in range(8)], 5, 7), "row 0 row 1"),
    "exited, a shell": (("Bye\n\nme@host:~$ ", (11, 2)), "me@host"),
}
ASKING = {
    "approval under a long command": screen([hint("⚠ ❯ ")], 4, rule=LONG),
    "approval": screen([hint("⚠ ❯ ")], 4),
    "a choice": screen([hint("? ❯ ")], 4, above=["│ ▸ A or B?  │", "│   ❯ 1. A   │", "╰────────────╯"]),
    "a secret": screen([E + "[39m🔑 ❯ " + hint("enter the value")], 5),
    "a command runs": screen([hint("⠹ ❯ ")], 4),
}


QUICK = {"verify_seconds": 0.3, "poll_seconds": 0.05, "enter_delay": 0}


class TestBox(D):
    def read(self, shot):
        return dispatch.input_box_detail(config.load(), screen=shot[0], cursor=shot[1], tool="hermes")

    def test_hints_read_as_empty(self):
        for k, shot in EMPTY.items():
            d = self.read(shot)
            self.assertTrue(d is not None and d["text"] == "" and not d.get("asks"), (k, d))

    def test_typed_is_refused(self):
        for k, (shot, said) in TYPED.items():
            d = self.read(shot)
            self.assertTrue(d and d["text"].startswith(said) and not d.get("asks"), (k, d))

    def test_a_question_is_no_input_box(self):
        for k, shot in ASKING.items():
            d = self.read(shot)
            self.assertTrue(d and d.get("asks") and d["text"], (k, d))

    def test_the_queue_over_the_box(self):
        def q(*dock, rule=LONG, text="[op -> h1 - #abcd1234]\nsay it"):
            shot = screen([STEER], 4, above=["────", "❯ [op -> h1 - #abcd1234]", "say it", "────"] + list(dock), rule=rule)
            return dispatch._hermes_queue(re.sub(r"\x1b\[[0-9;]*m", "", shot[0]).splitlines(), "abcd1234", text)
        mine, other = " 1. [op -> h1 - #abcd1234] say it", " 1. [IMPORTANT: Background process ended"
        for head in (" 队列 · 1 个排队中 · /queue list · Ctrl+R 折叠", " Queue · 1 queued · /queue list · Ctrl+R collapse",
                     " Warteschlange · 1 wartend · /queue list"):
            self.assertEqual(q(head, mine), "queued", head)
            self.assertEqual(q(head, mine, rule=None), "queued", head)
            self.assertEqual(q(head, other), "", head)           # a queue, but nothing says this message is in it
            self.assertEqual(q(head, other, "   +2 more"), "hidden", head)
            self.assertEqual(q(head, " 1. [op -> h1 - #ab…"), "hidden", head)
        self.assertEqual(q(" 1 queued · Ctrl+R restore · next: [op -> h1 - #abcd1234] say it"), "queued")
        self.assertEqual(q(" 1 个排队中 · Ctrl+R 展开 · 下一条：[op -> h1 - #abcd1234] say it"), "queued")
        self.assertEqual(q(), "")                                # only shown as sent
        self.assertEqual(q(" next: [op -> h1 - #abcd1234] 排队中"), "")    # the word is the message's own

    def test_running_turn_and_no_box(self):
        self.assertTrue(self.read(EMPTY["working"]).get("busy"))
        self.assertFalse(self.read(EMPTY["placeholder"]).get("busy"))
        self.assertFalse(self.read(EMPTY["a profile's name"]).get("busy"))
        self.assertTrue(self.read(TYPED["exited, a shell"][0]).get("guess"))
        self.assertFalse(self.read(TYPED["typed"][0]).get("guess"))

    def test_other_tools_do_not_take_italics_for_a_hint(self):
        box = "\n".join(["─" * 40, "❯ " + hint("words"), "─" * 40])
        d = dispatch.input_box_detail(config.load(), screen=box, cursor=(2, 1), tool="claude")
        self.assertEqual(d["text"], "words")


class H(D):
    def setUp(self):
        super().setUp()
        p = os.environ["SHEPHERD_BIN_HERMES"]
        with open(p, "w") as f:
            f.write('#!/bin/sh\nexec %s %s "$@"\n' % (sys.executable, os.path.join(FAKES, "fake_hermes.py")))
        os.chmod(p, 0o755)
        os.environ["FAKE_HERMES_STORE"] = os.path.join(self.t, "hermes.json")
        for k in ("FAKE_HERMES_TYPED", "FAKE_HERMES_DOWN"):
            os.environ.pop(k, None)
        adapters.Hermes._firsts.clear()
        adapters.Hermes._full.clear()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2}, "send": {
            "verify_seconds": 0.3, "poll_seconds": 0.05, "enter_delay": 0},
            "roles": {"lookup": {"tool": "hermes", "model": "m-1", "effort": "low"}}})
        m = mock.patch.object(adapters.Hermes, "show_path", lambda s, p: "W:" + p.replace("/", "\\"))
        m.start()
        self.addCleanup(m.stop)

    def ad(self, **opts):
        return adapters.Hermes(opts)

    def store(self, rows=None):
        p = os.environ["FAKE_HERMES_STORE"]
        if rows is not None:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rows, f)
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def argvs(self):
        with open(os.environ["FAKE_CALLS"]) as f:
            return [json.loads(x)["argv"] for x in f if '"hermes"' in x]

    def session(self, sid, first, t, **kw):
        return dict({"id": sid, "source": "cli", "title": "t " + sid, "model": "m-1", "cwd": self.work, "messages": [
            {"role": "user", "content": first, "timestamp": t}, {"role": "assistant", "content": "ok", "timestamp": t + 1}]},
            **kw)

    def live(self, shot):
        """A registered Hermes session in a fake window that shows `shot`; what is submitted is stored."""
        self.reg("h1", tool="claude")
        registry.update(config.load(), "h1", tool="hermes", native_id="local-live")
        self.store([self.session("local-live", "You are h1", time.time() - 60)])
        st_p = os.environ["FAKE_TMUX_STATE"]
        with open(st_p) as f:
            st = json.load(f)
        os.environ["FAKE_HERMES_TYPED"] = st["_transcripts"]["agents:h1"]["path"]
        st.setdefault("_pane", {})["agents:h1"], st.setdefault("_cursor", {})["agents:h1"] = shot
        with open(st_p, "w") as f:
            json.dump(st, f)

    def enters(self):
        with open(os.environ["FAKE_TMUX_CALLS"]) as f:
            return sum("send-keys" in x and "Enter" in x for x in f)


class TestSessions(H):
    def test_start_verified_and_named(self):
        p, _ = self.prompt("h9")
        self.assertEqual(self.sh("start", "--role", "lookup", "--name", "h9", "--prompt", p, "--cwd", self.work), 0, self.err)
        s = self.store()[0]
        self.assertEqual((self.row("h9")["native_id"], self.row("h9")["state"], s["title"]), (s["id"], "running", "h9"))
        argv = next(a for a in self.argvs() if a[0] == "chat")
        self.assertEqual(argv[:7], ["chat", "--cli", "-m", "m-1", "--reasoning", "low", "-q"])
        self.assertTrue(argv[7].startswith("You are h9"))
        self.assertIn("wsl.exe -e bash -lc", argv[7])             # how the paths look from Windows
        self.assertNotIn("--yolo", argv)
        self.assertNotIn("-z", argv)

    def test_name_taken_by_an_older_session(self):
        self.store([self.session("local-0ld", "You are h9", 5, title="h9"), self.session("local-abcdef123456", "x", 9)])
        self.assertEqual(self.ad().name_session(self.work, "local-abcdef123456", "h9"), "")
        self.assertEqual([s["title"] for s in self.store()], ["h9", "h9 (abcdef12)"])

    def test_find_whole_name_and_since(self):
        now = time.time()
        self.store([self.session("local-000000010", "You are w10", now), self.session("local-000000001", "You are w1", now),
                    self.session("local-000000009", "You are w1", now - 900)])
        self.assertEqual([h["id"] for h in self.ad().find_sessions(self.work, "You are w1", now - 60)], ["local-000000001"])

    def test_store_not_readable_is_unknown_not_gone(self):
        self.store([self.session("local-1", "You are w1", 5)])
        ad = self.ad()
        self.assertEqual((ad.session_exists("", "local-1"), ad.session_exists("", "local-2")), (True, False))
        os.environ["FAKE_HERMES_DOWN"] = "1"
        self.assertIsNone(ad.session_exists("", "local-1"))
        self.assertIsNone(ad.transcript_has("", "local-1", "You"))
        self.assertIsNone(self.ad().last_turn("", "local-3"))

    def test_resume_without_model(self):
        # Hermes refuses to resume with -m
        self.assertEqual(self.ad(args=["--x"]).resume_interactive("n", "m", "low", "local-1")[1][1:],
                         ["chat", "--cli", "--resume", "local-1", "--x"])
        self.assertEqual(self.ad().headless("n", "m", "low", "fix it", "/", "local-1")[1:],
                         ["-z", "fix it", "--resume", "local-1"])

    def test_one_shot_run_finds_its_session(self):
        p, log = self.prompt("z1")
        os.environ["FAKE_LOG"] = log
        self.assertEqual(self.sh("run", "--role", "lookup", "--name", "z1", "--prompt", p, "--cwd", self.work,
                                 "--log", log), 0, self.err + self.out)
        s = self.store()[0]
        self.assertEqual((s["source"], s["title"], self.row("z1")["native_id"]), ("oneshot", "z1", s["id"]))

    def test_prompt_too_long_for_a_windows_command_line(self):
        with self.assertRaises(NotImplementedError):
            self.ad().interactive("n", "", "", "x" * 30001)
        self.assertTrue(self.ad(bin="hermes"))
        with mock.patch.dict(os.environ, {"SHEPHERD_BIN_HERMES": "hermes"}):
            self.assertEqual(self.ad().interactive("n", "", "", "x" * 30001)[1][0], "hermes")
            self.assertEqual(self.ad().prompt_note(), "")

    def test_last_turn_and_usage(self):
        self.live(EMPTY["placeholder"])
        rows = self.store()
        rows[0]["model_config"] = json.dumps({"_usage_anchor": {"prompt_tokens": 399000, "completion_tokens": 1000},
                                              "_context_route": {"context_length": 1000000}})
        rows[0]["messages"] += [
            {"role": "user", "content": "[OUT-OF-BAND USER MESSAGE - x]\nmore", "timestamp": 100},
            {"role": "assistant", "content": "", "timestamp": 110},
            {"role": "assistant", "content": "the answer", "timestamp": 120},
            {"role": "user", "content": "job ended", "timestamp": 130, "display_kind": "notice"}]
        self.store(rows)
        self.assertEqual(self.ad().last_turn("", "local-live"),
                         {"human": 100, "reply": 120, "last": 120, "what": "text: the answer"})
        u = usage.measure(config.load(), self.row("h1"))
        self.assertEqual((u["tokens"], u["window"], u["pct"]), (400000, 1000000, 0.4))
        for bad in ("not json", "[]", json.dumps({"_usage_anchor": 3, "_context_route": {"context_length": "1M"}})):
            rows[0]["model_config"] = bad
            self.store(rows)
            adapters.Hermes._full.clear()
            u = usage.measure(config.load(), self.row("h1"))
            self.assertEqual((u["tokens"], u["window"], u["pct"]), (None, 0, None), bad)


class TestSend(H):
    def test_placeholder_does_not_stop_a_message(self):
        self.live(EMPTY["placeholder"])
        self.assertEqual(self.sh("send", "h1", "--text", "说一句“好” → 完", "--from", "op"), 0, self.err + self.out)
        self.assertEqual(self.deliveries()[-1]["result"], "verified")
        with open(os.environ["FAKE_HERMES_TYPED"], encoding="utf-8") as f:
            sent = json.loads(f.read().splitlines()[-1])["message"]["content"]
        self.assertIn('说一句"好" -> 完', sent)                    # written so that it survives the paste
        self.assertIn("[op -> h1 - #", sent)

    def test_what_a_paste_would_lose_goes_by_file(self):
        self.live(EMPTY["placeholder"])
        self.assertEqual(self.sh("send", "h1", "--text", "tick ✓ this", "--from", "op"), 0, self.err + self.out)
        d = self.deliveries()[-1]
        self.assertIn("characters a paste would lose (✓)", d["note"])
        path = d["note"].split("pointer to ")[1].split(";")[0]
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "tick ✓ this\n")
        with open(os.environ["FAKE_HERMES_TYPED"], encoding="utf-8") as f:
            self.assertIn("W:\\\\", f.read())                     # the path as Windows sees it
        self.assertEqual(self.ad().paste_loses("中文，。：（）「」éαß ascii"), "")
        with mock.patch.dict(os.environ, {"SHEPHERD_BIN_HERMES": "hermes"}):
            self.assertEqual((self.ad().paste_loses("✓"), self.ad().paste_text("→")), ("", "→"))

    def after_resume(self, *dock, box=STEER):
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.live(screen([box], 4 if box == STEER else 2, above=dock or ["  output"], rule=LONG))
        with mock.patch.object(dispatch, "msg_id", return_value="abcd1234"):
            code = self.sh("send", "h1", "--text", "hi", "--from", "op")
        return code, self.deliveries()[-1]["result"]

    def test_in_the_queue_after_a_resume(self):
        head = " 队列 · 1 个排队中 · /queue list · Ctrl+R 折叠"
        self.assertEqual(self.after_resume(head, " 1. [op -> h1 - #abcd1234] hi"), (0, "queued"))

    def test_queue_that_does_not_show_the_message(self):
        head = " 队列 · 4 个排队中 · /queue list · Ctrl+R 折叠"
        self.assertEqual(self.after_resume(head, " 1. something else", "   +3 个"), (0, "sent-unverified"))
        self.assertIn("do not send it again", self.out)

    def test_no_queue_and_no_turn_is_not_delivered(self):
        self.assertEqual(self.after_resume(box=IDLE), (3, "not-delivered"))
        self.assertIn("did not take it", self.out)

    def test_record_not_readable_is_not_a_failure(self):
        # Tab, the turn ends, and the record does not answer: not known is not "send it again"
        self.cfg(send=dict(QUICK, turn_wait_seconds=0.6))
        with mock.patch.object(adapters.Hermes, "transcript_has", return_value=None), \
                mock.patch.object(dispatch, "_submit", return_value="Tab"):
            self.assertEqual(self.after_resume(box=IDLE), (0, "sent-unverified"))
        self.assertIn("do not send it again", self.out)
        self.assertNotIn("; send it again", self.out)

    def test_record_readable_again_is_used(self):
        self.cfg(send=dict(QUICK, turn_wait_seconds=20))
        looks = iter([None] * 5)
        with mock.patch.object(adapters.Hermes, "transcript_has", lambda *a: next(looks, True)), \
                mock.patch.object(dispatch, "_submit", return_value="Tab"):
            self.assertEqual(self.after_resume(box=IDLE), (0, "verified"))

    def test_registered_session_that_hermes_does_not_have(self):
        self.live(screen([IDLE], 2))
        registry.update(config.load(), "h1", native_id="local-gone")
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        with mock.patch.object(dispatch, "_submit", return_value="Tab"):
            self.assertEqual(self.sh("send", "h1", "--text", "hi"), 0, self.err)
        self.assertEqual(self.deliveries()[-1]["result"], "sent-unverified")

    def test_a_running_turn_that_has_not_recorded_it_is_not_a_failure(self):
        self.cfg(send=dict(QUICK, turn_wait_seconds=0.3))
        self.assertEqual(self.after_resume(), (0, "sent-unverified"))
        self.assertIn("while a turn runs", self.out)

    def test_recorded_only_after_the_check(self):
        # the second of two messages: Hermes takes it when the turn the first one started has ended
        self.cfg(send=dict(QUICK, turn_wait_seconds=20))
        t0 = time.time()
        with mock.patch.object(adapters.Hermes, "transcript_has", lambda *a: time.time() - t0 > 3):
            self.assertEqual(self.after_resume(), (0, "verified"))

    def question_after_the_key(self, *dock, box=hint("⚠ ❯ "), args=()):
        """A turn runs; right after the key that submits the message Hermes opens an approval."""
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.live(EMPTY["working"])
        real = dispatch._submit

        def submit(cfg, r, steer):
            key = real(cfg, r, steer)
            self.live(screen([box], 4, above=dock + ("╭─ Hermes ─╮", "│ ▸ A or B? │", "╰──────────╯", "  Enter"), rule=LONG))
            return key
        with mock.patch.object(dispatch, "msg_id", return_value="abcd1234"), \
                mock.patch.object(dispatch, "_submit", submit):
            code = self.sh("send", "h1", "--text", "hi", "--from", "op", *args)
        self.assertNotIn("nothing pressed", self.out + self.err)
        return code, self.deliveries()[-1]["result"]

    def test_queued_and_then_a_question(self):
        # the list of the queue is hidden while a question is open; the line printed at the Tab is still there
        self.assertEqual(self.question_after_the_key("  已排入下一回合：[op -> h1 - #abcd1234]", "hi"), (0, "queued"))
        self.assertEqual(self.keys(), ["Tab"])

    def test_the_line_that_says_queued(self):
        text = "[a long name of a sender -> h1 - #abcd1234]\nsay it"

        def said(*lines, text=text):
            return dispatch._hermes_said_queued(["  output"] + list(lines) + ["────"], "abcd1234", text)
        self.assertTrue(said("  Queued for the next turn: [a long name of a sender -> h1 - #abcd1234]", "say it"))
        self.assertTrue(said("  已排入下一回合：[a long name of", " a sender -> h1 - #abc", "d1234]", "say it"))      # a narrow window
        self.assertTrue(said("  Queued for the next turn: [a -> h1 - #abcd1234]", text=""))
        self.assertFalse(said("  ↪ Redirected current turn: '[a long name of a sender -> h1 - #abcd1234]", "say it'"))
        self.assertFalse(said("  Queued for the next turn: [a long name of a sender -> h1 - #0000ffff]", "say it"))
        self.assertFalse(said("  Queued for the next turn: another", "❯ [a long name of a sender -> h1 - #abcd1234]", "say it"))
        self.assertFalse(said("❯ [a long name of a sender -> h1 - #abcd1234]", "say it"))

    def test_a_question_and_the_message_is_not_seen(self):
        # it may have been taken, or Hermes put it away and brings it back after the answer
        for args, key in (((), "Tab"), (("--steer",), "Enter")):
            open(os.environ["FAKE_TMUX_CALLS"], "w").close()
            t0 = time.time()
            self.assertEqual(self.question_after_the_key(args=args), (0, "sent-unverified"))
            self.assertIn("do not send it again", self.out)
            self.assertLess(time.time() - t0, 30)                # nobody may answer: not turn_wait_seconds
            self.assertEqual(self.keys(), [key])

    def test_a_question_that_came_before_the_key(self):
        box = hint("⚠ ❯ ") + E + "[39m[op -> h1 - #abcd1234] hi"
        self.assertEqual(self.question_after_the_key(box=box), (3, "not-delivered"))
        self.assertIn("still in the input box", self.out)
        self.assertEqual(self.keys(), ["Tab"])

    def test_question_opening_just_before_the_key_gets_no_key(self):
        for args in ((), ("--steer",)):
            self.live(EMPTY["working"])
            open(os.environ["FAKE_TMUX_CALLS"], "w").close()
            real = dispatch._asks

            def asks(cfg, r):
                was = real(cfg, r)
                self.live(ASKING["approval"])
                return was
            with mock.patch.object(dispatch, "_asks", asks):
                self.assertEqual(self.sh("send", "h1", "--text", "hi", *args), 3)
            self.assertIn("pasted, not submitted", self.deliveries()[-1]["note"])
            self.assertEqual(self.keys(), [])

    def test_record_that_stays_unreadable_is_not_waited_for(self):
        self.cfg(send=dict(QUICK, turn_wait_seconds=15))
        t0 = time.time()
        with mock.patch.object(adapters.Hermes, "transcript_has", return_value=None), \
                mock.patch.object(dispatch, "HERMES_UNREAD", 0.5, create=True), \
                mock.patch.object(dispatch, "_submit", return_value="Tab"):
            self.assertEqual(self.after_resume(), (0, "sent-unverified"))
        self.assertLess(time.time() - t0, 10)
        self.assertIn("could not be read", self.out)

    def keys(self):
        with open(os.environ["FAKE_TMUX_CALLS"]) as f:
            return [c[-1] for c in map(json.loads, f) if c[0] == "send-keys"]

    def test_tab_while_a_turn_runs_enter_when_idle(self):
        for shot, key in ((EMPTY["working"], "Tab"), (EMPTY["working, a long command"], "Tab"), (EMPTY["placeholder"], "Enter")):
            self.live(shot)
            open(os.environ["FAKE_TMUX_CALLS"], "w").close()
            self.assertEqual(self.sh("send", "h1", "--text", "hi"), 0, self.err + self.out)
            self.assertEqual(self.keys(), [key])

    def test_steer_puts_it_into_the_running_turn(self):
        self.live(EMPTY["working"])
        self.assertEqual(self.sh("send", "h1", "--text", "hi", "--steer"), 0, self.err + self.out)
        self.cfg(send=dict(QUICK, hermes_busy="steer"))
        self.assertEqual(self.sh("send", "h1", "--text", "hi"), 0, self.err + self.out)
        self.assertEqual(self.keys(), ["Enter", "Enter"])

    def test_a_long_message_hides_the_sign_not_the_turn(self):
        rows = ["row %d" % i for i in range(8)]
        for rule, busy in ((LONG, True), (None, None)):
            shot = screen(rows, 5, 7, rule=rule)
            d = dispatch.input_box_detail(config.load(), screen=shot[0], cursor=shot[1], tool="hermes")
            self.assertEqual(d.get("busy"), busy)

    def test_turn_that_ended_before_the_tab_gets_an_enter(self):
        self.live(EMPTY["working"])
        with mock.patch.object(dispatch, "input_box", return_value="hi"):
            self.assertEqual(self.sh("send", "h1", "--text", "hi"), 0, self.err + self.out)
        self.assertEqual(self.keys(), ["Tab", "Enter"])

    def test_queued_past_the_end_of_the_list(self):
        head = " 队列 · 4 个排队中 · /queue list · Ctrl+R 折叠"
        said = "  已排入下一回合：[op -> h1 - #abcd1234]"
        self.assertEqual(self.after_resume(said, head, " 1. something else", "   +3 个"), (0, "queued"))

    def test_box_that_stands_still_for_a_while(self):
        # Hermes's screen stops for some seconds with the text in the box; it takes the Enter afterwards
        self.cfg(send=dict(QUICK, turn_wait_seconds=20))
        t0 = time.time()
        typed = BUSY + E + "[0m[op -> h1 - #abcd1234] hi"
        empty = {"text": "", "raw": "", "reading": ""}
        with mock.patch.object(adapters.Hermes, "transcript_has", lambda *a: time.time() - t0 > 3), \
                mock.patch.object(dispatch, "await_box", return_value=(empty, "")):
            self.assertEqual(self.after_resume(box=typed), (0, "verified"))

    def test_box_that_never_empties(self):
        self.cfg(send=dict(QUICK, turn_wait_seconds=0.3))
        with mock.patch.object(dispatch, "await_box", return_value=({"text": "", "raw": "", "reading": ""}, "")):
            self.assertEqual(self.after_resume(box=BUSY + E + "[0mhi"), (3, "not-delivered"))
        self.assertIn("still in the input box", self.out)

    def test_turn_starting_is_no_question(self):
        # the frame Hermes draws first: the sign and the rule of the new turn, no status line yet
        text, cur = screen([STEER], 4, working=" ⠴ working... · 0s ")
        half = "\n".join(text.split("\n")[:-1])
        real, looks = dispatch.input_box_detail, []

        def detail(cfg, window=None, **kw):
            looks.append(1)
            return real(cfg, screen=half if len(looks) == 1 else text, cursor=cur, tool="hermes")
        r = {"window": "agents:h1", "tool": "hermes", "name": "h1"}
        self.assertTrue(real(config.load(), screen=half, cursor=cur, tool="hermes").get("asks"))
        with mock.patch.object(dispatch, "input_box_detail", detail):
            self.assertFalse(dispatch._asks(config.load(), r))
            looks.clear()
            with mock.patch.object(dispatch, "_tmux"):
                self.assertEqual(dispatch._submit(config.load(), r, False), "Tab")

    def test_question_open_nothing_pasted(self):
        self.live(ASKING["approval"])
        self.assertEqual(self.sh("send", "h1", "--text", "hi"), 2)
        self.assertIn("waits for an answer", self.deliveries()[-1]["note"])
        self.assertEqual(self.enters(), 0)

    def test_question_opening_after_the_paste_gets_no_enter(self):
        self.live(EMPTY["placeholder"])
        with mock.patch.object(dispatch, "_asks", return_value=True):
            self.assertEqual(self.sh("send", "h1", "--text", "hi"), 3)
        self.assertIn("pasted, not submitted", self.deliveries()[-1]["note"])
        self.assertEqual(self.enters(), 0)
