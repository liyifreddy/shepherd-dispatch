"""a hung resident inbox must not keep the registry locked.
Reads of the registry take no lock; a write waits at most registry.lock_timeout seconds and names the
holder; every log read in a pass has a timeout (a FIFO with no writer stands in for a disk that does not
answer); a hung inbox is replaced by the next command, `shepherd inbox restart` does it by hand, and one
that cannot be killed (state D, stood in for by a _signal that does nothing) gets its locks moved aside.
A pass that does not end writes every thread's stack and exits."""
import fcntl
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from test_dispatch import D  # noqa: E402
from shepherd import cli, config, dispatch, registry  # noqa: E402

# A resident inbox stuck in the middle of a pass: holds inbox.lock (its pid inside), a stale heartbeat,
# and - like pid 1378 on 12-02 - a shared lock on sessions.tsv.lock. argv: state_dir, age of heartbeat.
HUNG = r'''
import fcntl, json, os, sys, time
sd, age = sys.argv[1], float(sys.argv[2])
fd = os.open(os.path.join(sd, "inbox.lock"), os.O_RDWR | os.O_CREAT)
fcntl.flock(fd, fcntl.LOCK_EX); os.ftruncate(fd, 0); os.write(fd, str(os.getpid()).encode())
code = sys.argv[3] if len(sys.argv) > 3 else ""
json.dump({"pid": os.getpid(), "time": time.time() - age, "interval": 60, "wake": False, "exited": "",
           "code": code}, open(os.path.join(sd, "inbox_heartbeat.json"), "w"))
lk = open(os.path.join(sd, "sessions.tsv.lock"), "a")
fcntl.flock(lk, fcntl.LOCK_SH)
open(os.path.join(sd, "hung.ready"), "w").close()
while True:
    time.sleep(0.05)
'''


class BaseHung(D):
    def setUp(self):
        super().setUp()
        self.cfg(registry={"lock_timeout": 0.5}, inbox={"interval": 0.1, "term_wait": 1, "kill_wait": 1})
        self.procs = []
        self.addCleanup(self._kill_all)

    def _kill_all(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        cfg = config.load()
        try:
            hb = json.load(open(dispatch.heartbeat_path(cfg)))
            if hb.get("pid") and all(hb["pid"] != p.pid for p in self.procs) and not dispatch._gone(hb["pid"]):
                os.kill(hb["pid"], 9)
        except (OSError, ValueError):
            pass

    def hung_inbox(self, age=1000, code=""):
        cfg = config.load()
        sd = cfg["state_dir"]
        os.makedirs(sd, exist_ok=True)
        p = os.path.join(self.t, "hung_inbox.py")
        open(p, "w").write(HUNG)
        proc = subprocess.Popen([sys.executable, p, sd, str(age), code or dispatch.code_version()])
        self.procs.append(proc)
        for _ in range(250):
            if os.path.exists(os.path.join(sd, "hung.ready")):
                break
            time.sleep(0.02)
        os.remove(os.path.join(sd, "hung.ready"))
        return cfg, proc

    def gone_within(self, proc, secs=5):
        end = time.time() + secs
        while time.time() < end:
            if proc.poll() is not None:
                return True
            time.sleep(0.05)
        return False


class Reads(BaseHung):
    def test_load_takes_no_lock(self):
        self.reg("w1")
        cfg = config.load()
        lk = open(registry.path(cfg) + ".lock", "a")
        fcntl.flock(lk, fcntl.LOCK_EX)              # a writer holds it
        try:
            t0 = time.time()
            rows = registry.load(cfg)
            self.assertLess(time.time() - t0, 0.5)
            self.assertEqual([r["name"] for r in rows], ["w1"])
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
            lk.close()

    def test_scan_holds_no_registry_lock_while_a_log_does_not_answer(self):
        """A FIFO with no writer: open() blocks like a log on a disk that does not answer."""
        self.cfg(registry={"lock_timeout": 0.5}, inbox={"interval": 0.1, "log_timeout": 0.3})
        self.reg("w1")
        fifo = os.path.join(self.t, "logs", "stuck.md")
        os.mkfifo(fifo)
        with registry.locked(config.load()) as rows:
            registry.find(rows, "w1")["log_path"] = fifo
        self.addCleanup(self._release_fifo, fifo)
        cfg = config.load()
        done = {}
        th = threading.Thread(target=lambda: done.setdefault("lines", dispatch.scan_once(cfg)))
        th.start()
        time.sleep(0.1)                              # the scan is now waiting on the log
        t0 = time.time()
        with registry.locked(cfg, timeout=0.5) as rows:   # what start / close / send do
            rows.append(dict(registry.find(rows, "w1"), name="w2", log_path=""))
        self.assertLess(time.time() - t0, 0.5)
        th.join(5)
        self.assertFalse(th.is_alive())
        self.assertTrue(any("w1's log was skipped" in l for l in done["lines"]), done)
        # next pass: the stuck read is still there; no second helper thread, skipped at once
        n = threading.active_count()
        t0 = time.time()
        dispatch.scan_once(cfg)
        self.assertLess(time.time() - t0, 0.25)
        self.assertEqual(threading.active_count(), n)
        self.assertNotIn("skipped", self.inbox().split("w1's log was skipped", 1)[1])   # said once

    def _release_fifo(self, fifo):
        try:
            fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            os.close(fd)
        except OSError:
            pass
        for t in list(dispatch._log_readers.values()):
            t.join(2)
        dispatch._log_readers.clear()

    def test_pass_budget_leaves_the_rest_for_next_pass(self):
        self.cfg(inbox={"interval": 0.1, "pass_budget": 0.0001})
        log = self.reg("w1")
        self.write(log, "【状态 10:00】running · x\n")
        cfg = config.load()
        orig = dispatch._read_log
        dispatch._read_log = lambda p, t: (time.sleep(0.01), orig(p, t))[1]
        try:
            self.reg("w2")
            out = dispatch.scan_once(cfg)
        finally:
            dispatch._read_log = orig
        self.assertTrue(any("pass budget" in l for l in out), out)


class LockLimit(BaseHung):
    def test_start_reports_holder_instead_of_waiting(self):
        """Somebody (not our inbox) holds the registry lock: start gives up after lock_timeout, names it."""
        cfg = config.load()
        os.makedirs(cfg["state_dir"], exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c",
                                   "import fcntl,sys,time; f=open(sys.argv[1],'a'); fcntl.flock(f, fcntl.LOCK_SH);"
                                   "open(sys.argv[2],'w').close(); time.sleep(60)",
                                   registry.path(cfg) + ".lock", os.path.join(self.t, "h.ready")])
        self.procs.append(holder)
        for _ in range(250):
            if os.path.exists(os.path.join(self.t, "h.ready")):
                break
            time.sleep(0.02)
        p, log = self.prompt("s1")
        t0 = time.time()
        code = self.sh("start", "--name", "s1", "--tool", "claude", "--prompt", p, "--cwd", self.work)
        self.assertEqual(code, 5, self.out + self.err)
        self.assertLess(time.time() - t0, 5)
        self.assertIn("held by pid %d" % holder.pid, self.err)
        self.assertIn("python", self.err)                    # what it is: /proc/<pid>/comm
        self.assertIn("nothing done", self.err)

    def test_zh_message(self):
        self.cfg(language="zh", registry={"lock_timeout": 0.3}, inbox={"interval": 0.1})
        e = registry.LockBusy("/x/sessions.tsv.lock", [(os.getpid(), "READ")], 7.2)
        cfg = config.load()
        import io
        from contextlib import redirect_stderr
        buf = io.StringIO()
        with redirect_stderr(buf):
            self.assertEqual(cli.lock_busy(cfg, e), 5)
        self.assertIn("sessions.tsv 的锁被 pid %d" % os.getpid(), buf.getvalue())
        self.assertIn("握着 7 秒", buf.getvalue())


class HungInbox(BaseHung):
    def test_next_command_replaces_a_hung_inbox(self):
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "1"
        cfg, proc = self.hung_inbox(age=1000)
        self.assertEqual(dispatch.inbox_hung(cfg), proc.pid)
        self.assertIn("resident shepherd inbox", dispatch.describe_pid(cfg, proc.pid))
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertTrue(self.gone_within(proc), "hung inbox still there")
        self.assertIn("was hung", self.err)
        self.assertIn("started a new one", self.err)
        hb = json.load(open(dispatch.heartbeat_path(cfg)))
        self.assertNotEqual(hb["pid"], proc.pid)
        p, log = self.prompt("s1")
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"
        self.assertEqual(self.sh("start", "--name", "s1", "--tool", "claude", "--prompt", p, "--cwd", self.work), 0, self.err)

    def test_fresh_inbox_is_left_alone(self):
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "1"
        cfg, proc = self.hung_inbox(age=0)
        self.assertIsNone(dispatch.inbox_hung(cfg))
        self.sh("ls")
        self.assertIsNone(proc.poll())

    def test_lock_busy_in_a_command_replaces_the_hung_holder_and_retries(self):
        """Autostart off (as in a worker): start meets the lock, sees its holder is the hung inbox,
        stops it and goes on - no human kill."""
        cfg, proc = self.hung_inbox(age=1000)
        p, log = self.prompt("s1")
        code = self.sh("start", "--name", "s1", "--tool", "claude", "--prompt", p, "--cwd", self.work)
        self.assertEqual(code, 0, self.out + self.err)
        self.assertTrue(self.gone_within(proc))
        self.assertIn("held by the hung inbox (pid %d)" % proc.pid, self.err)
        self.assertEqual(registry.find(registry.load(config.load()), "s1")["state"], "running")

    def test_inbox_restart_by_hand(self):
        cfg, proc = self.hung_inbox(age=0)            # not even stale: restart is for when a human says so
        self.assertEqual(self.sh("inbox", "restart"), 0, self.err)
        self.assertTrue(self.gone_within(proc))
        self.assertIn("old pid %d (stopped)" % proc.pid, self.out)
        new = int(self.out.rsplit("new pid ", 1)[1].split()[0])
        self.assertNotEqual(new, proc.pid)
        self.assertEqual(dispatch.lock_holder(config.load()), str(new))

    def test_zombie_counts_as_gone(self):
        z = subprocess.Popen([sys.executable, "-c", "pass"])
        self.procs.append(z)
        for _ in range(100):
            if dispatch._proc_state(z.pid) == "Z":
                break
            time.sleep(0.02)
        self.assertTrue(dispatch._gone(z.pid))


class CannotKill(BaseHung):
    def test_d_state_inbox_gets_its_locks_moved_aside(self):
        cfg, proc = self.hung_inbox(age=1000)
        orig = dispatch._signal
        dispatch._signal = lambda pid, sig: None      # like a process in D: signals do not land
        try:
            res = dispatch.stop_inbox(cfg, proc.pid, term_wait=0.2, kill_wait=0.2)
        finally:
            dispatch._signal = orig
        self.assertEqual(res["how"], "bypassed")
        names = sorted(os.path.basename(x).split(".stuck-")[0] for x in res["renamed"])
        self.assertEqual(names, ["inbox.lock", "sessions.tsv.lock"])
        self.assertIsNone(proc.poll())                # still "stuck", still holding the old files
        # new writers take the fresh lock file at once
        t0 = time.time()
        with registry.locked(cfg, timeout=0.5) as rows:
            rows.append({"name": "after", "state": "running"})
        self.assertLess(time.time() - t0, 0.5)
        self.assertIsNone(dispatch.lock_holder(cfg))
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertIn("COULD NOT BE KILLED", self.out)
        self.assertIn("inbox.lock.stuck-%d" % proc.pid, self.out)
        proc.kill()
        proc.wait()
        self.assertEqual(dispatch.bypass_banner(cfg), "")
        self.assertFalse(os.path.exists(dispatch._bypass_path(cfg)))

    def test_restart_bypasses_and_starts_new(self):
        cfg, proc = self.hung_inbox(age=1000)
        orig = dispatch._signal
        dispatch._signal = lambda pid, sig: None
        try:
            self.assertEqual(self.sh("inbox", "restart"), 0, self.err)
        finally:
            dispatch._signal = orig
        self.assertIn("(bypassed)", self.out)
        new = int(self.out.split("new pid ", 1)[1].split()[0])
        self.assertNotEqual(new, proc.pid)
        self.assertIn("COULD NOT BE KILLED", self.out)


class Watchdog(BaseHung):
    def test_stuck_pass_dumps_stacks_and_exits(self):
        self.cfg(inbox={"interval": 0.1, "pass_timeout": 1})
        code = ("import time, sys; from shepherd import config, dispatch\n"
                "def stuck_scan(cfg, from_start=False):\n"
                "    while True: pass\n"
                "dispatch.scan_once = stuck_scan\n"
                "dispatch.inbox_loop(config.load(), interval=0.1)\n")
        env = dict(os.environ, PYTHONPATH=ROOT)
        t0 = time.time()
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)
        self.assertLess(time.time() - t0, 15)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("stuck_scan", r.stderr)          # the frame it was stuck in, for next time
        self.assertIn("Timeout", r.stderr)
        # and one line a human can read in the inbox itself
        self.assertIn("did not finish in 1s", self.inbox())
        self.assertIn("inbox.out", self.inbox())


class SlowRegistry(BaseHung):
    """The registry file stands on a disk that does not answer (12-13: two passes stuck in
    registry._read, killed by the watchdog): a FIFO with no writer stands in for it."""

    def _fifo_registry(self):
        cfg = config.load()
        p = registry.path(cfg)
        os.replace(p, p + ".real")
        os.mkfifo(p)

        def undo():
            try:
                fd = os.open(p, os.O_WRONLY | os.O_NONBLOCK)
                os.close(fd)
            except OSError:
                pass
            for t in list(registry._slow_reader.values()):
                t.join(2)
            registry._slow_reader.clear()
            os.remove(p)
            os.replace(p + ".real", p)
        self.addCleanup(undo)
        return cfg

    def test_scan_gives_up_on_a_slow_registry(self):
        self.reg("w1")
        self.cfg(inbox={"registry_timeout": 0.3})
        cfg = self._fifo_registry()
        t0 = time.time()
        with self.assertRaises(registry.ReadSlow):
            dispatch.scan_once(cfg)
        self.assertLess(time.time() - t0, 2)
        n = threading.active_count()
        t0 = time.time()
        with self.assertRaises(registry.ReadSlow):        # still stuck: no second thread, at once
            dispatch.scan_once(cfg)
        self.assertLess(time.time() - t0, 0.2)
        self.assertEqual(threading.active_count(), n)

    def test_resident_inbox_skips_the_pass_and_lives(self):
        self.reg("w1")
        self.cfg(inbox={"registry_timeout": 0.3, "interval": 0.1, "pass_timeout": 5})
        self._fifo_registry()
        code = ("import threading; from shepherd import config, dispatch\n"
                "threading.Timer(2.0, lambda: __import__('os')._exit(0)).start()\n"
                "dispatch.inbox_loop(config.load(), interval=0.1)\n")
        env = dict(os.environ, PYTHONPATH=ROOT)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)       # alive until the timer, not killed by the watchdog
        self.assertIn("this pass is skipped, the next one tries again", r.stderr)
        self.assertNotIn("Timeout", r.stderr)

    def test_large_registry_reads_fast(self):
        self.reg("w1")
        cfg = config.load()
        with registry.locked(cfg) as rows:
            base = dict(rows[0])
            rows.extend(dict(base, name="old%05d" % i, state="closed") for i in range(20000))
        t0 = time.time()
        rows = registry.load_timed(cfg, 20)
        self.assertEqual(len(rows), 20001)
        self.assertLess(time.time() - t0, 3)
        t0 = time.time()
        dispatch.scan_once(cfg)
        self.assertLess(time.time() - t0, 5)


if __name__ == "__main__":
    import unittest
    unittest.main()
