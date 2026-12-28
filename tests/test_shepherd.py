"""Self-tests. No model is called: claude / opencode / codex / tmux are fakes in tests/fakes/.

Run: python3 -m unittest discover -s tests -v
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from shepherd import cli, config, registry  # noqa: E402

FAKES = os.path.join(HERE, "fakes")


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="shepherd-test-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.env0 = dict(os.environ)
        self.addCleanup(self._restore)
        bins = os.path.join(self.t, "bin")
        os.makedirs(bins)
        for tool in ("claude", "opencode", "codex"):
            p = os.path.join(bins, tool)
            with open(p, "w") as f:
                f.write('#!/bin/sh\nexec %s %s %s "$@"\n' % (sys.executable, os.path.join(FAKES, "fake_agent.py"), tool))
            os.chmod(p, 0o755)
            os.environ["SHEPHERD_BIN_" + tool.upper()] = p
        # never the real one a machine may have; test_hermes.py writes a fake there
        os.environ["SHEPHERD_BIN_HERMES"] = os.path.join(bins, "hermes.exe")
        tm = os.path.join(bins, "tmux")
        with open(tm, "w") as f:
            f.write('#!/bin/sh\nexec %s %s "$@"\n' % (sys.executable, os.path.join(FAKES, "fake_tmux.py")))
        os.chmod(tm, 0o755)
        os.environ.update({
            "SHEPHERD_TMUX": tm,
            "FAKE_TMUX_STATE": os.path.join(self.t, "tmux.json"),
            "FAKE_TMUX_CALLS": os.path.join(self.t, "tmux_calls.jsonl"),
            "FAKE_CALLS": os.path.join(self.t, "calls.jsonl"),
            "SHEPHERD_STATE_DIR": os.path.join(self.t, "state"),
            "SHEPHERD_CLAUDE_PROJECTS": os.path.join(self.t, "claude_projects"),
            "SHEPHERD_OPENCODE_DB": os.path.join(self.t, "opencode.db"),
            "SHEPHERD_OPENCODE_TABS": os.path.join(self.t, "opencode-tabs.json"),
            "SHEPHERD_OPENCODE_SERVICE": os.path.join(self.t, "opencode-service.json"),     # never the real one
            "CODEX_HOME": os.path.join(self.t, "codex"),
            "SHEPHERD_CONFIG": os.path.join(self.t, "config.json"),
            "FAKE_MODE": "good",
            "SHEPHERD_INBOX_AUTOSTART": "0",
        })
        os.environ.pop("SHEPHERD_NAME", None)
        os.environ.pop("SHEPHERD_ROLE", None)
        os.environ.pop("FAKE_LOG", None)
        os.environ.pop("FAKE_SEEN_MODEL", None)
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2}})
        self.work = os.path.join(self.t, "work")
        os.makedirs(self.work)

    def _restore(self):
        os.environ.clear()
        os.environ.update(self.env0)

    def write_config(self, cfg):
        with open(os.environ["SHEPHERD_CONFIG"], "w") as f:
            json.dump(cfg, f)

    def prompt(self, name, log=None, first=None, fname=None):
        log = log or os.path.join(self.t, "logs", "%s.md" % name)
        p = os.path.join(self.t, fname or ("%s.prompt.md" % name))
        with open(p, "w", encoding="utf-8") as f:
            f.write("%s. Do a fake task.\nLog: %s\n" % (first or "You are %s" % name, log))
        return p, log

    def sh(self, *argv):
        out, er = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(er):
            try:
                code = cli.main(list(argv))
            except SystemExit as e:
                code = e.code
        self.out, self.err = out.getvalue(), er.getvalue()
        return code

    def rows(self):
        return registry.load(config.load())

    def row(self, name):
        return registry.find(self.rows(), name)


class TestStart(Base):
    def test_claude_start_verified(self):
        p, log = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "w1", "--prompt", p, "--cwd", self.work), 0, self.err)
        r = self.row("w1")
        self.assertEqual(r["state"], "running")
        self.assertEqual(r["tool"], "claude")
        self.assertEqual(r["model"], "claude-opus-9")
        self.assertTrue(r["native_id"])
        self.assertEqual(r["log_path"], log)
        self.assertEqual(r["window"], cli.tmux_names(config.load(), "w1")[0] + ":w1")
        self.assertEqual(len(r["prompt_sha256"]), 64)
        call = json.loads(open(os.environ["FAKE_CALLS"]).read().splitlines()[-1])
        self.assertEqual(call["argv"][:4], ["--model", "opus", "--effort", "medium"])

    def test_opencode_start_verified(self):
        p, _ = self.prompt("w2")
        self.assertEqual(self.sh("start", "--role", "bulk", "--name", "w2", "--prompt", p, "--cwd", self.work), 0, self.err)
        r = self.row("w2")
        self.assertEqual((r["state"], r["model"]), ("running", "opencode-go/deepseek-v4.1-flash"))
        self.assertTrue(r["native_id"].startswith("ses_"))

    def test_second_window_goes_into_existing_session(self):
        for n in ("a1", "a2"):
            p, _ = self.prompt(n)
            self.assertEqual(self.sh("start", "--role", "worker", "--name", n, "--prompt", p, "--cwd", self.work), 0)
        calls = [json.loads(l)[0] for l in open(os.environ["FAKE_TMUX_CALLS"])]
        self.assertIn("new-session", calls)
        self.assertIn("new-window", calls)

    def test_other_sessions_are_not_mistaken(self):
        # someone else's session file in the same directory: first message differs
        p, _ = self.prompt("w3")
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], cli.re.sub(r"[^A-Za-z0-9]", "-", self.work))
        os.makedirs(d)
        with open(os.path.join(d, "mine.jsonl"), "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": "mine",
                                "message": {"role": "user", "content": "start w3 for me: You are w3"}}) + "\n")
        os.environ["FAKE_MODE"] = "nofile"
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "w3", "--prompt", p, "--cwd", self.work), 3)
        self.assertEqual(self.row("w3")["state"], "unverified")
        self.assertEqual(self.row("w3")["native_id"], "")

    def test_model_mismatch_is_reported(self):
        p, _ = self.prompt("w4")
        os.environ["FAKE_SEEN_MODEL"] = "claude-haiku-1"
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "w4", "--prompt", p, "--cwd", self.work), 3)
        r = self.row("w4")
        self.assertIn("model mismatch", r["note"])
        self.assertEqual(r["state"], "unverified")

    def test_role_override_and_dry_run(self):
        p, _ = self.prompt("w5")
        self.assertEqual(self.sh("start", "--role", "lead", "--model", "sonnet", "--name", "w5", "--prompt", p,
                                 "--cwd", self.work, "-n"), 0)
        self.assertIn("claude sonnet medium", self.out)
        self.assertEqual(self.rows(), [])

    def test_launcher_prefix_and_env_unset(self):
        self.write_config({"launcher_prefix": ["env", "WRAPPED_FOR={name}"], "start": {"wait_seconds": 5, "poll_seconds": 0.2}})
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
        p, _ = self.prompt("w6")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "w6", "--prompt", p, "--cwd", self.work), 0)
        calls = [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"]).read().splitlines()]
        shell = [c for c in calls if c[0] in ("new-session", "new-window")][-1][-1]   # start also captures the pane
        self.assertIn("-u CLAUDE_CODE_ENTRYPOINT", shell)
        self.assertIn("WRAPPED_FOR=w6", shell)


class TestBadInput(Base):
    def bad(self, *extra, expect="", name="b1", prompt=None):
        p = prompt or self.prompt(name)[0]
        calls = os.environ["FAKE_TMUX_CALLS"]
        before = open(calls).read().count("new-") if os.path.exists(calls) else 0
        code = self.sh("start", "--role", "lead", "--name", name, "--prompt", p, "--cwd", self.work, *extra)
        self.assertEqual(code, 2, self.out + self.err)
        self.assertIn(expect, self.err)
        self.assertIn("nothing started", self.err)
        after = open(calls).read().count("new-") if os.path.exists(calls) else 0
        self.assertEqual(before, after, "a tmux window was opened")

    def test_unknown_role(self):
        self.bad("--role", "nope", expect="unknown role")

    def test_unknown_tool(self):
        self.bad("--tool", "gpt", expect="unknown tool")

    def test_missing_prompt(self):
        self.bad(prompt=os.path.join(self.t, "none.md"), expect="not found")

    def test_empty_prompt(self):
        p = os.path.join(self.t, "e.md")
        open(p, "w").close()
        self.bad(prompt=p, expect="empty")

    def test_not_utf8(self):
        p = os.path.join(self.t, "g.md")
        open(p, "wb").write(b"You are b1 \x82\x82 Log: /x/b1.md\n")
        self.bad(prompt=p, expect="not UTF-8")

    def test_wrong_first_line(self):
        p, _ = self.prompt("b1", first="You are somebody-else")
        self.bad(prompt=p, expect="must start with")

    def test_no_log_path(self):
        p = os.path.join(self.t, "nolog.md")
        open(p, "w").write("You are b1. no log here.\n")
        self.bad(prompt=p, expect="no log path")

    def test_bad_cwd(self):
        p, _ = self.prompt("b1")
        code = self.sh("start", "--role", "lead", "--name", "b1", "--prompt", p, "--cwd", os.path.join(self.t, "nope"))
        self.assertEqual(code, 2)
        self.assertIn("working directory", self.err)

    def test_naming_pattern_and_suffix(self):
        self.write_config({"naming": {"pattern": r"^[a-z]+-\d{3}-", "tool_suffix": {"claude": "cc"}}})
        self.bad(expect="naming.pattern", name="b1")
        self.bad(expect="should end with -cc", name="ab-001-x")

    def test_duplicate_name(self):
        p, _ = self.prompt("d1")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "d1", "--prompt", p, "--cwd", self.work), 0)
        self.bad(expect="already registered", name="d1", prompt=p)
        self.assertEqual(self.sh("close", "d1"), 0)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "d1", "--prompt", p, "--cwd", self.work), 0)
        self.assertEqual(len([r for r in self.rows() if r["name"] == "d1"]), 2)

    def test_log_path_from_prompt_prefers_own_name(self):
        p = os.path.join(self.t, "two.md")
        open(p, "w").write("You are b1.\nsee log: /x/other.md for background\nLog: /y/2026_b1.md\n")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "b1", "--prompt", p, "--cwd", self.work, "-n"), 0)
        self.assertIn("log /y/2026_b1.md", self.out)


class TestStatusLsCloseEod(Base):
    def start(self, name, role="lead"):
        p, log = self.prompt(name)
        self.assertEqual(self.sh("start", "--role", role, "--name", name, "--prompt", p, "--cwd", self.work), 0, self.err)
        return log

    def test_status_reads_logs(self):
        l1, l2, l3 = self.start("s1"), self.start("s2"), self.start("s3")
        os.makedirs(os.path.dirname(l1), exist_ok=True)
        open(l1, "w").write("x\n[status 10:00] Delivered · files in place\n\n")
        open(l2, "w").write("[status 10:00] done · x\nthen more text\n")
        open(l3, "w").write("[status 10:01] finished · x\n")
        self.assertEqual(self.sh("status", "-v"), 0)
        self.assertEqual(self.row("s1")["state"], "done")
        self.assertEqual(self.row("s2")["state"], "done")       # the last status line counts, not the last line
        self.assertIn("unknown status word", self.out)
        self.assertIn("Delivered · files in place", self.out)

    def test_status_with_chinese_example_config(self):
        ex = json.load(open(os.path.join(os.path.dirname(HERE), "examples", "zh", "config.json"), encoding="utf-8"))
        ex["start"] = {"wait_seconds": 5, "poll_seconds": 0.2}
        ex.pop("launcher_prefix", None)
        self.write_config(ex)
        name = "甲Z-1118-卡999-自测-cc"
        log = os.path.join(self.t, "日志", "2026-11-18_%s.md" % name)
        p, _ = self.prompt(name, log=log, first="你是 %s，新开" % name)
        open(p, "w", encoding="utf-8").write("你是 %s，新开。做个假活。\n【固定尾段】日志 %s；\n" % (name, log))
        self.assertEqual(self.sh("start", "--role", "lead", "--name", name, "--prompt", p, "--cwd", self.work), 0, self.err)
        os.makedirs(os.path.dirname(log))
        stuck = next(k for k, v in ex["status"]["aliases"].items() if v == "stuck")   # the example's word
        open(log, "w", encoding="utf-8").write("【状态 10:00】%s · 要人定\n" % stuck)
        self.sh("status")
        self.assertEqual(self.row(name)["state"], "stuck")
        self.assertEqual(self.row(name)["window"].split(":")[1], "甲Z-卡999")

    def test_ls_formats(self):
        self.start("l1")
        self.start("l2", role="bulk")
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("l1", self.out)
        self.assertEqual(self.sh("ls", "--md"), 0)
        self.assertTrue(self.out.startswith("| name |"))
        self.assertEqual(self.sh("ls", "--tsv"), 0)
        self.assertEqual(self.out.splitlines()[0].split("\t"), registry.FIELDS)
        self.assertEqual(len(self.out.splitlines()), 3)

    def test_close_and_ls_all(self):
        self.start("c1")
        self.assertEqual(self.sh("close", "c1"), 0)
        self.assertIn("window closed", self.out)
        r = self.row("c1")
        self.assertEqual(r["state"], "closed")
        self.assertTrue(r["ended"])
        self.sh("ls")
        self.assertNotIn("c1", self.out)
        self.sh("ls", "--all")
        self.assertIn("c1", self.out)
        self.assertEqual(self.sh("close", "nobody"), 2)

    def test_eod(self):
        self.start("e1")
        self.start("e2")
        self.sh("close", "e2")
        sess = cli.tmux_names(config.load(), "x")[0]
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        st[sess].append("stray-window")
        json.dump(st, open(os.environ["FAKE_TMUX_STATE"], "w"))
        loop = subprocess.Popen(["sh", "-c", "until false; do sleep 7; done"])
        self.addCleanup(loop.kill)
        time.sleep(0.2)
        self.assertEqual(self.sh("eod"), 0)
        self.assertIn("live sessions (1)", self.out)
        self.assertIn("e1", self.out)
        self.assertIn(sess + ":stray-window", self.out)
        self.assertIn("until false", self.out)
        self.assertIn("not delivered yet (1)", self.out)

    def test_registry_lock_parallel_writers(self):
        cfg = config.load()
        code = ("import sys; sys.path.insert(0, %r)\nfrom shepherd import config, registry\n"
                "cfg = config.load()\nfor i in range(25):\n"
                "    with registry.locked(cfg) as rows:\n"
                "        rows.append({'name': '%%s-%%d' %% (sys.argv[1], i), 'state': 'running'})\n") % os.path.dirname(HERE)
        ps = [subprocess.Popen([sys.executable, "-c", code, "p%d" % k]) for k in range(4)]
        for p in ps:
            p.wait()
        self.assertEqual(len(registry.load(cfg)), 100)


class TestRun(Base):
    def run_(self, name, tool, *extra):
        p, log = self.prompt(name)
        os.environ["FAKE_LOG"] = log
        return self.sh("run", "--tool", tool, "--name", name, "--prompt", p, "--cwd", self.work, *extra)

    def test_claude_good(self):
        self.assertEqual(self.run_("h1", "claude"), 0, self.err)
        r = self.row("h1")
        self.assertEqual((r["state"], r["native_id"], r["window"]), ("done", "fake-cc-1", "headless"))
        self.assertTrue(r["ended"])

    def test_codex_fix_once(self):
        os.environ["FAKE_MODE"] = "fix"
        self.assertEqual(self.run_("h2", "codex"), 0, self.err)
        calls = [json.loads(l) for l in open(os.environ["FAKE_CALLS"])]
        self.assertEqual(len(calls), 2)
        a = calls[1]["argv"]
        self.assertEqual(a[:2], ["exec", "resume"])
        self.assertIn("fake-codex-1", a)
        self.assertIn('sandbox_mode="workspace-write"', a)
        self.assertIn("fix1", self.row("h2")["note"])

    def test_opencode_never(self):
        os.environ["FAKE_MODE"] = "never"
        self.assertEqual(self.run_("h3", "opencode"), 3)
        r = self.row("h3")
        self.assertEqual((r["state"], r["native_id"]), ("stuck", "ses_fake1"))

    def test_agent_reports_stuck(self):
        os.environ["FAKE_MODE"] = "stuck"
        self.assertEqual(self.run_("h4", "claude"), 3)
        self.assertIn("reported by the agent", self.row("h4")["note"])

    def test_fail_no_resume(self):
        os.environ["FAKE_MODE"] = "fail"
        self.assertEqual(self.run_("h5", "claude"), 1)
        self.assertEqual(len(open(os.environ["FAKE_CALLS"]).read().splitlines()), 1)
        self.assertEqual(self.row("h5")["state"], "failed")

    def test_timeout(self):
        os.environ["FAKE_MODE"] = "hang"
        self.assertEqual(self.run_("h6", "claude", "--timeout", "1"), 1)
        self.assertIn("timeout", self.row("h6")["note"])

    def test_limit_and_stale_locks(self):
        d = os.path.join(os.environ["SHEPHERD_STATE_DIR"], "locks")
        os.makedirs(d)
        s1 = subprocess.Popen(["sleep", "30"])
        self.addCleanup(s1.kill)
        open(os.path.join(d, str(s1.pid)), "w").close()
        open(os.path.join(d, "999999"), "w").close()   # dead pid: cleaned
        self.assertEqual(self.run_("h7", "claude", "--limit", "1"), 2)
        self.assertIn("already running", self.err)
        s1.kill(); s1.wait()
        self.assertEqual(self.run_("h7", "claude", "--limit", "1", "-n"), 0)
        self.assertEqual(os.listdir(d), [])

    def test_check(self):
        log = os.path.join(self.t, "c.md")
        self.assertEqual(self.sh("check", "--log", log), 1)
        open(log, "w").write("x\n[status 9:05] waiting for lead · decide A or B\n")
        self.assertEqual(self.sh("check", "--log", log), 0)
        self.assertIn("ok · waiting", self.out)

class TestResume(Base):
    """After a reboot tmux is empty; resume reopens sessions by native id in their own cwd."""

    def start(self, name, role="lead", mode="good"):
        os.environ["FAKE_MODE"] = mode
        p, log = self.prompt(name)
        self.sh("start", "--role", role, "--name", name, "--prompt", p, "--cwd", self.work)
        os.environ["FAKE_MODE"] = "good"
        return log

    def reboot(self):
        os.remove(os.environ["FAKE_TMUX_STATE"])

    def tmux_calls(self):
        return [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"])]

    def test_claude_and_opencode_resume_by_id(self):
        self.start("r1")
        self.start("r2", role="bulk")
        ids = {n: self.row(n)["native_id"] for n in ("r1", "r2")}
        self.reboot()
        os.environ["VSCODE_IPC_HOOK_CLI"] = "/tmp/vscode-ipc-gone.sock"
        self.assertEqual(self.sh("resume", "--all-live", "--gap", "0"), 0, self.err)
        shells = [c[-1] for c in self.tmux_calls() if c[0] in ("new-session", "new-window")][-2:]
        self.assertIn("claude --resume " + ids["r1"], shells[0])
        self.assertIn("--model claude-opus-9", shells[0])   # the model actually seen at start
        self.assertIn("--session " + ids["r2"], shells[1])
        for sh_ in shells:
            self.assertIn("-u VSCODE_IPC_HOOK_CLI", sh_)
        cwd = [c[c.index("-c") + 1] for c in self.tmux_calls() if c[0] in ("new-session", "new-window")][-1]
        self.assertEqual(cwd, self.work)
        self.assertIn("resumed", self.row("r1")["note"])
        self.assertEqual(self.row("r1")["state"], "running")

    def test_no_id_found_later_from_session_file(self):
        # start was not verified (no session file in time); the file shows up later
        self.start("r3", mode="nofile")
        self.assertEqual(self.row("r3")["native_id"], "")
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], cli.re.sub(r"[^A-Za-z0-9]", "-", self.work))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "late.jsonl"), "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": "late-id",
                                "message": {"role": "user", "content": "You are r3. Do a fake task."}}) + "\n")
        self.reboot()
        self.assertEqual(self.sh("resume", "r3", "--gap", "0"), 0, self.err)
        self.assertEqual(self.row("r3")["native_id"], "late-id")

    def test_no_id_is_listed_not_guessed(self):
        self.start("r4", mode="nofile")
        self.start("r5")
        self.reboot()
        self.assertEqual(self.sh("resume", "--all-live", "--gap", "0"), 4)     # loud, own exit code
        first = self.out.splitlines()[0]
        self.assertIn("CANNOT RESUME 1", first)
        self.assertIn("r4 · claude · no native id registered, none found", self.out)
        self.assertIn("shepherd backfill r4", self.out)
        self.assertIn("resumed r5", self.out)

    def test_skip_done_and_open_windows_and_batch(self):
        for n in ("b1", "b2", "b3"):
            self.start(n)
        self.sh("close", "b3")
        self.assertEqual(self.sh("resume", "--all-live", "--gap", "0"), 3)      # windows still open
        self.assertIn("still open", self.err)
        self.reboot()
        self.assertEqual(self.sh("resume", "--all-live", "--gap", "0", "--max", "1"), 3)
        self.assertIn("resumed b1", self.out)
        self.assertIn("b2 not resumed: over resume.max_batch 1", self.err)
        self.assertNotRegex(self.out + self.err, r"\bb3\b")

    def test_nudge_and_dry_run(self):
        log = self.start("n1")
        self.reboot()
        self.assertEqual(self.sh("resume", "n1", "-n"), 0)
        self.assertIn("would resume n1", self.out)
        self.assertFalse(os.path.exists(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(self.sh("resume", "n1", "--gap", "0", "--nudge", "--nudge-wait", "0"), 0, self.err)
        sends = [c for c in self.tmux_calls() if c[0] == "send-keys"]
        self.assertIn(log, sends[0][-1])
        self.assertEqual(sends[1][-1], "Enter")

    def test_bad_input(self):
        self.assertEqual(self.sh("resume"), 2)
        self.assertEqual(self.sh("resume", "nobody"), 2)
        self.assertIn("not registered", self.err)


if __name__ == "__main__":
    unittest.main()
