"""a session never inherits who it is. `start` / `resume` set SHEPHERD_ROLE (the session's
own role, unset when it has none) and SHEPHERD_NAME on the command line, over whatever the shell or the
tmux server had; the tmux server is started without them and `up` drops them from its global
environment; the Stop hook and `inbox --wake` know the operator by role AND registered name, so a
worker that inherited the operator's role is let go and cannot start (or replace) a waker."""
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
from shepherd import cli, config, dispatch, registry  # noqa: E402

LEAK = {"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": "op-leak"}


class BaseIdentity(D):
    def setUp(self):
        super().setUp()
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"
        c = {k: dict(v) for k, v in FAST.items()}
        c["operator"] = {"cwd": self.work, "name": "op-{mmdd}"}
        c["resume"] = {"gap_seconds": 0, "verify_seconds": 2}
        self.write_config(c)
        self.procs = []
        self.addCleanup(self._kill)

    def _kill(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()

    def tmux_state(self):
        with open(os.environ["FAKE_TMUX_STATE"]) as fh:
            return json.load(fh)

    def agent_env(self, n=-1, wait=10):
        end = time.time() + wait
        while time.time() < end:
            if os.path.exists(os.environ["FAKE_CALLS"]):
                calls = [json.loads(x) for x in open(os.environ["FAKE_CALLS"]).read().splitlines()]
                if len(calls) >= (n + 1 if n >= 0 else 1):
                    return calls[n]["env_shepherd"]
            time.sleep(0.05)
        self.fail("no agent call")

    def start(self, name, role="lead"):
        p, _ = self.prompt(name)
        self.assertEqual(self.sh("start", "--role", role, "--name", name, "--prompt", p, "--cwd", self.work),
                         0, self.err)

    def start_op(self):
        self.assertEqual(self.sh("op"), 0, self.err)
        return self.out.split("operator: ", 1)[1].split(" ", 1)[0]


class ChildEnv(BaseIdentity):
    def test_start_from_operator_shell_sets_own_role_and_name(self):
        os.environ.update(LEAK)                       # `shepherd start` run in the operator's shell
        self.start("w1")
        self.assertEqual(self.agent_env(), {"SHEPHERD_ROLE": "lead", "SHEPHERD_NAME": "w1"})
        # the tmux server it started does not keep the operator's identity either
        self.assertEqual(self.tmux_state().get("_server_env"), {})

    def test_window_of_a_leaky_server_gets_its_own(self):
        # a server started by an older version from the operator's shell: global env has the operator's
        sess = cli.tmux_names(config.load(), "w2")[0]
        with open(os.environ["FAKE_TMUX_STATE"], "w") as fh:
            json.dump({sess: ["old"], "_server_env": dict(LEAK)}, fh)
        self.start("w2")
        self.assertEqual(self.agent_env(), {"SHEPHERD_ROLE": "lead", "SHEPHERD_NAME": "w2"})

    def test_no_role_unsets_role(self):
        self.assertEqual(cli.own_env("x", ""), ["-u", "SHEPHERD_ROLE", "SHEPHERD_NAME=x"])
        self.assertEqual(cli.own_env("x", "lead"), ["SHEPHERD_ROLE=lead", "SHEPHERD_NAME=x"])

    def test_resume_sets_own_role_and_name(self):
        self.start("w3")
        self.agent_env(0)
        registry.update(config.load(), "w3", state="closed")
        os.remove(os.environ["FAKE_TMUX_STATE"])          # a reboot: no server
        os.environ.update(LEAK)
        self.assertEqual(self.sh("resume", "w3"), 0, self.err + self.out)
        self.assertEqual(self.agent_env(1), {"SHEPHERD_ROLE": "lead", "SHEPHERD_NAME": "w3"})
        self.assertEqual(self.tmux_state().get("_server_env"), {})
        shell = cli.resume_shell(config.load(), self.row("w3"), {"SHEPHERD_ROLE": "operator"}, ["claude"])
        self.assertIn("SHEPHERD_ROLE=lead", shell)
        self.assertNotIn("SHEPHERD_ROLE=operator", shell)

    def test_op_sets_role_and_name(self):
        name = self.start_op()
        self.assertIn("SHEPHERD_ROLE=operator", self.out)
        self.assertIn("SHEPHERD_NAME=%s" % name, self.out)

    def test_up_drops_identity_from_the_server(self):
        sess = cli.tmux_names(config.load(), "x")[0]
        with open(os.environ["FAKE_TMUX_STATE"], "w") as fh:
            json.dump({sess: ["shepherd"], "_server_env": dict(LEAK)}, fh)
        os.environ.update(LEAK)
        self.sh("up")
        self.assertEqual(self.tmux_state().get("_server_env"), {}, self.err + self.out)

    def test_up_starts_the_server_clean(self):
        os.environ.update(LEAK)
        self.sh("up")
        self.assertIn("created tmux session", self.out, self.err)
        self.assertEqual(self.tmux_state().get("_server_env"), {})


class Identity(BaseIdentity):
    def hook(self, env):
        cfg = config.load()
        cfg["inbox"]["stop_hook_wait"] = 0
        return cli.hook_stop(cfg, {"session_id": "s"}, env)

    def test_identity_and_hook_four_ways(self):
        op = self.start_op()
        self.reg("w1")
        cfg = config.load()
        cases = [
            ({"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": op}, "operator", True),
            ({"SHEPHERD_ROLE": "operator"}, "operator", True),          # an older `op`: role only
            ({"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": "w1"}, "worker", False),   # inherited role
            ({"SHEPHERD_ROLE": "lead", "SHEPHERD_NAME": "w1"}, "worker", False),
            ({"SHEPHERD_NAME": "w1"}, "worker", False),
            ({}, "", False),
        ]
        for env, who, blocks in cases:
            self.assertEqual(cli.session_identity(cfg, env), who, env)
            self.assertEqual(bool(self.hook(env)), blocks, env)

    def test_handed_over_operator_name_is_not_the_operator(self):
        op = self.start_op()
        registry.update(config.load(), op, state="done")
        env = {"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": op}
        self.assertEqual(cli.session_identity(config.load(), env), "worker")
        self.assertIsNone(self.hook(env))


class Waker(BaseIdentity):
    def run_wake(self, env, wait=True):
        e = dict(os.environ, PYTHONPATH=ROOT)
        for k in ("SHEPHERD_ROLE", "SHEPHERD_NAME"):
            e.pop(k, None)
        e.update(env)
        p = subprocess.Popen([sys.executable, "-m", "shepherd", "inbox", "--wake", "--interval", "0.1"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=e, cwd=self.t)
        self.procs.append(p)
        if wait:
            end = time.time() + 10
            while time.time() < end and dispatch.waker_alive(config.load()):
                time.sleep(0.05)
            self.assertEqual(dispatch.waker_alive(config.load()), "")
        return p

    def test_worker_wake_refused_and_operator_waker_kept(self):
        op = self.start_op()
        self.reg("w1")
        mine = self.run_wake({"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": op})
        with open(dispatch.waker_path(config.load())) as fh:
            pid = json.load(fh)["pid"]
        for env in ({"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": "w1"}, {"SHEPHERD_NAME": "w1"}):
            w = self.run_wake(env, wait=False)
            out, _ = w.communicate(timeout=20)
            self.assertEqual(w.returncode, 0, out)
            self.assertIn("you are not the operator (w1)", out)
            self.assertNotIn("replaced", out)
        self.assertIsNone(mine.poll())                 # the operator's waker still waits
        self.assertEqual(dispatch.waker_alive(config.load()), "")
        with open(dispatch.waker_path(config.load())) as fh:
            self.assertEqual(json.load(fh)["pid"], pid)

    def test_operator_and_plain_shell_still_wake(self):
        self.start_op()
        p = self.run_wake({"SHEPHERD_ROLE": "operator"})          # operator started by an older `op`
        q = self.run_wake({})                                      # a plain shell (a person) replaces it
        out, _ = p.communicate(timeout=20)
        self.assertIn("replaced by a newer inbox --wake", out)
        self.assertIsNone(q.poll())

    def test_zh_words(self):
        c = json.load(open(os.environ["SHEPHERD_CONFIG"]))
        c["language"] = "zh"
        self.write_config(c)
        self.start_op()
        self.reg("w1")
        w = self.run_wake({"SHEPHERD_ROLE": "operator", "SHEPHERD_NAME": "w1"}, wait=False)
        out, _ = w.communicate(timeout=20)
        self.assertIn("你不是总务（w1），不用挂 inbox --wake", out)


if __name__ == "__main__":
    import unittest
    unittest.main()
