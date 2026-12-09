"""First-time setup (`shepherd init`, `shepherd op` with no config), the probe, and one looping inbox.
Fakes only: agent CLIs are shell wrappers around tests/fakes/fake_agent.py that also answer --version."""
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

from test_shepherd import FAKES, Base, cli, config, registry
from test_dispatch import FAST
from test_review_cases import wire
from shepherd import dispatch, firstrun, i18n

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class FirstBase(Base):
    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.t, "home")
        os.makedirs(self.home)
        self.bins = os.path.join(self.t, "pbin")
        os.makedirs(self.bins)
        for tool in ("claude", "opencode", "codex"):
            self.fake(tool)
        sysbin = os.path.join(self.t, "sysbin")                # sh and env only, so no real agent CLI is found
        os.makedirs(sysbin)
        for b in ("sh", "env"):
            os.symlink(shutil.which(b), os.path.join(sysbin, b))
        os.environ.update({"HOME": self.home, "PATH": self.bins + os.pathsep + sysbin, "SHEPHERD_OP_NOEXEC": "1"})
        self.cfgpath = os.path.join(self.home, ".config", "shepherd", "config.json")
        os.environ["SHEPHERD_CONFIG"] = self.cfgpath           # not there yet: first time
        os.remove(os.path.join(self.t, "config.json"))

    def fake(self, tool, version_rc=0):
        p = os.path.join(self.bins, tool)
        with open(p, "w") as f:
            f.write('#!/bin/sh\nif [ "$1" = "--version" ]; then echo "%s 1.0 (fake)"; exit %d; fi\n'
                    'exec %s %s %s "$@"\n' % (tool, version_rc, sys.executable, os.path.join(FAKES, "fake_agent.py"), tool))
        os.chmod(p, 0o755)
        os.environ["SHEPHERD_BIN_" + tool.upper()] = p

    def gone(self, tool):
        os.environ["SHEPHERD_BIN_" + tool.upper()] = os.path.join(self.t, "nowhere", tool)

    def stdin(self, text):
        old = sys.stdin
        sys.stdin = io.StringIO(text)
        self.addCleanup(setattr, sys, "stdin", old)

    def conf(self):
        with open(self.cfgpath, encoding="utf-8") as f:
            return json.load(f)


class TestDefaults(FirstBase):
    def test_defaults_in_three_languages(self):
        for lang in i18n.LANGS:
            if os.path.exists(self.cfgpath):
                os.remove(self.cfgpath)
            self.assertEqual(self.sh("init", "--defaults", "--lang", lang), 0, self.err)
            P = i18n.pack(lang)
            self.assertIn(P["next_op"], self.out)
            self.assertIn(P["probe_title"], self.out)
            cfg = config.load()
            self.assertEqual(set(cfg["roles"]), {"operator", "worker"})          # lead / bulk removed
            self.assertEqual(cfg["roles"]["worker"]["tool"], "claude")
            self.assertEqual(cfg["setup"]["stage"], "done")
            for w in P["words"]:
                self.assertIsNotNone(config.state_of(cfg, w), (lang, w))
            d = os.path.dirname(self.cfgpath)
            for fn in ("launch-operator.md", "handover-checklist.md", "launch-worker.md"):
                self.assertTrue(os.path.isfile(os.path.join(d, fn)), fn)
            self.assertEqual(cfg["operator"]["prompt_template"], os.path.join(d, "launch-operator.md"))
            # the status example of the language is a status line in its own config
            line = P["status_example"]
            self.assertTrue(re.search(cfg["status"]["line_re"], line), (lang, line))

    def test_defaults_refuses_an_existing_config_unless_forced(self):
        self.assertEqual(self.sh("init", "--defaults"), 0, self.err)
        self.assertEqual(self.sh("init", "--defaults", "--lang", "de"), 2)
        self.assertIn("already", self.err)
        self.assertEqual(self.sh("init", "--defaults", "--lang", "de", "--force"), 0, self.err)
        self.assertEqual(self.conf()["lang"], "de")
        self.assertTrue([f for f in os.listdir(os.path.dirname(self.cfgpath)) if ".bak-" in f])

    def test_opencode_only_gets_its_own_empty_model(self):
        self.gone("claude")
        self.assertEqual(self.sh("init", "--defaults"), 0, self.err)
        w = config.load()["roles"]["worker"]
        self.assertEqual((w["tool"], w["model"]), ("opencode", ""))   # not the built-in claude model

    def test_bad_language(self):
        self.assertEqual(self.sh("init", "--defaults", "--lang", "fr"), 2)
        self.assertFalse(os.path.exists(self.cfgpath))


class TestProbe(FirstBase):
    def tool(self, pr, name):
        return [t for t in pr["tools"] if t["tool"] == name][0]

    def test_table_lists_found_runs_login(self):
        os.makedirs(os.path.join(self.home, ".codex"))
        open(os.path.join(self.home, ".codex", "auth.json"), "w").close()
        self.fake("opencode", version_rc=1)
        pr = firstrun.probe(config.load())
        self.assertTrue(pr["tmux"])
        c, o, x = self.tool(pr, "claude"), self.tool(pr, "opencode"), self.tool(pr, "codex")
        self.assertEqual((c["runs"], c["version"]), (True, "claude 1.0 (fake)"))
        self.assertEqual(c["login"], "unknown" if sys.platform == "darwin" else "no")
        self.assertEqual(x["login"], "yes")
        self.assertEqual(o["runs"], False)
        self.assertIsNone(self.tool(pr, "gemini")["path"])
        self.assertEqual(firstrun.usable(pr), ["claude"])             # opencode does not run, codex is headless
        t = firstrun.table(pr, "en")
        self.assertIn("Codex (codex)", t)
        self.assertIn("headless only", t)

    def test_api_key_variable_counts_as_logged_in(self):
        os.environ["ANTHROPIC_API_KEY"] = "x"
        self.assertEqual(self.tool(firstrun.probe(config.load()), "claude")["login"], "yes")

    def test_missing_tmux_says_how_to_install(self):
        os.environ["SHEPHERD_TMUX"] = os.path.join(self.t, "nowhere", "tmux")
        self.assertEqual(self.sh("init", "--defaults", "--lang", "zh"), 0, self.err)
        self.assertIn(i18n.pack("zh")["tmux_missing"], self.out)
        self.assertIn("sudo apt install tmux", self.out)

    def test_no_agent_cli(self):
        for t in ("claude", "opencode", "codex"):
            self.gone(t)
        self.assertEqual(self.sh("init", "--defaults", "--lang", "de"), 0, self.err)
        self.assertIn(i18n.pack("de")["no_cli"], self.out)
        os.remove(self.cfgpath)
        self.stdin("en\n")
        self.assertEqual(self.sh("op"), 2)                              # first-time mode stops, writes nothing
        self.assertIn(i18n.pack("en")["no_cli"], self.out)
        self.assertFalse(os.path.exists(self.cfgpath))


class TestFirstTime(FirstBase):
    def test_op_without_config_asks_language_and_starts_setup(self):
        self.stdin("de\n")
        self.assertEqual(self.sh("op"), 0, self.err)
        self.assertIn(i18n.ASK_LANG.strip(), self.out)
        self.assertIn(i18n.pack("de")["probe_title"], self.out)
        self.assertNotIn("INBOX NOT RUNNING", self.out)
        self.assertIn("exec: ", self.out)
        self.assertEqual(self.conf()["setup"]["stage"], "chat")
        self.assertEqual(self.conf()["lang"], "de")
        prompt = [r for r in self.rows() if r["role"] == "operator"][0]["prompt_path"]
        text = read(prompt)
        self.assertIn("ERSTEINRICHTUNG", text)
        self.assertIn("setup-answers.json", text)
        self.assertIn("Claude Code (claude)", text)                    # the probe table goes in
        self.assertIn("shepherd init --finish", text)                  # the steps, even without the skill installed

    def test_whole_setup_with_answers_trial_and_finish(self):
        self.assertEqual(self.sh("init", "--lang", "en"), 0, self.err)   # same as op with no config
        self.assertEqual(self.conf()["setup"]["stage"], "chat")
        logs = os.path.join(self.t, "logs")
        ans = os.path.join(self.t, "answers.json")
        with open(ans, "w") as f:
            json.dump({"lang": "en", "purpose": "a test", "project_dir": self.work, "log_dir": logs,
                       "leads": [{"name": "alpha", "owns": "everything"}],
                       "roles": {"worker": {"tool": "claude", "model": "sonnet", "effort": "low"},
                                 "bulk": {"tool": "opencode", "model": "p/cheap"}},
                       "operator": {"tool": "claude", "model": "opus", "effort": "medium"},
                       "max_live": 1}, f)
        self.assertEqual(self.sh("init", "--answers", ans), 0, self.out + self.err)
        c = self.conf()
        self.assertEqual(c["setup"]["stage"], "trial")
        self.assertEqual(c["leads"], [{"name": "alpha", "owns": "everything"}])
        self.assertEqual(c["limits"], {"max_live": 1})
        cfg = config.load()
        self.assertEqual(set(cfg["roles"]), {"operator", "worker", "bulk"})
        self.assertEqual(cfg["operator"]["handover_dir"], os.path.join(logs, "handover"))
        self.assertIn("all set", self.out)                              # doctor ran
        m = re.search(r"trial: shepherd start --role (\S+) --name (\S+) --prompt (\S+) --cwd (\S+)", self.out)
        role, name, tp, cwd = m.groups()
        self.assertEqual((role, name), ("worker", "trial-" + datetime.datetime.now().strftime("%m%d")))
        # not finished before the trial went through
        self.assertEqual(self.sh("init", "--finish"), 3)
        c.update(FAST)
        with open(self.cfgpath, "w", encoding="utf-8") as f:
            json.dump(c, f)
        os.environ["FAKE_LOG"] = os.path.join(logs, name + ".md")
        self.assertEqual(self.sh("start", "--role", role, "--name", name, "--prompt", tp, "--cwd", cwd), 0, self.err)
        time.sleep(0.5)
        wire(self.t, name, self.row(name))
        # max_live 1: a second session is refused
        p, _ = self.prompt("w2")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w2", "--prompt", p, "--cwd", self.work), 2)
        self.assertIn("max_live", self.err)
        self.assertEqual(self.sh("send", name, "--text", "hello"), 0, self.out + self.err)
        self.assertIn("verified", self.out)
        self.assertEqual(self.sh("inbox", "--once"), 0, self.err)
        self.assertIn("done · fake agent delivered", self.out)
        self.assertEqual(self.sh("status", name), 0, self.err)
        self.assertEqual(self.row(name)["state"], "done")
        self.assertEqual(self.sh("close", name), 0, self.err)
        self.assertEqual(self.sh("init", "--finish"), 0, self.err)
        self.assertEqual(self.conf()["setup"]["stage"], "done")
        # setup done: the next operator gets the normal launch prompt, not the setup one
        cfg = config.load()
        _, text = cli.op_prompt(cfg, cli.operator_fields(cfg, seq=2))
        self.assertNotIn("FIRST-TIME", text)
        self.assertIn("the operator", text)

    def test_answers_with_an_unknown_tool_write_nothing(self):
        self.assertEqual(self.sh("init", "--defaults"), 0)
        before = read(self.cfgpath)
        ans = os.path.join(self.t, "a.json")
        with open(ans, "w") as f:
            json.dump({"roles": {"w": {"tool": "nosuch"}}}, f)
        self.assertEqual(self.sh("init", "--answers", ans, "--force"), 2)
        self.assertIn("unknown tool", self.err)
        self.assertEqual(read(self.cfgpath), before)

    def test_answers_do_not_replace_a_finished_config_without_force(self):
        self.assertEqual(self.sh("init", "--defaults"), 0)
        ans = os.path.join(self.t, "a.json")
        with open(ans, "w") as f:
            json.dump({"roles": {"worker": {"tool": "claude"}}}, f)
        self.assertEqual(self.sh("init", "--answers", ans), 2)


class TestExample(Base):
    def test_multi_line_desk_config_loads_and_names_match(self):
        path = os.path.join(REPO, "examples", "multi-line-desk", "config.json")
        cfg = config.load(path)
        name = cfg["operator"]["name"].format(mmdd="1125", seq=1)
        self.assertTrue(re.match(cfg["naming"]["pattern"], name), name)
        self.assertTrue(re.match(cfg["naming"]["pattern"], "B-1125-r042-parser-fix-cc"))
        for line in ("- [status UTC 14:05] waiting for owner · x", "[status 09:00] done · y"):
            m = re.search(cfg["status"]["line_re"], line)
            self.assertTrue(m and config.state_of(cfg, m.group("word")), line)


class TestOneInbox(Base):
    def test_second_looping_inbox_prints_the_first_pid_and_exits_0(self):
        cfg = config.load()
        fd, holder = dispatch.inbox_lock(cfg)
        self.assertIsNotNone(fd)
        try:
            t0 = time.time()
            self.assertEqual(self.sh("inbox", "--interval", "30"), 0)
            self.assertLess(time.time() - t0, 5)
            self.assertIn("already running (pid %d)" % os.getpid(), self.out)
            # --wake next to a running inbox only watches the inbox file (no second scanner)
            dispatch.mark_woken(cfg)
            dispatch.notify(cfg, "w1", "please look")
            self.assertEqual(self.sh("inbox", "--wake", "--interval", "30"), 0)
            self.assertLess(time.time() - t0, 5)
            self.assertIn("watching", self.out)
            self.assertIn("!! w1: please look", self.out)
            self.assertEqual(self.sh("inbox", "--once"), 0)             # --once is not a second loop
        finally:
            os.close(fd)
        fd, holder = dispatch.inbox_lock(cfg)                          # let go: can be taken again
        self.assertIsNotNone(fd)
        os.close(fd)

    def test_two_processes(self):
        env = dict(os.environ, PYTHONPATH=REPO)
        cmd = [sys.executable, "-m", "shepherd", "inbox", "--interval", "30"]
        first = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(first.wait)
        self.addCleanup(first.kill)
        hb = dispatch.heartbeat_path(config.load())
        for _ in range(100):
            if os.path.exists(hb):
                break
            time.sleep(0.1)
        second = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already running (pid %d)" % first.pid, second.stdout)
        self.assertIsNone(first.poll())


if __name__ == "__main__":
    unittest.main()
