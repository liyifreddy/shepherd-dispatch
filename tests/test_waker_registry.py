"""the waker (`inbox --wake`) registers itself in waker.json while it waits and removes it when
it exits, its last line says how to re-arm; every command run outside a worker prints a first line while
an operator is registered and nobody waits; `shepherd hook stop` (Claude Code Stop hook) holds only the
operator (SHEPHERD_ROLE, set by `op`) while no waker waits, and lets go on any error."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from test_dispatch import D  # noqa: E402
from shepherd import cli, config, dispatch, registry  # noqa: E402


class Waker(D):
    def setUp(self):
        super().setUp()
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"
        self.cfg(operator={"cwd": self.work, "name": "op-{mmdd}"}, inbox={"interval": 0.1})
        self.procs = []
        self.addCleanup(self._kill)

    def _kill(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()

    def start_op(self):
        self.assertEqual(self.sh("op"), 0, self.err)
        return self.out.split("operator: ", 1)[1].split(" ", 1)[0]

    def waker(self):
        env = dict(os.environ, PYTHONPATH=ROOT)
        p = subprocess.Popen([sys.executable, "-m", "shepherd", "inbox", "--wake", "--interval", "0.1"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=self.t)
        self.procs.append(p)
        end = time.time() + 10
        while time.time() < end and dispatch.waker_alive(config.load()):
            time.sleep(0.05)
        self.assertEqual(dispatch.waker_alive(config.load()), "")
        return p

    def hook(self, data, role="operator", extra=None):
        env = dict(os.environ, PYTHONPATH=ROOT, **(extra or {}))
        env.pop("SHEPHERD_ROLE", None)
        if role is not None:
            env["SHEPHERD_ROLE"] = role
        t0 = time.time()
        r = subprocess.run([sys.executable, "-m", "shepherd", "hook", "stop"], input=json.dumps(data),
                           capture_output=True, text=True, env=env, cwd=self.t, timeout=30)
        return r, time.time() - t0

    # ---- registration
    def test_waker_registers_and_clears_with_rearm_last(self):
        cfg = config.load()
        self.assertTrue(dispatch.waker_alive(cfg))
        p = self.waker()
        self.assertEqual(self.sh("notify", "--from", "w1", "done"), 0, self.err)
        out, _ = p.communicate(timeout=15)
        self.assertEqual(out.strip().splitlines()[-1], cfg["inbox"]["rearm_line"])
        self.assertIn("WAKE:", out)
        self.assertFalse(os.path.exists(dispatch.waker_path(cfg)))
        self.assertEqual(dispatch.waker_alive(cfg), "no inbox --wake waiting")

    def test_killed_waker_is_seen_gone(self):
        cfg = config.load()
        p = self.waker()
        p.kill()
        p.wait()
        self.assertIn("is gone", dispatch.waker_alive(cfg))

    def test_term_clears(self):
        cfg = config.load()
        p = self.waker()
        p.terminate()
        p.communicate(timeout=10)
        self.assertFalse(os.path.exists(dispatch.waker_path(cfg)))

    def test_stale_waker(self):
        cfg = config.load()
        os.makedirs(cfg["state_dir"], exist_ok=True)
        with open(dispatch.waker_path(cfg), "w") as fh:
            json.dump({"pid": os.getpid(), "time": time.time() - 3600, "interval": 5}, fh)
        self.assertIn("silent since", dispatch.waker_alive(cfg))

    # ---- first line
    def test_banner_first_line_only_with_operator(self):
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertNotIn("NOBODY WAITS", self.out)              # no operator registered: quiet
        self.start_op()
        self.sh("ls")
        self.assertTrue(self.out.startswith("NOBODY WAITS ON THE INBOX (no inbox --wake waiting)"), self.out)
        self.sh("status")
        self.assertTrue(self.out.startswith("NOBODY WAITS"), self.out)
        self.sh("ls", "--tsv")
        self.assertNotIn("NOBODY WAITS", self.out)
        p = self.waker()
        self.sh("ls")
        self.assertNotIn("NOBODY WAITS", self.out)
        p.kill()
        p.wait()
        self.cfg(operator={"cwd": self.work, "name": "op-{mmdd}"}, inbox={"interval": 0.1, "warn_no_waker": False})
        self.sh("ls")
        self.assertNotIn("NOBODY WAITS", self.out)

    def test_banner_zh(self):
        self.cfg(language="zh", operator={"cwd": self.work, "name": "op-{mmdd}"}, inbox={"interval": 0.1})
        self.start_op()
        self.sh("ls")
        self.assertTrue(self.out.startswith("没人在等收件箱（"), self.out)
        self.assertIn("挂 shepherd inbox --wake（run_in_background；Code Mode", self.out.splitlines()[0])

    def test_not_shown_inside_worker(self):
        self.start_op()
        self.reg("w1")
        os.environ["SHEPHERD_NAME"] = "w1"
        self.sh("ls")
        self.assertNotIn("NOBODY WAITS", self.out)

    def test_op_sets_role(self):
        self.start_op()
        self.assertIn("SHEPHERD_ROLE=operator", self.out)

    # ---- the Stop hook: four cases
    def test_hook_blocks_without_waker(self):
        r, secs = self.hook({"session_id": "s1", "stop_hook_active": False})
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d["decision"], "block")
        self.assertIn("shepherd inbox --wake", d["reason"])
        self.assertLess(secs, 15)

    def test_hook_lets_go_with_waker(self):
        self.waker()
        r, secs = self.hook({"session_id": "s1", "stop_hook_active": False})
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertLess(secs, 5)

    def test_hook_waits_for_a_waker_just_started(self):
        cfg = config.load()
        env = dict(os.environ, PYTHONPATH=ROOT)
        later = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1); import subprocess, sys; "
                                  "subprocess.Popen([sys.executable, '-m', 'shepherd', 'inbox', '--wake', "
                                  "'--interval', '0.1'], stdout=subprocess.DEVNULL); time.sleep(30)"],
                                 env=env, cwd=self.t)
        self.procs.append(later)
        r, _ = self.hook({"session_id": "s1"})
        self.assertEqual(r.stdout, "")
        with open(dispatch.waker_path(cfg)) as fh:
            pid = json.load(fh)["pid"]
        os.kill(pid, 15)

    def test_hook_not_operator(self):
        for role in (None, "", "worker"):
            r, secs = self.hook({"session_id": "s1"}, role=role)
            self.assertEqual((r.returncode, r.stdout), (0, ""), (role, r.stderr))
        r, _ = self.hook({"session_id": "s1"}, extra={"SHEPHERD_ROLE": "operator"}, role="operator")
        self.assertIn("block", r.stdout)                      # sanity: the same call as operator blocks

    def test_hook_error_lets_go(self):
        with open(os.environ["SHEPHERD_CONFIG"], "w") as fh:
            fh.write("{ not json")
        r, _ = self.hook({"session_id": "s1"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.write_config({"inbox": {"interval": 0.1}})
        r = subprocess.run([sys.executable, "-m", "shepherd", "hook", "stop"], input="garbage{",
                           capture_output=True, text=True, cwd=self.t, timeout=30,
                           env=dict(os.environ, PYTHONPATH=ROOT, SHEPHERD_ROLE="operator"))
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_hook_off_by_config(self):
        self.write_config({"inbox": {"interval": 0.1, "stop_hook": False}})
        r, _ = self.hook({"session_id": "s1"})
        self.assertEqual(r.stdout, "")

    def test_hook_lets_go_after_max_blocks(self):
        cfg = config.cfg = config.load()
        cfg["inbox"]["stop_hook_wait"] = 0
        env = {"SHEPHERD_ROLE": "operator"}
        got = [cli.hook_stop(cfg, {"session_id": "s", "stop_hook_active": i > 0}, env) for i in range(4)]
        self.assertTrue(all(got[:3]), got)
        self.assertIsNone(got[3])
        self.assertTrue(cli.hook_stop(cfg, {"session_id": "s", "stop_hook_active": False}, env))  # a new turn

    def test_doctor_reports_hook(self):
        home = os.path.join(self.t, "home")
        os.makedirs(os.path.join(home, ".claude"))
        os.environ["HOME"] = home
        self.sh("doctor")
        self.assertIn("operator Stop hook (holds the operator while no `inbox --wake` waits): not installed", self.out)
        self.assertIn("shepherd hook stop", self.out)
        snippet = subprocess.run([sys.executable, "-m", "shepherd", "hook", "snippet"], capture_output=True,
                                 text=True, env=dict(os.environ, PYTHONPATH=ROOT)).stdout
        with open(os.path.join(home, ".claude", "settings.json"), "w") as fh:
            fh.write(snippet)
        self.sh("doctor")
        self.assertIn("operator Stop hook (holds the operator while no `inbox --wake` waits): %s"
                      % os.path.join(home, ".claude", "settings.json"), self.out)
