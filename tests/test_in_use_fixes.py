"""Self-tests: the window a tool itself works with, no false not-delivered, no stale unverified,
Remote Control for worker sessions. No model is called."""
import json
import os
import re
import sqlite3
import sys
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D  # noqa: E402
from shepherd import adapters, config, dispatch, registry, usage  # noqa: E402

M = "claude-opus-9"


class W(D):
    def setUp(self):
        super().setUp()
        for k in ("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "CLAUDE_CODE_DISABLE_1M_CONTEXT", "DISABLE_AUTO_COMPACT"):
            os.environ.pop(k, None)

    def put(self, rel, data):
        p = os.path.join(self.t, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def catalog(self, full=1000000, auto=400000):
        self.put("cache/model-catalog/a-cc.json", {"catalog": {"config": {"models": [
            {"id": M, "runtime": {"max_input_tokens": full}}]}}})
        if auto:
            self.put(".claude.json", {"cachedFlags": {"some_flag": {"windows": {M: auto}}}})

    def win(self, model=M, tool="claude", tokens=None, **over):
        cfg = self.cfg(**over)
        return usage.window_for(cfg, model, tool, {"cwd": self.work, "native_id": "sid"}, tokens)[0]

    def transcript(self, sid):
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, sid + ".jsonl")

    def line(self, sid, kind, **msg):
        with open(self.transcript(sid), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": kind, "sessionId": sid, "message": dict(msg, role=kind)}) + "\n")

    def answer(self, sid, model=M, tokens=1000):
        self.line(sid, "assistant", model=model, usage={"input_tokens": tokens})


class TestWindow(W):
    def test_claude_auto_compact_window_is_the_measure(self):
        self.catalog()
        self.assertEqual(self.win(), 400000)
        self.assertEqual(self.win(tokens=450000), 1000000)       # resumed past it: the full window until it compacts

    def test_claude_own_settings(self):
        self.catalog()
        self.put("settings.json", {"autoCompactWindow": 300000})
        self.assertEqual(self.win(), 300000)
        self.put("settings.json", {"autoCompactWindow": 300000, "modelSettings": {M: {"autoCompactWindow": "1M"}}})
        self.assertEqual(self.win(), 1000000)
        self.put("work/.claude/settings.json", {"autoCompactWindow": 500000})
        self.assertEqual(self.win(), 500000)
        self.assertEqual(self.win(adapters={"claude": {"args": ["--autocompact", "600"]}}), 600000)
        os.environ["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = "200000"
        self.assertEqual(self.win(), 200000)

    def test_claude_auto_compact_off_and_1m_off(self):
        self.catalog()
        self.put("settings.json", {"autoCompactEnabled": False})
        self.assertEqual(self.win(), 1000000)
        self.put("settings.json", {"env": {"CLAUDE_CODE_DISABLE_1M_CONTEXT": "1"}})
        self.assertEqual(self.win(), 200000)

    def test_claude_not_readable_falls_back_to_the_config(self):
        self.assertEqual(self.win(), 0)                          # nothing on disk
        self.catalog(auto=0)
        self.assertEqual(self.win(), 0)                          # full window alone would mislead
        self.assertEqual(self.win(usage={"context_window": {"claude-opus-*": 350000}}), 350000)
        self.catalog(full=200000, auto=0)
        self.assertEqual(self.win(), 200000)                     # compacts at its full window

    def test_a_window_that_is_no_number_is_not_read(self):
        for bad in ("1M", "", {"value": 1000000}, [1000000], True, None, -5, float("nan"), float("inf")):
            self.catalog(full=bad)
            self.assertEqual(self.win(), 0, repr(bad))
            self.assertEqual(self.win(usage={"context_window": {"claude-opus-*": "350k"}}), 350000, repr(bad))
        self.put("cache/model-catalog/b-older.json", {"models": [{"id": M, "runtime": {"max_input_tokens": 1000000}}]})
        os.utime(os.path.join(self.t, "cache/model-catalog/b-older.json"), (1, 1))
        self.assertEqual(self.win(), 400000)                     # the next file that has one

    def test_bad_window_or_tokens_never_stop_usage_and_doctor(self):
        self.reg("a")
        self.answer("sid-a")
        for bad in ("1M", {"value": 1}):
            self.catalog(full=bad)
            self.assertEqual(self.sh("usage"), 0, self.err)
            self.assertIn("unknown window", self.out)
            self.sh("doctor")
            self.assertIn("context window not known for: %s " % M, self.out)
        self.line("sid-a", "assistant", model=M, usage={"input_tokens": "many", "output_tokens": {"n": 1}})
        self.assertEqual(self.sh("usage"), 0, self.err)

    def test_over_the_tools_number_the_config_counts(self):
        self.catalog(full=200000, auto=0)
        self.assertEqual(self.win(tokens=250000), 200000)        # nothing configured: reported as over it
        for n, want in ((180000, 200000), (240000, 200000), (500000, 500000)):
            self.assertEqual(self.win(tokens=250000, usage={"context_window": {"claude-opus-*": n}}), want)
        self.assertEqual(self.win(tokens=150000, usage={"context_window": {"claude-opus-*": 500000}}), 200000)

    def test_the_tools_number_comes_before_the_config(self):
        self.catalog()
        self.assertEqual(self.win(usage={"context_window": {"claude-opus-*": 200000}}), 400000)

    def test_broken_pattern_is_no_crash(self):
        self.assertEqual(self.win(usage={"context_window": {"*opus*": 5, "(": 6}}), 5)

    def test_codex_session_file(self):
        os.environ["CODEX_HOME"] = os.path.join(self.t, "codex")
        ev = lambda t, p: json.dumps({"type": t, "payload": p}) + "\n"  # noqa: E731
        tok = lambda n: ev("event_msg", {"type": "token_count", "info": {  # noqa: E731
            "total_token_usage": {"total_tokens": 999999}, "last_token_usage": {"total_tokens": n},
            "model_context_window": 258400}})
        self.put("codex/sessions/2026/01/02/rollout-x-sid-cx.jsonl",
                 ev("turn_context", {"model": "gpt-x"}) + tok(1000) + tok(129200)
                 + ev("event_msg", {"type": "token_count", "info": None}))
        self.reg("cx", tool="codex")
        u = usage.measure(config.load(), registry.find(registry.load(config.load()), "cx"))
        self.assertEqual((u["tokens"], u["window"], u["model"], u["pct"]), (129200, 258400, "gpt-x", 0.5))

    def test_opencode_list_in_its_database(self):
        db = os.environ["SHEPHERD_OPENCODE_DB"]
        c = sqlite3.connect(db)
        c.execute("create table kv (key text, value text)")
        c.execute("insert into kv values ('models-dev:catalog', ?)", (json.dumps({"body": json.dumps(
            {"go": {"models": {"m": {"limit": {"context": 262144}}}}})}),))
        c.commit()
        c.close()
        self.assertEqual(self.win("go/m", "opencode"), 262144)

    def test_doctor_says_once_what_to_set(self):
        for n in ("a", "b"):
            self.reg(n)
            self.answer("sid-" + n)
        self.sh("doctor")
        self.assertEqual(self.out.count("context window not known for: %s " % M), 1)
        self.assertIn('{"context_window": {"claude-opus-*": 200000}}', self.out)
        self.catalog()
        self.sh("doctor")
        self.assertNotIn("context window not known", self.out)


class TestDelivered(W):
    def test_queued_after_the_second_enter(self):
        os.environ.update(FAKE_TMUX_SUBMIT="second", FAKE_TMUX_QUEUE="1")
        self.reg("b1")
        # the box is not recognised, so the first look does not see that the Enter was lost
        with mock.patch.object(dispatch, "input_box", return_value=None):
            self.assertEqual(self.sh("send", "b1", "--text", "waits in the queue"), 0, self.out)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "queued")
        self.assertIn("second Enter", d["note"])

    def test_registered_with_the_id_of_the_session_before(self):
        self.reg("b2")
        live = "sid-live"
        self.line(live, "user", content="You are b2, new. Do it.")
        self.line("sid-other", "user", content="You are b20, new. Do it.")
        p = os.environ["FAKE_TMUX_STATE"]
        st = json.load(open(p))
        st["_transcripts"]["agents:b2"]["path"] = self.transcript(live)
        json.dump(st, open(p, "w"))
        self.assertEqual(self.sh("send", "b2", "--text", "to the live one"), 0, self.out)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "verified")
        self.assertIn("corrected", d["note"])
        self.assertEqual(self.row("b2")["native_id"], live)

    def test_restart_under_the_same_name_gets_the_new_id(self):
        p, _ = self.prompt("r1")
        a = ("start", "--role", "worker", "--name", "r1", "--prompt", p, "--cwd", self.work)
        self.assertEqual(self.sh(*a), 0, self.err)
        old = self.row("r1")["native_id"]
        registry.update(config.load(), "r1", state="closed")
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        json.dump({k: v for k, v in st.items() if k.startswith("_")}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        t = time.time() + 5                            # its last lines were written just now
        os.utime(self.transcript(old), (t, t))
        self.assertEqual(self.sh(*a, "--force"), 0, self.err)
        self.assertNotEqual(self.row("r1")["native_id"], old)


class TestSettled(W):
    def stale(self, name, note):
        self.reg(name, state="unverified")
        registry.update(config.load(), name, model="<synthetic>", note=note)

    def test_delivery_clears_unverified(self):
        self.stale("s1", "model mismatch: wanted opus-9, saw <synthetic>")
        self.answer("sid-s1")
        self.answer("sid-s1", model="<synthetic>", tokens=0)
        self.assertEqual(self.sh("send", "s1", "--text", "hello"), 0, self.out)
        r = self.row("s1")
        self.assertEqual((r["state"], r["model"]), ("running", M))
        self.assertNotIn("mismatch", r["note"])
        self.sh("ls")
        self.assertNotIn("unverified", self.out)
        self.assertNotIn("synthetic", self.out)

    def test_a_real_mismatch_stays(self):
        self.stale("s2", "model mismatch: wanted sonnet, saw <synthetic>")
        self.answer("sid-s2")
        self.assertEqual(self.sh("send", "s2", "--text", "hello"), 0, self.out)
        r = self.row("s2")
        self.assertEqual((r["state"], r["model"]), ("unverified", M))
        self.assertIn("wanted sonnet, saw %s" % M, r["note"])

    def test_not_delivered_changes_nothing(self):
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.stale("s3", "model mismatch: wanted opus-9, saw <synthetic>")
        self.answer("sid-s3")
        self.assertEqual(self.sh("send", "s3", "--text", "never arrives"), 3)
        self.assertEqual(self.row("s3")["state"], "unverified")

    def test_synthetic_is_not_a_model(self):
        self.line("sid-x", "user", content="You are x, new.")
        self.answer("sid-x", model="<synthetic>")
        ad = adapters.get(config.load(), "claude")
        self.assertEqual(ad.find_session(self.work, "You are x", 0)["model"], "")
        self.answer("sid-x")
        self.assertEqual(ad.find_session(self.work, "You are x", 0)["model"], M)


class TestWorkerRemoteControl(W):
    def start(self, name="w1", role="worker"):
        p, _ = self.prompt(name)
        self.assertEqual(self.sh("start", "-n", "--role", role, "--name", name, "--prompt", p, "--cwd", self.work),
                         0, self.err)
        return "--remote-control " + name in self.out

    def test_start(self):
        self.assertFalse(self.start())
        self.cfg(start={"remote_control": True})
        self.assertTrue(self.start())
        self.cfg(start={"remote_control": True}, roles={"worker": {"remote_control": False}})
        self.assertFalse(self.start())
        self.cfg(roles={"worker": {"remote_control": True}})
        self.assertTrue(self.start())

    def test_resume_and_doctor(self):
        self.reg("r1", window="gone:r1")
        self.line("sid-r1", "user", content="You are r1")
        self.sh("resume", "-n", "r1")
        self.assertNotIn("--remote-control", self.out)
        self.cfg(start={"remote_control": True})
        self.sh("resume", "-n", "r1")
        self.assertIn("--remote-control r1 --resume sid-r1", self.out)
        self.sh("doctor")
        self.assertIn("remote control for role worker", self.out)
        self.assertNotIn("remote control for role operator", self.out)       # it has its own key


if __name__ == "__main__":
    import unittest
    unittest.main()
