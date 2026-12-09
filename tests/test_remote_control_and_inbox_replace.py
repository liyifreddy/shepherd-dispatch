"""op starts the operator with Remote Control when configured; an inbox left over from older code
is replaced by the next shepherd command (only when its pid really is a shepherd inbox)."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, dispatch

OLD = r'''
import fcntl, json, os, sys, time
sd = sys.argv[1]
fd = os.open(os.path.join(sd, "inbox.lock"), os.O_RDWR | os.O_CREAT)
fcntl.flock(fd, fcntl.LOCK_EX); os.ftruncate(fd, 0); os.write(fd, str(os.getpid()).encode())
json.dump({"pid": os.getpid(), "time": time.time(), "interval": 60, "wake": False, "exited": ""},
          open(os.path.join(sd, "inbox_heartbeat.json"), "w"))
open(os.path.join(sd, "old.ready"), "w").close()
time.sleep(60)
'''


class RemoteControl(D):
    def setUp(self):
        super().setUp()
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"

    def tearDown(self):
        os.environ.pop("SHEPHERD_OP_NOEXEC", None)
        os.environ.pop("SHEPHERD_INBOX_AUTOSTART", None)
        super().tearDown()

    def test_off_by_default(self):
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertNotIn("--remote-control", self.out)

    def test_on_new_and_resume(self):
        self.cfg(operator={"cwd": self.work, "remote_control": True, "name": "op-{mmdd}"})
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        name = self.out.split("operator: ", 1)[1].split(" ", 1)[0]
        self.assertIn("claude --remote-control %s" % name, self.out)
        self.assertIn("answer y once", self.out)
        self.assertEqual(self.sh("op"), 0, self.err)          # registers it (NOEXEC)
        self.assertIn("--remote-control", self.out)
        from shepherd import registry
        registry.update(config.load(), name, native_id="sid-x")
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertIn("resumed", self.out)
        self.assertIn("claude --remote-control %s --resume sid-x" % name, self.out)

    def test_other_tool_ignores_and_doctor_says(self):
        self.cfg(operator={"cwd": self.work, "remote_control": True},
                 roles={"operator": {"tool": "opencode", "model": "m"}, "worker": {"tool": "claude"}})
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertNotIn("--remote-control", self.out)
        self.sh("doctor")
        self.assertIn("opencode has no Remote Control; ignored", self.out)

    def test_role_flag_for_start(self):
        from shepherd import adapters, cli
        cfg = config.load()
        ad = adapters.get(cfg, "claude")
        self.assertEqual(cli.with_rc(ad, ["claude", "--model", "x", "PROMPT"], "w1", True),
                         ["claude", "--remote-control", "w1", "--model", "x", "PROMPT"])
        self.assertEqual(cli.with_rc(ad, ["claude", "P"], "w1", False), ["claude", "P"])


class Replace(D):
    def spawn(self, script_name):
        cfg = config.load(); sd = cfg["state_dir"]; os.makedirs(sd, exist_ok=True)
        d = os.path.join(self.t, "bin"); os.makedirs(d, exist_ok=True)
        p = os.path.join(d, script_name); open(p, "w").write(OLD)
        proc = subprocess.Popen([sys.executable, p, sd] + (["inbox"] if script_name == "shepherd" else ["x"]))
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait()))
        for _ in range(200):
            if os.path.exists(os.path.join(sd, "old.ready")):
                break
            time.sleep(0.02)
        return cfg, proc

    def test_old_code_inbox_replaced(self):
        cfg, proc = self.spawn("shepherd")
        self.assertEqual(dispatch.inbox_alive(cfg), "")
        self.assertEqual(dispatch.replace_old_inbox(cfg), proc.pid)
        proc.wait(timeout=5)
        self.assertIsNone(dispatch.lock_holder(cfg))

    def test_same_code_left_alone(self):
        cfg, proc = self.spawn("shepherd")
        hb = json.load(open(dispatch.heartbeat_path(cfg))); hb["code"] = dispatch.code_version()
        json.dump(hb, open(dispatch.heartbeat_path(cfg), "w"))
        self.assertIsNone(dispatch.replace_old_inbox(cfg))
        self.assertIsNone(proc.poll())

    def test_not_a_shepherd_inbox_left_alone(self):
        cfg, proc = self.spawn("other.py")
        self.assertIsNone(dispatch.replace_old_inbox(cfg))
        self.assertIsNone(proc.poll())

    def test_heartbeat_carries_code(self):
        cfg = config.load()
        dispatch.write_heartbeat(cfg, 60, False)
        self.assertEqual(json.load(open(dispatch.heartbeat_path(cfg)))["code"], dispatch.code_version())


if __name__ == "__main__":
    import unittest; unittest.main()
