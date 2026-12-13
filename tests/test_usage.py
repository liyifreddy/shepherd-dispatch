"""Self-tests for open-075: bad names exit 2, send -n, shepherd usage. No model is called."""
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D  # noqa: E402
from test_shepherd import Base  # noqa: E402
from shepherd import config, registry  # noqa: E402


class TestBadName(Base):
    def test_window_template_field_missing_exits_2(self):
        # Name passes the (empty) pattern, but the window template wants groups it cannot give.
        self.write_config({"tmux": {"window": "{code}-{card}"}})
        p, _ = self.prompt("plain1")
        code = self.sh("start", "-n", "--role", "worker", "--name", "plain1", "--prompt", p, "--cwd", self.work)
        self.assertEqual(code, 2)
        self.assertIn("plain1", self.err)
        self.assertIn("tmux.window", self.err)
        self.assertNotIn("Traceback", self.err + self.out)
        self.assertIsNone(self.row("plain1"))

    def test_optional_groups_not_matched_exits_2(self):
        self.write_config({"naming": {"pattern": r"^(?:(?P<code>[a-z]+)-(?P<card>\d+)-)?"},
                           "tmux": {"window": "{code}-{card}"}})
        p, _ = self.prompt("zz")
        self.assertEqual(self.sh("start", "-n", "--role", "worker", "--name", "zz", "--prompt", p,
                                 "--cwd", self.work), 2)
        self.assertIn("no field", self.err)

    def test_good_name_still_fills_template(self):
        self.write_config({"naming": {"pattern": r"^(?P<code>[a-z]+)-(?P<card>\d+)-"},
                           "tmux": {"window": "{code}-{card}"}})
        p, _ = self.prompt("ab-12-x")
        self.assertEqual(self.sh("start", "-n", "--role", "worker", "--name", "ab-12-x", "--prompt", p,
                                 "--cwd", self.work), 0, self.err)
        self.assertIn(":ab-12", self.out)


class TestSendDryRun(D):
    def calls(self):
        p = os.environ["FAKE_TMUX_CALLS"]
        if not os.path.exists(p):
            return []
        return [json.loads(l) for l in open(p) if l.strip()]

    def test_dry_run_pastes_nothing(self):
        self.reg("s1")
        self.assertEqual(self.sh("send", "-n", "s1", "--text", "hello dry", "--from", "op"), 0, self.err)
        self.assertIn("window agents:s1", self.out)
        self.assertIn("hello dry", self.out)
        self.assertIn("op -> s1", self.out)
        m = re.search(r"id #(\w+)", self.out)
        self.assertTrue(m)
        self.assertIn("look for %r" % m.group(1), self.out)
        flat = json.dumps(self.calls())
        for verb in ("paste-buffer", "load-buffer", "send-keys"):
            self.assertNotIn(verb, flat)
        self.assertEqual(self.deliveries(), [])

    def test_dry_run_refuses_like_send(self):
        self.reg("c1", state="closed")
        self.assertEqual(self.sh("send", "-n", "c1", "--text", "hi"), 2)
        self.assertEqual(self.sh("send", "-n", "nobody", "--text", "hi"), 2)
        self.assertEqual(self.deliveries(), [])


class TestUsage(D):
    def claude_file(self, name):
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        return os.path.join(d, "sid-%s.jsonl" % name)

    def add_claude_usage(self, name, tokens, model="claude-opus-9"):
        with open(self.claude_file(name), "a") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "x"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {
                "role": "assistant", "model": model,
                "usage": {"input_tokens": 10, "cache_read_input_tokens": tokens - 20,
                          "cache_creation_input_tokens": 5, "output_tokens": 5}}}) + "\n")

    def add_opencode_tokens(self, name, total):
        c = sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"])
        c.execute("create table if not exists message (id text, session_id text, time_created int, data text)")
        c.execute("insert into message values (?,?,?,?)", ("m1", "sid-" + name, 1, json.dumps(
            {"role": "assistant", "providerID": "p", "modelID": "m-small",
             "tokens": {"input": total - 100, "output": 50, "reasoning": 0, "cache": {"read": 50, "write": 0}}})))
        c.commit()
        c.close()

    def windows_cfg(self, **usage):
        u = {"context_window": {r"^claude-opus-9$": 200000, r"^p/m-small$": 200000}}
        u.update(usage)
        self.write_config(dict(self.cfg_over(), usage=u))

    def setUp(self):
        super().setUp()
        self.windows_cfg()

    def test_levels_and_advice(self):
        self.reg("low")
        self.add_claude_usage("low", 50000)
        self.reg("warn")
        self.add_claude_usage("warn", 165000)
        self.reg("full")
        self.add_claude_usage("full", 185000)
        self.reg("big1m")
        self.add_claude_usage("big1m", 185000, model="claude-opus-9[1m]")
        self.assertEqual(self.sh("usage"), 3, self.err)
        lines = {l.split()[0] if not l.startswith("!") else l.split()[1]: l for l in self.out.splitlines()[1:]}
        self.assertIn(" 25 ", lines["low"])
        self.assertIn("write the hand-over", lines["warn"])
        self.assertTrue(lines["warn"].startswith("! "))
        self.assertTrue(lines["full"].startswith("!! "))
        self.assertIn("start a fresh session", lines["full"])
        self.assertIn("1000k", lines["big1m"])
        self.assertIn(" 18 ", lines["big1m"])

    def test_all_quiet_exits_0(self):
        self.reg("q1")
        self.add_claude_usage("q1", 1000)
        self.assertEqual(self.sh("usage"), 0, self.err)

    def test_estimate_from_file_size(self):
        self.windows_cfg(default_window=200000)
        self.reg("e1")
        with open(self.claude_file("e1"), "a") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "z" * 80000}}) + "\n")
        self.sh("usage", "e1")
        self.assertIn("est", self.out)
        self.assertIn("~10k", self.out)

    def test_opencode_tokens(self):
        self.reg("o1", tool="opencode")
        self.add_opencode_tokens("o1", 170000)
        self.sh("usage", "o1")
        self.assertIn("p/m-small", self.out)
        self.assertIn(" 85 ", self.out)

    def test_unknown_window_is_said_not_guessed(self):
        self.write_config(self.cfg_over())                 # no window known for claude-opus-9
        self.reg("u1")
        self.add_claude_usage("u1", 265000)
        self.assertEqual(self.sh("usage", "u1"), 0, self.err)
        line = self.out.splitlines()[1]
        self.assertIn("265k / unknown window", line)
        self.assertIn("set usage.context_window", line)
        self.assertNotIn("%", line.split("unknown window", 1)[1].split("set usage")[0].replace("?", ""))
        self.assertFalse(line.startswith("!"))

    def test_over_the_window_means_the_window_is_wrong(self):
        # 12-13: an Opus session showed 265k / 200k = 133%
        self.reg("o9")
        self.add_claude_usage("o9", 265000)
        self.sh("usage", "o9")
        line = self.out.splitlines()[1]
        self.assertIn("265k / unknown window", line)
        self.assertIn("over the 200k from usage.context_window", line)
        self.assertNotIn("133", line)

    def test_context_window_per_model_and_thresholds(self):
        self.windows_cfg(context_window={r"^claude-opus-9$": 1000000})
        self.reg("a")
        self.add_claude_usage("a", 265000)
        self.reg("b")
        self.add_claude_usage("b", 810000)
        self.reg("c")
        self.add_claude_usage("c", 905000)
        self.assertEqual(self.sh("usage"), 3, self.err)
        lines = {l.split()[0] if not l.startswith("!") else l.split()[1]: l for l in self.out.splitlines()[1:]}
        self.assertIn("265k / 1000k", lines["a"])
        self.assertIn(" 26 ", lines["a"])
        self.assertTrue(lines["b"].startswith("! "))         # 81% of the real window
        self.assertTrue(lines["c"].startswith("!! "))        # 90.5%

    def test_opencode_window_from_its_models_list(self):
        # 12-12: a DeepSeek V4.1 Flash session at 817k was shown against 200k (409%)
        models = os.path.join(self.t, "models.json")
        with open(models, "w") as f:
            json.dump({"go": {"models": {"m-big": {"limit": {"context": 1048576, "output": 1000}}}},
                       "other": {"models": {"m-big": {"limit": {"context": 1048576}}}}}, f)
        self.write_config(dict(self.cfg_over(), usage={"opencode_models": models}))
        self.reg("ob", tool="opencode")
        c = sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"])
        c.execute("create table if not exists message (id text, session_id text, time_created int, data text)")
        c.execute("insert into message values (?,?,?,?)", ("m1", "sid-ob", 1, json.dumps(
            {"role": "assistant", "providerID": "go", "modelID": "m-big",
             "tokens": {"input": 817000, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}})))
        c.commit()
        c.close()
        self.sh("usage", "ob")
        line = self.out.splitlines()[1]
        self.assertIn("817k / 1049k", line)
        self.assertIn(" 78 ", line)

    def test_error_counts(self):
        log = self.reg("err1")
        self.add_claude_usage("err1", 1000)
        self.write(log, "[status 10:00] stuck · waiting for key\nsent back by lead: wrong table\n"
                        "[status 10:30] running · again\nCorrection: path was wrong\n")
        self.assertEqual(self.sh("usage", "err1"), 3)
        line = self.out.splitlines()[1]
        self.assertIn("repeated mistakes", line)
        cells = re.split(r"\s{2,}", line)
        self.assertEqual(cells[5:7], ["1", "2"])

    def test_zh_keywords_from_config(self):
        self.write_config(dict(self.cfg_over(), usage={"context_window": {"claude-opus-9$": 200000}, "stuck_keywords": ["受阻"], "sent_back_keywords": ["退回", "更正"]}))
        log = self.reg("z1")
        self.add_claude_usage("z1", 1000)
        self.write(log, "状态：受阻 · 等钥\n负责人退回：表错\n更正：路径\n")
        self.assertEqual(self.sh("usage", "z1"), 3)

    def cfg_over(self):
        return {"send": {"verify_seconds": 0.3, "poll_seconds": 0.05, "enter_delay": 0}}

    def test_closed_left_out_unless_all(self):
        self.reg("done1", state="closed")
        self.sh("usage")
        self.assertNotIn("done1", self.out)
        self.sh("usage", "--all", "--md")
        self.assertIn("| done1 |", self.out)

    def test_unknown_name_exits_2(self):
        self.assertEqual(self.sh("usage", "ghost"), 2)
