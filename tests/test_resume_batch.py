"""resume many sessions in one command (memory gate, waves, checked, result table, --send);
a resumed session's old status lines do not reach the inbox again; send presses Enter on its own
message left in the input box; one `inbox --wake` at a time (a new one replaces the old)."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from test_dispatch import D, FAST  # noqa: E402
from shepherd import config, dispatch, registry  # noqa: E402


class BaseResume(D):
    def cfg(self, **over):
        c = {k: dict(v) for k, v in FAST.items()}
        c["resume"] = {"gap_seconds": 0, "verify_seconds": 2}
        for k, v in over.items():
            c.setdefault(k, {}).update(v)
        self.write_config(c)
        return config.load()

    def setUp(self):
        super().setUp()
        self.cfg()

    def reboot(self):
        os.remove(os.environ["FAKE_TMUX_STATE"])

    def calls(self):
        p = os.environ["FAKE_TMUX_CALLS"]
        return [json.loads(l) for l in open(p)] if os.path.exists(p) else []

    def row(self, n):
        return registry.find(registry.load(config.load()), n)


class Batch(BaseResume):
    def test_waves_gate_table_from_file(self):
        names = ["w%d" % i for i in range(6)]
        for n in names:
            self.reg(n)
        self.reboot()
        mark = os.path.join(self.t, "gate.txt")
        self.cfg(resume={"parallel": 4, "gate_cmd": ["sh", "-c", "echo {n} {mem} > " + mark],
                         "mem_per_session": "512M"})
        lst = os.path.join(self.t, "names.txt")
        with open(lst, "w") as f:
            f.write("# batch\n" + "\n".join(names[2:]) + "\n")
        self.assertEqual(self.sh("resume", names[0], names[1], "--from-file", lst), 0, self.err)
        with open(mark) as f:
            self.assertEqual(f.read().split(), ["6", "3072M"])
        self.assertIn("== resume ==", self.out)
        for n in names:
            self.assertRegex(self.out, r"  %s · resumed · agents-\d{4}:%s · ready" % (n, n))
            self.assertRegex(self.row(n)["window"], r"^agents-\d{4}:%s$" % n)
        opened = [c for c in self.calls() if c[0] in ("new-session", "new-window")]
        self.assertEqual(len(opened), 6)

    def test_gate_says_no(self):
        self.reg("g1")
        self.reboot()
        self.cfg(resume={"gate_cmd": ["sh", "-c", "echo no room >&2; exit 75"]})
        self.assertEqual(self.sh("resume", "g1"), 5)
        self.assertIn("memory gate said no", self.err)
        self.assertIn("no room", self.err)
        self.assertFalse([c for c in self.calls() if c[0] in ("new-session", "new-window")])

    def test_send_after_resume_and_dead_window(self):
        self.reg("s1")
        self.reg("s2")
        st0 = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        self.reboot()
        from shepherd import cli
        tr = {}
        for n in ("s1", "s2"):
            sess, win = cli.tmux_names(config.load(), n)
            tr["%s:%s" % (sess, win)] = st0["_transcripts"]["agents:" + n]
        json.dump({"_transcripts": tr}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        msg = os.path.join(self.t, "msg.md")
        with open(msg, "w", encoding="utf-8") as f:
            f.write("one line for everyone\n")
        self.assertEqual(self.sh("resume", "s1", "s2", "--send", msg), 0, self.err)
        self.assertEqual(self.out.count("send verified"), 2, self.out)
        self.assertEqual([d["result"] for d in self.deliveries()], ["verified", "verified"])

    def _resume_send(self, names):
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            st0 = json.load(f)
        self.reboot()
        from shepherd import cli
        tr = {}
        for n in names:
            sess, win = cli.tmux_names(config.load(), n)
            tr["%s:%s" % (sess, win)] = st0["_transcripts"]["agents:" + n]
        with open(os.environ["FAKE_TMUX_STATE"], "w") as f:
            json.dump({"_transcripts": tr}, f)
        msg = os.path.join(self.t, "msg.md")
        with open(msg, "w", encoding="utf-8") as f:
            f.write("one line after the resume\n")
        return self.sh("resume", *names, "--send", msg)

    def test_box_drawn_after_the_wait_still_gets_the_message(self):
        # a resumed session (seen with opencode) draws its input box late: the wait ends without seeing it,
        # and --send then delivers the same way `send` does instead of leaving it to a human
        self.reg("late1")
        os.environ["FAKE_TMUX_BOX_LATE"] = "100000"
        self.cfg(resume={"verify_seconds": 0.3})
        try:
            code = self._resume_send(["late1"])
        finally:
            del os.environ["FAKE_TMUX_BOX_LATE"]
        self.assertEqual(code, 0, self.out + self.err)
        self.assertRegex(self.out, r"resumed late1 · .* · delivered \(input box not recognised within 0.3s")
        self.assertRegex(self.out, r"send late\d · verified")
        self.assertEqual([d["result"] for d in self.deliveries()], ["verified"])

    def test_box_drawn_late_inside_the_wait_is_ready(self):
        self.reg("late2")
        os.environ["FAKE_TMUX_BOX_LATE"] = "3"
        try:
            code = self._resume_send(["late2"])
        finally:
            del os.environ["FAKE_TMUX_BOX_LATE"]
        self.assertEqual(code, 0, self.out + self.err)
        self.assertNotIn("not recognised", self.out)
        self.assertRegex(self.out, r"send late\d · verified")

    def test_box_never_seen_and_send_fails_is_not_ok(self):
        self.reg("late3")
        os.environ["FAKE_TMUX_BOX_LATE"] = "100000"
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.cfg(resume={"verify_seconds": 0.3})
        try:
            code = self._resume_send(["late3"])
        finally:
            del os.environ["FAKE_TMUX_BOX_LATE"], os.environ["FAKE_TMUX_SUBMIT"]
        self.assertEqual(code, 3, self.out + self.err)
        self.assertNotIn("send verified", self.out)

    def test_opencode_screen_is_ready(self):
        # a real opencode 2.0.26 screen: a bar box with no prompt sign and a dim placeholder
        self.reg("oc1")
        os.environ["FAKE_TMUX_STYLE"] = "opencode"
        try:
            code = self._resume_send(["oc1"])
        finally:
            del os.environ["FAKE_TMUX_STYLE"]
        self.assertEqual(code, 0, self.out + self.err)
        self.assertNotIn("not recognised", self.out)
        self.assertRegex(self.out, r"resumed oc1 · id \S+ · \S+\n")
        self.assertRegex(self.out, r"send oc1 · verified")

    def test_opencode_box_reads_typed_text(self):
        with open(os.path.join(HERE, "fakes", "opencode_screen.txt"), encoding="utf-8") as fh:
            screen = fh.read()
        cfg = config.load()
        lines = screen.split("\n")
        y = next(i for i, l in enumerate(lines) if "Ask anything" in l)
        plain = dispatch._SGR.sub("", lines[y])
        x = plain.index("Ask")                       # an empty box: the cursor where text would start
        self.assertEqual(dispatch.input_box_detail(cfg, screen=screen, cursor=(x, y))["text"], "")
        typed = screen.replace("\x1b[38;2;128;128;128mAsk anything", "\x1b[38;2;238;238;238mhello there\x1b[38;2;128;128;128m")
        d = dispatch.input_box_detail(cfg, screen=typed, cursor=(x + 11, y))
        self.assertEqual(d["text"][:11], "hello there")
        self.assertIsNone(dispatch.input_box_detail(cfg, screen="some output\nloading", cursor=(0, 1)))

    def test_opencode_send_refuses_typed_text(self):
        self.reg("oc2")
        os.environ["FAKE_TMUX_STYLE"] = "opencode"
        try:
            st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
            st.setdefault("_input", {})["agents:oc2"] = "half a sentence"
            json.dump(st, open(os.environ["FAKE_TMUX_STATE"], "w"))
            res = dispatch.send(config.load(), "oc2", "hello")
        finally:
            del os.environ["FAKE_TMUX_STYLE"]
        self.assertEqual(res.result, "refused", res)

    def test_window_that_dies_is_not_resumed(self):
        self.reg("x1")
        self.reboot()
        from shepherd import cli
        a = cli.parser().parse_args(["resume", "x1"])
        real = dispatch.window_alive
        dispatch.window_alive = lambda cfg, w: False
        try:
            code = a.fn(config.load(), a)
        finally:
            dispatch.window_alive = real
        self.assertEqual(code, 1)
        self.assertNotIn("resumed", self.row("x1")["note"])


class NoReReport(BaseResume):
    def test_old_status_lines_stay_out(self):
        log = self.reg("r1", state="done")
        self.write(log, "work\n[status 9:00] done · finished the old card\n")
        self.sh("inbox", "--once")
        self.reboot()
        self.assertEqual(self.sh("resume", "r1"), 0, self.err)
        self.assertEqual(self.sh("inbox", "--once"), 0, self.err)
        self.assertNotIn("finished the old card", self.inbox())
        self.write(log, "[status 9:30] done · the new part\n")
        self.sh("inbox", "--once")
        self.assertIn("the new part", self.inbox())
        self.assertNotIn("finished the old card", self.inbox())

    def test_without_mark_it_would_come_back(self):
        # the control: a session the inbox never saw is read from the top
        log = self.reg("r2")
        self.write(log, "[status 9:00] done · seen from the top\n")
        self.sh("inbox", "--once")
        self.assertIn("seen from the top", self.inbox())


class SameInBox(BaseResume):
    def test_own_message_left_in_box_gets_enter(self):
        self.reg("b1")
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.assertEqual(self.sh("send", "b1", "--text", "please read the new card now"), 3)
        os.environ["FAKE_TMUX_SUBMIT"] = "first"
        self.assertEqual(self.sh("send", "b1", "--text", "please read the new card now"), 0, self.err)
        d = self.deliveries()
        self.assertEqual(d[-1]["result"], "verified")
        self.assertIn("already in the input box", d[-1]["note"])
        self.assertEqual(d[-1]["id"], d[-2]["id"])          # the one in the box, not a second paste
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(st["_input"]["agents:b1"], "")

    def test_other_text_in_box_is_refused(self):
        self.reg("b2")
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.sh("send", "b2", "--text", "first message that stays")
        self.assertEqual(self.sh("send", "b2", "--text", "a different message"), 2)
        self.assertTrue(self.deliveries()[-1]["note"].startswith("input box not empty: "))

    def test_human_typing_is_refused(self):
        self.reg("b3")
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        st.setdefault("_input", {})["agents:b3"] = "half a sentence by hand"
        json.dump(st, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("send", "b3", "--text", "half a sentence by hand"), 2)


class ResendClaim(BaseResume):
    """A resend presses Enter only when the box holds the earlier paste and nothing else."""
    MSG = "please read the new card\nand then start with part one"

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in (
            "FAKE_TMUX_SUBMIT", "FAKE_TMUX_PLACEHOLDER", "FAKE_TMUX_TYPED_NEXT")])

    def state(self):
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            return json.load(f)

    def lost(self, n, placeholder=False):
        """A send whose Enter was lost. -> what the box shows now."""
        self.reg(n)
        os.environ.pop("FAKE_TMUX_PLACEHOLDER", None)
        if placeholder:
            os.environ["FAKE_TMUX_PLACEHOLDER"] = "1"
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.assertEqual(self.sh("send", n, "--text", self.MSG), 3, self.err)
        os.environ["FAKE_TMUX_SUBMIT"] = "first"
        st = self.state()
        return st["_shown"]["agents:" + n] if placeholder else st["_input"]["agents:" + n]

    def resend(self, n, box):
        """The box shows `box`; the same message is sent again. -> (exit code, Enters pressed, the delivery)."""
        st = self.state()
        st.setdefault("_shown", {})["agents:" + n] = box
        with open(os.environ["FAKE_TMUX_STATE"], "w") as f:
            json.dump(st, f)
        was = st["_enters"]["agents:" + n]
        code = self.sh("send", n, "--text", self.MSG)
        return code, self.state()["_enters"]["agents:" + n] - was, self.deliveries()[-1]

    def refused(self, n, box, said):
        code, enters, d = self.resend(n, box)
        self.assertEqual((code, enters, d["result"]), (2, 0, "refused"), (box, d))
        self.assertTrue(d["note"].startswith("input box not empty: "), d)
        self.assertIn(said, d["note"])                      # the box as it is, for whoever looks
        self.assertEqual(self.sh("send", "-n", n, "--text", self.MSG), 2)     # the rehearsal says the same
        self.assertIn("input box not empty", self.out + self.err)

    def test_typed_around_the_message(self):
        box = self.lost("c1")
        self.assertIn("\n", box)
        for typed, said in ((box + " wait, not yet", "wait, not yet"), (box + "\nwait, not yet", "wait, not yet"),
                            (box + "x", "part onex"), ("no: " + box, "no: "),
                            (box.split("\n")[0] + " my own words", "my own words"),
                            (box + "[Pasted text #2 +9 lines]", "#2 +9 lines")):
            self.refused("c1", typed, said)

    def test_only_a_part_of_the_message(self):
        box = self.lost("c2")
        for part in (box.split("\n")[0], box.split("\n")[1], box[:-4]):
            self.refused("c2", part, part[-8:])

    def test_typed_around_the_placeholder(self):
        box = self.lost("c3", placeholder=True)
        self.assertEqual(box, "[Pasted text #1 +2 lines]")
        for typed, said in ((box + " and more", "and more"), (box + "x", "]x"), (box + "\nand more", "and more"),
                            ("no: " + box, "no: "), (box + "[Pasted text #2 +2 lines]", "#2 +2 lines")):
            self.refused("c3", typed, said)

    def test_placeholder_of_someone_elses_paste(self):
        self.lost("c4", placeholder=True)
        self.refused("c4", "[Pasted text #2 +2 lines]", "#2 +2 lines")      # same size, another paste
        self.lost("c5")                                                     # ours was never drawn as one
        self.refused("c5", "[Pasted text #1 +2 lines]", "#1 +2 lines")

    def test_exactly_ours_gets_enter(self):
        for n, ph in (("c6", False), ("c7", True)):
            code, enters, d = self.resend(n, self.lost(n, ph))
            self.assertEqual((code, enters, d["result"]), (0, 1, "verified"), d)
            self.assertIn("already in the input box", d["note"])

    def test_placeholder_typed_on_before_it_was_recorded(self):
        self.reg("x")
        cfg = config.load()
        ph = "[Pasted text #1 +2 lines]"
        for box, ours in ((ph, True), (ph + " hm", False)):
            dispatch._remember_paste(cfg, "x", "b", "id1", "b", 1, box)
            self.assertEqual(bool(dispatch._left_in_box(cfg, "x", "b", box)), ours, box)

    def test_no_second_enter_on_what_was_typed_since(self):
        box = self.lost("c8")
        os.environ["FAKE_TMUX_TYPED_NEXT"] = "my own words"
        code, enters, d = self.resend("c8", box)
        self.assertEqual((code, enters, d["result"]), (0, 1, "verified"), d)

    def test_after_it_arrived_the_same_text_is_not_ours(self):
        box = self.lost("c9")
        self.assertEqual(self.resend("c9", box)[0], 0)
        self.refused("c9", box, "part one")                 # e.g. taken back from the queue to edit it

    def test_wrapped_by_the_box(self):
        from test_grey_hints import CL, NB, claude_rows
        self.reg("b")
        cfg = config.load()
        text = "[a -> b · #abcd1234]\n请先读任务卡再开工，读完以后列出要改的文件 /a/long/path/file.md"
        dispatch._remember_paste(cfg, "b", "body", "abcd1234", text, 99)
        rows = [CL + NB + "[a -> b · #abcd1234]", "  请先读任务卡再开工，读完以后", "  列出要改的文件 /a/long/pa", "  th/file.md"]
        for more, ours in (("", True), (" ok", False)):
            screen, cur, tool = claude_rows(rows[:-1] + [rows[-1] + more], 12 + len(more), 3)
            box = dispatch.input_box_detail(cfg, screen=screen, cursor=cur, tool=tool)["text"]
            self.assertEqual(bool(dispatch._left_in_box(cfg, "b", "body", box)), ours, box)


class OneWaker(BaseResume):
    def setUp(self):
        super().setUp()
        self.cfg(inbox={"interval": 0.1})
        self.procs = []
        self.addCleanup(self._kill)

    def _kill(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()

    def spawn(self, argv):
        env = dict(os.environ, PYTHONPATH=ROOT)
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=self.t)
        self.procs.append(p)
        return p

    def waker(self):
        p = self.spawn([sys.executable, "-m", "shepherd", "inbox", "--wake", "--interval", "0.1"])
        end = time.time() + 10
        cfg = config.load()
        while time.time() < end:
            try:
                if json.load(open(dispatch.waker_path(cfg))).get("pid") == p.pid:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        return p

    def test_new_waker_replaces_old(self):
        cfg = config.load()
        p1 = self.waker()
        p2 = self.waker()
        out1, _ = p1.communicate(timeout=15)
        self.assertEqual(p1.returncode, 0)
        self.assertEqual(out1.strip().splitlines()[-1], cfg["inbox"]["waker_gone_line"])
        self.assertIsNone(p2.poll())
        self.assertEqual(dispatch.waker_pids(cfg), [p2.pid])
        self.assertEqual(dispatch.waker_alive(cfg), "")

    def test_ls_counts_and_new_one_replaces_all(self):
        cfg = config.load()
        p1 = self.waker()
        # an old-style waker that never took the lock
        stray = self.spawn([sys.executable, "-c", "import time; time.sleep(60)", "shepherd", "inbox", "--wake"])
        end = time.time() + 5
        while time.time() < end and len(dispatch.waker_pids(cfg)) < 2:
            time.sleep(0.05)
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertIn("2 inbox --wake are waiting", self.out.splitlines()[0])
        p3 = self.waker()
        p1.communicate(timeout=15)
        stray.wait(timeout=15)
        self.assertEqual(dispatch.waker_pids(cfg), [p3.pid])
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertNotIn("inbox --wake are waiting", self.out)
