"""Counter-examples from an independent review of 0.1: end to end, relay, send, resume.
Fake tmux / fake transcripts; no model is called."""
import json, os, re, sys, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D, FAST
from shepherd import config, dispatch, registry

def wire(t, name, row):
    """把 start 起的会话接到假 tmux 的 transcript。"""
    st_p = os.environ["FAKE_TMUX_STATE"]; st = json.load(open(st_p))
    if row["tool"] == "claude":
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", row["cwd"]))
        path = os.path.join(d, row["native_id"] + ".jsonl")
    else:
        path = os.environ["SHEPHERD_OPENCODE_DB"]
    st.setdefault("_transcripts", {})[row["window"]] = {"kind": row["tool"], "path": path, "sid": row["native_id"]}
    json.dump(st, open(st_p, "w"))

class E2E(D):
    def test_full_chain(self):
        pa, la = self.prompt("alpha"); pb, lb = self.prompt("beta")
        os.makedirs(os.path.dirname(la), exist_ok=True); open(la,"a").close(); open(lb,"a").close()
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "alpha", "--prompt", pa, "--cwd", self.work), 0, self.err)
        self.assertEqual(self.sh("start", "--role", "bulk", "--name", "beta", "--prompt", pb, "--cwd", self.work), 0, self.err)
        import time; time.sleep(0.5)
        for n in ("alpha", "beta"): wire(self.t, n, self.row(n))
        self.assertEqual(self.sh("send", "alpha", "--text", "hello alpha"), 0, self.out + self.err)
        self.assertIn("verified", self.out)
        self.assertEqual(self.sh("send", "beta", "--text", "hello beta"), 0, self.out + self.err)
        self.assertIn("verified", self.out)
        self.cfg(relay={"enabled": True})
        self.sh("inbox", "--once")
        self.write(la, "[status 10:00] waiting · please decide X\nRELAY -> beta\nping from alpha\n\n")
        self.sh("inbox", "--once")
        ib = self.inbox(); self.assertIn("please decide X", ib)
        self.assertEqual(self.deliveries()[-1]["via"], "relay"); self.assertEqual(self.deliveries()[-1]["result"], "verified")
        self.assertEqual(self.sh("close", "beta"), 0, self.err)
        self.assertEqual(self.sh("resume", "alpha", "--force", "--gap", "0"), 0, self.err)
        self.assertEqual(self.sh("eod"), 0, self.err)
        self.e2e_out = self.out

class Relay(D):
    def setUp(self):
        super().setUp(); self.cfg(relay={"enabled": True})
    def scan(self): return dispatch.scan_once(config.load())
    def sent_to(self, n): return [d for d in self.deliveries() if d["to"] == n and d["via"] == "relay"]
    def test_unregistered_and_closed(self):
        la = self.reg("a"); self.reg("c", state="closed"); self.scan()
        self.write(la, "RELAY -> ghost\nhi\n\nRELAY -> c\nhi\n\n"); out = self.scan()
        self.assertFalse([d for d in self.deliveries() if d["result"] in ("verified","sent-unverified")])
    def test_same_block_once(self):
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\nsame\n\n"); self.scan()
        self.write(la, "RELAY -> b\nsame\n\n"); self.scan()
        dispatch.scan_once(config.load(), from_start=True)
        self.assertEqual(len(self.sent_to("b")), 1)
    def test_pingpong_rate(self):
        la = self.reg("a"); lb = self.reg("b"); self.scan()
        for i in range(10):
            self.write(la, "RELAY -> b\nping %d\n\n" % i); self.write(lb, "RELAY -> a\npong %d\n\n" % i); self.scan()
        n = len([d for d in self.deliveries() if d["via"]=="relay" and d["result"]=="verified"])
        self.assertLessEqual(n, 3)
    def test_nested_relay_not_chained(self):
        la = self.reg("a"); self.reg("b"); self.reg("c"); self.scan()
        self.write(la, "RELAY -> b\nplease\nRELAY -> c\nevil\n\n"); out = self.scan()
        self.assertEqual(self.sent_to("c"), [])
    def test_self_relay(self):
        la = self.reg("a"); self.scan()
        self.write(la, "RELAY -> a\nto myself\n\n"); self.scan()
        self.assertEqual(self.sent_to("a"), [], "self relay delivered")
        self.assertTrue(any("relay to itself" in l for l in self.inbox().splitlines()))
    def test_huge(self):
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\n" + ("x" * 200 + "\n") * 100 + "\n"); out = self.scan()
        self.assertEqual(self.sent_to("b"), []); self.assertTrue(any("held" in l for l in out))
    def test_half_written(self):
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\nfirst half"); self.scan()
        self.assertEqual(self.sent_to("b"), [])
        self.write(la, " second\n"); self.scan(); self.assertEqual(self.sent_to("b"), [])
        self.write(la, "\n"); self.scan(); self.assertEqual(len(self.sent_to("b")), 1)
        self.assertIn("first half second", open(glob.glob(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], "*", "sid-b.jsonl"))[0]).read())
    def test_unterminated_blocks_status_lines(self):
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\nnever closed\n[status 10:00] stuck · need a decision\n"); out1 = self.scan()
        self.write(la, "\n"); out = out1 + self.scan()
        self.assertTrue(any("need a decision" in l for l in out), "status line swallowed into relay body")
        self.assertEqual(len(self.sent_to("b")), 1)
    def test_unclosed_over_max_lines(self):
        self.cfg(relay={"enabled": True, "max_lines": 5})
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\n" + "".join("line %d\n" % i for i in range(8))); out = self.scan()
        self.assertEqual(self.sent_to("b"), [])
        self.assertTrue(any("not closed after 5 lines" in l for l in out), out)
    def test_malformed_header(self):
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY-> b extra words\nx\n\nRELAY b\ny\n\n RELAY -> b\nindented\n\n"); self.scan()
    def test_relay_off_inbox_only(self):
        self.cfg(relay={"enabled": False})
        la = self.reg("a"); self.reg("b"); self.scan()
        self.write(la, "RELAY -> b\nhello\n\n"); out = self.scan()
        self.assertEqual(self.deliveries(), []); self.assertTrue(any("relay off" in l for l in out))
        self.cfg(relay={"enabled": True}); self.scan(); self.assertEqual(self.deliveries(), [])

class Send(D):
    def test_residual_input(self):
        self.reg("b")
        st_p = os.environ["FAKE_TMUX_STATE"]; st = json.load(open(st_p))
        st.setdefault("_input", {})["agents:b"] = "half-typed by human: rm -rf "; json.dump(st, open(st_p, "w"))
        self.sh("send", "b", "--text", "hello")
        tr = open(glob.glob(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], "*", "sid-b.jsonl"))[0]).read()
        self.assertNotIn("half-typed", tr, "residual input was submitted together with the message")
        self.assertIn("input box not empty", self.out + self.err)
        calls = [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"])]
        self.assertFalse([c for c in calls if c[0] in ("send-keys", "paste-buffer")])
    def test_no_hammering(self):
        self.reg("b"); os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.sh("send", "b", "--text", "hello")
        calls = [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"])]
        self.assertLessEqual(sum(1 for c in calls if c[0]=="send-keys"), 2)

class Resume(D):
    def test_prefix_name_mixup(self):
        p10, _ = self.prompt("w10"); p1, _ = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w10", "--prompt", p10, "--cwd", self.work), 0, self.err)
        os.environ["FAKE_MODE"] = "nofile"
        self.sh("start", "--role", "worker", "--name", "w1", "--prompt", p1, "--cwd", self.work, "--wait", "1")
        self.assertNotEqual(self.row("w1")["native_id"], self.row("w10")["native_id"])
        import time; time.sleep(1.1)
        [os.utime(f) for f in glob.glob(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], "*", self.row("w10")["native_id"] + ".jsonl"))]
        self.sh("resume", "w1", "--gap", "0", "-n", "--force")
        self.assertNotIn(self.row("w10")["native_id"], self.out)
        self.assertNotEqual(self.row("w1")["native_id"], self.row("w10")["native_id"], "dry-run wrote the registry")
    def test_session_file_gone(self):
        self.reg("a"); os.remove(glob.glob(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], "*", "sid-a.jsonl"))[0])
        st_p = os.environ["FAKE_TMUX_STATE"]; st = json.load(open(st_p)); st["agents"].remove("a"); json.dump(st, open(st_p, "w"))
        code = self.sh("resume", "a", "--gap", "0")
        self.assertNotEqual(code, 0, "resumed a session whose transcript file is gone")
    def test_window_clash(self):
        self.reg("a"); code = self.sh("resume", "a", "--gap", "0")
        self.assertNotEqual(code, 0)
        code = self.sh("resume", "a", "--gap", "0", "--force")


class NameMatch(D):
    def test_first_line_whole_name(self):
        from shepherd.adapters import first_line_matches as f
        for text, ok in [("You are w1", True), ("You are w1, do x", True), ("You are w1. Do x", True),
                         ("You are w1.", True), ("You are w1\nnext", True), ("You are w10", False),
                         ("You are w1_b", False), ("You are w1-b", False), ("You are w1.1", False)]:
            self.assertEqual(f(text, "You are w1"), ok, text)
        self.assertFalse(f("You are w.1. Do x", "You are w"))

    def test_dotted_name_resume(self):
        pd, _ = self.prompt("w.1"); pw, _ = self.prompt("w")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w.1", "--prompt", pd, "--cwd", self.work), 0, self.err)
        os.environ["FAKE_MODE"] = "nofile"
        self.sh("start", "--role", "worker", "--name", "w", "--prompt", pw, "--cwd", self.work, "--wait", "1")
        self.assertNotEqual(self.row("w")["native_id"], self.row("w.1")["native_id"])
        import time; time.sleep(1.1)
        [os.utime(f) for f in glob.glob(os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], "*", self.row("w.1")["native_id"] + ".jsonl"))]
        self.sh("resume", "w", "--gap", "0", "-n", "--force")
        self.assertNotIn(self.row("w.1")["native_id"], self.out)
